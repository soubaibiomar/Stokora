"""BUSINESS-01: Distributed Spark Silver integration for the 7 observable synthetic business tables.

Strictly excludes simulator-only sim_demand_ground_truth. Enforces typed schemas (Decimal(22,6)
for prices/costs/budgets), tenant-scoped referential integrity, missing-observation preservation
(never coerced to 0), exact inventory conservation, deduplication, and explicit quarantine.
"""

from pathlib import Path
import time

from pyspark.sql import functions as F
from pyspark.sql.types import BooleanType, DateType, DecimalType, IntegerType, LongType, StringType, StructField, StructType, TimestampType
from pyspark.sql.window import Window

from pipelines.batch.import_business_sim import OBSERVABLE_TABLES
from pipelines.quality.silver import validate_business_silver_gx

QUARANTINE_SCHEMA = StructType([
    StructField("dataset", StringType(), True),
    StructField("tenant_id", StringType(), True),
    StructField("source_table", StringType(), False),
    StructField("business_key", StringType(), True),
    StructField("reason", StringType(), False),
    StructField("source_sha256", StringType(), True),
    StructField("ingested_at", TimestampType(), True),
])


def _dedup_latest(df, key_cols):
    w = Window.partitionBy(*key_cols).orderBy(F.desc("ingested_at"), F.desc("source_sha256"))
    return df.withColumn("_rn", F.row_number().over(w)).where(F.col("_rn") == 1).drop("_rn")


def _quarantine(df, source_table, key_expr, reason, tenant_col=None):
    t_col = F.col(tenant_col) if tenant_col else F.lit(None).cast(StringType())
    return df.select(
        F.col("dataset").cast(StringType()).alias("dataset"),
        t_col.cast(StringType()).alias("tenant_id"),
        F.lit(source_table).alias("source_table"),
        key_expr.cast(StringType()).alias("business_key"),
        F.lit(reason).alias("reason"),
        F.col("source_sha256").cast(StringType()).alias("source_sha256"),
        F.col("ingested_at").cast(TimestampType()).alias("ingested_at"),
    )


