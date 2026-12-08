"""STEP 09A: Forecast horizon reconciliation, forward-looking inference, eligibility, and P02 dual-model contract."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import math
from pathlib import Path
from typing import Any

from pyspark.ml import PipelineModel
from pyspark.sql import DataFrame, Window, functions as F

from pipelines.ml.step08 import FEATURE_CONTRACT_VERSION, P01_HORIZON_DAYS
from pipelines.ml.step08.features import CATEGORICAL_FEATURES, NUMERIC_FEATURES
from pipelines.ml.step09 import FORECAST_ELIGIBILITY_CONTRACT_VERSION, P02_DUAL_CONTRACT_VERSION


@dataclass(frozen=True)
class ForecastEligibilityAssessment:
    """Decision-time-only forecast eligibility assessment (zero future leakage)."""

    eligibility_status: str  # eligible | eligible_with_censoring_warning | ineligible | unavailable
    is_replenishment_eligible: bool
    censoring_warning: bool
    horizon_completeness: str  # complete_7d | incomplete_horizon | unavailable
    eligibility_reasons: tuple[str, ...]
    forecast_target_type: str = "observed_fulfilled_sales"
    contract_version: str = FORECAST_ELIGIBILITY_CONTRACT_VERSION
    assumption_notice: str = (
        "Controlled synthetic observed-sales optimization; NOT verified unconstrained-demand optimization."
    )


def reconcile_forecast_horizons(daily_df: DataFrame, agg_7d_df: DataFrame) -> dict[str, Any]:
    """Reconcile daily vs 7-day forecast cardinalities, continuity, and completeness."""
    key_cols = ["dataset", "tenant_id", "site_id", "product_id", "forecast_origin", "model_name"]
    grouped = (
        daily_df.groupBy(*key_cols)
        .agg(
            F.count("*").alias("row_count"),
            F.countDistinct("horizon_day").alias("distinct_horizons"),
            F.min("horizon_day").alias("min_h"),
            F.max("horizon_day").alias("max_h"),
            F.min("target_date").alias("min_target"),
            F.max("target_date").alias("max_target"),
        )
        .withColumn("date_span_days", F.datediff(F.col("max_target"), F.col("min_target")))
        .withColumn("has_dup_horizon", F.col("row_count") != F.col("distinct_horizons"))
        .withColumn(
            "is_complete_7d",
            (F.col("row_count") == P01_HORIZON_DAYS)
            & (F.col("distinct_horizons") == P01_HORIZON_DAYS)
            & (F.col("min_h") == 1)
            & (F.col("max_h") == P01_HORIZON_DAYS)
            & (F.col("date_span_days") == P01_HORIZON_DAYS - 1),
        )
        .withColumn(
            "continuity_violation",
            (F.col("distinct_horizons") == P01_HORIZON_DAYS) & (F.col("date_span_days") != P01_HORIZON_DAYS - 1),
        )
    )

    total_daily = daily_df.count()
    published_7d = agg_7d_df.count()
    summary = grouped.agg(
        F.count("*").alias("total_groups"),
        F.sum(F.when(F.col("is_complete_7d"), 1).otherwise(0)).alias("complete_groups"),
        F.sum(F.when(~F.col("is_complete_7d"), 1).otherwise(0)).alias("incomplete_groups"),
        F.sum(F.when(F.col("has_dup_horizon"), 1).otherwise(0)).alias("duplicate_horizon_groups"),
        F.sum(F.when(F.col("continuity_violation"), 1).otherwise(0)).alias("continuity_violations"),
        F.sum(F.when(F.col("is_complete_7d"), F.col("row_count")).otherwise(0)).alias("complete_daily_rows"),
        F.sum(F.when(~F.col("is_complete_7d"), F.col("row_count")).otherwise(0)).alias("incomplete_daily_rows"),
    ).first()

    hist_rows = (
        grouped.where(~F.col("is_complete_7d"))
        .groupBy("distinct_horizons")
        .count()
        .orderBy("distinct_horizons")
        .collect()
    )
    incomplete_breakdown = {str(r["distinct_horizons"]): int(r["count"]) for r in hist_rows}

    complete_groups = int(summary["complete_groups"] or 0)
    incomplete_groups = int(summary["incomplete_groups"] or 0)
    complete_daily = int(summary["complete_daily_rows"] or 0)
    incomplete_daily = int(summary["incomplete_daily_rows"] or 0)

    return {
        "total_daily_rows": int(total_daily),
        "published_7d_rows": int(published_7d),
        "total_origin_series_groups": int(summary["total_groups"] or 0),
        "complete_7d_groups": complete_groups,
        "incomplete_horizon_groups": incomplete_groups,
        "incomplete_horizon_breakdown_by_days_present": incomplete_breakdown,
        "complete_daily_rows": complete_daily,
        "excluded_incomplete_daily_rows": incomplete_daily,
        "duplicate_horizon_groups": int(summary["duplicate_horizon_groups"] or 0),
        "continuity_violations": int(summary["continuity_violations"] or 0),
        "published_matches_complete_exactly": published_7d == complete_groups,
        "accounting_reconciles": (complete_daily + incomplete_daily == total_daily)
        and (complete_groups * P01_HORIZON_DAYS == complete_daily),
    }


def assess_forecast_eligibility(
    *,
    horizon_days_present: int,
    distinct_horizons: int,
    date_span_days: int | None,
    forecast_origin: str,
    available_at: str,
    decision_timestamp: str,
    snapshot_consistent: bool,
    model_compatible: bool,
    hist_missing_rate_28: float | None = 0.0,
    hist_stockout_rate_28: float | None = 0.0,
    last_stockout_censored: int | None = 0,
    has_sufficient_history: bool = True,
    max_forecast_age_days: int = 7,
    max_missing_rate: float = 0.25,
    severe_censoring_rate: float = 0.30,
) -> ForecastEligibilityAssessment:
    """Evaluate replenishment eligibility strictly from decision-time-available metadata."""
    reasons: list[str] = []

    # 1. Horizon completeness check (partial sum NEVER treated as complete 7-day forecast)
    if (
        horizon_days_present != P01_HORIZON_DAYS
        or distinct_horizons != P01_HORIZON_DAYS
        or date_span_days != P01_HORIZON_DAYS - 1
    ):
        reasons.append(f"incomplete_horizon:{distinct_horizons}/{P01_HORIZON_DAYS}_days")
        return ForecastEligibilityAssessment(
            eligibility_status="unavailable",
            is_replenishment_eligible=False,
            censoring_warning=False,
            horizon_completeness="incomplete_horizon",
            eligibility_reasons=tuple(reasons),
        )

    # 2. Temporal leakage & staleness checks (strictly decision-time)
    try:
        origin_d = date.fromisoformat(str(forecast_origin)[:10])
        avail_dt = datetime.fromisoformat(str(available_at).replace("Z", "+00:00"))
        dec_dt = datetime.fromisoformat(str(decision_timestamp).replace("Z", "+00:00"))
        if avail_dt.tzinfo is None:
            avail_dt = avail_dt.replace(tzinfo=timezone.utc)
        if dec_dt.tzinfo is None:
            dec_dt = dec_dt.replace(tzinfo=timezone.utc)
    except Exception:
        return ForecastEligibilityAssessment(
            eligibility_status="ineligible",
            is_replenishment_eligible=False,
            censoring_warning=False,
            horizon_completeness="complete_7d",
            eligibility_reasons=("invalid_timestamp_metadata",),
        )

    if avail_dt > dec_dt:
        reasons.append("future_forecast_leakage:available_at>decision_timestamp")
    age_days = (dec_dt.date() - origin_d).days
    if age_days > max_forecast_age_days:
        reasons.append(f"stale_forecast:age={age_days}d>{max_forecast_age_days}d")
    if age_days < 0:
        reasons.append(f"future_origin_relative_to_decision:origin={origin_d}>decision={dec_dt.date()}")

    # 3. Provenance & model compatibility
    if not snapshot_consistent:
        reasons.append("snapshot_mismatch")
    if not model_compatible:
        reasons.append("model_incompatible")
    if not has_sufficient_history:
        reasons.append("cold_start_insufficient_history")

    # 4. Historical observation missingness
    miss = float(hist_missing_rate_28 or 0.0)
    if miss > max_missing_rate:
        reasons.append(f"high_missing_observation_rate:{miss:.3f}>{max_missing_rate:.2f}")

    # 5. Historical stockout censoring exposure (decision-time only!)
    so_rate = float(hist_stockout_rate_28 or 0.0)
    last_so = int(last_stockout_censored or 0)
    censoring_warning = False
    if so_rate >= severe_censoring_rate:
        reasons.append(f"severe_historical_stockout_censoring:{so_rate:.3f}>={severe_censoring_rate:.2f}")
    elif so_rate > 0.0 or last_so == 1:
        censoring_warning = True
        reasons.append(
            f"historical_stockout_censoring_warning:rate_28d={so_rate:.3f},last_day_censored={last_so}"
        )

    hard_blockers = [r for r in reasons if not r.startswith("historical_stockout_censoring_warning")]
    if hard_blockers:
        return ForecastEligibilityAssessment(
            eligibility_status="ineligible",
            is_replenishment_eligible=False,
            censoring_warning=censoring_warning,
            horizon_completeness="complete_7d",
            eligibility_reasons=tuple(reasons),
        )

    if censoring_warning:
        return ForecastEligibilityAssessment(
            eligibility_status="eligible_with_censoring_warning",
            is_replenishment_eligible=True,
            censoring_warning=True,
            horizon_completeness="complete_7d",
            eligibility_reasons=tuple(reasons),
        )

    return ForecastEligibilityAssessment(
        eligibility_status="eligible",
        is_replenishment_eligible=True,
        censoring_warning=False,
        horizon_completeness="complete_7d",
        eligibility_reasons=("all_eligibility_checks_passed",),
    )


def run_forward_inference(
    spark,
    *,
    model_path: str | Path,
    model_name: str,
    mlflow_run_id: str,
    sales_df: DataFrame,
    inv_df: DataFrame,
    calendar_df: DataFrame,
    products_df: DataFrame,
    forecast_origin: str,
    dataset_id: str,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Reload selected Spark PipelineModel and issue forward-looking 7-day forecasts without requiring future targets."""
    origin_d = date.fromisoformat(forecast_origin)
    gen_ts = generated_at or datetime.now(timezone.utc).isoformat()
    target_dates = [origin_d + timedelta(days=h) for h in range(1, P01_HORIZON_DAYS + 1)]
    target_strs = [d.isoformat() for d in target_dates]

    # Verify known-future calendar availability for all 7 target dates (NEVER fabricate calendar events!)
    cal_avail = (
        calendar_df.where(F.col("business_date").cast("string").isin(*target_strs))
        .select(F.col("business_date").cast("date").alias("target_date"))
        .distinct()
        .collect()
    )
    present_dates = {r["target_date"] for r in cal_avail}
    missing_dates = [d.isoformat() for d in target_dates if d not in present_dates]
    if missing_dates:
        return {
            "status": "unavailable",
            "prediction_mode": "forward_looking",
            "simulated_business_date": forecast_origin,
            "generated_at": gen_ts,
            "model_name": model_name,
            "mlflow_run_id": mlflow_run_id,
            "reason": "known_future_calendar_unavailable",
            "missing_target_dates": missing_dates,
            "daily_count": 0,
            "weekly_count": 0,
            "daily_df": None,
            "weekly_df": None,
        }

    # Build strictly causal historical features up to (origin_d - 1 day) — zero future target observations needed!
    hist_cutoff = (origin_d - timedelta(days=1)).isoformat()
    s_hist = (
        sales_df.where((F.col("dataset") == dataset_id) & (F.col("business_date").cast("string") <= hist_cutoff))
        .select(
            "dataset",
            "tenant_id",
            "site_id",
            "product_id",
            F.col("business_date").cast("date").alias("obs_date"),
            F.when(F.col("is_missing_observation").cast("boolean"), F.lit(None).cast("double"))
            .otherwise(F.col("units_sold").cast("double"))
            .alias("units_sold"),
            F.col("is_missing_observation").cast("int").alias("is_missing"),
            F.col("stockout_censored").cast("int").alias("stockout_censored"),
            F.col("is_simulated").cast("boolean").alias("is_simulated"),
        )
    )
    inv_hist = (
        inv_df.where((F.col("dataset") == dataset_id) & (F.col("business_date").cast("string") <= hist_cutoff))
        .select(
            "dataset",
            "tenant_id",
            "site_id",
            "product_id",
            F.col("business_date").cast("date").alias("obs_date"),
            F.col("closing_inventory").cast("double").alias("closing_inventory"),
            F.col("coverage_days").cast("double").alias("coverage_days"),
        )
    )
    base = s_hist.join(inv_hist, on=["dataset", "tenant_id", "site_id", "product_id", "obs_date"], how="left")

    # Compute rolling history ending on hist_cutoff (exact same semantics as STEP 08A rowsBetween(-k, -1) from origin_d)
    w_ord = Window.partitionBy("dataset", "tenant_id", "site_id", "product_id").orderBy("obs_date")
    w_7 = w_ord.rowsBetween(-6, 0)
    w_14 = w_ord.rowsBetween(-13, 0)
    w_28 = w_ord.rowsBetween(-27, 0)
    w_desc = Window.partitionBy("dataset", "tenant_id", "site_id", "product_id").orderBy(F.desc("obs_date"))

    hist_feats = (
        base.withColumn("lag_1", F.col("units_sold"))
        .withColumn("lag_7", F.lag("units_sold", 6).over(w_ord))
        .withColumn("lag_14", F.lag("units_sold", 13).over(w_ord))
        .withColumn("lag_28", F.lag("units_sold", 27).over(w_ord))
        .withColumn("lag_56", F.lag("units_sold", 55).over(w_ord))
        .withColumn("roll_mean_7", F.avg("units_sold").over(w_7))
        .withColumn("roll_mean_14", F.avg("units_sold").over(w_14))
        .withColumn("roll_mean_28", F.avg("units_sold").over(w_28))
        .withColumn("roll_std_28", F.coalesce(F.stddev_pop("units_sold").over(w_28), F.lit(0.0)))
        .withColumn("roll_min_28", F.min("units_sold").over(w_28))
        .withColumn("roll_max_28", F.max("units_sold").over(w_28))
        .withColumn("zero_rate_28", F.avg(F.when(F.col("units_sold") == 0, 1.0).otherwise(0.0)).over(w_28))
        .withColumn("hist_stockout_rate_28", F.avg(F.col("stockout_censored").cast("double")).over(w_28))
        .withColumn("hist_missing_rate_28", F.avg(F.col("is_missing").cast("double")).over(w_28))
        .withColumn("hist_avg_coverage_7", F.avg("coverage_days").over(w_7))
        .withColumn("last_closing_inventory", F.col("closing_inventory"))
        .withColumn("last_stockout_censored", F.col("stockout_censored").cast("double"))
        .withColumn("rn", F.row_number().over(w_desc))
        .where(F.col("rn") == 1)
        .drop("rn")
        .withColumn("demand_trend_7_28", F.col("roll_mean_7") - F.col("roll_mean_28"))
        .withColumn("forecast_origin", F.lit(origin_d))
        .withColumn("origin_ts", F.to_timestamp(F.concat(F.lit(forecast_origin), F.lit(" 00:00:00"))))
    )

    # Join static product category & sell_price with available_at <= origin_ts (NEVER future price!)
    prods = (
        products_df.where(
            (F.col("dataset") == dataset_id)
            & (F.col("available_at").cast("timestamp") <= F.to_timestamp(F.lit(f"{forecast_origin} 00:00:00")))
        )
        .select(
            "dataset",
            "tenant_id",
            "product_id",
            "category_id",
            F.col("sell_price").cast("double").alias("sell_price_num"),
        )
        .dropDuplicates(["dataset", "tenant_id", "product_id"])
    )
    hist_feats = hist_feats.join(prods, on=["dataset", "tenant_id", "product_id"], how="inner")

    # Cross-join 7 horizons h=1..7 with known-future calendar
    h_df = spark.createDataFrame(
        [(h, (origin_d + timedelta(days=h)).isoformat()) for h in range(1, P01_HORIZON_DAYS + 1)],
        ["horizon_day", "target_date_str"],
    ).withColumn("target_date", F.col("target_date_str").cast("date")).drop("target_date_str")

    cal_sel = (
        calendar_df.select(
            F.col("business_date").cast("date").alias("target_date"),
            F.col("day_of_week").cast("double").alias("target_dow"),
            F.col("month").cast("double").alias("target_month"),
            F.col("quarter").cast("double").alias("target_quarter"),
            F.sin(F.lit(2.0 * math.pi) * F.weekofyear(F.col("business_date").cast("date")) / F.lit(52.0)).alias("target_sin_woy"),
            F.cos(F.lit(2.0 * math.pi) * F.weekofyear(F.col("business_date").cast("date")) / F.lit(52.0)).alias("target_cos_woy"),
            F.when(F.col("day_of_week").cast("int").isin(6, 7), 1.0).otherwise(0.0).alias("target_is_weekend"),
            F.col("holiday_flag").cast("double").alias("target_holiday_flag"),
            F.col("commercial_event_flag").cast("double").alias("target_commercial_event_flag"),
            F.col("season_label").alias("target_season_label"),
        )
        .dropDuplicates(["target_date"])
    )

    scoring_df = hist_feats.crossJoin(h_df).join(cal_sel, on="target_date", how="inner")
    for col_name in NUMERIC_FEATURES:
        scoring_df = scoring_df.withColumn(col_name, F.coalesce(F.col(col_name).cast("double"), F.lit(0.0)))
    for col_name in CATEGORICAL_FEATURES:
        scoring_df = scoring_df.withColumn(col_name, F.coalesce(F.col(col_name).cast("string"), F.lit("UNKNOWN")))

    reloaded_model = PipelineModel.load(str(model_path))
    pred_df = reloaded_model.transform(scoring_df).withColumn(
        "pred_nonneg", F.round(F.greatest(F.lit(0.0), F.col("prediction")), 4)
    )

    daily_out = pred_df.select(
        "dataset",
        "tenant_id",
        "site_id",
        "product_id",
        "category_id",
        "forecast_origin",
        F.col("horizon_day").cast("int").alias("horizon_day"),
        "target_date",
        F.col("pred_nonneg").alias("predicted_quantity"),
        F.lit("observed_fulfilled_sales").alias("forecast_target_type"),
        F.lit("forward_looking").alias("prediction_mode"),
        F.lit(model_name).alias("model_name"),
        F.lit(mlflow_run_id).alias("mlflow_run_id"),
        F.col("hist_missing_rate_28"),
        F.col("hist_stockout_rate_28"),
        F.col("last_stockout_censored"),
        F.col("is_simulated"),
        F.col("origin_ts").alias("available_at"),
        F.lit(gen_ts).alias("generated_at"),
    )

    weekly_out = (
        daily_out.groupBy(
            "dataset",
            "tenant_id",
            "site_id",
            "product_id",
            "category_id",
            "forecast_origin",
            "forecast_target_type",
            "prediction_mode",
            "model_name",
            "mlflow_run_id",
            "is_simulated",
            "available_at",
            "generated_at",
        )
        .agg(
            F.count("*").alias("horizon_days_present"),
            F.countDistinct("horizon_day").alias("distinct_horizons"),
            F.round(F.sum("predicted_quantity"), 4).alias("predicted_7d_quantity"),
            F.first("hist_missing_rate_28").alias("hist_missing_rate_28"),
            F.first("hist_stockout_rate_28").alias("hist_stockout_rate_28"),
            F.first("last_stockout_censored").alias("last_stockout_censored"),
            F.collect_list(F.struct("horizon_day", "target_date", "predicted_quantity")).alias("daily_breakdown"),
        )
        .where((F.col("horizon_days_present") == P01_HORIZON_DAYS) & (F.col("distinct_horizons") == P01_HORIZON_DAYS))
    )

    return {
        "status": "ok",
        "prediction_mode": "forward_looking",
        "simulated_business_date": forecast_origin,
        "generated_at": gen_ts,
        "model_name": model_name,
        "mlflow_run_id": mlflow_run_id,
        "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "daily_count": daily_out.count(),
        "weekly_count": weekly_out.count(),
        "daily_df": daily_out,
        "weekly_df": weekly_out,
    }


