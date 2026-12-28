"""BUSINESS-01: Gold analytical KPI marts for A01 (Inventory BI) and A02 (Seasonal & Event Sales BI).

Provides atomic snapshot publication (manifest barrier written LAST under writer_lock),
authorized tenant-scoped reader (business_view), incremental sales/inventory append recomputation
with explicit full-rebuild fallback when dimensions or calendar change, and exact KPI formulas
aligned with contracts/business_kpis.md.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import unquote
from uuid import uuid4

from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, DoubleType, StringType
from pyspark.sql.window import Window

from pipelines.batch.import_business_sim import OBSERVABLE_TABLES
from pipelines.silver.business import build_silver_business, unpersist_silver
from pipelines.storage.bronze import writer_lock

KPI_VERSION = "business-kpi-v1.0"
BUSINESS_MARTS = {
    "inventory_daily_metrics",
    "inventory_period_metrics",
    "stock_risk_product_site",
    "sales_seasonal_metrics",
    "sales_event_metrics",
    "product_seasonal_rankings",
    "silver_business_quarantine",
}
ALLOWED_FILTERS = {"site_id", "product_id", "category_id", "season_label", "commercial_event_name", "event_type", "period_month"}


def _bronze_versions(spark, bronze_root: Path) -> dict[str, int]:
    vers = {}
    for tbl in OBSERVABLE_TABLES:
        p = bronze_root / tbl
        vers[tbl] = int(spark.sql(f"DESCRIBE HISTORY delta.`{p}`").first()["version"])
    return vers


def _append_only_files(table_path: Path, base_ver: int, target_ver: int):
    log_dir = table_path / "_delta_log"
    added = []
    for v in range(base_ver + 1, target_ver + 1):
        cf = log_dir / f"{v:020d}.json"
        if not cf.is_file():
            return None, "missing_delta_commit"
        for line in cf.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            act = json.loads(line)
            if "remove" in act:
                return None, "non_append_bronze_history"
            if "add" in act:
                rel = unquote(act["add"]["path"])
                added.append(str(table_path / rel) if not Path(rel).is_absolute() else rel)
    return tuple(added), "ok"


def _compute_marts(silver: dict, snapshot_id: str, published_at: datetime, publish_attempt_id: str = "") -> dict:
    """Compute all 6 A01 & A02 Gold KPI marts from validated Silver DataFrames."""
    cat = F.broadcast(silver["sim_product_catalog"].select(
        "dataset", "tenant_id", "product_id", "category_id", "unit_acquisition_cost", "sell_price", "currency", "product_priority_tier"
    ))
    cal = F.broadcast(silver["sim_calendar_events"].select(
        "dataset", "business_date", "month", "quarter", "season_label",
        "holiday_flag", "holiday_name", "commercial_event_flag", "commercial_event_name",
        "event_type", "calendar_source_type",
    ))

    # Join sales & inventory on exact tenant-scoped daily grain (NEVER drops missing observations; keeps units_sold NULL)
    daily_base = (
        silver["sim_inventory_daily"]
        .join(
            silver["sim_sales_daily"].select(
                "dataset", "tenant_id", "site_id", "product_id", "business_date",
                "units_sold", "is_missing_observation", "stockout_censored",
            ),
            ["dataset", "tenant_id", "site_id", "product_id", "business_date"],
            "left",
        )
        .join(cat, ["dataset", "tenant_id", "product_id"], "inner")
        .join(cal, ["dataset", "business_date"], "inner")
        .cache()
    )

    # A01 Mart 1: inventory_daily_metrics
    inv_daily = daily_base.select(
        "dataset", "tenant_id", "site_id", "product_id", "category_id", "business_date",
        F.date_format("business_date", "yyyy-MM").alias("period_month"),
        "units_sold",
        F.coalesce("is_missing_observation", F.lit(True)).alias("is_missing_observation"),
        "opening_inventory", "incoming_receipts", "stock_adjustments", "fulfilled_sales", "closing_inventory",
        (F.col("closing_inventory") == 0).alias("is_zero_closing_inventory"),
        "is_stockout", "is_overstock", "coverage_days", "safety_stock_units",
        "unit_acquisition_cost", "currency",
        (F.col("closing_inventory").cast(DecimalType(22, 6)) * F.col("unit_acquisition_cost")).cast(DecimalType(22, 6)).alias("inventory_value_at_cost"),
        "is_simulated",
    )

    # A01 Mart 2: inventory_period_metrics (monthly grain per tenant x site x product)
    inv_period = (
        inv_daily
        .groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "period_month", "currency", "is_simulated")
        .agg(
            F.count("*").alias("total_days"),
            F.sum(F.when(~F.col("is_missing_observation"), F.lit(1)).otherwise(F.lit(0))).alias("observed_days"),
            F.sum(F.when(F.col("is_missing_observation"), F.lit(1)).otherwise(F.lit(0))).alias("missing_days"),
            F.coalesce(F.sum("units_sold"), F.lit(0)).alias("units_sold_total"),
            F.sum(F.when(F.col("is_stockout"), F.lit(1)).otherwise(F.lit(0))).alias("stockout_days"),
            F.sum(F.when(F.col("is_overstock"), F.lit(1)).otherwise(F.lit(0))).alias("overstock_days"),
            F.sum(F.when(F.col("is_zero_closing_inventory"), F.lit(1)).otherwise(F.lit(0))).alias("zero_closing_days"),
            F.avg(F.col("closing_inventory").cast(DoubleType())).alias("avg_inventory_units"),
            F.avg(F.col("coverage_days").cast(DoubleType())).alias("avg_coverage_days"),
            F.avg(F.col("inventory_value_at_cost").cast(DoubleType())).alias("avg_inventory_value_at_cost"),
            F.avg(
                F.when(F.col("is_overstock"), F.col("inventory_value_at_cost").cast(DoubleType()))
                .otherwise(F.lit(0.0))
            ).alias("immobilized_value_overstock"),
        )
        .withColumn("completeness_rate", F.col("observed_days") / F.col("total_days"))
        .withColumn("stockout_rate", F.col("stockout_days") / F.col("total_days"))
        .withColumn("overstock_rate", F.col("overstock_days") / F.col("total_days"))
        .withColumn("availability_rate", F.lit(1.0) - (F.col("stockout_days") / F.col("total_days")))
        .withColumn(
            "inventory_turnover",
            F.when((F.col("avg_inventory_units") > 0) & (F.col("observed_days") > 0),
                   F.col("units_sold_total").cast(DoubleType()) / F.col("avg_inventory_units"))
            .otherwise(F.lit(None).cast(DoubleType())),
        )
        .withColumn(
            "kpi_status",
            F.when(F.col("avg_inventory_units") <= 0, F.lit("unavailable_zero_denominator"))
            .when(F.col("observed_days") == 0, F.lit("unavailable_missing_observations"))
            .otherwise(F.lit("available")),
        )
    )

    # A01 Mart 3: stock_risk_product_site (ranked top stockout & overstock products per tenant x site)
    w_so = Window.partitionBy("dataset", "tenant_id", "site_id").orderBy(F.desc("stockout_rate"), F.desc("stockout_days"), F.asc("product_id"))
    w_ov = Window.partitionBy("dataset", "tenant_id", "site_id").orderBy(F.desc("overstock_rate"), F.desc("immobilized_value_overstock"), F.asc("product_id"))
    stock_risk = (
        inv_daily
        .groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "currency", "is_simulated")
        .agg(
            F.count("*").alias("total_days"),
            F.sum(F.when(F.col("is_stockout"), F.lit(1)).otherwise(F.lit(0))).alias("stockout_days"),
            F.sum(F.when(F.col("is_overstock"), F.lit(1)).otherwise(F.lit(0))).alias("overstock_days"),
            F.coalesce(F.sum("units_sold"), F.lit(0)).alias("units_sold_total"),
            F.avg(F.col("closing_inventory").cast(DoubleType())).alias("avg_inventory_units"),
            F.avg(F.col("inventory_value_at_cost").cast(DoubleType())).alias("avg_inventory_value_at_cost"),
            F.avg(F.when(F.col("is_overstock"), F.col("inventory_value_at_cost").cast(DoubleType())).otherwise(F.lit(0.0))).alias("immobilized_value_overstock"),
        )
        .withColumn("stockout_rate", F.col("stockout_days") / F.col("total_days"))
        .withColumn("overstock_rate", F.col("overstock_days") / F.col("total_days"))
        .withColumn("availability_rate", F.lit(1.0) - (F.col("stockout_days") / F.col("total_days")))
        .withColumn("stockout_rank", F.dense_rank().over(w_so))
        .withColumn("overstock_rank", F.dense_rank().over(w_ov))
    )

    # A02 Observed Sales Base (excludes missing observations from averages; keeps valid 0 sales!)
    obs_sales = daily_base.where(~F.coalesce("is_missing_observation", F.lit(True))).withColumn(
        "revenue", (F.col("units_sold").cast(DecimalType(22, 6)) * F.col("sell_price")).cast(DecimalType(22, 6))
    ).withColumn("year", F.year("business_date"))

    # A02 Mart 4: sales_seasonal_metrics (season x year x site x product + seasonal demand index + YoY growth)
    sku_overall = obs_sales.groupBy("dataset", "tenant_id", "site_id", "product_id").agg(
        F.avg(F.col("units_sold").cast(DoubleType())).alias("_sku_overall_avg_daily")
    )
    seas_agg = (
        obs_sales
        .groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "year", "season_label", "currency", "calendar_source_type", "is_simulated")
        .agg(
            F.count("*").alias("observed_days"),
            F.sum("units_sold").alias("units_sold_total"),
            F.sum("revenue").cast(DecimalType(22, 6)).alias("revenue_total"),
            F.avg(F.col("units_sold").cast(DoubleType())).alias("avg_daily_units"),
            F.avg(F.col("revenue").cast(DoubleType())).alias("avg_daily_revenue"),
        )
        .join(sku_overall, ["dataset", "tenant_id", "site_id", "product_id"], "left")
        .withColumn(
            "seasonal_demand_index",
            F.when(F.col("_sku_overall_avg_daily") > 0, F.col("avg_daily_units") / F.col("_sku_overall_avg_daily"))
            .otherwise(F.lit(None).cast(DoubleType())),
        )
        .drop("_sku_overall_avg_daily")
    )
    w_yoy = Window.partitionBy("dataset", "tenant_id", "site_id", "product_id", "season_label").orderBy("year")
    sales_seasonal = (
        seas_agg
        .withColumn("_prev_avg", F.lag("avg_daily_units").over(w_yoy))
        .withColumn("_prev_year", F.lag("year").over(w_yoy))
        .withColumn(
            "yoy_growth_pct",
            F.when((F.col("_prev_year") == (F.col("year") - 1)) & (F.col("_prev_avg") > 0),
                   (F.col("avg_daily_units") - F.col("_prev_avg")) / F.col("_prev_avg"))
            .otherwise(F.lit(None).cast(DoubleType())),
        )
        .drop("_prev_avg", "_prev_year")
    )

    # A02 Mart 5: sales_event_metrics (mutually exclusive event_type prevents double-counting overlapping holiday+promo!)
    ev_labeled = obs_sales.withColumn(
        "event_name",
        F.when(F.col("event_type") == "holiday_and_promo", F.concat_ws("+", "holiday_name", "commercial_event_name"))
        .when(F.col("event_type") == "holiday", F.col("holiday_name"))
        .when(F.col("event_type") == "commercial_event", F.col("commercial_event_name"))
        .otherwise(F.lit("REGULAR_DAY")),
    )
    reg_baseline = (
        ev_labeled.where(F.col("event_type") == "regular")
        .groupBy("dataset", "tenant_id", "site_id", "category_id")
        .agg(F.avg(F.col("units_sold").cast(DoubleType())).alias("regular_avg_daily_units"))
    )
    sales_event = (
        ev_labeled
        .groupBy("dataset", "tenant_id", "site_id", "category_id", "event_type", "event_name", "currency", "calendar_source_type", "is_simulated")
        .agg(
            F.countDistinct("business_date").alias("event_days"),
            F.count("*").alias("observed_sku_days"),
            F.sum("units_sold").alias("raw_units_total"),
            F.sum("revenue").cast(DecimalType(22, 6)).alias("raw_revenue_total"),
            F.avg(F.col("units_sold").cast(DoubleType())).alias("avg_daily_units"),
            F.avg(F.col("revenue").cast(DoubleType())).alias("avg_daily_revenue"),
        )
        .join(reg_baseline, ["dataset", "tenant_id", "site_id", "category_id"], "left")
        .withColumn(
            "comparable_uplift_pct",
            F.when(F.col("regular_avg_daily_units") > 0,
                   (F.col("avg_daily_units") - F.col("regular_avg_daily_units")) / F.col("regular_avg_daily_units"))
            .otherwise(F.lit(None).cast(DoubleType())),
        )
        .withColumn("association_label", F.lit("association observée"))
    )

    # A02 Mart 6: product_seasonal_rankings (top products per tenant x season)
    w_srank = Window.partitionBy("dataset", "tenant_id", "season_label").orderBy(F.desc("avg_daily_units"), F.asc("product_id"))
    prod_seasonal_rank = (
        sales_seasonal
        .groupBy("dataset", "tenant_id", "season_label", "product_id", "category_id", "currency", "calendar_source_type", "is_simulated")
        .agg(
            F.sum("units_sold_total").alias("units_sold_total"),
            F.sum("revenue_total").cast(DecimalType(22, 6)).alias("revenue_total"),
            F.avg("avg_daily_units").alias("avg_daily_units"),
            F.avg("seasonal_demand_index").alias("seasonal_demand_index"),
        )
        .withColumn("seasonal_rank", F.dense_rank().over(w_srank))
    )

    def _stamp(df):
        return (
            df.withColumn("snapshot_id", F.lit(snapshot_id))
            .withColumn("published_at", F.lit(published_at))
            .withColumn("publish_attempt_id", F.lit(publish_attempt_id))
            .withColumn("kpi_version", F.lit(KPI_VERSION))
        )

    marts = {
        "inventory_daily_metrics": _stamp(inv_daily),
        "inventory_period_metrics": _stamp(inv_period),
        "stock_risk_product_site": _stamp(stock_risk),
        "sales_seasonal_metrics": _stamp(sales_seasonal),
        "sales_event_metrics": _stamp(sales_event),
        "product_seasonal_rankings": _stamp(prod_seasonal_rank),
        "silver_business_quarantine": _stamp(silver["quarantine"]),
    }
    return marts, daily_base


def publish_business_marts(
    spark,
    bronze_root: Path,
    gold_root: Path,
    dataset_id: str,
    *,
    allow_incremental: bool = True,
    before_manifest_commit=None,
) -> dict:
    """Publish A01 & A02 Gold marts atomically with manifest barrier & incremental/fallback planning."""
    t_total = time.perf_counter()
    b_root = Path(bronze_root)
    g_root = Path(gold_root)
    g_root.mkdir(parents=True, exist_ok=True)
    manifest_path = g_root / "business_snapshot_manifest"

    with writer_lock(g_root):
        versions = _bronze_versions(spark, b_root)
        identity = json.dumps([KPI_VERSION, dataset_id, versions], sort_keys=True, separators=(",", ":"))
        snapshot_id = hashlib.sha256(identity.encode()).hexdigest()

        # Idempotent skip if snapshot already committed
        prior_committed = []
        if (manifest_path / "_delta_log").exists():
            m_df = spark.read.format("delta").load(str(manifest_path)).where(
                (F.col("dataset") == dataset_id) & (F.col("status") == "committed")
            )
            if not m_df.where(F.col("snapshot_id") == snapshot_id).isEmpty():
                return {"snapshot_id": snapshot_id, "written": False, "processing_mode": "idempotent_skip",
                        "mode_reason": "snapshot_already_committed", "elapsed_s": round(time.perf_counter() - t_total, 3)}
            prior_committed = m_df.orderBy(F.desc("published_at")).limit(5).collect()

        # Plan incremental vs explicit full-rebuild fallback
        mode = "full_rebuild"
        mode_reason = "no_base_snapshot"
        base_snapshot = None
        base_published_at = None
        base_attempt_id = None
        affected_keys_df = None
        if allow_incremental and prior_committed:
            base = prior_committed[0]
            base_vers = json.loads(base.bronze_versions_json)
            dim_tables = ("sim_sites", "sim_product_catalog", "sim_calendar_events", "sim_supplier_constraints", "sim_budget_scenarios")
            if any(base_vers.get(t) != versions.get(t) for t in dim_tables):
                mode_reason = "dimension_or_calendar_changed"
            elif versions["sim_sales_daily"] < base_vers["sim_sales_daily"] or versions["sim_inventory_daily"] < base_vers["sim_inventory_daily"]:
                mode_reason = "bronze_version_not_advancing"
            else:
                s_files, s_st = _append_only_files(b_root / "sim_sales_daily", base_vers["sim_sales_daily"], versions["sim_sales_daily"])
                i_files, i_st = _append_only_files(b_root / "sim_inventory_daily", base_vers["sim_inventory_daily"], versions["sim_inventory_daily"])
                if s_st != "ok" or i_st != "ok":
                    mode_reason = s_st if s_st != "ok" else i_st
                else:
                    delta_keys = None
                    for files in (s_files, i_files):
                        if files:
                            kdf = spark.read.parquet(*files).where(F.col("dataset") == dataset_id).select("dataset", "tenant_id", "site_id", "product_id").distinct()
                            delta_keys = kdf if delta_keys is None else delta_keys.unionByName(kdf).distinct()
                    if delta_keys is not None and not delta_keys.isEmpty():
                        mode = "incremental"
                        mode_reason = "fact_append_delta"
                        base_snapshot = base.snapshot_id
                        base_published_at = base.published_at
                        base_attempt_id = getattr(base, "publish_attempt_id", None)
                        affected_keys_df = delta_keys.cache()
                    else:
                        mode_reason = "no_fact_delta_files"
        elif not allow_incremental:
            mode_reason = "incremental_disabled_by_caller"

        silver = build_silver_business(spark, b_root, dataset_id, versions=versions)
        silver_s = silver["elapsed_s"]
        daily_base = None
        try:
            t_gold = time.perf_counter()
            now = datetime.now(timezone.utc)
            attempt_id = uuid4().hex
            if mode == "incremental" and affected_keys_df is not None:
                # Recompute affected (dataset, tenant_id, site_id, product_id) series for inventory_daily/period + sales_seasonal,
                # carry forward unchanged series from base_snapshot, then derive site/season rankings cleanly.
                key_cols = ["dataset", "tenant_id", "site_id", "product_id"]
                sub_silver = dict(silver)
                sub_silver["sim_sales_daily"] = silver["sim_sales_daily"].join(F.broadcast(affected_keys_df), key_cols, "left_semi")
                sub_silver["sim_inventory_daily"] = silver["sim_inventory_daily"].join(F.broadcast(affected_keys_df), key_cols, "left_semi")
                inc_marts, daily_base = _compute_marts(sub_silver, snapshot_id, now, attempt_id)

                def _merge_series(mart_name):
                    raw_base = spark.read.format("delta").load(str(g_root / mart_name))
                    pred = (F.col("snapshot_id") == base_snapshot) & (F.col("published_at") == F.lit(base_published_at))
                    if base_attempt_id and "publish_attempt_id" in raw_base.columns:
                        pred = (F.col("snapshot_id") == base_snapshot) & (F.col("publish_attempt_id") == F.lit(base_attempt_id))
                    base_df = (
                        raw_base.where(pred)
                        .join(F.broadcast(affected_keys_df), key_cols, "left_anti")
                        .withColumn("snapshot_id", F.lit(snapshot_id))
                        .withColumn("published_at", F.lit(now))
                        .withColumn("publish_attempt_id", F.lit(attempt_id))
                    )
                    return base_df.unionByName(inc_marts[mart_name])

                inv_daily_full = _merge_series("inventory_daily_metrics").cache()
                inv_period_full = _merge_series("inventory_period_metrics")
                sales_seasonal_full = _merge_series("sales_seasonal_metrics").cache()

                # Re-rank stock_risk and product_seasonal_rankings cleanly from merged daily/seasonal marts
                w_so = Window.partitionBy("dataset", "tenant_id", "site_id").orderBy(F.desc("stockout_rate"), F.desc("stockout_days"), F.asc("product_id"))
                w_ov = Window.partitionBy("dataset", "tenant_id", "site_id").orderBy(F.desc("overstock_rate"), F.desc("immobilized_value_overstock"), F.asc("product_id"))
                stock_risk_full = (
                    inv_daily_full
                    .groupBy("dataset", "tenant_id", "site_id", "product_id", "category_id", "currency", "is_simulated")
                    .agg(
                        F.count("*").alias("total_days"),
                        F.sum(F.when(F.col("is_stockout"), F.lit(1)).otherwise(F.lit(0))).alias("stockout_days"),
                        F.sum(F.when(F.col("is_overstock"), F.lit(1)).otherwise(F.lit(0))).alias("overstock_days"),
                        F.coalesce(F.sum("units_sold"), F.lit(0)).alias("units_sold_total"),
                        F.avg(F.col("closing_inventory").cast(DoubleType())).alias("avg_inventory_units"),
                        F.avg(F.col("inventory_value_at_cost").cast(DoubleType())).alias("avg_inventory_value_at_cost"),
                        F.avg(F.when(F.col("is_overstock"), F.col("inventory_value_at_cost").cast(DoubleType())).otherwise(F.lit(0.0))).alias("immobilized_value_overstock"),
                    )
                    .withColumn("stockout_rate", F.col("stockout_days") / F.col("total_days"))
                    .withColumn("overstock_rate", F.col("overstock_days") / F.col("total_days"))
                    .withColumn("availability_rate", F.lit(1.0) - (F.col("stockout_days") / F.col("total_days")))
                    .withColumn("stockout_rank", F.dense_rank().over(w_so))
                    .withColumn("overstock_rank", F.dense_rank().over(w_ov))
                    .withColumn("snapshot_id", F.lit(snapshot_id))
                    .withColumn("published_at", F.lit(now))
                    .withColumn("publish_attempt_id", F.lit(attempt_id))
                    .withColumn("kpi_version", F.lit(KPI_VERSION))
                )
                w_srank = Window.partitionBy("dataset", "tenant_id", "season_label").orderBy(F.desc("avg_daily_units"), F.asc("product_id"))
                prod_rank_full = (
                    sales_seasonal_full
                    .groupBy("dataset", "tenant_id", "season_label", "product_id", "category_id", "currency", "calendar_source_type", "is_simulated")
                    .agg(
                        F.sum("units_sold_total").alias("units_sold_total"),
                        F.sum("revenue_total").cast(DecimalType(22, 6)).alias("revenue_total"),
                        F.avg("avg_daily_units").alias("avg_daily_units"),
                        F.avg("seasonal_demand_index").alias("seasonal_demand_index"),
                    )
                    .withColumn("seasonal_rank", F.dense_rank().over(w_srank))
                    .withColumn("snapshot_id", F.lit(snapshot_id))
                    .withColumn("published_at", F.lit(now))
                    .withColumn("publish_attempt_id", F.lit(attempt_id))
                    .withColumn("kpi_version", F.lit(KPI_VERSION))
                )
                # Event metrics depend on category-level regular baseline; recompute cleanly for affected categories or full silver
                full_marts_ev, ev_base = _compute_marts(silver, snapshot_id, now, attempt_id)
                ev_base.unpersist()
                marts = {
                    "inventory_daily_metrics": inv_daily_full,
                    "inventory_period_metrics": inv_period_full,
                    "stock_risk_product_site": stock_risk_full,
                    "sales_seasonal_metrics": sales_seasonal_full,
                    "sales_event_metrics": full_marts_ev["sales_event_metrics"],
                    "product_seasonal_rankings": prod_rank_full,
                    "silver_business_quarantine": inc_marts["silver_business_quarantine"],
                }
            else:
                marts, daily_base = _compute_marts(silver, snapshot_id, now, attempt_id)

            mart_counts = {}
            for name, df in marts.items():
                cnt = df.count()
                parts = max(1, min(4, (cnt + 49_999) // 50_000))
                df.coalesce(parts).write.format("delta").mode("append").option("userMetadata", snapshot_id).save(str(g_root / name))
                mart_counts[name] = cnt

            if before_manifest_commit:
                before_manifest_commit()

            # Atomic publication barrier: commit manifest row LAST so readers never observe partial snapshots!
            manifest_row = spark.createDataFrame([{
                "snapshot_id": snapshot_id,
                "publish_attempt_id": attempt_id,
                "dataset": dataset_id,
                "kpi_version": KPI_VERSION,
                "status": "committed",
                "processing_mode": mode,
                "mode_reason": mode_reason,
                "base_snapshot": base_snapshot or "",
                "bronze_versions_json": json.dumps(versions, sort_keys=True),
                "mart_counts_json": json.dumps(mart_counts, sort_keys=True),
                "is_simulated": True,
                "published_at": now,
            }])
            manifest_row.coalesce(1).write.format("delta").mode("append").option("userMetadata", snapshot_id).save(str(manifest_path))
            gold_s = round(time.perf_counter() - t_gold, 3)
        finally:
            if affected_keys_df is not None:
                affected_keys_df.unpersist()
            if daily_base is not None:
                daily_base.unpersist()
            unpersist_silver(silver)

    return {
        "snapshot_id": snapshot_id,
        "publish_attempt_id": attempt_id,
        "dataset": dataset_id,
        "written": True,
        "processing_mode": mode,
        "mode_reason": mode_reason,
        "base_snapshot": base_snapshot,
        "silver_s": silver_s,
        "gold_s": gold_s,
        "elapsed_s": round(time.perf_counter() - t_total, 3),
        "mart_counts": mart_counts,
    }


def business_view(spark, gold_root: Path, mart: str, snapshot_id: str, *, principal: str, grants: dict, tenant: str, dataset: str | None = None, filters: dict | None = None):
    """Authorized tenant-scoped analytical reader enforcing manifest barrier and safe filters."""
    if mart not in BUSINESS_MARTS or tenant not in grants.get(principal, ()):
        raise PermissionError("business_gold_scope_denied")
    g_root = Path(gold_root)
    manifest_path = g_root / "business_snapshot_manifest"
    if not (manifest_path / "_delta_log").exists():
        raise PermissionError("business_snapshot_uncommitted")
    m_row = (
        spark.read.format("delta").load(str(manifest_path))
        .where((F.col("snapshot_id") == snapshot_id) & (F.col("status") == "committed"))
        .first()
    )
    if m_row is None:
        return spark.read.format("delta").load(str(g_root / mart)).limit(0)
    if dataset is not None and m_row.dataset != dataset:
        raise PermissionError("business_dataset_scope_mismatch")

    raw_mart = spark.read.format("delta").load(str(g_root / mart))
    m_attempt = getattr(m_row, "publish_attempt_id", None)
    attempt_pred = (
        (F.col("publish_attempt_id") == F.lit(m_attempt))
        if (m_attempt and "publish_attempt_id" in raw_mart.columns)
        else (F.col("published_at") == F.lit(m_row.published_at))
    )
    df = raw_mart.where(
        (F.col("snapshot_id") == snapshot_id)
        & attempt_pred
        & (F.col("tenant_id") == tenant)
        & (F.col("dataset") == m_row.dataset)
    )
    if filters:
        for k, v in filters.items():
            if k == "date_from" and "business_date" in df.columns:
                df = df.where(F.col("business_date") >= F.lit(v))
            elif k == "date_to" and "business_date" in df.columns:
                df = df.where(F.col("business_date") <= F.lit(v))
            elif k in ALLOWED_FILTERS and k in df.columns:
                df = df.where(F.col(k) == F.lit(v))
            else:
                raise ValueError(f"unsupported_filter:{k}")
    return df


def build_analytical_cube(inv_daily):
    """Compute a Spark SQL multidimensional OLAP cube over inventory_daily_metrics using explicit CUBE(...).

    Preserves all existing Gold marts untouched while exposing all 2^3 = 8 grouping combinations of
    (site_id, category_id, period_month) per (dataset, tenant_id, currency, is_simulated) with
    GROUPING_ID bitmask and human-readable grouping_level.
    """
    spark = inv_daily.sparkSession
    view_name = f"_stokora_cube_src_{uuid4().hex}"
    inv_daily.createOrReplaceTempView(view_name)
    try:
        cube_df = spark.sql(
            f"""
            SELECT
                dataset,
                tenant_id,
                currency,
                is_simulated,
                site_id,
                category_id,
                period_month,
                GROUPING(site_id) AS grp_site,
                GROUPING(category_id) AS grp_category,
                GROUPING(period_month) AS grp_period,
                GROUPING_ID(dataset, tenant_id, currency, is_simulated, site_id, category_id, period_month) AS grouping_id,
                CASE GROUPING_ID(dataset, tenant_id, currency, is_simulated, site_id, category_id, period_month)
                    WHEN 0 THEN 'site_category_month'
                    WHEN 1 THEN 'site_category_all_months'
                    WHEN 2 THEN 'site_all_categories_month'
                    WHEN 3 THEN 'site_total'
                    WHEN 4 THEN 'all_sites_category_month'
                    WHEN 5 THEN 'category_total'
                    WHEN 6 THEN 'month_total'
                    WHEN 7 THEN 'tenant_grand_total'
                END AS grouping_level,
                COUNT(*) AS total_days,
                SUM(CASE WHEN NOT COALESCE(is_missing_observation, true) THEN 1 ELSE 0 END) AS observed_days,
                COALESCE(SUM(units_sold), 0) AS units_sold_total,
                SUM(CASE WHEN is_stockout THEN 1 ELSE 0 END) AS stockout_days,
                SUM(CASE WHEN is_overstock THEN 1 ELSE 0 END) AS overstock_days,
                1.0 - (CAST(SUM(CASE WHEN is_stockout THEN 1 ELSE 0 END) AS DOUBLE) / CAST(COUNT(*) AS DOUBLE)) AS availability_rate,
                AVG(CAST(inventory_value_at_cost AS DOUBLE)) AS avg_inventory_value_at_cost,
                AVG(CASE WHEN is_overstock THEN CAST(inventory_value_at_cost AS DOUBLE) ELSE 0.0 END) AS immobilized_value_overstock
            FROM {view_name}
            GROUP BY
                dataset,
                tenant_id,
                currency,
                is_simulated,
                CUBE(site_id, category_id, period_month)
            """
        )
        return cube_df
    finally:
        spark.catalog.dropTempView(view_name)


def query_analytical_cube(
    spark,
    gold_root: Path,
    snapshot_id: str,
    *,
    principal: str,
    grants: dict,
    tenant: str,
    dataset: str | None = None,
    filters: dict | None = None,
):
    """Query the Spark SQL CUBE(site_id, category_id, period_month) through the authorized business_view barrier."""
    inv_daily = business_view(
        spark,
        gold_root,
        "inventory_daily_metrics",
        snapshot_id,
        principal=principal,
        grants=grants,
        tenant=tenant,
        dataset=dataset,
        filters=filters,
    )
    return build_analytical_cube(inv_daily)
