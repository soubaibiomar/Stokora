"""Publish typed Silver and Gold views from pinned Bronze into one Delta snapshot."""

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time

from pyspark.sql import functions as F
from pyspark.sql.window import Window

from pipelines.generators.transactions import generate
from pipelines.gold.incremental import compute_incremental, plan_incremental
from pipelines.quality.silver import validate
from pipelines.silver.distributed import batch_sales_df, cdc_sales_df, reconcile_df
from pipelines.silver.overlap_policy import APPROVALS, VERSION, fingerprint
from pipelines.storage.bronze import spark_session, writer_lock

SPEC = "step06-fixture-v3"
DEFAULT_MAX_SOURCE_ROWS = 1_000_000
BRONZE = "/batch/m5-fixture/m5_bronze"
CDC = "/stream/cdc_bronze"
OUTPUT = Path("/home/jovyan/work")
SCHEMA = """kind STRING, dataset STRING, tenant STRING, site STRING, product STRING, day DATE,
    event_id STRING, op STRING, quantity LONG, currency STRING, price DECIMAL(22,6),
    source_ref STRING, overlap_ref STRING, detail STRING, source_ms LONG, bronze_version LONG,
    refreshed_source TIMESTAMP, reason STRING, simulated BOOLEAN"""
GRAIN = ["dataset", "tenant", "site", "product", "simulated"]
MARTS = {"sales_daily", "sales_weekly", "forecast_features", "product_store_metrics",
         "products", "stores", "stock_snapshot_simulated", "stock_movement"}


def open_source(spark, path, version, max_rows=None):
    """Open a pinned Delta Bronze table distributedly with an explicit workload row bound (SCALE-01A)."""
    if any(char in str(path) for char in ("`", "\r", "\n")):
        raise ValueError("invalid_delta_path")
    if max_rows is None:
        max_rows = int(os.environ.get("STOKORA_GOLD_MAX_SOURCE_ROWS", str(DEFAULT_MAX_SOURCE_ROWS)))
    from pipelines.storage.delta_history import read_version

    table, _evidence = read_version(spark, path, version)
    if table.limit(max_rows + 1).count() > max_rows:
        raise ValueError("gold_source_row_limit_exceeded")
    detail = spark.sql(f"DESCRIBE DETAIL delta.`{path}`").first()
    return table, detail.id, detail.properties


def read_source(spark, path, version):
    """Legacy driver-side bounded helper retained only for explicit fixture inspection."""
    table, table_id, properties = open_source(spark, path, version, max_rows=10000)
    return table.collect(), table_id, properties


def inventory():
    fixture = generate(42)
    for event in fixture["events"]:
        if event["type"] != "stock_movement":
            continue
        payload = event["payload"]
        yield dict(kind="stock_movement", dataset="simulator:sim-v1-42", tenant=event["tenant_id"],
                   site=event["site_id"], product=payload["product_id"], simulated=True,
                   op=payload["reason"], day=date.fromisoformat(event["origin_timestamp"][:10]),
                   quantity=payload["quantity_signed"], source_ref=event["event_id"],
                   event_id=event["event_id"])


def aggregate(facts, stock):
    daily = facts.groupBy(*GRAIN, "day").agg(
        F.sum("quantity").alias("quantity"), F.max("refreshed_source").alias("refreshed_source"),
    )
    weekly = daily.withColumn("day", F.date_trunc("week", "day").cast("date")).groupBy(*GRAIN, "day").agg(
        F.sum("quantity").alias("quantity"), F.max("refreshed_source").alias("refreshed_source"),
    )
    series = Window.partitionBy(*GRAIN).orderBy("day")
    features = daily.withColumn("lag_quantity", F.when(F.datediff("day", F.lag("day").over(series)) == 1,
                                                      F.lag("quantity").over(series)))
    metrics = daily.groupBy(*GRAIN).agg(F.sum("quantity").alias("quantity"),
                                       F.max("refreshed_source").alias("refreshed_source"))
    stock_daily = stock.groupBy(*GRAIN, "day").agg(F.sum("quantity").alias("quantity"))
    stock_daily = (
        stock_daily.withColumn("coverage_days", F.col("quantity") / F.lit(5))
        .withColumn("op", F.when(F.col("quantity") <= 0, "simulated_stockout")
                    .when(F.col("coverage_days") > 20, "simulated_overstock")
                    .otherwise("within_simulated_threshold"))
        .withColumn("detail", F.lit("scenario assumption: five units/day; overstock above 20 days"))
    )
    return {
        "sales_daily": daily, "sales_weekly": weekly, "forecast_features": features,
        "product_store_metrics": metrics,
        "products": daily.select("dataset", "tenant", "product", "simulated").distinct(),
        "stores": daily.select("dataset", "tenant", "site", "simulated").distinct(),
        "stock_snapshot_simulated": stock_daily, "stock_movement": stock.drop("kind"),
    }


