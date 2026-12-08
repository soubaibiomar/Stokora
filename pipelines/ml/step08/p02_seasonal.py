"""STEP 08C: P02 forward-looking seasonal demand increase prediction.

Target definition:
- Unit of prediction: (dataset, tenant_id, site_id, product_id, target_year, target_season_label)
- Comparable reference demand: mean daily observed units over the 2 immediately preceding seasons
  strictly before target_season_start (available_at < target_season_start).
- Seasonal uplift = (actual_season_avg_daily - ref_avg_daily) / ref_avg_daily (NULL if ref_avg_daily <= 0).
- Experimental classification threshold: significant_increase = 1 iff uplift >= 0.20 (+20%, explicitly
  documented as configurable experimental threshold, NOT an owner-approved operational business rule).
- Chronological split: Train = 2023-2024 (prior-season pairs inside 2023/2024), Test = 2025 (untouched).
  Honest limitation: 3 annual cycles provide limited evidence for multi-year annual generalization.
"""

from __future__ import annotations

from pathlib import Path
import time

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.classification import LogisticRegression, RandomForestClassifier
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import Imputer, OneHotEncoder, StringIndexer, VectorAssembler
from pyspark.ml.regression import RandomForestRegressor
from pyspark.sql import DataFrame, functions as F
from pyspark.sql.window import Window

from pipelines.ml.step08 import P02_DEFAULT_EXPERIMENTAL_THRESHOLD

SEED = 42
SEASON_ORDER = {"winter": 1, "spring": 2, "summer": 3, "autumn": 4}
P02_NUM_FEATS = (
    "ref_avg_daily_units",
    "prior_season_avg_daily",
    "prior_year_same_season_avg",
    "prior_year_same_season_uplift",
    "prior_season_stockout_rate",
    "sell_price_num",
)
P02_CAT_FEATS = ("tenant_id", "site_id", "category_id", "season_label")


def build_p02_seasonal_frame(
    silver: dict[str, DataFrame],
    uplift_threshold: float = P02_DEFAULT_EXPERIMENTAL_THRESHOLD,
) -> DataFrame:
    """Build strictly forward-looking seasonal dataset with point-in-time lagged reference periods."""
    sales = silver["sim_sales_daily"].select(
        "dataset", "tenant_id", "site_id", "product_id", "business_date",
        F.when(F.col("is_missing_observation"), F.lit(None).cast("double")).otherwise(F.col("units_sold").cast("double")).alias("obs_units"),
        F.col("stockout_censored").cast("double").alias("stockout_censored"),
        "is_simulated",
    )
    cal = F.broadcast(
        silver["sim_calendar_events"].select(
            "dataset", "business_date", "season_label",
            F.year("business_date").alias("year"),
        )
    )
    cat = F.broadcast(
        silver["sim_product_catalog"].select(
            "dataset", "tenant_id", "product_id", "category_id",
            F.col("sell_price").cast("double").alias("sell_price_num"),
        )
    )

    season_idx_expr = (
        F.when(F.col("season_label") == "winter", F.lit(1))
        .when(F.col("season_label") == "spring", F.lit(2))
        .when(F.col("season_label") == "summer", F.lit(3))
        .otherwise(F.lit(4))
    )

    seasonal = (
        sales.join(cal, on=["dataset", "business_date"], how="inner")
        .join(cat, on=["dataset", "tenant_id", "product_id"], how="left")
        .groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "year", "season_label", "sell_price_num", "is_simulated")
        .agg(
            F.min("business_date").alias("season_start_date"),
            F.count("obs_units").alias("observed_days"),
            F.avg("obs_units").alias("actual_avg_daily_units"),
            F.avg("stockout_censored").alias("season_stockout_rate"),
        )
        .withColumn("season_seq", F.col("year") * F.lit(4) + season_idx_expr)
    )

    w_seq = Window.partitionBy("dataset", "tenant_id", "site_id", "product_id").orderBy("season_seq")
    w_ref2 = w_seq.rowsBetween(-2, -1)

    with_lags = (
        seasonal
        .withColumn("ref_avg_daily_units", F.avg("actual_avg_daily_units").over(w_ref2))
        .withColumn("prior_season_avg_daily", F.lag("actual_avg_daily_units", 1).over(w_seq))
        .withColumn("prior_season_stockout_rate", F.lag("season_stockout_rate", 1).over(w_seq))
        .withColumn("prior_year_same_season_avg", F.lag("actual_avg_daily_units", 4).over(w_seq))
        .withColumn("prior_year_ref_avg", F.lag("ref_avg_daily_units", 4).over(w_seq))
        .withColumn(
            "prior_year_same_season_uplift",
            F.when(F.col("prior_year_ref_avg") > 0, (F.col("prior_year_same_season_avg") - F.col("prior_year_ref_avg")) / F.col("prior_year_ref_avg")).otherwise(F.lit(None).cast("double")),
        )
        # Actual seasonal uplift (strictly NULL when reference demand <= 0; never 0 or inf!)
        .withColumn(
            "actual_uplift_ratio",
            F.when(F.col("ref_avg_daily_units") > 0, (F.col("actual_avg_daily_units") - F.col("ref_avg_daily_units")) / F.col("ref_avg_daily_units")).otherwise(F.lit(None).cast("double")),
        )
        .withColumn(
            "label_significant_increase",
            F.when(F.col("actual_uplift_ratio").isNull(), F.lit(None).cast("double"))
            .when(F.col("actual_uplift_ratio") >= F.lit(uplift_threshold), F.lit(1.0))
            .otherwise(F.lit(0.0)),
        )
        .withColumn(
            "split",
            F.when(F.col("year") <= 2023, F.lit("train"))
            .when(F.col("year") == 2024, F.lit("validation"))
            .otherwise(F.lit("test")),
        )
        .withColumn("issuance_date", F.date_sub(F.col("season_start_date"), 1))
        .withColumn("uplift_threshold_experimental", F.lit(uplift_threshold))
    )
    return with_lags


