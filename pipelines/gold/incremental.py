"""SCALE-02A/B: Incremental change detection, impact planning, and Silver/Gold recomputation."""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from urllib.parse import unquote

from pyspark.sql import functions as F
from pyspark.sql.window import Window

from pipelines.silver.distributed import SILVER_SCHEMA, _align, cdc_sales_df

DEFAULT_INC_MAX_CHANGED_ROWS = 100_000
DEFAULT_INC_MAX_AFFECTED_KEYS = 50_000
GRAIN = ["dataset", "tenant", "site", "product", "simulated"]


@dataclass
class IncrementalPlan:
    mode: str  # "incremental" or "full_rebuild"
    reason: str
    base_snapshot: str | None = None
    base_cdc_version: int | None = None
    changed_bronze_rows: int = 0
    affected_keys_count: int = 0
    added_files: tuple[str, ...] = ()
    use_cdf: bool = False


def _read_delta_commit_files(stream_path, base_version, target_version):
    """Inspect Delta commit JSONs (base_version+1..target_version) for append-only safety and added files."""
    log_dir = Path(stream_path) / "_delta_log"
    if not log_dir.is_dir():
        return None, "missing_delta_log"
    added = []
    for ver in range(base_version + 1, target_version + 1):
        commit_file = log_dir / f"{ver:020d}.json"
        if not commit_file.is_file():
            return None, "missing_or_expired_cdc_history"
        for line in commit_file.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            action = json.loads(line)
            if "remove" in action:
                return None, "non_append_cdc_history"
            if "add" in action:
                rel = unquote(action["add"]["path"])
                full = str(Path(stream_path) / rel) if not Path(rel).is_absolute() else rel
                added.append(full)
    return tuple(added), "ok"


def plan_incremental(
    spark,
    output,
    *,
    spec,
    batch_id,
    batch_version,
    stream_path,
    stream_id,
    cdc_version,
    mapping,
    policy_digest,
    cdc_properties,
):
    """Decide whether incremental CDC recomputation is eligible, or return explicit full_rebuild fallback."""
    if mapping:
        return IncrementalPlan("full_rebuild", "overlap_mapping_active")
    if not (output / "_delta_log").exists():
        return IncrementalPlan("full_rebuild", "no_base_snapshot")

    prior_quality = (
        spark.read.format("delta")
        .load(str(output))
        .where(F.col("kind") == "quality")
        .select("snapshot", "detail")
        .collect()
    )
    if not prior_quality:
        return IncrementalPlan("full_rebuild", "no_base_snapshot")

    best_base = None
    best_cdc_ver = -1
    saw_batch_mismatch = False
    saw_policy_or_mapping_mismatch = False
    saw_stream_mismatch = False
    saw_non_advancing = False

    for row in prior_quality:
        try:
            audit = json.loads(row.detail)
            inputs = audit["inputs"]
        except (ValueError, KeyError, TypeError):
            continue
        if len(inputs) != 7 or inputs[0] != spec:
            continue
        p_bid, p_bver, p_sid, p_cver, p_map, p_pol = inputs[1:]
        if p_bid != batch_id or p_bver != batch_version:
            saw_batch_mismatch = True
            continue
        if p_sid != stream_id:
            saw_stream_mismatch = True
            continue
        if p_map != list(mapping) or p_pol != policy_digest:
            saw_policy_or_mapping_mismatch = True
            continue
        if p_cver >= cdc_version:
            saw_non_advancing = True
            continue
        if p_cver > best_cdc_ver:
            best_cdc_ver = p_cver
            best_base = row.snapshot

    if best_base is None:
        if saw_non_advancing:
            return IncrementalPlan("full_rebuild", "cdc_version_not_advancing")
        if saw_policy_or_mapping_mismatch:
            return IncrementalPlan("full_rebuild", "mapping_or_policy_changed")
        if saw_stream_mismatch:
            return IncrementalPlan("full_rebuild", "cdc_table_id_changed")
        if saw_batch_mismatch:
            return IncrementalPlan("full_rebuild", "batch_version_changed")
        return IncrementalPlan("full_rebuild", "no_compatible_base_snapshot")

    use_cdf = str(cdc_properties.get("delta.enableChangeDataFeed", "")).lower() == "true"
    added_files, hist_status = _read_delta_commit_files(stream_path, best_cdc_ver, cdc_version)
    if hist_status != "ok":
        return IncrementalPlan("full_rebuild", hist_status, base_snapshot=best_base, base_cdc_version=best_cdc_ver)

    if not added_files:
        return IncrementalPlan(
            "incremental",
            "cdc_metadata_only_no_new_rows",
            base_snapshot=best_base,
            base_cdc_version=best_cdc_ver,
            changed_bronze_rows=0,
            affected_keys_count=0,
            added_files=(),
            use_cdf=use_cdf,
        )

    max_changed = int(os.environ.get("STOKORA_GOLD_INC_MAX_CHANGED_ROWS", str(DEFAULT_INC_MAX_CHANGED_ROWS)))
    max_keys = int(os.environ.get("STOKORA_GOLD_INC_MAX_AFFECTED_KEYS", str(DEFAULT_INC_MAX_AFFECTED_KEYS)))

    delta_df = (
        spark.read.format("delta")
        .option("readChangeFeed", "true")
        .option("startingVersion", best_cdc_ver + 1)
        .option("endingVersion", cdc_version)
        .load(str(stream_path))
        if use_cdf
        else spark.read.parquet(*added_files)
    )

    changed_count = delta_df.limit(max_changed + 1).count()
    if changed_count > max_changed:
        return IncrementalPlan(
            "full_rebuild",
            "incremental_changed_rows_limit",
            base_snapshot=best_base,
            base_cdc_version=best_cdc_ver,
            changed_bronze_rows=changed_count,
        )

    null_key_rows = delta_df.where(
        F.col("tenant_id").isNull() | F.col("site_id").isNull() | F.col("business_event_id").isNull()
    )
    if not null_key_rows.isEmpty():
        return IncrementalPlan(
            "full_rebuild",
            "null_key_in_cdc_delta",
            base_snapshot=best_base,
            base_cdc_version=best_cdc_ver,
            changed_bronze_rows=changed_count,
        )

    keys_df = delta_df.select("tenant_id", "site_id", "business_event_id").distinct()
    n_keys = keys_df.limit(max_keys + 1).count()
    if n_keys > max_keys:
        return IncrementalPlan(
            "full_rebuild",
            "incremental_affected_keys_limit",
            base_snapshot=best_base,
            base_cdc_version=best_cdc_ver,
            changed_bronze_rows=changed_count,
            affected_keys_count=n_keys,
        )

    return IncrementalPlan(
        "incremental",
        "cdc_cdf_delta" if use_cdf else "cdc_append_delta",
        base_snapshot=best_base,
        base_cdc_version=best_cdc_ver,
        changed_bronze_rows=changed_count,
        affected_keys_count=n_keys,
        added_files=added_files,
        use_cdf=use_cdf,
    )


