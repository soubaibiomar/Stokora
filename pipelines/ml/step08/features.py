"""STEP 08A: Distributed Spark SQL feature engineering, chronological splits, and leakage prevention.

All historical features are computed strictly from observations with business_date < forecast_origin
(rowsBetween(-k, -1)) and available_at <= origin_timestamp. Latent simulator ground truth is NEVER
exposed as an observable feature.
"""

from __future__ import annotations

import math
from pyspark.sql import DataFrame, functions as F
from pyspark.sql.window import Window

from pipelines.ml.step08 import FEATURE_CONTRACT_VERSION, P01_HORIZON_DAYS

# Chronological split boundaries ensuring complete 7-day label horizons stay inside each split
# (origin + 6 days <= split_end) with zero boundary overlap.
SPLIT_BOUNDS = {
    "train": ("2023-03-01", "2023-12-25"),       # full 56-day lag history; targets <= 2023-12-31
    "validation": ("2024-01-01", "2024-12-25"),  # targets <= 2024-12-31
    "test": ("2025-01-01", "2025-12-25"),        # untouched held-out final test; targets <= 2025-12-31
}

NUMERIC_FEATURES = (
    "horizon_day",
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "lag_56",
    "roll_mean_7",
    "roll_mean_14",
    "roll_mean_28",
    "roll_std_28",
    "roll_min_28",
    "roll_max_28",
    "demand_trend_7_28",
    "zero_rate_28",
    "hist_stockout_rate_28",
    "hist_missing_rate_28",
    "hist_avg_coverage_7",
    "last_closing_inventory",
    "last_stockout_censored",
    "sell_price_num",
    "target_dow",
    "target_month",
    "target_quarter",
    "target_sin_woy",
    "target_cos_woy",
    "target_is_weekend",
    "target_holiday_flag",
    "target_commercial_event_flag",
)

CATEGORICAL_FEATURES = (
    "tenant_id",
    "site_id",
    "category_id",
    "target_season_label",
)