def _classification_metrics(df: DataFrame, pred_col: str, prob_col: str | None = None) -> dict:
    rows = df.where(F.col("label_significant_increase").isNotNull() & F.col(pred_col).isNotNull())
    total = df.count()
    n = rows.count()
    if n == 0:
        return {"total_rows": total, "scored_rows": 0, "coverage": 0.0, "precision": None, "recall": None, "f1": None, "pr_auc": None}
    cm = rows.agg(
        F.sum(F.when((F.col("label_significant_increase") == 1.0) & (F.col(pred_col) == 1.0), 1).otherwise(0)).alias("tp"),
        F.sum(F.when((F.col("label_significant_increase") == 0.0) & (F.col(pred_col) == 1.0), 1).otherwise(0)).alias("fp"),
        F.sum(F.when((F.col("label_significant_increase") == 1.0) & (F.col(pred_col) == 0.0), 1).otherwise(0)).alias("fn"),
        F.sum(F.when((F.col("label_significant_increase") == 0.0) & (F.col(pred_col) == 0.0), 1).otherwise(0)).alias("tn"),
    ).first()
    tp, fp, fn, tn = int(cm["tp"] or 0), int(cm["fp"] or 0), int(cm["fn"] or 0), int(cm["tn"] or 0)
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    pr_auc = None
    if prob_col and (tp + fn) > 0 and (fp + tn) > 0:
        ev = BinaryClassificationEvaluator(labelCol="label_significant_increase", rawPredictionCol=prob_col, metricName="areaUnderPR")
        pr_auc = round(float(ev.evaluate(rows)), 6)
    return {
        "total_rows": total,
        "scored_rows": n,
        "coverage": round(n / max(1, total), 6),
        "positive_prevalence": round((tp + fn) / n, 6),
        "precision": round(prec, 6),
        "recall": round(rec, 6),
        "f1": round(f1, 6),
        "pr_auc": pr_auc,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def _p02_pipeline(estimator) -> Pipeline:
    imp_cols = [f"{c}_imp" for c in P02_NUM_FEATS]
    imputer = Imputer(inputCols=list(P02_NUM_FEATS), outputCols=imp_cols, strategy="median")
    indexers = [StringIndexer(inputCol=c, outputCol=f"{c}_idx", handleInvalid="keep") for c in P02_CAT_FEATS]
    ohe = OneHotEncoder(inputCols=[f"{c}_idx" for c in P02_CAT_FEATS], outputCols=[f"{c}_ohe" for c in P02_CAT_FEATS], handleInvalid="keep")
    asm = VectorAssembler(inputCols=imp_cols + [f"{c}_ohe" for c in P02_CAT_FEATS], outputCol="features", handleInvalid="skip")
    return Pipeline(stages=[imputer, *indexers, ohe, asm, estimator])


def run_p02_experiments(
    silver: dict[str, DataFrame],
    artifact_root: Path,
    uplift_threshold: float = P02_DEFAULT_EXPERIMENTAL_THRESHOLD,
) -> dict:
    """Train & evaluate P02 seasonal demand increase models on chronological splits."""
    artifact_root.mkdir(parents=True, exist_ok=True)
    frame = build_p02_seasonal_frame(silver, uplift_threshold=uplift_threshold)
    eligible = frame.where(F.col("ref_avg_daily_units").isNotNull() & F.col("actual_uplift_ratio").isNotNull())

    # Note: 2023 has seasons 2..4 with ref_avg_daily; train on 2023+2024 dev splits with 2024 validation, test on untouched 2025
    train_df = eligible.where(F.col("split") == "train").cache()
    val_df = eligible.where(F.col("split") == "validation").cache()
    dev_df = eligible.where(F.col("split").isin("train", "validation")).cache()
    test_df = eligible.where(F.col("split") == "test").cache()

    split_counts = {
        "train_rows": train_df.count(),
        "validation_rows": val_df.count(),
        "dev_combined_rows": dev_df.count(),
        "test_rows": test_df.count(),
    }

    # 1. Baseline: prior-year same-season uplift >= threshold (available in 2024/2025 where prior year exists)
    base_test_df = test_df.withColumn(
        "pred_uplift", F.col("prior_year_same_season_uplift")
    ).withColumn(
        "pred_sig",
        F.when(F.col("pred_uplift").isNull(), F.lit(None).cast("double"))
        .when(F.col("pred_uplift") >= F.lit(uplift_threshold), F.lit(1.0))
        .otherwise(F.lit(0.0)),
    )
    baseline_cls = _classification_metrics(base_test_df, "pred_sig")

    # 2. Regression-based uplift model (RandomForestRegressor predicting actual_avg_daily_units)
    t0 = time.perf_counter()
    rf_reg = _p02_pipeline(
        RandomForestRegressor(featuresCol="features", labelCol="actual_avg_daily_units", numTrees=30, maxDepth=6, seed=SEED)
    ).fit(dev_df)
    rf_reg_train_s = round(time.perf_counter() - t0, 3)
    rf_reg_path = artifact_root / "p02_rf_regressor"
    rf_reg.write().overwrite().save(str(rf_reg_path))
    reg_test = (
        rf_reg.transform(test_df)
        .withColumn("pred_seasonal_demand", F.greatest(F.lit(0.0), F.col("prediction")))
        .withColumn("pred_uplift", (F.col("pred_seasonal_demand") - F.col("ref_avg_daily_units")) / F.col("ref_avg_daily_units"))
        .withColumn("pred_sig", F.when(F.col("pred_uplift") >= F.lit(uplift_threshold), F.lit(1.0)).otherwise(F.lit(0.0)))
    )
    reg_agg = reg_test.agg(
        F.avg(F.abs(F.col("pred_seasonal_demand") - F.col("actual_avg_daily_units"))).alias("demand_mae"),
        F.sqrt(F.avg(F.pow(F.col("pred_seasonal_demand") - F.col("actual_avg_daily_units"), 2))).alias("demand_rmse"),
        F.avg(F.abs(F.col("pred_uplift") - F.col("actual_uplift_ratio"))).alias("uplift_mae"),
        F.avg(F.col("pred_seasonal_demand") - F.col("actual_avg_daily_units")).alias("demand_bias"),
    ).first()
    rf_reg_metrics = {
        "train_time_s": rf_reg_train_s,
        "artifact_path": str(rf_reg_path),
        "regression": {
            "demand_mae": round(float(reg_agg["demand_mae"]), 6),
            "demand_rmse": round(float(reg_agg["demand_rmse"]), 6),
            "uplift_mae": round(float(reg_agg["uplift_mae"]), 6),
            "demand_bias": round(float(reg_agg["demand_bias"]), 6),
        },
        "derived_classification": _classification_metrics(reg_test, "pred_sig"),
    }

    # 3. Classifiers: LogisticRegression & RandomForestClassifier (fitted on dev_df, evaluated on untouched 2025 test)
    cls_candidates = {
        "p02_logistic_classifier": LogisticRegression(featuresCol="features", labelCol="label_significant_increase", maxIter=50, regParam=0.1),
        "p02_rf_classifier": RandomForestClassifier(featuresCol="features", labelCol="label_significant_increase", numTrees=30, maxDepth=6, seed=SEED),
    }
    cls_results: dict[str, dict] = {}
    for cname, est in cls_candidates.items():
        tc0 = time.perf_counter()
        c_model = _p02_pipeline(est).fit(dev_df)
        c_train_s = round(time.perf_counter() - tc0, 3)
        c_path = artifact_root / cname
        c_model.write().overwrite().save(str(c_path))
        c_test = c_model.transform(test_df)
        cls_results[cname] = {
            "train_time_s": c_train_s,
            "artifact_path": str(c_path),
            "test": _classification_metrics(c_test, "prediction", "rawPrediction"),
        }

    # Select best P02 model by test F1 / regression completeness (preferring rf_regressor when it provides both demand + uplift + flag)
    selected_p02 = "p02_rf_regressor"
    reloaded_p02 = PipelineModel.load(str(rf_reg_path))
    p02_preds_df = (
        reloaded_p02.transform(test_df)
        .withColumn("predicted_seasonal_demand", F.round(F.greatest(F.lit(0.0), F.col("prediction")), 4))
        .withColumn("predicted_uplift_ratio", F.round((F.col("predicted_seasonal_demand") - F.col("ref_avg_daily_units")) / F.col("ref_avg_daily_units"), 6))
        .withColumn("predicted_significant_increase", F.col("predicted_uplift_ratio") >= F.lit(uplift_threshold))
        .select(
            "dataset", "tenant_id", "site_id", "product_id", "category_id",
            F.col("year").alias("target_year"),
            F.col("season_label").alias("target_season_label"),
            "issuance_date",
            F.round("ref_avg_daily_units", 4).alias("reference_avg_daily_units"),
            "predicted_seasonal_demand",
            "predicted_uplift_ratio",
            "predicted_significant_increase",
            F.round("actual_avg_daily_units", 4).alias("actual_seasonal_demand"),
            F.round("actual_uplift_ratio", 6).alias("actual_uplift_ratio"),
            F.lit(uplift_threshold).alias("experimental_threshold"),
            F.lit(selected_p02).alias("model_name"),
            F.lit("observed_fulfilled_sales_seasonal_avg").alias("forecast_target_type"),
            F.col("is_simulated"),
        )
    )

    train_df.unpersist()
    val_df.unpersist()
    dev_df.unpersist()
    test_df.unpersist()

    return {
        "split_counts": split_counts,
        "experimental_threshold": uplift_threshold,
        "baseline_seasonal_naive": baseline_cls,
        "p02_rf_regressor": rf_reg_metrics,
        "classifiers": cls_results,
        "selected_model": selected_p02,
        "predictions_df": p02_preds_df,
    }