def _select_silver_cols(df):
    return df.select(*[F.col(f.name).cast(f.dataType).alias(f.name) for f in SILVER_SCHEMA.fields])


def compute_incremental(spark, output, cdc_table, cdc_version, binding, plan):
    """Recompute affected CDC Silver, quarantine, and Gold marts; carry forward unchanged rows from base_snapshot."""
    epoch = hashlib.sha256(json.dumps(binding, separators=(",", ":")).encode()).hexdigest()
    cdc_dataset = "cdc:" + epoch

    base_all = spark.read.format("delta").load(str(output)).where(F.col("snapshot") == plan.base_snapshot).cache()
    base_silver_batch = _select_silver_cols(base_all.where(F.col("kind") == "silver_batch"))
    base_silver_cdc = _select_silver_cols(base_all.where(F.col("kind") == "silver_cdc"))
    base_quarantine = _select_silver_cols(base_all.where(F.col("kind") == "quarantine"))
    base_sales = _select_silver_cols(base_all.where(F.col("kind") == "silver_sales"))

    if not plan.added_files:
        # Metadata-only CDC version advance: carry forward all facts and marts cleanly with updated bronze_version on CDC.
        silver_cdc = base_silver_cdc.withColumn("bronze_version", F.lit(cdc_version).cast("long"))
        quarantine = base_quarantine.withColumn(
            "bronze_version",
            F.when(F.col("dataset") == F.lit(cdc_dataset), F.lit(cdc_version).cast("long")).otherwise(F.col("bronze_version")),
        )
        frame = base_sales.withColumn(
            "bronze_version",
            F.when(F.col("dataset") == F.lit(cdc_dataset), F.lit(cdc_version).cast("long")).otherwise(F.col("bronze_version")),
        )
        marts = {
            name: base_all.where(F.col("kind") == name).drop("kind", "snapshot", "published_at", "schema_version", "unit")
            for name in (
                "sales_daily", "sales_weekly", "forecast_features", "product_store_metrics",
                "products", "stores", "stock_snapshot_simulated", "stock_movement",
            )
        }
        return (base_all,), base_silver_batch, silver_cdc, quarantine, frame, marts

    delta_df = (
        spark.read.format("delta")
        .option("readChangeFeed", "true")
        .option("startingVersion", plan.base_cdc_version + 1)
        .option("endingVersion", cdc_version)
        .load(str(cdc_table._jdf.queryExecution().analyzed().toString()))
        if False  # Always read via added_files for zero-overhead direct Parquet scan
        else spark.read.parquet(*plan.added_files)
    )
    affected_keys = delta_df.select(
        F.col("tenant_id").alias("_ak_tenant"),
        F.col("site_id").alias("_ak_site"),
        F.col("business_event_id").alias("_ak_event"),
    ).distinct().cache()

    # Pull full CDC Bronze history ONLY for affected (tenant_id, site_id, business_event_id) keys.
    cdc_subset = cdc_table.join(
        F.broadcast(affected_keys),
        (F.col("tenant_id") == F.col("_ak_tenant"))
        & (F.col("site_id") == F.col("_ak_site"))
        & (F.col("business_event_id") == F.col("_ak_event")),
        "left_semi",
    )
    inc_silver_cdc, inc_latest, inc_cdc_rejects = cdc_sales_df(spark, cdc_subset, cdc_version, binding)
    inc_silver_cdc = inc_silver_cdc.cache()
    inc_latest = inc_latest.cache()
    inc_cdc_rejects = inc_cdc_rejects.cache()

    key_match = (
        (F.col("dataset") == F.lit(cdc_dataset))
        & (F.col("tenant") == F.col("_ak_tenant"))
        & (F.col("site") == F.col("_ak_site"))
        & (F.col("event_id") == F.col("_ak_event"))
    )

    unchanged_cdc = base_silver_cdc.join(F.broadcast(affected_keys), key_match, "left_anti").withColumn(
        "bronze_version", F.lit(cdc_version).cast("long")
    )
    silver_cdc = unchanged_cdc.unionByName(inc_silver_cdc)

    unchanged_q = base_quarantine.join(F.broadcast(affected_keys), key_match, "left_anti").withColumn(
        "bronze_version",
        F.when(F.col("dataset") == F.lit(cdc_dataset), F.lit(cdc_version).cast("long")).otherwise(F.col("bronze_version")),
    )
    quarantine = unchanged_q.unionByName(inc_cdc_rejects)

    unchanged_sales = base_sales.join(F.broadcast(affected_keys), key_match, "left_anti").withColumn(
        "bronze_version",
        F.when(F.col("dataset") == F.lit(cdc_dataset), F.lit(cdc_version).cast("long")).otherwise(F.col("bronze_version")),
    )
    inc_sales = _align(inc_latest.where(F.col("op") != "d"), "silver_sales")
    frame = unchanged_sales.unionByName(inc_sales).cache()

    # Affected series closure: union of OLD series (before update/delete/move) and NEW series (after change).
    old_series = base_sales.join(F.broadcast(affected_keys), key_match, "left_semi").select(*GRAIN)
    new_series = inc_sales.select(*GRAIN)
    affected_series = old_series.unionByName(new_series).distinct().cache()

    # Recompute Gold marts ONLY for affected (dataset, tenant, site, product, simulated) series.
    affected_facts = frame.join(F.broadcast(affected_series), GRAIN, "left_semi")
    inc_daily = affected_facts.groupBy(*GRAIN, "day").agg(
        F.sum("quantity").alias("quantity"), F.max("refreshed_source").alias("refreshed_source"),
    ).cache()
    inc_weekly = inc_daily.withColumn("day", F.date_trunc("week", "day").cast("date")).groupBy(*GRAIN, "day").agg(
        F.sum("quantity").alias("quantity"), F.max("refreshed_source").alias("refreshed_source"),
    )
    series_win = Window.partitionBy(*GRAIN).orderBy("day")
    inc_features = inc_daily.withColumn(
        "lag_quantity",
        F.when(F.datediff("day", F.lag("day").over(series_win)) == 1, F.lag("quantity").over(series_win)),
    )
    inc_metrics = inc_daily.groupBy(*GRAIN).agg(
        F.sum("quantity").alias("quantity"), F.max("refreshed_source").alias("refreshed_source")
    )

    def _base_mart(name, cols):
        return base_all.where(F.col("kind") == name).select(*cols)

    daily = _base_mart("sales_daily", [*GRAIN, "day", "quantity", "refreshed_source"]).join(
        F.broadcast(affected_series), GRAIN, "left_anti"
    ).unionByName(inc_daily).cache()
    weekly = _base_mart("sales_weekly", [*GRAIN, "day", "quantity", "refreshed_source"]).join(
        F.broadcast(affected_series), GRAIN, "left_anti"
    ).unionByName(inc_weekly)
    features = _base_mart("forecast_features", [*GRAIN, "day", "quantity", "refreshed_source", "lag_quantity"]).join(
        F.broadcast(affected_series), GRAIN, "left_anti"
    ).unionByName(inc_features)
    metrics = _base_mart("product_store_metrics", [*GRAIN, "quantity", "refreshed_source"]).join(
        F.broadcast(affected_series), GRAIN, "left_anti"
    ).unionByName(inc_metrics)

    stock_snap = _base_mart("stock_snapshot_simulated", [*GRAIN, "day", "quantity", "coverage_days", "op", "detail"])
    stock_mov = _base_mart(
        "stock_movement",
        ["dataset", "tenant", "site", "product", "simulated", "op", "day", "quantity", "source_ref", "event_id"],
    )

    marts = {
        "sales_daily": daily,
        "sales_weekly": weekly,
        "forecast_features": features,
        "product_store_metrics": metrics,
        "products": daily.select("dataset", "tenant", "product", "simulated").distinct(),
        "stores": daily.select("dataset", "tenant", "site", "simulated").distinct(),
        "stock_snapshot_simulated": stock_snap,
        "stock_movement": stock_mov,
    }
    caches_to_free = (base_all, affected_keys, inc_silver_cdc, inc_latest, inc_cdc_rejects, affected_series, inc_daily, daily, frame)
    return caches_to_free, base_silver_batch, silver_cdc, quarantine, frame, marts