def build_p02_dual_contract(
    *,
    reg_row: dict[str, Any],
    cls_increase_flag: bool,
    cls_raw_score: float | None,
    reg_model_name: str,
    reg_mlflow_run_id: str,
    cls_model_name: str,
    cls_mlflow_run_id: str,
    experimental_threshold: float = 0.20,
) -> dict[str, Any]:
    """Explicit dual-model P02 output preserving separate regression and classification model identities."""
    reg_flag = bool(reg_row.get("predicted_significant_increase", False))
    agree = reg_flag == bool(cls_increase_flag)
    return {
        "dataset": reg_row["dataset"],
        "tenant_id": reg_row["tenant_id"],
        "site_id": reg_row["site_id"],
        "product_id": reg_row["product_id"],
        "category_id": reg_row["category_id"],
        "target_year": int(reg_row["target_year"]),
        "target_season": str(reg_row["target_season"]),
        "reference_demand_daily": float(reg_row["prior_avg_daily"]),
        "predicted_seasonal_demand_daily": float(reg_row["predicted_seasonal_avg_daily"]),
        "predicted_seasonal_uplift_pct": float(reg_row["predicted_uplift_pct"]),
        "experimental_threshold_pct": float(experimental_threshold),
        "regression_model_name": reg_model_name,
        "regression_mlflow_run_id": reg_mlflow_run_id,
        "regression_derived_increase_flag": reg_flag,
        "classification_model_name": cls_model_name,
        "classification_mlflow_run_id": cls_mlflow_run_id,
        "classification_increase_flag": bool(cls_increase_flag),
        "classification_raw_score": None if cls_raw_score is None else round(float(cls_raw_score), 6),
        "probability_calibrated": False,
        "models_agree": agree,
        "disagreement_note": None if agree else "regression_threshold_and_classifier_disagree",
        "contract_version": P02_DUAL_CONTRACT_VERSION,
        "annual_cycles_limitation": "Trained on 3 synthetic annual cycles (2023-2025); experimental +20% threshold.",
        "is_simulated": bool(reg_row.get("is_simulated", True)),
    }
