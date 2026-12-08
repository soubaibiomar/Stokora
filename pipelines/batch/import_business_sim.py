"""DATA-01: Batch Delta Bronze ingestion for the synthetic business dataset (sim-spec-v1.0).

Ingests the 7 observable synthetic CSV tables (excluding sim_demand_ground_truth from observable
Bronze) into isolated Delta Bronze tables with idempotency, SHA-256 provenance, strict domain
validation, and explicit quarantine for malformed records.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType, LongType

from pipelines.storage.bronze import writer_lock

OBSERVABLE_TABLES = (
    "sim_sites",
    "sim_product_catalog",
    "sim_calendar_events",
    "sim_sales_daily",
    "sim_inventory_daily",
    "sim_supplier_constraints",
    "sim_budget_scenarios",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def ingest_business_sim(spark, source_dir: Path, bronze_root: Path) -> dict:
    """Ingest observable synthetic business CSVs into isolated Delta Bronze with quarantine & idempotency."""
    src = Path(source_dir)
    root = Path(bronze_root)
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = src / "manifest.json"
    if not manifest_path.is_file():
        raise ValueError("missing_synthetic_manifest")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("is_simulated") is not True:
        raise ValueError("non_simulated_dataset_rejected")
    dataset_id = manifest["dataset"]
    if not str(dataset_id).startswith("simulator:sim-spec-v1-"):
        raise ValueError("invalid_synthetic_dataset_namespace")

    t0 = time.perf_counter()
    reg_path = root / "sim_bronze_registry"
    q_path = root / "sim_bronze_quarantine"

    with writer_lock(root):
        loaded_hashes = set()
        if (reg_path / "_delta_log").exists():
            reg_df = spark.read.format("delta").load(str(reg_path))
            loaded_hashes = {
                (r.table_name, r.source_sha256)
                for r in reg_df.where(F.col("dataset") == dataset_id).select("table_name", "source_sha256").collect()
            }

        now = datetime.now(timezone.utc)
        summary = {"dataset": dataset_id, "ingested_tables": {}, "skipped_tables": [], "quarantined_rows": 0}
        reg_entries = []
        q_frames = []

        for tbl in OBSERVABLE_TABLES:
            csv_path = src / f"{tbl}.csv"
            if not csv_path.is_file():
                raise ValueError(f"missing_table_csv:{tbl}")
            file_hash = _sha256_file(csv_path)
            expected_hash = manifest["tables"][tbl]["sha256"]
            if file_hash != expected_hash:
                raise ValueError(f"manifest_sha256_mismatch:{tbl}")
            if (tbl, file_hash) in loaded_hashes:
                summary["skipped_tables"].append(tbl)
                continue

            raw_df = spark.read.option("header", "true").csv(str(csv_path))
            # Enforce is_simulated == "true" and non-null dataset on every table
            valid_cond = (F.col("dataset") == F.lit(dataset_id)) & (F.col("is_simulated") == F.lit("true"))
            if tbl == "sim_product_catalog":
                cost = F.col("unit_acquisition_cost").cast(DecimalType(22, 6))
                price = F.col("sell_price").cast(DecimalType(22, 6))
                valid_cond = valid_cond & F.col("tenant_id").isNotNull() & F.col("product_id").isNotNull() & cost.isNotNull() & price.isNotNull() & (cost > 0) & (cost < price)
            elif tbl == "sim_inventory_daily":
                op = F.col("opening_inventory").cast(LongType())
                inc = F.col("incoming_receipts").cast(LongType())
                adj = F.col("stock_adjustments").cast(LongType())
                ful = F.col("fulfilled_sales").cast(LongType())
                cl = F.col("closing_inventory").cast(LongType())
                valid_cond = (
                    valid_cond & F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("product_id").isNotNull()
                    & op.isNotNull() & inc.isNotNull() & adj.isNotNull() & ful.isNotNull() & cl.isNotNull()
                    & (cl >= 0) & (cl == (op + inc + adj - ful))
                )
            elif tbl == "sim_sales_daily":
                u = F.col("units_sold").cast(LongType())
                valid_cond = (
                    valid_cond & F.col("tenant_id").isNotNull() & F.col("site_id").isNotNull() & F.col("product_id").isNotNull()
                    & (
                        ((F.col("is_missing_observation") == "true") & (F.col("units_sold").isNull() | (F.col("units_sold") == "")))
                        | ((F.col("is_missing_observation") == "false") & u.isNotNull() & (u >= 0))
                    )
                )
            elif tbl == "sim_budget_scenarios":
                cap = F.col("budget_cap").cast(DecimalType(22, 6))
                valid_cond = valid_cond & cap.isNotNull() & (cap > 0) & (F.col("approval_status") == "pending_human_approval")

            valid_cond = F.coalesce(valid_cond, F.lit(False))
            good_df = (
                raw_df.where(valid_cond)
                .withColumn("source_sha256", F.lit(file_hash))
                .withColumn("ingested_at", F.lit(now))
            )
            bad_df = raw_df.where(~valid_cond).select(
                F.lit(dataset_id).alias("dataset"),
                F.lit(tbl).alias("table_name"),
                F.lit(file_hash).alias("source_sha256"),
                F.to_json(F.struct(*raw_df.columns)).alias("raw_json"),
                F.lit("synthetic_bronze_validation_failed").alias("reason"),
                F.lit(now).alias("ingested_at"),
            )
            n_good = good_df.count()
            n_bad = bad_df.count()
            good_df.coalesce(2).write.format("delta").mode("append").save(str(root / tbl))
            if n_bad > 0:
                q_frames.append(bad_df)
            summary["ingested_tables"][tbl] = {"accepted": n_good, "quarantined": n_bad}
            summary["quarantined_rows"] += n_bad
            reg_entries.append({
                "dataset": dataset_id,
                "table_name": tbl,
                "source_sha256": file_hash,
                "accepted_rows": n_good,
                "quarantined_rows": n_bad,
                "ingested_at": now,
            })

        if q_frames:
            q_all = q_frames[0]
            for qf in q_frames[1:]:
                q_all = q_all.unionByName(qf)
            q_all.coalesce(1).write.format("delta").mode("append").save(str(q_path))
        if reg_entries:
            spark.createDataFrame(reg_entries).coalesce(1).write.format("delta").mode("append").save(str(reg_path))

    summary["elapsed_s"] = round(time.perf_counter() - t0, 3)
    return summary
