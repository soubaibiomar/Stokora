"""Materialize committed STEP 09 Delta forecast marts by reloading exact persisted STEP 08 MLflow models (no retraining)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.gold.business_marts import publish_business_marts
from pipelines.ml.step08.features import build_p01_feature_frame
from pipelines.ml.step08.p02_seasonal import build_p02_seasonal_frame
from pipelines.ml.step08.publish import publish_forecast_marts
from pipelines.ml.step09.forecast_serving import reconcile_forecast_horizons, run_forward_inference
from pipelines.silver.business import build_silver_business, unpersist_silver
from pipelines.storage.bronze import spark_session


def _find_mlflow_model(mlruns_dir: Path, run_id: str) -> Path:
    for p in mlruns_dir.rglob("spark_pipeline_model"):
        if run_id in str(p):
            return p
    raise FileNotFoundError(f"Persisted MLflow spark_pipeline_model not found for run_id={run_id}")


def main() -> int:
    datasets_dir = Path(os.environ.get("STEP08_DATASETS_DIR", "/datasets"))
    step08_run_dir = Path(os.environ.get("STEP08_RUN_DIR", "/step08_run"))
    out_dir = Path(os.environ.get("STEP09_OUT_DIR", "/out"))
    out_dir.mkdir(parents=True, exist_ok=True)

    step08_res = json.loads((step08_run_dir / "step08_results.json").read_text(encoding="utf-8"))
    p01_run_id = step08_res["step08d"]["mlflow"]["p01_run_ids"]["mllib_gbt_regressor"]
    p02_reg_run_id = step08_res["step08d"]["mlflow"]["p02_run_ids"]["p02_rf_regressor"]
    p02_cls_run_id = step08_res["step08d"]["mlflow"]["p02_run_ids"]["p02_logistic_classifier"]
    mlruns_dir = step08_run_dir / "mlruns"

    p01_model_dir = _find_mlflow_model(mlruns_dir, p01_run_id)
    p02_reg_dir = _find_mlflow_model(mlruns_dir, p02_reg_run_id)
    p02_cls_dir = _find_mlflow_model(mlruns_dir, p02_cls_run_id)

    ds_root = datasets_dir / "seasonal_ml_s42"
    dataset_id = "simulator:sim-spec-v1-seasonal_ml-42"
    work = Path(tempfile.mkdtemp(prefix="step09_mat_", dir="/tmp"))
    bronze_root = work / "bronze"

    spark = spark_session()
    try:
        # 1. Ingest DATA-01 into Bronze + Silver and materialize A01/A02 Business Gold marts
        ingest_business_sim(spark, ds_root, bronze_root)
        silver = build_silver_business(spark, bronze_root, dataset_id)
        gold_root = out_dir / "business_gold"
        if not (gold_root / "business_snapshot_manifest" / "_delta_log").exists():
            publish_business_marts(spark, bronze_root, gold_root, dataset_id)
            print("MATERIALIZED business_gold", flush=True)

        # 2. Reload exact STEP 08 mllib_gbt_regressor and score locked 2025 test partition (NO retraining!)
        feat_df = build_p01_feature_frame(silver)
        test_df = feat_df.where((F.col("split") == "test") & F.col("y_observed_units").isNotNull())
        p01_model = PipelineModel.load(str(p01_model_dir))
        scored_test = p01_model.transform(test_df).withColumn("pred_nonneg", F.round(F.greatest(F.lit(0.0), F.col("prediction")), 4))

        daily_preds = scored_test.select(
            "dataset", "tenant_id", "site_id", "product_id", "category_id",
            "forecast_origin",
            F.col("horizon_day").cast("int").alias("horizon_day"),
            "target_date",
            F.col("pred_nonneg").alias("predicted_quantity"),
            F.col("y_observed_units").alias("observed_quantity"),
            F.lit("observed_fulfilled_sales").alias("forecast_target_type"),
            F.lit("mllib_gbt_regressor").alias("model_name"),
            F.lit(True).alias("forecast_eligible"),
            F.col("hist_missing_rate_28"),
            F.col("hist_stockout_rate_28"),
            F.col("last_stockout_censored"),
            F.col("is_simulated"),
            F.col("origin_ts").alias("available_at"),
        ).cache()

        agg_7d = (
            daily_preds.groupBy(
                "dataset", "tenant_id", "site_id", "product_id", "category_id",
                "forecast_origin", "forecast_target_type", "model_name", "is_simulated", "available_at",
            )
            .agg(
                F.count("*").alias("horizon_days_present"),
                F.round(F.sum("predicted_quantity"), 4).alias("predicted_7d_quantity"),
                F.sum("observed_quantity").alias("observed_7d_quantity"),
            )
            .where(F.col("horizon_days_present") == 7)
        )

        # Exact horizon cardinality reconciliation
        recon = reconcile_forecast_horizons(daily_preds, agg_7d)
        print("RECONCILIATION:", json.dumps(recon, sort_keys=True), flush=True)

        # 3. Reload exact STEP 08 P02 regressor + logistic classifier for dual-model seasonal mart
        seasonal_df = build_p02_seasonal_frame(silver, uplift_threshold=0.20)
        s_test = seasonal_df.where(F.col("year") == 2025)
        p02_reg = PipelineModel.load(str(p02_reg_dir))
        p02_cls = PipelineModel.load(str(p02_cls_dir))

        reg_out = (
            p02_reg.transform(s_test)
            .withColumn("predicted_seasonal_avg_daily", F.round(F.greatest(F.lit(0.0), F.col("prediction")), 4))
            .withColumn(
                "predicted_uplift_pct",
                F.when(F.col("ref_avg_daily_units") > 0, F.round((F.col("predicted_seasonal_avg_daily") - F.col("ref_avg_daily_units")) / F.col("ref_avg_daily_units"), 4)).otherwise(F.lit(None)),
            )
            .withColumn("predicted_significant_increase", F.col("predicted_uplift_pct") >= F.lit(0.20))
            .select(
                "dataset", "tenant_id", "site_id", "product_id", "category_id",
                F.col("year").alias("target_year"),
                F.col("season_label").alias("target_season"),
                F.round(F.col("ref_avg_daily_units"), 4).alias("prior_avg_daily"),
                "predicted_seasonal_avg_daily", "predicted_uplift_pct", "predicted_significant_increase",
                F.lit(0.20).alias("experimental_threshold"),
                F.lit("p02_rf_regressor").alias("model_name"),
                F.lit(True).alias("is_simulated"),
            )
        )
        cls_out = (
            p02_cls.transform(s_test)
            .withColumn("probs", vector_to_array(F.col("probability")))
            .select(
                "dataset", "tenant_id", "site_id", "product_id",
                F.col("year").alias("target_year"),
                F.col("season_label").alias("target_season"),
                (F.col("prediction") == 1.0).alias("classification_increase_flag"),
                F.round(F.col("probs")[1], 6).alias("classification_raw_score"),
                F.lit("p02_logistic_classifier").alias("classification_model_name"),
                F.lit(p02_cls_run_id).alias("classification_mlflow_run_id"),
            )
        )
        p02_dual = reg_out.join(cls_out, on=["dataset", "tenant_id", "site_id", "product_id", "target_year", "target_season"], how="inner")

        # 4. Model evaluation metrics table preserving exact STEP 08 locked 2025 metrics
        gbt_t = step08_res["step08b"]["mllib_models"]["mllib_gbt_regressor"]["test"]
        p02_r = step08_res["step08c"]["p02_rf_regressor"]
        p02_c = step08_res["step08c"]["classifiers"]["p02_logistic_classifier"]["test"]
        p02_rfc = step08_res["step08c"]["classifiers"]["p02_rf_classifier"]["test"]
        eval_rows = [
            {
                "dataset": dataset_id, "business_requirement": "P01", "model_name": "mllib_gbt_regressor",
                "model_role": "selected_7d_forecaster", "split": "test_2025_locked",
                "mae": float(gbt_t["mae"]), "rmse": float(gbt_t["rmse"]), "wape": float(gbt_t["wape"]),
                "mase": float(gbt_t["mase"]), "bias": float(gbt_t["bias"]), "f1": None, "pr_auc": None, "is_simulated": True,
            },
            {
                "dataset": dataset_id, "business_requirement": "P02", "model_name": "p02_rf_regressor",
                "model_role": "selected_seasonal_regressor", "split": "test_2025_locked",
                "mae": float(p02_r["regression"]["demand_mae"]), "rmse": float(p02_r["regression"]["demand_rmse"]),
                "wape": None, "mase": None, "bias": float(p02_r["regression"]["demand_bias"]),
                "f1": float(p02_r["derived_classification"]["f1"]), "pr_auc": None, "is_simulated": True,
            },
            {
                "dataset": dataset_id, "business_requirement": "P02", "model_name": "p02_logistic_classifier",
                "model_role": "selected_seasonal_classifier", "split": "test_2025_locked",
                "mae": None, "rmse": None, "wape": None, "mase": None, "bias": None,
                "f1": float(p02_c["f1"]), "pr_auc": float(p02_c["pr_auc"]), "is_simulated": True,
            },
            {
                "dataset": dataset_id, "business_requirement": "P02", "model_name": "p02_rf_classifier",
                "model_role": "evaluated_seasonal_classifier", "split": "test_2025_locked",
                "mae": None, "rmse": None, "wape": None, "mase": None, "bias": None,
                "f1": float(p02_rfc["f1"]), "pr_auc": float(p02_rfc["pr_auc"]), "is_simulated": True,
            },
        ]

        f_root = out_dir / "forecasts"
        pub = publish_forecast_marts(
            spark, f_root,
            dataset_id=dataset_id, source_snapshot_id="step08-locked-2025-src",
            p01_daily_df=daily_preds, p01_7d_df=agg_7d, p02_seasonal_df=p02_dual,
            eval_metrics_rows=eval_rows, p01_run_id=p01_run_id, p02_run_id=p02_reg_run_id,
        )

        # 5. Forward-looking inference verification (2025-12-24 valid, 2025-12-28 missing calendar -> unavailable)
        sales_csv = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_sales_daily.csv"))
        inv_csv = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_inventory_daily.csv"))
        cal_csv = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_calendar_events.csv"))
        prod_csv = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_product_catalog.csv"))

        fwd_ok = run_forward_inference(
            spark, model_path=p01_model_dir, model_name="mllib_gbt_regressor", mlflow_run_id=p01_run_id,
            sales_df=sales_csv, inv_df=inv_csv, calendar_df=cal_csv, products_df=prod_csv,
            forecast_origin="2025-12-24", dataset_id=dataset_id,
        )
        fwd_unavail = run_forward_inference(
            spark, model_path=p01_model_dir, model_name="mllib_gbt_regressor", mlflow_run_id=p01_run_id,
            sales_df=sales_csv, inv_df=inv_csv, calendar_df=cal_csv, products_df=prod_csv,
            forecast_origin="2025-12-28", dataset_id=dataset_id,
        )

        inc_sample = (
            daily_preds.where(F.col("tenant_id") == "SIM_A")
            .groupBy("site_id", "product_id", "forecast_origin")
            .count()
            .where(F.col("count") < 7)
            .orderBy(F.desc("forecast_origin"), "site_id", "product_id")
            .first()
        )
        summary = {
            "publication": pub,
            "reconciliation": recon,
            "forward_inference_2025_12_24": {k: v for k, v in fwd_ok.items() if k not in ("daily_df", "weekly_df")},
            "forward_inference_2025_12_28": {k: v for k, v in fwd_unavail.items() if k not in ("daily_df", "weekly_df")},
            "incomplete_horizon_sample_sim_a": {
                "site_id": inc_sample["site_id"],
                "product_id": inc_sample["product_id"],
                "forecast_origin": str(inc_sample["forecast_origin"]),
                "days_present": int(inc_sample["count"]),
            } if inc_sample else None,
        }
        (out_dir / "step09_materialize_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print("MATERIALIZE_DONE:", json.dumps(summary, sort_keys=True), flush=True)
        daily_preds.unpersist()
        unpersist_silver(silver)
    finally:
        spark.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