def rebuild(
    spark,
    root,
    batch_path,
    stream_path,
    batch_version,
    cdc_version,
    mapping=(),
    *,
    after_commit=None,
    allow_incremental=True,
    before_commit=None,
):
    output = root / "lambda_snapshot"
    with writer_lock(root):
        now = datetime.now(timezone.utc)
        batch_table, batch_id, _ = open_source(spark, batch_path, batch_version)
        cdc_table, stream_id, properties = open_source(spark, stream_path, cdc_version)
        policy_digest = fingerprint()
        identity = json.dumps([SPEC, batch_id, batch_version, stream_id, cdc_version, mapping, policy_digest],
                              sort_keys=True, separators=(",", ":"))
        snapshot = hashlib.sha256(identity.encode()).hexdigest()
        if (output / "_delta_log").exists():
            prior = spark.read.format("delta").load(str(output))
            if not prior.where((F.col("snapshot") == snapshot) & (F.col("kind") == "quality")).isEmpty():
                return snapshot, False

        binding = json.loads(properties["stokora.kafkaBinding"])
        if allow_incremental:
            plan = plan_incremental(
                spark, output,
                spec=SPEC, batch_id=batch_id, batch_version=batch_version,
                stream_path=stream_path, stream_id=stream_id, cdc_version=cdc_version,
                mapping=mapping, policy_digest=policy_digest, cdc_properties=properties,
            )
        else:
            from pipelines.gold.incremental import IncrementalPlan
            plan = IncrementalPlan("full_rebuild", "incremental_disabled_by_caller")

        caches = []
        try:
            if plan.mode == "incremental":
                inc_caches, silver_batch, silver_cdc, rejects, frame, marts = compute_incremental(
                    spark, output, cdc_table, cdc_version, binding, plan
                )
                caches.extend(inc_caches)
            else:
                silver_batch, batch_rejects = batch_sales_df(spark, batch_table, batch_version)
                silver_cdc, latest, cdc_rejects = cdc_sales_df(spark, cdc_table, cdc_version, binding)
                silver_batch = silver_batch.cache()
                silver_cdc = silver_cdc.cache()
                latest = latest.cache()
                rejects = batch_rejects.unionByName(cdc_rejects).cache()
                caches.extend([silver_batch, silver_cdc, latest, rejects])
                frame = reconcile_df(
                    spark, silver_batch, silver_cdc, latest, mapping,
                    source_table_id=batch_id, as_of=now.date(),
                ).cache()
                caches.append(frame)
                stock = spark.createDataFrame(list(inventory()), SCHEMA)
                marts = aggregate(frame, stock)
                daily_cached = marts["sales_daily"].cache()
                marts["sales_daily"] = daily_cached
                caches.append(daily_cached)

            quality = validate(frame)
            n_batch = silver_batch.count()
            n_cdc = silver_cdc.count()
            n_quarantine = rejects.count()
            n_sales = frame.count()
            quality_row = spark.createDataFrame([dict(kind="quality", detail=json.dumps({
                "gx_expectations_passed": quality, "batch": n_batch, "cdc_mutations": n_cdc,
                "quarantine": n_quarantine, "accepted_sales": n_sales,
                "inputs": json.loads(identity),
                "policy_version": VERSION, "policy_sha256": policy_digest,
                "processing_mode": plan.mode,
                "mode_reason": plan.reason,
                "base_snapshot": plan.base_snapshot,
                "changed_bronze_rows": plan.changed_bronze_rows,
                "affected_keys": plan.affected_keys_count,
            }))], SCHEMA)

            result = (
                silver_batch
                .unionByName(silver_cdc)
                .unionByName(rejects)
                .unionByName(quality_row)
                .unionByName(frame)
            )
            for name, table in marts.items():
                result = result.unionByName(table.withColumn("kind", F.lit(name)), allowMissingColumns=True)

            if before_commit:
                before_commit()
            out_parts = max(2, min(8, (n_sales + 49_999) // 50_000))
            (result.withColumn("snapshot", F.lit(snapshot)).withColumn("published_at", F.lit(now))
             .withColumn("schema_version", F.lit(1)).withColumn("unit", F.lit("each"))
             .coalesce(out_parts).write.format("delta").mode("append").option("userMetadata", snapshot).save(str(output)))
        finally:
            for cached in reversed(caches):
                if cached is not None:
                    cached.unpersist()
        if after_commit:
            after_commit()
        return snapshot, True


def gold_view(spark, output, mart, snapshot, *, principal, grants, tenant):
    """The trusted host supplies authenticated identity and grants; Spark enforces the row scope."""
    if mart not in MARTS or tenant not in grants.get(principal, ()):
        raise PermissionError("gold_scope_denied")
    table = spark.read.format("delta").load(str(output)).where(F.col("snapshot") == snapshot)
    quality = table.where(F.col("kind") == "quality").select("detail").first()
    if quality is None:
        return table.limit(0)
    audit = json.loads(quality.detail)
    links = audit["inputs"][5]
    if links:
        today = datetime.now(timezone.utc).date()
        active = {a.id for a in APPROVALS if not a.revoked and a.valid_from <= today < a.valid_until}
        if (audit.get("policy_sha256") != fingerprint()
                or any(link.get("approval_id") not in active for link in links)):
            raise PermissionError("gold_mapping_policy_denied")
    return table.where((F.col("tenant") == tenant) & (F.col("kind") == mart))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch-version", type=int, required=True)
    parser.add_argument("--cdc-version", type=int, required=True)
    parser.add_argument("--mapping", type=Path)
    args = parser.parse_args()
    mapping = json.loads(args.mapping.read_text()) if args.mapping else []
    started = time.monotonic()
    spark = spark_session()
    try:
        snapshot, written = rebuild(spark, OUTPUT, BRONZE, CDC, args.batch_version, args.cdc_version, mapping)
        peak = Path("/sys/fs/cgroup/memory.peak")
        print(json.dumps({"snapshot": snapshot, "written": written, "elapsed_s": time.monotonic() - started,
                          "peak_bytes": int(peak.read_text()) if peak.exists() else None}), flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
