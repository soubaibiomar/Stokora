"""FreshRetailNet-LT real-data execution (RD2-SEC-01 cleared runtime only): workloads, Bronze, Silver, Gold.

Every entry point calls `require_real_data_runtime_clearance()` first. Only the publisher `train` split is read for
development workloads; the `eval` split (locked final test, 70,000 rows) is hashed for integrity and never read.

Workload selection (deterministic, documented in each run's `_workload_manifest.json`):
  1. per series (store_id, product_id) of the train split: lifecycle class over the dataset window, share of observed
     days with a business-window stockout, share of observed zero-sales days;
  2. stratum = lifecycle x stockout band x zero-sales band;
  3. allocation of n series proportional to stratum size (largest remainder, at least one per non-empty stratum when
     n >= number of strata);
  4. inside a stratum, series ordered by xxhash64(seed, store_id, product_id), then (store_id, product_id).
Coverage of stores, cities and level-1 categories is reported, not forced.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import time
import uuid

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.quality.freshretailnet import validate_train_silver
from pipelines.realdata.evaluation import contract_for

CONTRACT = contract_for(frn.DATASET_IDENTITY)
WINDOW = (CONTRACT.history_start, CONTRACT.history_end)  # publisher train window 2023-06-05..2025-07-13
SEED = 20261210
MANIFEST = Path("manifests/freshretailnet_lt_manifest.json")
TRAIN = Path("parquet/train/train.parquet")
KEY = ["store_id", "product_id"]


def spark_session(app: str, driver_memory: str = "2g", partitions: int = 8, *, append_only: bool = True,
                  extra_jars: str = "", conf: dict | None = None) -> SparkSession:
    """append_only=True for Bronze (immutable source record); False for recomputable Silver/Gold publications,
    which are overwritten as complete snapshots. The Delta time-travel retention guard stays enforced in both."""
    from pipelines.storage.bronze import JARS
    spark = (SparkSession.builder.master("local[2]").appName(app)
             .config("spark.driver.memory", driver_memory)
             .config("spark.driver.host", "127.0.0.1").config("spark.driver.bindAddress", "127.0.0.1")
             .config("spark.ui.enabled", "false").config("spark.ui.showConsoleProgress", "false")
             .config("spark.sql.session.timeZone", "UTC").config("spark.sql.shuffle.partitions", str(partitions))
             .config("spark.sql.broadcastExchange.maxThreadThreshold", "16")
             .config("spark.sql.shuffleExchange.maxThreadThreshold", "16")
             .config("spark.sql.resultQueryStage.maxThreadThreshold", "16")
             .config("spark.databricks.delta.properties.defaults.appendOnly", "true" if append_only else "false")
             .config("spark.jars", ",".join(j for j in (JARS, extra_jars) if j))
             .config(map=dict(conf or {}))
             .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
             .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


# ---------------------------------------------------------------------------------------------- selection

def series_profile(src: DataFrame) -> DataFrame:
    """One row per series of the train split (bounded: 22,939 rows on the full dataset)."""
    ws, we = F.lit(WINDOW[0]).cast("date"), F.lit(WINDOW[1]).cast("date")
    d = F.to_date("dt")
    prof = src.groupBy(*KEY).agg(
        F.first("city_id").alias("city_id"), F.first("management_group_id").alias("management_group_id"),
        F.first("first_category_id").alias("first_category_id"),
        F.first("second_category_id").alias("second_category_id"),
        F.first("third_category_id").alias("third_category_id"),
        F.min(d).alias("first_observed"), F.max(d).alias("last_observed"), F.count(F.lit(1)).alias("observed_days"),
        F.sum(F.when(F.col("stock_hour6_22_cnt") > 0, 1).otherwise(0)).alias("stockout_days"),
        F.sum(F.when(F.col("sale_amount") == 0, 1).otherwise(0)).alias("zero_sales_days"))
    internal = F.datediff("last_observed", "first_observed") + 1 - F.col("observed_days")
    starts, ends = F.col("first_observed") == ws, F.col("last_observed") == we
    so = F.col("stockout_days") / F.col("observed_days")
    zs = F.col("zero_sales_days") / F.col("observed_days")
    return (prof.withColumn("internal_missing_days", internal)
            .withColumn("lifecycle", F.when(starts & ends, F.when(internal == 0, "complete")
                                            .otherwise("incomplete_full_span_with_gaps"))
                        .when(ends, "newly_introduced").when(starts, "discontinued_or_suspended")
                        .otherwise("introduced_then_discontinued_or_suspended"))
            .withColumn("stockout_band", F.when(so == 0, "none").when(so < 0.1, "low").when(so < 0.4, "mid").otherwise("high"))
            .withColumn("zero_sales_band", F.when(zs == 0, "none").when(zs < 0.5, "some").otherwise("mostly"))
            .withColumn("stratum", F.concat_ws("|", "lifecycle", "stockout_band", "zero_sales_band")))


def allocate(sizes: dict[str, int], n: int) -> dict[str, int]:
    total = sum(sizes.values())
    if n >= total:
        return dict(sizes)
    strata = sorted(sizes)
    floor_min = 1 if n >= len(strata) else 0
    quotas = {s: n * sizes[s] / total for s in strata}
    alloc = {s: min(sizes[s], max(floor_min, math.floor(quotas[s]))) for s in strata}
    while sum(alloc.values()) > n:  # minimums overshoot: trim the largest allocations first
        s = max(strata, key=lambda k: (alloc[k] - quotas[k], alloc[k], k))
        alloc[s] -= 1
    for s in sorted(strata, key=lambda k: (-(quotas[k] - math.floor(quotas[k])), k)):
        if sum(alloc.values()) >= n:
            break
        if alloc[s] < sizes[s]:
            alloc[s] += 1
    while sum(alloc.values()) < n:  # capacity left only in other strata
        s = max((k for k in strata if alloc[k] < sizes[k]), key=lambda k: (quotas[k] - alloc[k], k))
        alloc[s] += 1
    return alloc


def select_series(profile: DataFrame, n: int | None, seed: int = SEED) -> tuple[DataFrame, dict]:
    sizes = {r["stratum"]: int(r["n"]) for r in profile.groupBy("stratum").agg(F.count(F.lit(1)).alias("n")).collect()}
    if n is None:
        alloc = dict(sizes)
        chosen = profile.withColumn("stratum_rank", F.lit(0))
    else:
        alloc = allocate(sizes, n)
        order = Window.partitionBy("stratum").orderBy(F.xxhash64(F.lit(seed), "store_id", "product_id"), *KEY)
        quota = F.create_map(*[x for s, k in sorted(alloc.items()) for x in (F.lit(s), F.lit(k))])
        chosen = (profile.withColumn("stratum_rank", F.row_number().over(order))
                  .where(F.col("stratum_rank") <= quota[F.col("stratum")]))
    keys = sorted(f"{r.store_id}|{r.product_id}" for r in chosen.select(*KEY).collect())
    return chosen, {"requested": n, "selected": len(keys), "seed": seed, "strata": len(sizes),
                    "allocation": dict(sorted(alloc.items())), "population_strata": dict(sorted(sizes.items())),
                    "selection_sha256": hashlib.sha256("\n".join(keys).encode()).hexdigest(),
                    "algorithm": __doc__.split("Workload selection")[1].split("Coverage")[0].strip()}


def coverage(frame: DataFrame) -> dict:
    row = frame.agg(F.count(F.lit(1)).alias("series"), F.countDistinct("store_id").alias("stores"),
                    F.countDistinct("product_id").alias("products"), F.countDistinct("city_id").alias("cities"),
                    F.countDistinct("first_category_id").alias("cat1"),
                    F.countDistinct("management_group_id", "first_category_id", "second_category_id",
                                    "third_category_id").alias("category_paths"),
                    F.sum("observed_days").alias("observations"), F.sum("internal_missing_days").alias("internal_missing"),
                    F.sum(F.when(F.col("stockout_days") > 0, 1).otherwise(0)).alias("series_with_stockout"),
                    F.sum(F.when(F.col("zero_sales_days") > 0, 1).otherwise(0)).alias("series_with_zero_sales")).first()
    out = {k: int(row[k] or 0) for k in row.asDict()}
    out["lifecycle"] = {r["lifecycle"]: int(r["n"]) for r in frame.groupBy("lifecycle").agg(F.count(F.lit(1)).alias("n")).collect()}
    return out


# ---------------------------------------------------------------------------------------------- bronze

def record_checksum(frame: DataFrame) -> dict:
    """Order-independent record checksum over the source columns (every value, arrays included)."""
    h = F.xxhash64(*[F.col(c) for c in frn.SOURCE_COLUMNS])
    row = frame.agg(F.count(F.lit(1)).alias("rows"), F.sum(h.cast("decimal(38,0)")).alias("sum_hash"),
                    F.countDistinct("store_id", "product_id", "dt").alias("distinct_keys"),
                    F.countDistinct(*KEY).alias("series")).first()
    return {"rows": int(row["rows"]), "distinct_keys": int(row["distinct_keys"]), "series": int(row["series"]),
            "record_checksum": str(row["sum_hash"])}


def delta_version(spark: SparkSession, path: Path) -> int | None:
    # An interrupted first write can leave _delta_log/ without any commit: that is "no table", not an error.
    log = path / "_delta_log"
    if not log.is_dir() or not any(f.name.endswith(".json") and f.name[:20].isdigit() for f in log.iterdir()):
        return None
    return int(spark.sql(f"DESCRIBE HISTORY delta.`{path}`").agg(F.max("version")).first()[0])


def run_bronze(source: Path, out: Path, n: int | None, *, label: str, replay: bool = True) -> dict:
    clearance = frn.require_real_data_runtime_clearance()
    t0 = time.perf_counter()
    manifest = frn.load_manifest(source / MANIFEST)
    checked = frn.verify_files(source, manifest)  # SHA-256 of train AND eval (eval is hashed, never read)
    train_entry = next(f for f in manifest["files"] if f["split"] == "train")
    t_hash = time.perf_counter() - t0
    spark = spark_session(f"stokora-frn-bronze-{label}")
    try:
        src = spark.read.parquet(str(source / TRAIN))
        imp.check_source_schema(src)
        source_rows = src.count()
        if source_rows != manifest["splits"]["train"]["num_rows"]:
            raise frn.SourceError("train row count differs from the manifest", code="MANIFEST_ERROR")
        profile = series_profile(src).cache()
        chosen, selection = select_series(profile, n)
        out.mkdir(parents=True, exist_ok=True)
        sel_path = out / "workload_series"
        if delta_version(spark, sel_path) is None:
            chosen.write.format("delta").mode("errorifexists").save(str(sel_path))
        sel = spark.read.format("delta").load(str(sel_path))
        # The append-only selection is written once; a rerun must reproduce exactly the same series.
        stored = sorted(f"{r.store_id}|{r.product_id}" for r in sel.select(*KEY).collect())
        if hashlib.sha256("\n".join(stored).encode()).hexdigest() != selection["selection_sha256"]:
            raise frn.SourceError("stored workload selection differs from the deterministic selection",
                                  code="MANIFEST_ERROR")
        selection["coverage_selected"] = coverage(sel)
        selection["coverage_population"] = coverage(profile)
        # left_semi puts the join keys first; restore the contractual source column order
        expected = src.join(F.broadcast(sel.select(*KEY)), KEY, "left_semi").select(*src.columns)
        expected_stats = record_checksum(expected)
        run_id = f"frn-{label}-{uuid.uuid4().hex[:12]}"
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        frame = imp.bronze_frame(expected, split="train", source_file=train_entry["source_path"],
                                 source_sha256=train_entry["sha256_local"], revision=manifest["revision"],
                                 run_id=run_id, ingested_at=now, is_simulated=False, identity=frn.DATASET_IDENTITY)
        bronze_path = out / imp.BRONZE
        app_id = f"stokora-frn-bronze-train-{train_entry['sha256_local'][:16]}-{selection['selection_sha256'][:16]}"
        v_before = delta_version(spark, bronze_path)
        t1 = time.perf_counter()
        frame.write.format("delta").mode("append").option("txnAppId", app_id).option("txnVersion", 1) \
            .partitionBy("source_split").save(str(bronze_path))
        ingest_s = time.perf_counter() - t1
        v_after = delta_version(spark, bronze_path)
        bronze = spark.read.format("delta").load(str(bronze_path))
        committed = record_checksum(bronze)
        prov = bronze.agg(F.countDistinct("observation_key").alias("keys"),
                          F.countDistinct("ingestion_run_id").alias("runs"),
                          F.sum(F.when(F.col("is_simulated"), 1).otherwise(0)).alias("simulated"),
                          F.countDistinct("source_sha256").alias("hashes"),
                          F.sum(F.when(F.col("source_split") != "train", 1).otherwise(0)).alias("non_train")).first()
        replay_result = None
        if replay:
            t2 = time.perf_counter()
            frame2 = imp.bronze_frame(expected, split="train", source_file=train_entry["source_path"],
                                      source_sha256=train_entry["sha256_local"], revision=manifest["revision"],
                                      run_id=f"{run_id}-replay", ingested_at=now, is_simulated=False,
                                      identity=frn.DATASET_IDENTITY)
            frame2.write.format("delta").mode("append").option("txnAppId", app_id).option("txnVersion", 1) \
                .partitionBy("source_split").save(str(bronze_path))
            after_replay = record_checksum(spark.read.format("delta").load(str(bronze_path)))
            replay_result = {"delta_version_after_replay": delta_version(spark, bronze_path),
                             "stats_after_replay": after_replay, "replay_seconds": round(time.perf_counter() - t2, 3),
                             "no_duplicate": after_replay == committed}
        recon = {
            "input_equals_committed": expected_stats == committed,
            "distinct_keys_equal_rows": committed["distinct_keys"] == committed["rows"],
            "observation_keys_unique": int(prov["keys"]) == committed["rows"],
            "single_ingestion_run": int(prov["runs"]) == 1, "is_simulated_rows": int(prov["simulated"]),
            "source_hashes": int(prov["hashes"]), "non_train_rows": int(prov["non_train"]),
            "selected_series_equal_committed_series": committed["series"] == selection["selected"],
        }
        result = {
            "label": label, "run_id": run_id, "clearance": clearance, "dataset_revision": manifest["revision"],
            "source_files": checked, "source_rows_train": source_rows, "selection": selection,
            "input": expected_stats, "committed": committed, "accepted_records": committed["rows"],
            "rejected_records": 0, "quarantined_records_bronze": 0,
            "note": "Bronze keeps every schema-valid source row unchanged; row-level quality rules quarantine at Silver.",
            "delta_version_before": v_before, "delta_version_after": v_after, "txn_app_id": app_id,
            "hash_seconds": round(t_hash, 3), "ingest_seconds": round(ingest_s, 3),
            "records_per_second": round(committed["rows"] / ingest_s, 1) if ingest_s else None,
            "replay": replay_result, "reconciliation": recon,
            "gate": "PASS" if all(v is True for k, v in recon.items() if isinstance(v, bool))
                    and recon["is_simulated_rows"] == 0 and recon["non_train_rows"] == 0 and recon["source_hashes"] == 1
                    and (replay_result is None or replay_result["no_duplicate"]) else "FAIL",
        }
        (out / "_bronze_report.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        (out / "_workload_manifest.json").write_text(json.dumps(selection, indent=2, default=str), encoding="utf-8")
        return result
    finally:
        spark.stop()


# ---------------------------------------------------------------------------------------------- silver / gold

def extra_gold(silver_t: DataFrame) -> dict[str, DataFrame]:
    s = silver_t.where(F.col("source_split") == "train")
    perf = [F.count(F.lit(1)).alias("observed_days"), F.sum("sales_normalized").alias("sales_normalized"),
            F.sum(F.when(F.col("sales_normalized") == 0, 1).otherwise(0)).alias("zero_sales_days"),
            F.sum(F.when(F.col("stockout_hours_business") > 0, 1).otherwise(0)).alias("days_with_stockout"),
            F.countDistinct(*KEY).alias("series")]
    unit = F.lit(frn.SALES_UNIT)
    store = s.groupBy("store_id", "city_id").agg(*perf, F.countDistinct("product_id").alias("products")) \
        .withColumn("stockout_frequency", F.col("days_with_stockout") / F.col("observed_days")).withColumn("sales_unit", unit)
    product = s.groupBy("product_id", *imp.HIERARCHY_KEY).agg(*perf, F.countDistinct("store_id").alias("stores")) \
        .withColumn("category_path_key", F.concat_ws("/", *[F.col(c).cast("string") for c in imp.HIERARCHY_KEY])) \
        .withColumn("stockout_frequency", F.col("days_with_stockout") / F.col("observed_days")).withColumn("sales_unit", unit)
    demand = (s.withColumn("day_of_week", F.dayofweek("business_date"))
              .groupBy("first_category_id", "day_of_week")
              .agg(F.count(F.lit(1)).alias("observations"), F.avg("sales_normalized").alias("mean_sales_normalized"),
                   F.avg(F.when(F.col("censoring_class") == "uncensored", F.col("sales_normalized"))).alias("mean_sales_normalized_uncensored"),
                   F.avg(F.when(F.col("sales_normalized") == 0, 1.0).otherwise(0.0)).alias("zero_sales_share"))
              .withColumn("sales_unit", unit).withColumn("interpretation", F.lit("profil observe, non causal")))
    return {"store_performance": store, "product_performance": product, "demand_patterns": demand}


def gold_reconciliation(spark: SparkSession, out: Path, silver_t: DataFrame) -> dict:
    s = silver_t.where(F.col("source_split") == "train")
    base = s.agg(F.count(F.lit(1)).alias("rows"), F.sum("sales_normalized").alias("sales"),
                 F.sum(F.when(F.col("stockout_hours_business") > 0, 1).otherwise(0)).alias("so_days")).first()
    def load(name):
        return spark.read.format("delta").load(str(out / imp.GOLD / name))
    checks = {}
    for name, rows_col in (("store_performance", "observed_days"), ("product_performance", "observed_days"),
                           ("category_path_stockout", "observed_days"), ("series_stockout", "observed_days"),
                           ("city_stockout", "observed_days"), ("category_stockout", "observed_days"),
                           ("monthly_stockout", "observed_days")):
        g = load(name).agg(F.sum(rows_col).alias("rows"), F.sum("sales_normalized").alias("sales"),
                           F.sum("days_with_stockout").alias("so_days")).first()
        checks[name] = {"rows_equal": int(g["rows"]) == int(base["rows"]),
                        "stockout_days_equal": int(g["so_days"]) == int(base["so_days"]),
                        "sales_abs_diff": abs(float(g["sales"]) - float(base["sales"]))}
    daily = load("daily_sales").agg(F.sum("observations").alias("rows"), F.sum("sales_normalized").alias("sales")).first()
    checks["daily_sales"] = {"rows_equal": int(daily["rows"]) == int(base["rows"]), "stockout_days_equal": True,
                             "sales_abs_diff": abs(float(daily["sales"]) - float(base["sales"]))}
    demand = load("demand_patterns").agg(F.sum("observations").alias("rows")).first()
    checks["demand_patterns"] = {"rows_equal": int(demand["rows"]) == int(base["rows"]), "stockout_days_equal": True,
                                 "sales_abs_diff": 0.0}
    tol = 1e-6 * max(1.0, abs(float(base["sales"])))
    ok = all(c["rows_equal"] and c["stockout_days_equal"] and c["sales_abs_diff"] <= tol for c in checks.values())
    return {"silver_rows": int(base["rows"]), "silver_sales_normalized": float(base["sales"]),
            "silver_stockout_days": int(base["so_days"]), "tolerance": tol, "tables": checks, "pass": ok}


def table_digest(spark: SparkSession, path: Path) -> dict:
    df = spark.read.format("delta").load(str(path))
    cols = sorted(df.columns)
    row = df.agg(F.count(F.lit(1)).alias("n"),
                 F.sum(F.xxhash64(*[F.col(c) for c in cols]).cast("decimal(38,0)")).alias("h")).first()
    return {"rows": int(row["n"]), "content_checksum": str(row["h"])}


def run_silver_gold(out: Path, *, label: str, republish: bool = True) -> dict:
    clearance = frn.require_real_data_runtime_clearance()
    spark = spark_session(f"stokora-frn-silver-gold-{label}", append_only=False)
    try:
        t0 = time.perf_counter()
        bronze_path = str(out / imp.BRONZE)
        escaped_bronze_path = bronze_path.replace("`", "``")
        bronze_history = spark.sql(f"DESCRIBE HISTORY delta.`{escaped_bronze_path}` LIMIT 1")
        bronze_version = bronze_history.select("version").first().version
        bronze = spark.read.format("delta").option("versionAsOf", bronze_version).load(bronze_path)
        bronze_rows = bronze.count()
        silver, quarantine = imp.silver_frames(bronze)
        run_id = f"frn-{label}-sg-{uuid.uuid4().hex[:12]}"
        quality_path = out / f"_{run_id}_quality.json"
        quality = validate_train_silver(silver, WINDOW, quality_path)
        pub = imp.publish(spark, out, silver, quarantine, run_id=run_id, identity=frn.DATASET_IDENTITY,
                          revision=frn.PINNED_REVISION, is_simulated=False, window=WINDOW)
        silver_t = spark.read.format("delta").load(str(out / imp.SILVER))
        for name, frame in extra_gold(silver_t).items():
            frame.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(out / imp.GOLD / name))
        publish_s = time.perf_counter() - t0
        q = spark.read.format("delta").load(str(out / imp.QUARANTINE))
        keys = (silver_t.select("observation_key").unionByName(q.select("observation_key")))
        key_stats = keys.agg(F.count(F.lit(1)).alias("n"), F.countDistinct("observation_key").alias("d")).first()
        bronze_keys = bronze.select("observation_key")
        missing = bronze_keys.join(keys, "observation_key", "left_anti").count()
        states = {r["sales_state"]: int(r["n"]) for r in silver_t.groupBy("sales_state").agg(F.count(F.lit(1)).alias("n")).collect()}
        censoring = {r["censoring_class"]: int(r["n"]) for r in silver_t.groupBy("censoring_class").agg(F.count(F.lit(1)).alias("n")).collect()}
        paths = spark.read.format("delta").load(str(out / imp.GOLD / "hierarchy_paths"))
        cat161 = [r.asDict() for r in paths.where("third_category_id = 161").orderBy("category_path_key").collect()]
        product_paths = (silver_t.select("product_id", *imp.HIERARCHY_KEY).distinct().groupBy("product_id")
                         .count().where("count > 1").count())
        silver_recon = {
            "bronze_rows": bronze_rows, "silver_rows": pub["silver_rows"], "quarantine_rows": pub["quarantine_rows"],
            "bronze_equals_silver_plus_quarantine": bronze_rows == pub["silver_rows"] + pub["quarantine_rows"],
            "no_key_in_both_or_duplicated": int(key_stats["n"]) == int(key_stats["d"]),
            "no_bronze_key_lost": missing == 0, "sales_states": states, "censoring_classes": censoring,
            "products_with_more_than_one_path": product_paths, "category_161_paths": cat161,
        }
        gold_recon = gold_reconciliation(spark, out, silver_t)
        digests = {name: table_digest(spark, out / imp.GOLD / name)
                   for name in sorted(p.name for p in (out / imp.GOLD).iterdir() if (p / "_delta_log").exists())}
        digests[imp.SILVER] = table_digest(spark, out / imp.SILVER)
        rerun = None
        if republish:
            t1 = time.perf_counter()
            imp.publish(spark, out, silver, quarantine,
                        run_id=f"{run_id}-republish", identity=frn.DATASET_IDENTITY, revision=frn.PINNED_REVISION,
                        is_simulated=False, window=WINDOW)
            silver_t2 = spark.read.format("delta").load(str(out / imp.SILVER))
            for name, frame in extra_gold(silver_t2).items():
                frame.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(out / imp.GOLD / name))
            again = {name: table_digest(spark, out / imp.GOLD / name) for name in digests if name != imp.SILVER}
            again[imp.SILVER] = table_digest(spark, out / imp.SILVER)
            rerun = {"identical": again == digests, "seconds": round(time.perf_counter() - t1, 3),
                     "differences": sorted(k for k in digests if digests[k] != again.get(k))}
        lifecycle = pub["lifecycle"]
        result = {"label": label, "run_id": run_id, "clearance": clearance, "publish_seconds": round(publish_s, 3),
                  "bronze_version": bronze_version, "silver_quality": quality, "silver_quality_report": quality_path.name,
                  "silver": silver_recon, "quarantine_reasons": pub["quarantine_reasons"],
                  "consistency": pub["consistency"], "lifecycle": lifecycle, "gold_rows": pub["gold_rows"],
                  "gold_reconciliation": gold_recon, "digests": digests, "republish": rerun,
                  "sales_unit": frn.SALES_UNIT}
        lc = lifecycle["category_path_reconciliation"]
        result["gate"] = "PASS" if (silver_recon["bronze_equals_silver_plus_quarantine"]
                                    and silver_recon["no_key_in_both_or_duplicated"] and silver_recon["no_bronze_key_lost"]
                                    and silver_recon["products_with_more_than_one_path"] == 0
                                    and gold_recon["pass"] and lc["silver_products"] == lc["path_products"]
                                    and lc["silver_observed_days"] == lc["path_observed_days"]
                                    and (rerun is None or rerun["identical"])) else "FAIL"
        (out / "_silver_gold_report.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        return result
    finally:
        spark.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("bronze", "silver_gold"))
    parser.add_argument("--source", type=Path, default=Path("/dataset"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--series", default="500", help="number of series, or 'full'")
    parser.add_argument("--label", required=True)
    parser.add_argument("--no-replay", action="store_true")
    args = parser.parse_args(argv)
    n = None if args.series == "full" else int(args.series)
    if args.stage == "bronze":
        result = run_bronze(args.source, args.output, n, label=args.label, replay=not args.no_replay)
    else:
        result = run_silver_gold(args.output, label=args.label)
    print("FRN_RESULT " + json.dumps({k: result[k] for k in ("label", "gate")}), flush=True)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