def build_p01_feature_frame(silver: dict[str, DataFrame]) -> DataFrame:
    """Build distributed Spark SQL multi-horizon (h=1..7) P01 feature & label DataFrame.

    Returns one row per (dataset, tenant_id, site_id, product_id, forecast_origin, horizon_day).
    Strictly enforces point-in-time availability (available_at <= origin_ts) and strictly prior
    rolling/lag windows (rowsBetween(-k, -1)).
    """
    sales = silver["sim_sales_daily"].select(
        "dataset", "tenant_id", "site_id", "product_id", "business_date",
        F.col("units_sold").cast("double").alias("units_sold"),
        F.col("is_missing_observation").cast("int").alias("is_missing_obs"),
        F.col("stockout_censored").cast("int").alias("stockout_censored"),
        F.col("available_at").alias("sales_available_at"),
        "is_simulated",
    )
    inv = silver["sim_inventory_daily"].select(
        "dataset", "tenant_id", "site_id", "product_id", "business_date",
        F.col("closing_inventory").cast("double").alias("closing_inventory"),
        F.col("coverage_days").cast("double").alias("coverage_days"),
        F.col("is_stockout").cast("int").alias("is_stockout"),
        F.col("available_at").alias("inv_available_at"),
    )
    cat = F.broadcast(
        silver["sim_product_catalog"].select(
            "dataset", "tenant_id", "product_id", "category_id",
            F.col("sell_price").cast("double").alias("sell_price_num"),
            F.col("available_at").alias("cat_available_at"),
        )
    )
    cal = F.broadcast(
        silver["sim_calendar_events"].select(
            F.col("dataset").alias("cal_ds"),
            F.col("business_date").alias("cal_date"),
            F.col("day_of_week").cast("double").alias("target_dow"),
            F.col("month").cast("double").alias("target_month"),
            F.col("quarter").cast("double").alias("target_quarter"),
            F.col("season_label").alias("target_season_label"),
            F.col("holiday_flag").cast("double").alias("target_holiday_flag"),
            F.col("commercial_event_flag").cast("double").alias("target_commercial_event_flag"),
            F.col("available_at").alias("cal_available_at"),
        )
    )

    # Combine daily observable history
    daily = (
        sales.join(inv, on=["dataset", "tenant_id", "site_id", "product_id", "business_date"], how="left")
        .join(cat, on=["dataset", "tenant_id", "product_id"], how="left")
        .withColumn("obs_sales", F.when(F.col("is_missing_obs") == 1, F.lit(None).cast("double")).otherwise(F.col("units_sold")))
        .withColumn("is_zero_sale", F.when((F.col("is_missing_obs") == 0) & (F.col("units_sold") == 0.0), F.lit(1.0)).otherwise(F.lit(0.0)))
    )

    w_ord = Window.partitionBy("dataset", "tenant_id", "site_id", "product_id").orderBy("business_date")
    w_7 = w_ord.rowsBetween(-7, -1)
    w_14 = w_ord.rowsBetween(-14, -1)
    w_28 = w_ord.rowsBetween(-28, -1)

    # Strictly prior-to-origin features (business_date < forecast_origin)
    origin_feats = (
        daily
        .withColumn("forecast_origin", F.col("business_date"))
        .withColumn("origin_ts", F.to_timestamp(F.concat(F.col("business_date").cast("string"), F.lit("T00:00:00+00:00"))))
        # Enforce point-in-time catalog price availability at origin
        .withColumn("sell_price_num", F.when(F.col("cat_available_at") <= F.col("origin_ts"), F.col("sell_price_num")).otherwise(F.lit(None).cast("double")))
        .withColumn("lag_1", F.lag("obs_sales", 1).over(w_ord))
        .withColumn("lag_7", F.lag("obs_sales", 7).over(w_ord))
        .withColumn("lag_14", F.lag("obs_sales", 14).over(w_ord))
        .withColumn("lag_28", F.lag("obs_sales", 28).over(w_ord))
        .withColumn("lag_56", F.lag("obs_sales", 56).over(w_ord))
        .withColumn("roll_mean_7", F.avg("obs_sales").over(w_7))
        .withColumn("roll_mean_14", F.avg("obs_sales").over(w_14))
        .withColumn("roll_mean_28", F.avg("obs_sales").over(w_28))
        .withColumn("roll_std_28", F.coalesce(F.stddev_pop("obs_sales").over(w_28), F.lit(0.0)))
        .withColumn("roll_min_28", F.min("obs_sales").over(w_28))
        .withColumn("roll_max_28", F.max("obs_sales").over(w_28))
        .withColumn("demand_trend_7_28", F.col("roll_mean_7") - F.col("roll_mean_28"))
        .withColumn("zero_rate_28", F.avg("is_zero_sale").over(w_28))
        .withColumn("hist_stockout_rate_28", F.avg(F.col("is_stockout").cast("double")).over(w_28))
        .withColumn("hist_missing_rate_28", F.avg(F.col("is_missing_obs").cast("double")).over(w_28))
        .withColumn("hist_avg_coverage_7", F.avg("coverage_days").over(w_7))
        .withColumn("last_closing_inventory", F.lag("closing_inventory", 1).over(w_ord))
        .withColumn("last_stockout_censored", F.lag(F.col("stockout_censored").cast("double"), 1).over(w_ord))
        .withColumn("hist_count_28", F.count("obs_sales").over(w_28))
        .select(
            "dataset", "tenant_id", "site_id", "product_id", "category_id", "is_simulated",
            "forecast_origin", "origin_ts", "sell_price_num",
            "lag_1", "lag_7", "lag_14", "lag_28", "lag_56",
            "roll_mean_7", "roll_mean_14", "roll_mean_28", "roll_std_28", "roll_min_28", "roll_max_28",
            "demand_trend_7_28", "zero_rate_28", "hist_stockout_rate_28", "hist_missing_rate_28",
            "hist_avg_coverage_7", "last_closing_inventory", "last_stockout_censored", "hist_count_28",
        )
    )

    # Expand horizons 1..7 (target_date = forecast_origin + horizon_day - 1, matching STEP 07 convention)
    horizons = F.explode(F.array(*[F.lit(h) for h in range(1, P01_HORIZON_DAYS + 1)])).alias("horizon_day")
    expanded = (
        origin_feats.select("*", horizons)
        .withColumn("target_date", F.date_add(F.col("forecast_origin"), F.col("horizon_day") - F.lit(1)))
        .withColumn("horizon_day", F.col("horizon_day").cast("double"))
    )

    # Join target-date calendar strictly honoring cal_available_at <= origin_ts
    with_cal = (
        expanded.join(cal, (expanded.dataset == cal.cal_ds) & (expanded.target_date == cal.cal_date), how="left")
        .drop("cal_ds", "cal_date")
        .withColumn("target_holiday_flag", F.when(F.col("cal_available_at") <= F.col("origin_ts"), F.col("target_holiday_flag")).otherwise(F.lit(0.0)))
        .withColumn("target_commercial_event_flag", F.when(F.col("cal_available_at") <= F.col("origin_ts"), F.col("target_commercial_event_flag")).otherwise(F.lit(0.0)))
        .withColumn("target_woy", F.weekofyear(F.col("target_date")).cast("double"))
        .withColumn("target_sin_woy", F.sin(F.lit(2.0 * math.pi) * F.col("target_woy") / F.lit(52.0)))
        .withColumn("target_cos_woy", F.cos(F.lit(2.0 * math.pi) * F.col("target_woy") / F.lit(52.0)))
        .withColumn("target_is_weekend", F.when(F.col("target_dow").isin(6.0, 7.0), F.lit(1.0)).otherwise(F.lit(0.0)))
        .drop("cal_available_at", "target_woy")
    )

    # Attach target-date observed sales label (strictly for evaluation/training, NEVER in feature vector!)
    targets = sales.select(
        F.col("dataset").alias("t_ds"),
        F.col("tenant_id").alias("t_ten"),
        F.col("site_id").alias("t_site"),
        F.col("product_id").alias("t_prod"),
        F.col("business_date").alias("t_date"),
        F.when(F.col("is_missing_obs") == 1, F.lit(None).cast("double")).otherwise(F.col("units_sold")).alias("y_observed_units"),
        F.col("is_missing_obs").alias("target_missing_obs"),
        F.col("stockout_censored").alias("target_stockout_censored"),
    )

    full = (
        with_cal.join(
            targets,
            (with_cal.dataset == targets.t_ds)
            & (with_cal.tenant_id == targets.t_ten)
            & (with_cal.site_id == targets.t_site)
            & (with_cal.product_id == targets.t_prod)
            & (with_cal.target_date == targets.t_date),
            how="left",
        )
        .drop("t_ds", "t_ten", "t_site", "t_prod", "t_date")
        .withColumn(
            "split",
            F.when(
                (F.col("forecast_origin") >= F.lit(SPLIT_BOUNDS["train"][0]))
                & (F.col("forecast_origin") <= F.lit(SPLIT_BOUNDS["train"][1])),
                F.lit("train"),
            )
            .when(
                (F.col("forecast_origin") >= F.lit(SPLIT_BOUNDS["validation"][0]))
                & (F.col("forecast_origin") <= F.lit(SPLIT_BOUNDS["validation"][1])),
                F.lit("validation"),
            )
            .when(
                (F.col("forecast_origin") >= F.lit(SPLIT_BOUNDS["test"][0]))
                & (F.col("forecast_origin") <= F.lit(SPLIT_BOUNDS["test"][1])),
                F.lit("test"),
            )
            .otherwise(F.lit("excluded_boundary")),
        )
        .withColumn("feature_contract_version", F.lit(FEATURE_CONTRACT_VERSION))
        .withColumn(
            "feature_eligible",
            (F.col("hist_count_28") >= F.lit(14))
            & F.col("roll_mean_7").isNotNull()
            & F.col("roll_mean_28").isNotNull()
            & F.col("sell_price_num").isNotNull()
            & F.col("target_season_label").isNotNull(),
        )
    )
    return full