def build_silver_business(
    spark,
    bronze_root: Path,
    dataset_id: str,
    *,
    versions: dict[str, int] | None = None,
    quality_report_path: Path | None = None,
    enforce_gx_gate: bool = False,
    allow_quarantine: bool = False,
) -> dict:
    """Build validated Silver DataFrames and quarantine from pinned Delta Bronze tables."""
    t0 = time.perf_counter()
    root = Path(bronze_root)
    versions = versions or {}

    def _read(tbl):
        reader = spark.read.format("delta")
        if tbl in versions:
            reader = reader.option("versionAsOf", int(versions[tbl]))
        return reader.load(str(root / tbl)).where(F.col("dataset") == F.lit(dataset_id))

    q_parts = []

    # 1. sim_sites
    raw_sites = _read("sim_sites")
    sites_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull()
        & (F.col("is_simulated") == "true") & F.col("available_at").isNotNull(),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_sites.where(~sites_ok), "sim_sites", F.concat_ws(":", "tenant_id", "site_id"), "invalid_site_record", "tenant_id"))
    silver_sites = _dedup_latest(
        raw_sites.where(sites_ok).select(
            F.col("dataset"), F.col("tenant_id"), F.col("site_id"),
            F.col("region_code"), F.col("calendar_region"), F.col("timezone"),
            F.lit(True).cast(BooleanType()).alias("is_simulated"),
            F.to_timestamp("available_at").alias("available_at"),
            F.col("source_sha256"), F.col("ingested_at"),
        ),
        ["dataset", "tenant_id", "site_id"],
    ).cache()

    # 2. sim_calendar_events
    raw_cal = _read("sim_calendar_events")
    cal_date = F.to_date("business_date")
    cal_ok = F.coalesce(
        cal_date.isNotNull() & F.col("season_label").isin("winter", "spring", "summer", "autumn")
        & (F.col("is_simulated") == "true") & F.col("available_at").isNotNull(),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_cal.where(~cal_ok), "sim_calendar_events", F.col("business_date"), "invalid_calendar_record"))
    silver_calendar = _dedup_latest(
        raw_cal.where(cal_ok).select(
            F.col("dataset"), cal_date.alias("business_date"),
            F.col("day_of_week").cast(IntegerType()).alias("day_of_week"),
            F.col("month").cast(IntegerType()).alias("month"),
            F.col("quarter").cast(IntegerType()).alias("quarter"),
            F.col("season_label"),
            (F.col("holiday_flag") == "true").cast(BooleanType()).alias("holiday_flag"),
            F.coalesce(F.col("holiday_name"), F.lit("")).alias("holiday_name"),
            (F.col("commercial_event_flag") == "true").cast(BooleanType()).alias("commercial_event_flag"),
            F.coalesce(F.col("commercial_event_name"), F.lit("")).alias("commercial_event_name"),
            F.col("event_type"),
            F.col("region_code"),
            F.col("event_start_date"), F.col("event_end_date"),
            F.col("calendar_source_type"),
            F.lit(True).cast(BooleanType()).alias("is_simulated"),
            F.to_timestamp("available_at").alias("available_at"),
            F.col("source_sha256"), F.col("ingested_at"),
        ),
        ["dataset", "business_date"],
    ).cache()

    # 3. sim_product_catalog (strict cost < sell_price separation)
    raw_cat = _read("sim_product_catalog")
    c_cost = F.col("unit_acquisition_cost").cast(DecimalType(22, 6))
    c_price = F.col("sell_price").cast(DecimalType(22, 6))
    cat_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("product_id").isNotNull() & F.col("category_id").isNotNull()
        & c_cost.isNotNull() & c_price.isNotNull() & (c_cost > 0) & (c_cost < c_price)
        & (F.col("is_simulated") == "true") & F.col("available_at").isNotNull(),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_cat.where(~cat_ok), "sim_product_catalog", F.concat_ws(":", "tenant_id", "product_id"), "invalid_catalog_or_cost_price", "tenant_id"))
    silver_catalog = _dedup_latest(
        raw_cat.where(cat_ok).select(
            F.col("dataset"), F.col("tenant_id"), F.col("product_id"), F.col("category_id"),
            F.col("unit"), c_cost.alias("unit_acquisition_cost"), c_price.alias("sell_price"),
            F.col("currency"), F.col("product_priority_tier"),
            F.to_date("launch_date").alias("launch_date"), F.col("supplier_id"),
            F.lit(True).cast(BooleanType()).alias("is_simulated"),
            F.to_timestamp("available_at").alias("available_at"),
            F.col("source_sha256"), F.col("ingested_at"),
        ),
        ["dataset", "tenant_id", "product_id"],
    ).cache()

    site_fk = F.broadcast(silver_sites.select("dataset", "tenant_id", "site_id"))
    prod_fk = F.broadcast(silver_catalog.select("dataset", "tenant_id", "product_id"))
    cal_fk = F.broadcast(silver_calendar.select("dataset", "business_date"))

    # 4. sim_sales_daily (missing observations kept NULL, NEVER coerced to 0; tenant-scoped FKs)
    raw_sales = _read("sim_sales_daily")
    s_date = F.to_date("business_date")
    s_miss = F.col("is_missing_observation") == "true"
    s_units = F.when(s_miss, F.lit(None).cast(LongType())).otherwise(F.col("units_sold").cast(LongType()))
    sales_val_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("product_id").isNotNull()
        & s_date.isNotNull() & (F.col("is_simulated") == "true") & F.col("available_at").isNotNull()
        & (
            (s_miss & (F.col("units_sold").isNull() | (F.col("units_sold") == "")))
            | (~s_miss & s_units.isNotNull() & (s_units >= 0))
        ),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_sales.where(~sales_val_ok), "sim_sales_daily", F.concat_ws(":", "tenant_id", "site_id", "product_id", "business_date"), "invalid_sales_record", "tenant_id"))
    sales_typed = raw_sales.where(sales_val_ok).select(
        F.col("dataset"), F.col("tenant_id"), F.col("site_id"), F.col("product_id"),
        s_date.alias("business_date"), s_units.alias("units_sold"), F.col("unit"),
        s_miss.cast(BooleanType()).alias("is_missing_observation"),
        (F.col("stockout_censored") == "true").cast(BooleanType()).alias("stockout_censored"),
        F.lit(True).cast(BooleanType()).alias("is_simulated"),
        F.to_timestamp("available_at").alias("available_at"),
        F.col("source_sha256"), F.col("ingested_at"),
    )
    sales_fk_ok = (
        sales_typed
        .join(site_fk, ["dataset", "tenant_id", "site_id"], "left_semi")
        .join(prod_fk, ["dataset", "tenant_id", "product_id"], "left_semi")
        .join(cal_fk, ["dataset", "business_date"], "left_semi")
    )
    sales_fk_bad = sales_typed.join(
        sales_fk_ok.select("dataset", "tenant_id", "site_id", "product_id", "business_date"),
        ["dataset", "tenant_id", "site_id", "product_id", "business_date"],
        "left_anti",
    )
    q_parts.append(_quarantine(sales_fk_bad, "sim_sales_daily", F.concat_ws(":", "tenant_id", "site_id", "product_id", F.col("business_date").cast("string")), "broken_referential_integrity", "tenant_id"))
    silver_sales = _dedup_latest(sales_fk_ok, ["dataset", "tenant_id", "site_id", "product_id", "business_date"]).cache()

    # 5. sim_inventory_daily (exact conservation & non-negative closing_inventory)
    raw_inv = _read("sim_inventory_daily")
    i_date = F.to_date("business_date")
    i_op = F.col("opening_inventory").cast(LongType())
    i_inc = F.col("incoming_receipts").cast(LongType())
    i_adj = F.col("stock_adjustments").cast(LongType())
    i_ful = F.col("fulfilled_sales").cast(LongType())
    i_cl = F.col("closing_inventory").cast(LongType())
    inv_val_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("product_id").isNotNull()
        & i_date.isNotNull() & (F.col("is_simulated") == "true") & F.col("available_at").isNotNull()
        & i_op.isNotNull() & i_inc.isNotNull() & i_adj.isNotNull() & i_ful.isNotNull() & i_cl.isNotNull()
        & (i_cl >= 0) & (i_cl == (i_op + i_inc + i_adj - i_ful)),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_inv.where(~inv_val_ok), "sim_inventory_daily", F.concat_ws(":", "tenant_id", "site_id", "product_id", "business_date"), "invalid_inventory_conservation", "tenant_id"))
    inv_typed = raw_inv.where(inv_val_ok).select(
        F.col("dataset"), F.col("tenant_id"), F.col("site_id"), F.col("product_id"),
        i_date.alias("business_date"),
        i_op.alias("opening_inventory"), i_inc.alias("incoming_receipts"),
        i_adj.alias("stock_adjustments"), i_ful.alias("fulfilled_sales"),
        i_cl.alias("closing_inventory"),
        F.col("expected_receipts").cast(LongType()).alias("expected_receipts"),
        F.col("safety_stock_units").cast(LongType()).alias("safety_stock_units"),
        F.col("coverage_days").cast(DecimalType(12, 2)).alias("coverage_days"),
        (F.col("is_stockout") == "true").cast(BooleanType()).alias("is_stockout"),
        (F.col("is_overstock") == "true").cast(BooleanType()).alias("is_overstock"),
        F.lit(True).cast(BooleanType()).alias("is_simulated"),
        F.to_timestamp("available_at").alias("available_at"),
        F.col("source_sha256"), F.col("ingested_at"),
    )
    inv_fk_ok = (
        inv_typed
        .join(site_fk, ["dataset", "tenant_id", "site_id"], "left_semi")
        .join(prod_fk, ["dataset", "tenant_id", "product_id"], "left_semi")
        .join(cal_fk, ["dataset", "business_date"], "left_semi")
    )
    inv_fk_bad = inv_typed.join(
        inv_fk_ok.select("dataset", "tenant_id", "site_id", "product_id", "business_date"),
        ["dataset", "tenant_id", "site_id", "product_id", "business_date"],
        "left_anti",
    )
    q_parts.append(_quarantine(inv_fk_bad, "sim_inventory_daily", F.concat_ws(":", "tenant_id", "site_id", "product_id", F.col("business_date").cast("string")), "broken_referential_integrity", "tenant_id"))
    silver_inventory = _dedup_latest(inv_fk_ok, ["dataset", "tenant_id", "site_id", "product_id", "business_date"]).cache()

    # 6. sim_supplier_constraints (preserved for D01)
    raw_sup = _read("sim_supplier_constraints")
    sup_cost = F.col("unit_acquisition_cost").cast(DecimalType(22, 6))
    sup_lt = F.col("lead_time_days").cast(IntegerType())
    sup_moq = F.col("moq_units").cast(LongType())
    sup_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("product_id").isNotNull()
        & sup_cost.isNotNull() & (sup_cost > 0) & sup_lt.between(1, 365) & (sup_moq >= 1)
        & (F.col("is_simulated") == "true"),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_sup.where(~sup_ok), "sim_supplier_constraints", F.concat_ws(":", "tenant_id", "site_id", "product_id"), "invalid_supplier_constraint", "tenant_id"))
    silver_suppliers = _dedup_latest(
        raw_sup.where(sup_ok).select(
            F.col("dataset"), F.col("tenant_id"), F.col("site_id"), F.col("product_id"),
            F.col("supplier_id"), sup_cost.alias("unit_acquisition_cost"),
            sup_lt.alias("lead_time_days"), sup_moq.alias("moq_units"),
            F.col("order_multiple").cast(LongType()).alias("order_multiple"),
            F.col("safety_stock_days").cast(IntegerType()).alias("safety_stock_days"),
            F.col("product_priority_tier"), F.col("currency"),
            F.lit(True).cast(BooleanType()).alias("is_simulated"),
            F.to_timestamp("available_at").alias("available_at"),
            F.col("source_sha256"), F.col("ingested_at"),
        ).join(site_fk, ["dataset", "tenant_id", "site_id"], "left_semi")
         .join(prod_fk, ["dataset", "tenant_id", "product_id"], "left_semi"),
        ["dataset", "tenant_id", "site_id", "product_id"],
    ).cache()

    # 7. sim_budget_scenarios (preserved for D01; explicit pending_human_approval)
    raw_bud = _read("sim_budget_scenarios")
    b_cap = F.col("budget_cap").cast(DecimalType(22, 6))
    bud_ok = F.coalesce(
        F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("scenario_id").isNotNull()
        & b_cap.isNotNull() & (b_cap > 0)
        & (F.col("approval_status") == "pending_human_approval")
        & (F.col("is_simulated") == "true"),
        F.lit(False),
    )
    q_parts.append(_quarantine(raw_bud.where(~bud_ok), "sim_budget_scenarios", F.concat_ws(":", "tenant_id", "site_id", "scenario_id"), "invalid_budget_scenario", "tenant_id"))
    silver_budgets = _dedup_latest(
        raw_bud.where(bud_ok).select(
            F.col("dataset"), F.col("tenant_id"), F.col("site_id"), F.col("scenario_id"),
            F.col("scenario_regime"), b_cap.alias("budget_cap"), F.col("currency"),
            F.col("approval_status"),
            F.lit(True).cast(BooleanType()).alias("is_simulated"),
            F.to_timestamp("available_at").alias("available_at"),
            F.col("source_sha256"), F.col("ingested_at"),
        ).join(site_fk, ["dataset", "tenant_id", "site_id"], "left_semi"),
        ["dataset", "tenant_id", "site_id", "scenario_id"],
    ).cache()

    quarantine_df = q_parts[0]
    for qp in q_parts[1:]:
        quarantine_df = quarantine_df.unionByName(qp)
    quarantine_df = quarantine_df.cache()

    bundle = {
        "sim_sites": silver_sites,
        "sim_calendar_events": silver_calendar,
        "sim_product_catalog": silver_catalog,
        "sim_sales_daily": silver_sales,
        "sim_inventory_daily": silver_inventory,
        "sim_supplier_constraints": silver_suppliers,
        "sim_budget_scenarios": silver_budgets,
        "quarantine": quarantine_df,
        "elapsed_s": round(time.perf_counter() - t0, 3),
    }
    if quality_report_path is not None or enforce_gx_gate:
        bundle["quality_report"] = validate_business_silver_gx(
            bundle,
            report_path=quality_report_path,
            strict=enforce_gx_gate,
            allow_quarantine=allow_quarantine,
        )
    return bundle


def unpersist_silver(silver_bundle: dict):
    for k, v in silver_bundle.items():
        if hasattr(v, "unpersist"):
            v.unpersist()
