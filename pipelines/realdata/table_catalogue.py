"""Operator catalogue for a committed synthetic Gold snapshot and its Bronze inputs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import OBSERVABLE_TABLES
from pipelines.gold.business_marts import BUSINESS_MARTS
from pipelines.realdata.api_contracts import capability_catalogue
from pipelines.realdata.field_provenance import synthetic_source_fields
from pipelines.silver.business import build_silver_business, unpersist_silver
from pipelines.storage.bronze import spark_session
from pipelines.storage.delta_history import read_version


def build_catalogue(spark, bronze_root: Path, gold_root: Path, dataset: str, *, include_silver: bool = False) -> dict:
    if not dataset.startswith("simulator:sim-spec-v1-"):
        raise ValueError("a synthetic dataset identity is required")
    manifest = (spark.read.format("delta").load(str(gold_root / "business_snapshot_manifest"))
                .where((F.col("status") == "committed") & (F.col("dataset") == dataset)
                       & (F.col("is_simulated") == F.lit(True)))
                .orderBy(F.desc("published_at"), F.desc("publish_attempt_id")).first())
    if manifest is None:
        raise LookupError("no committed synthetic snapshot")
    versions = json.loads(manifest.bronze_versions_json)
    counts = json.loads(manifest.mart_counts_json)
    if set(versions) != set(OBSERVABLE_TABLES) or set(counts) != BUSINESS_MARTS:
        raise ValueError("manifest tables do not match the published business contract")

    tables = {}
    for name, version in sorted(versions.items()):
        frame, _ = read_version(spark, str(bronze_root / name), version)
        schema = frame.schema
        tables[name] = {"layer": "bronze", "version": version, "schema": schema.jsonValue(),
                        "field_provenance": synthetic_source_fields(name),
                        "source": f"{name}.csv from the synthetic simulator",
                        "owner": "pipelines.batch.import_business_sim", "access": "operator_only",
                        "quality": "ingestion_validation_with_separate_quarantine"}
    for name, count in sorted(counts.items()):
        schema = spark.read.format("delta").load(str(gold_root / name)).schema
        required = {"dataset", "tenant_id", "snapshot_id", "publish_attempt_id"}
        if not required.issubset(schema.fieldNames()):
            raise ValueError(f"physical Gold table lacks snapshot and tenant keys: {name}")
        tables[name] = {"layer": "gold", "schema": schema.jsonValue(), "published_rows": count,
                        "schema_scope": "current_physical_table", "source": "Silver business reconciliation",
                        "owner": "pipelines.gold.business_marts", "bronze_snapshot_inputs": versions,
                        "access": "tenant_scoped_business_view" if name != "silver_business_quarantine" else "operator_only",
                        "quality": "quarantine" if name == "silver_business_quarantine" else "published_after_silver_validation"}
    if include_silver:
        silver = build_silver_business(spark, bronze_root, dataset, versions=versions)
        try:
            for name in sorted((*OBSERVABLE_TABLES, "quarantine")):
                tables[f"silver.{name}"] = {
                    "layer": "silver", "schema": silver[name].schema.jsonValue(),
                    "schema_scope": "derived_view", "source": "pinned Bronze inputs",
                    "owner": "pipelines.silver.business", "bronze_snapshot_inputs": versions,
                    "access": "operator_only", "quality": "quarantine" if name == "quarantine" else "validated_view",
                }
        finally:
            unpersist_silver(silver)
    capabilities = next(entry for entry in capability_catalogue()["datasets"] if entry["identity"] == "synthetic_demo")
    return {"capability_identity": capabilities["identity"], "dataset": dataset, "is_simulated": True,
            "snapshot_id": manifest.snapshot_id, "publish_attempt_id": manifest.publish_attempt_id,
            "published_at": manifest.published_at.isoformat(), "tables": tables}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bronze-root", type=Path, required=True)
    parser.add_argument("--gold-root", type=Path, required=True)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--include-silver", action="store_true")
    args = parser.parse_args()
    spark = spark_session()
    try:
        print(json.dumps(build_catalogue(spark, args.bronze_root, args.gold_root, args.dataset,
                                         include_silver=args.include_silver), indent=2))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
