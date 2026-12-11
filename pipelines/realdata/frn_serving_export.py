"""Bounded serving snapshot of validated FreshRetailNet-LT Gold outputs (Spark job, cleared runtime only).

The API never scans Delta tables for this reference dataset: it serves this immutable, size-bounded JSON
snapshot (hash-pinned by a manifest). Every value is copied or aggregated from published Gold tables of one
workload; nothing is invented. Units: normalized sales index (publisher-normalized, coefficient unknown),
never quantities or money. Observed values, derived metrics and forecasts are labelled as such.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp

SNAPSHOT_VERSION = 1
TOP_N = 25


def _rows(df, cols, order=None, limit=None):
    if order is not None:
        df = df.orderBy(*order)
    if limit:
        df = df.limit(limit)
    out = []
    for r in df.select(*cols).collect():
        row = []
        for c in cols:
            v = r[c]
            row.append(v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else (round(v, 6) if isinstance(v, float) else v))
        out.append(row)
    return {"columns": cols, "rows": out}


def _version(spark, path: Path) -> int:
    return int(spark.sql(f"DESCRIBE HISTORY delta.`{path}`").agg(F.max("version")).first()[0])


def build(spark, workload: Path, label: str) -> dict:
    gold = workload / imp.GOLD
    load = lambda name: spark.read.format("delta").load(str(gold / name))  # noqa: E731
    sg = json.loads((workload / "_silver_gold_report.json").read_text(encoding="utf-8"))
    bronze = json.loads((workload / "_bronze_report.json").read_text(encoding="utf-8"))
    grid = sg["lifecycle"]["grid_decomposition"]
    daily = load("daily_sales")
    snap = {
        "snapshot_version": SNAPSHOT_VERSION, "dataset_identity": frn.DATASET_IDENTITY,
        "source_revision": bronze["dataset_revision"], "is_simulated": False, "workload": label,
        "sales_unit": frn.SALES_UNIT, "attribution": frn.ATTRIBUTION,
        "provenance": {"bronze_run_id": bronze["run_id"], "silver_gold_run_id": sg["run_id"],
                       "selection_sha256": bronze["selection"]["selection_sha256"],
                       "gold_digests": sg["digests"], "runtime_fingerprint": sg["clearance"]["fingerprint"],
                       "gold_table_versions": {p.name: _version(spark, p) for p in sorted(gold.iterdir())
                                               if (p / "_delta_log").is_dir()}},
        "notes_fr": [
            "Ventes en indice normalisé par l'éditeur (coefficient inconnu) : ni quantités physiques, ni chiffre d'affaires.",
            "Une date manquante n'est jamais une vente nulle ; les jours en rupture sont une demande censurée (borne basse).",
            "Aucune donnée monétaire, de stock, de fournisseur ou de coût n'existe dans cette source.",
        ],
        "observed": {
            "series": grid["series"], "observations": grid["observed"], "window": grid["window"],
            "sales_states": sg["silver"]["sales_states"], "censoring_classes": sg["silver"]["censoring_classes"],
            "silver_sales_normalized_total": sg["gold_reconciliation"]["silver_sales_normalized"],
            "silver_stockout_days": sg["gold_reconciliation"]["silver_stockout_days"],
        },
        "completeness": {k: grid[k] for k in ("grid_cells", "observed", "missing", "internal_missing",
                                              "internal_gap_runs", "before_first", "after_last", "days_in_window")},
        "lifecycle": grid["lifecycle_counts"],
        "daily_total": _rows(daily.groupBy("business_date").agg(F.sum("sales_normalized").alias("sales_normalized"),
                                                                F.sum("observations").alias("observations")),
                             ["business_date", "sales_normalized", "observations"], ["business_date"]),
        "daily_by_category": _rows(daily.groupBy("business_date", "first_category_id").agg(
            F.sum("sales_normalized").alias("sales_normalized"), F.sum("observations").alias("observations")),
            ["business_date", "first_category_id", "sales_normalized", "observations"], ["business_date", "first_category_id"]),
        "daily_by_city": _rows(daily.groupBy("business_date", "city_id").agg(
            F.sum("sales_normalized").alias("sales_normalized"), F.sum("observations").alias("observations")),
            ["business_date", "city_id", "sales_normalized", "observations"], ["business_date", "city_id"]),
        "monthly_stockout": _rows(load("monthly_stockout"), ["year_month", "observed_days", "days_with_stockout",
                                                             "stockout_frequency", "availability_rate_business",
                                                             "sales_normalized"], ["year_month"]),
        "city_stockout": _rows(load("city_stockout"), ["city_id", "observed_days", "days_with_stockout",
                                                       "stockout_frequency", "availability_rate_business",
                                                       "sales_normalized"], ["city_id"]),
        "category_stockout": _rows(load("category_stockout"), ["first_category_id", "observed_days", "days_with_stockout",
                                                               "stockout_frequency", "availability_rate_business",
                                                               "sales_normalized"], ["first_category_id"]),
        "category_paths": _rows(load("category_path_stockout"), ["category_path_key", "products", "observed_days",
                                                                 "days_with_stockout", "stockout_frequency",
                                                                 "sales_normalized"], ["category_path_key"]),
        "shared_level3_paths": _rows(load("hierarchy_paths").where("shared_level3_id"),
                                     ["category_path_key", "third_category_id", "parent_paths", "products"],
                                     ["category_path_key"]),
        "top_stores": _rows(load("store_performance"), ["store_id", "city_id", "observed_days", "sales_normalized",
                                                        "days_with_stockout", "stockout_frequency", "series"],
                            [F.desc("sales_normalized"), "store_id"], TOP_N),
        "top_products": _rows(load("product_performance"), ["product_id", "category_path_key", "observed_days",
                                                            "sales_normalized", "days_with_stockout",
                                                            "stockout_frequency", "stores"],
                              [F.desc("sales_normalized"), "product_id"], TOP_N),
        "demand_patterns": _rows(load("demand_patterns"), ["first_category_id", "day_of_week", "observations",
                                                           "mean_sales_normalized", "mean_sales_normalized_uncensored",
                                                           "zero_sales_share"], ["first_category_id", "day_of_week"]),
        "forecasts": None,
    }
    fc_path = workload / "_forecast_report.json"
    if fc_path.exists() and (gold / "forecast_latest" / "_delta_log").is_dir():
        fc = json.loads(fc_path.read_text(encoding="utf-8"))
        latest = load("forecast_latest")
        val = load("forecast_validation")
        snap["forecasts"] = {
            "status": "forecast_issued_targets_locked", "method": fc["selected_method"],
            "best_baseline_fold_a": fc["best_baseline_fold_a"],
            "ml_beats_best_baseline_on_both_folds": fc["ml_beats_best_baseline_on_both_folds"],
            "contract": fc["contract"], "selection_metric": fc["selection_metric"],
            "folds": {f: {"validation_cutoff": r["validation_cutoff"], "validation_series": r["validation_series"],
                          "validation_rows": r["validation_rows"], "eligibility_at_h1": r["eligibility_at_h1"],
                          "train_rows_uncensored_labels": r["train_rows_uncensored_labels"],
                          "overall": r["overall"], "uncensored_targets": r["uncensored_targets"],
                          "by_lifecycle": r["by_lifecycle"]} for f, r in fc["folds"].items()},
            "mlflow_runs": fc.get("mlflow", {}).get("runs", {}),
            "mlflow_experiment": fc.get("mlflow", {}).get("experiment"),
            "latest_by_date": _rows(latest.groupBy("target_date").agg(F.sum("forecast").alias("forecast_total"),
                                                                      F.count(F.lit(1)).alias("series")),
                                    ["target_date", "forecast_total", "series"], ["target_date"]),
            "validation_fold_b_by_date": _rows(
                val.groupBy("target_date").agg(F.sum("actual").alias("actual"),
                                               *[F.sum(F.greatest(F.col(f"pred_{m}"), F.lit(0.0))).alias(m)
                                                 for m in ("naive", "seasonal_naive", "moving_average_28")
                                                 if f"pred_{m}" in val.columns],
                                               *[F.sum(F.greatest(F.col(c), F.lit(0.0))).alias(c[5:])
                                                 for c in val.columns if c.startswith("pred_mllib")],
                                               F.count(F.lit(1)).alias("series")),
                ["target_date", "actual", "naive", "seasonal_naive", "moving_average_28",
                 *[c[5:] for c in val.columns if c.startswith("pred_mllib")], "series"], ["target_date"]),
        }
    return snap


def main(argv=None):
    from pipelines.batch.frn_real import spark_session
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workload", type=Path, required=True)
    p.add_argument("--serving", type=Path, required=True)
    p.add_argument("--label", required=True)
    a = p.parse_args(argv)
    clearance = frn.require_real_data_runtime_clearance()
    spark = spark_session(f"stokora-frn-serving-{a.label}", driver_memory="2g")
    try:
        snap = build(spark, a.workload, a.label)
    finally:
        spark.stop()
    snap["generated_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    body = json.dumps(snap, sort_keys=True, separators=(",", ":"), default=str).encode()
    out = a.serving / a.label
    out.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(body).hexdigest()
    # Atomic publication: the content-addressed snapshot is written first (never modified afterwards), then the
    # manifest that points to it is swapped in with os.replace. A reader sees the old pair or the new pair.
    name = f"frn_snapshot-{digest[:16]}.json"
    tmp = out / f".{name}.tmp"
    tmp.write_bytes(body)
    os.replace(tmp, out / name)
    manifest = {"snapshot_version": SNAPSHOT_VERSION, "file": name, "sha256": digest, "bytes": len(body),
                "workload": a.label, "has_forecasts": snap["forecasts"] is not None,
                "source_revision": snap["source_revision"], "gold_table_versions": snap["provenance"]["gold_table_versions"],
                "runtime_fingerprint": clearance["fingerprint"], "generated_at_utc": snap["generated_at_utc"]}
    mtmp = out / ".manifest.json.tmp"
    mtmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    os.replace(mtmp, out / "manifest.json")
    print("SERVING_RESULT " + json.dumps(manifest), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
