"""STEP 08B: P01 seven-day demand forecasting (4 baselines + 3 Spark MLlib models).

Forecast target type: observed_fulfilled_sales (explicitly distinguished from unconstrained/latent demand).
All learned transformers (Imputer, StringIndexer, OneHotEncoder, VectorAssembler, Estimator) are fitted
exclusively on the chronological train split, selected on validation, and evaluated once on untouched test.
"""

from __future__ import annotations

import math
from pathlib import Path
import time

from pyspark.ml import Pipeline, PipelineModel
from pyspark.ml.feature import Imputer, OneHotEncoder, StringIndexer, VectorAssembler
from pyspark.ml.regression import GBTRegressor, LinearRegression, RandomForestRegressor
from pyspark.sql import DataFrame, functions as F

from pipelines.ml.step08.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES

SEED = 42


def compute_regression_metrics(
    df: DataFrame,
    pred_col: str,
    label_col: str = "y_observed_units",
    naive_scale_col: str = "lag_1",
) -> dict[str, float | int | None]:
    """Compute MAE, RMSE, WAPE, MASE, signed bias, and coverage on eligible non-null actuals."""
    total_rows = df.count()
    scored = df.where(F.col(label_col).isNotNull() & F.col(pred_col).isNotNull())
    agg = scored.agg(
        F.count("*").alias("n"),
        F.avg(F.abs(F.col(pred_col) - F.col(label_col))).alias("mae"),
        F.sqrt(F.avg(F.pow(F.col(pred_col) - F.col(label_col), 2))).alias("rmse"),
        F.sum(F.abs(F.col(pred_col) - F.col(label_col))).alias("sum_abs_err"),
        F.sum(F.abs(F.col(label_col))).alias("sum_abs_actual"),
        F.avg(F.col(pred_col) - F.col(label_col)).alias("bias"),
        F.avg(F.abs(F.col(naive_scale_col) - F.col(label_col))).alias("naive_mae"),
    ).first()

    n = int(agg["n"] or 0)
    if n == 0:
        return {
            "total_rows": total_rows,
            "scored_rows": 0,
            "coverage": 0.0,
            "mae": None,
            "rmse": None,
            "wape": None,
            "mase": None,
            "bias": None,
        }
    sum_abs_act = float(agg["sum_abs_actual"] or 0.0)
    naive_mae = float(agg["naive_mae"] or 0.0)
    mae = float(agg["mae"])
    return {
        "total_rows": total_rows,
        "scored_rows": n,
        "coverage": round(n / max(1, total_rows), 6),
        "mae": round(mae, 6),
        "rmse": round(float(agg["rmse"]), 6),
        "wape": round(float(agg["sum_abs_err"]) / sum_abs_act, 6) if sum_abs_act > 0 else None,
        "mase": round(mae / naive_mae, 6) if naive_mae > 0 else None,
        "bias": round(float(agg["bias"]), 6),
    }


def evaluate_segmented_metrics(df: DataFrame, pred_col: str, group_col: str) -> dict[str, dict]:
    """Compute MAE, RMSE, WAPE, and bias grouped by a single segment column (e.g. horizon_day, tenant_id)."""
    rows = (
        df.where(F.col("y_observed_units").isNotNull() & F.col(pred_col).isNotNull())
        .groupBy(group_col)
        .agg(
            F.count("*").alias("n"),
            F.avg(F.abs(F.col(pred_col) - F.col("y_observed_units"))).alias("mae"),
            F.sqrt(F.avg(F.pow(F.col(pred_col) - F.col("y_observed_units"), 2))).alias("rmse"),
            F.sum(F.abs(F.col(pred_col) - F.col("y_observed_units"))).alias("sum_abs_err"),
            F.sum(F.abs(F.col("y_observed_units"))).alias("sum_abs_actual"),
            F.avg(F.col(pred_col) - F.col("y_observed_units")).alias("bias"),
        )
        .orderBy(group_col)
        .collect()
    )
    out = {}
    for r in rows:
        key = str(r[group_col])
        sa = float(r["sum_abs_actual"] or 0.0)
        out[key] = {
            "scored_rows": int(r["n"]),
            "mae": round(float(r["mae"]), 6),
            "rmse": round(float(r["rmse"]), 6),
            "wape": round(float(r["sum_abs_err"]) / sa, 6) if sa > 0 else None,
            "bias": round(float(r["bias"]), 6),
        }
    return out


def _build_mllib_pipeline(estimator) -> Pipeline:
    """Build a leakage-safe Spark MLlib Pipeline fitted strictly on training data."""
    imputed_cols = [f"{c}_imp" for c in NUMERIC_FEATURES]
    imputer = Imputer(inputCols=list(NUMERIC_FEATURES), outputCols=imputed_cols, strategy="median")
    indexers = [
        StringIndexer(inputCol=c, outputCol=f"{c}_idx", handleInvalid="keep")
        for c in CATEGORICAL_FEATURES
    ]
    encoder = OneHotEncoder(
        inputCols=[f"{c}_idx" for c in CATEGORICAL_FEATURES],
        outputCols=[f"{c}_ohe" for c in CATEGORICAL_FEATURES],
        handleInvalid="keep",
    )
    assembler = VectorAssembler(
        inputCols=imputed_cols + [f"{c}_ohe" for c in CATEGORICAL_FEATURES],
        outputCol="features",
        handleInvalid="skip",
    )
    return Pipeline(stages=[imputer, *indexers, encoder, assembler, estimator])


def run_p01_experiments(
    feature_df: DataFrame,
    artifact_root: Path,
    *,
    model_names: tuple[str, ...] | None = None,
) -> dict:
    """Evaluate 4 baselines + train/evaluate 3 Spark MLlib candidates, select on validation, score untouched test."""
    artifact_root.mkdir(parents=True, exist_ok=True)

    # Identical eligible evaluation population across all models (eliminates apples-to-oranges comparison)
    eligible = feature_df.where(F.col("feature_eligible") & F.col("y_observed_units").isNotNull())
    train_df = eligible.where(F.col("split") == "train").cache()
    val_df = eligible.where(F.col("split") == "validation").cache()
    test_df = eligible.where(F.col("split") == "test").cache()

    split_counts = {
        "train_rows": train_df.count(),
        "validation_rows": val_df.count(),
        "test_rows": test_df.count(),
    }

    # 1. Four Baselines on validation & test
    baseline_defs = {
        "baseline_naive_lag1": F.greatest(F.lit(0.0), F.coalesce(F.col("lag_1"), F.col("roll_mean_7"))),
        "baseline_seasonal_naive_lag7": F.greatest(F.lit(0.0), F.coalesce(F.col("lag_7"), F.col("roll_mean_7"))),
        "baseline_moving_avg_7d": F.greatest(F.lit(0.0), F.col("roll_mean_7")),
        "baseline_historical_28d": F.greatest(F.lit(0.0), F.col("roll_mean_28")),
    }
    baselines_val: dict[str, dict] = {}
    baselines_test: dict[str, dict] = {}
    for bname, expr in baseline_defs.items():
        t0 = time.perf_counter()
        v_pred = val_df.withColumn("pred", expr)
        baselines_val[bname] = compute_regression_metrics(v_pred, "pred")
        baselines_val[bname]["eval_time_s"] = round(time.perf_counter() - t0, 3)

        t1 = time.perf_counter()
        te_pred = test_df.withColumn("pred", expr)
        baselines_test[bname] = compute_regression_metrics(te_pred, "pred")
        baselines_test[bname]["eval_time_s"] = round(time.perf_counter() - t1, 3)

    # 2. Three Spark MLlib Models (fitted strictly on train_df!)
    candidates = {
        "mllib_linear_regression": (
            LinearRegression(featuresCol="features", labelCol="y_observed_units", regParam=0.1, elasticNetParam=0.0, maxIter=50),
            {"regParam": 0.1, "elasticNetParam": 0.0, "maxIter": 50, "seed": SEED},
        ),
        "mllib_random_forest": (
            RandomForestRegressor(featuresCol="features", labelCol="y_observed_units", numTrees=40, maxDepth=8, seed=SEED),
            {"numTrees": 40, "maxDepth": 8, "seed": SEED},
        ),
        "mllib_gbt_regressor": (
            GBTRegressor(featuresCol="features", labelCol="y_observed_units", maxIter=35, maxDepth=5, stepSize=0.1, seed=SEED),
            {"maxIter": 35, "maxDepth": 5, "stepSize": 0.1, "seed": SEED},
        ),
    }

    mllib_results: dict[str, dict] = {}
    fitted_models: dict[str, PipelineModel] = {}

    for mname in model_names if model_names is not None else candidates:
        estimator, params = candidates[mname]
        pipe = _build_mllib_pipeline(estimator)
        t_tr0 = time.perf_counter()
        model = pipe.fit(train_df)
        train_s = round(time.perf_counter() - t_tr0, 3)
        fitted_models[mname] = model

        # Save model artifact
        m_dir = artifact_root / mname
        model.write().overwrite().save(str(m_dir))
        art_bytes = sum(p.stat().st_size for p in m_dir.rglob("*") if p.is_file())

        # Evaluate on validation
        t_v0 = time.perf_counter()
        val_pred_df = model.transform(val_df).withColumn("pred_nonneg", F.greatest(F.lit(0.0), F.col("prediction")))
        val_m = compute_regression_metrics(val_pred_df, "pred_nonneg")
        val_s = round(time.perf_counter() - t_v0, 3)

        # Evaluate on untouched held-out test (recorded, NOT used for selection!)
        t_te0 = time.perf_counter()
        test_pred_df = model.transform(test_df).withColumn("pred_nonneg", F.greatest(F.lit(0.0), F.col("prediction")))
        test_m = compute_regression_metrics(test_pred_df, "pred_nonneg")
        test_s = round(time.perf_counter() - t_te0, 3)

        mllib_results[mname] = {
            "params": params,
            "train_time_s": train_s,
            "val_eval_time_s": val_s,
            "test_eval_time_s": test_s,
            "artifact_path": str(m_dir),
            "artifact_bytes": art_bytes,
            "validation": val_m,
            "test": test_m,
        }

    # 3. Model Selection strictly on VALIDATION MAE (never test!)
    all_val_scores = {
        **{k: v["mae"] for k, v in baselines_val.items() if v["mae"] is not None},
        **{k: v["validation"]["mae"] for k, v in mllib_results.items() if v["validation"]["mae"] is not None},
    }
    selected_name = min(all_val_scores, key=lambda k: all_val_scores[k])

    # 4. Reload verification & segmented test breakdown for the selected model
    reload_max_diff = 0.0
    t_inf0 = time.perf_counter()
    if selected_name in fitted_models:
        reloaded = PipelineModel.load(mllib_results[selected_name]["artifact_path"])
        orig_test_df = fitted_models[selected_name].transform(test_df).select(
            "dataset", "tenant_id", "site_id", "product_id", "forecast_origin", "horizon_day",
            F.greatest(F.lit(0.0), F.col("prediction")).alias("p_orig"),
        )
        sel_test_pred_df = reloaded.transform(test_df).withColumn("pred_nonneg", F.greatest(F.lit(0.0), F.col("prediction")))
        diff_row = (
            orig_test_df.join(
                sel_test_pred_df.select("dataset", "tenant_id", "site_id", "product_id", "forecast_origin", "horizon_day", "pred_nonneg"),
                on=["dataset", "tenant_id", "site_id", "product_id", "forecast_origin", "horizon_day"],
            )
            .agg(F.max(F.abs(F.col("p_orig") - F.col("pred_nonneg"))).alias("max_diff"))
            .first()
        )
        reload_max_diff = float(diff_row["max_diff"] or 0.0)
    else:
        sel_test_pred_df = test_df.withColumn("pred_nonneg", baseline_defs[selected_name])
    inf_s = round(time.perf_counter() - t_inf0, 3)

    segments = {
        "by_horizon": evaluate_segmented_metrics(sel_test_pred_df, "pred_nonneg", "horizon_day"),
        "by_tenant": evaluate_segmented_metrics(sel_test_pred_df, "pred_nonneg", "tenant_id"),
        "by_site": evaluate_segmented_metrics(sel_test_pred_df, "pred_nonneg", "site_id"),
        "by_category": evaluate_segmented_metrics(sel_test_pred_df, "pred_nonneg", "category_id"),
        "by_stockout_censored": evaluate_segmented_metrics(sel_test_pred_df, "pred_nonneg", "target_stockout_censored"),
    }

    # Build publishable daily & 7-day aggregated predictions on test split
    daily_preds = (
        sel_test_pred_df.select(
            "dataset", "tenant_id", "site_id", "product_id", "category_id",
            "forecast_origin",
            F.col("horizon_day").cast("int").alias("horizon_day"),
            "target_date",
            F.round(F.col("pred_nonneg"), 4).alias("predicted_quantity"),
            F.col("y_observed_units").alias("observed_quantity"),
            F.lit("observed_fulfilled_sales").alias("forecast_target_type"),
            F.lit(selected_name).alias("model_name"),
            F.lit(True).alias("forecast_eligible"),
            F.col("is_simulated"),
            F.col("origin_ts").alias("available_at"),
        )
    )
    agg_7d = (
        daily_preds.groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "forecast_origin", "forecast_target_type", "model_name", "is_simulated", "available_at")
        .agg(
            F.count("*").alias("horizon_days_present"),
            F.round(F.sum("predicted_quantity"), 4).alias("predicted_7d_quantity"),
            F.sum("observed_quantity").alias("observed_7d_quantity"),
        )
        .where(F.col("horizon_days_present") == 7)
    )

    train_df.unpersist()
    val_df.unpersist()
    test_df.unpersist()

    return {
        "split_counts": split_counts,
        "feature_count": len(NUMERIC_FEATURES) + len(CATEGORICAL_FEATURES),
        "numeric_features": list(NUMERIC_FEATURES),
        "categorical_features": list(CATEGORICAL_FEATURES),
        "baselines_validation": baselines_val,
        "baselines_test": baselines_test,
        "mllib_models": mllib_results,
        "selected_model": selected_name,
        "reload_max_abs_diff": reload_max_diff,
        "batch_inference_time_s": inf_s,
        "test_segments": segments,
        "daily_preds_df": daily_preds,
        "agg_7d_df": agg_7d,
    }
