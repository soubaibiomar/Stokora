"""Before/after benchmark of replay_events compaction (cleared runtime; no Kafka; disposable table copies only).

reads    — on ONE table, alternately at two Delta versions (uncompacted `--before`, compacted `--after`; the replaced files
           are still on disk because no VACUUM runs): snapshot/metadata load, query planning, the consumer's batch-date
           lookup on fixed date sets (5 consecutive, 60 consecutive, 60 spread), a full-history aggregate and a single
           series lookup. Spark REST metrics ("number/size of files read") per query; median of `--repeats`.
batches  — runs the real v2 micro-batch handler over staged files of already-committed events (duplicate replay of
           older partitions) against a table copy, with per-batch duration, files and bytes read (Probe from
           bench_consumer). Run once on an uncompacted copy and once on a compacted copy of the same table.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.realdata import kafka_replay as kr
from scripts.replay.bench_consumer import SOURCE, Probe

UI = {"spark.ui.enabled": "true", "spark.ui.port": "4040", "spark.ui.retainedJobs": "100000",
      "spark.ui.retainedStages": "100000", "spark.sql.ui.retainedExecutions": "100000"}


def _load(spark, table, version):
    """version: an int (time travel on `table`) or a Path (latest snapshot of another table copy)."""
    if isinstance(version, Path):
        return spark.read.format("delta").load(str(version))
    return spark.read.format("delta").option("versionAsOf", int(version)).load(str(table))


def date_sets(spark, table: Path, version: int) -> dict:
    dates = sorted(r[0] for r in _load(spark, table, version).select("business_date").distinct().collect())
    mid = len(dates) // 2
    step = max(1, len(dates) // 60)
    return {"consecutive_5": dates[mid:mid + 5], "consecutive_60": dates[mid:mid + 60], "spread_60": dates[::step][:60]}


def measure(probe, fn) -> dict:
    probe.snapshot()
    t = time.perf_counter()
    value = fn()
    s = time.perf_counter() - t
    m = probe.snapshot()
    return {"seconds": round(s, 4), "files_read": m["sql_files_read"], "bytes_read": m["sql_bytes_read"], "value": value}


def reads(spark, table: Path, before, after, repeats: int) -> dict:
    """before/after: Delta versions of `table`, or two table copies compared at their latest snapshots (no time travel)."""
    jvm = spark._jvm
    probe = Probe()
    sets = date_sets(spark, table, after)
    first = _load(spark, table, after).select("store_id", "product_id").limit(1).first()
    raw = {v: {} for v in (before, after)}
    for rep in range(repeats):
        for version in ((before, after) if rep % 2 == 0 else (after, before)):
            r = raw[version]
            jvm.org.apache.spark.sql.delta.DeltaLog.clearCache()
            t = time.perf_counter()
            df = _load(spark, table, version)
            df.schema  # forces snapshot reconstruction for this version
            r.setdefault("snapshot_load_seconds", []).append(time.perf_counter() - t)
            for name, ds in sets.items():
                q = (_load(spark, table, version).where(F.col("business_date").isin(ds))
                     .select(F.sum(F.xxhash64("event_id", "payload_sha256").cast("decimal(38,0)")).cast("string").alias("h")))
                t = time.perf_counter()
                q._jdf.queryExecution().executedPlan()
                r.setdefault(f"plan_seconds_{name}", []).append(time.perf_counter() - t)
                r.setdefault(f"lookup_{name}", []).append(measure(probe, lambda q=q: q.first()["h"]))
            agg = _load(spark, table, version).groupBy("business_date").agg(F.sum("payload.sales").alias("s"))
            r.setdefault("full_history_aggregate", []).append(measure(probe, lambda agg=agg: agg.count()))
            one = _load(spark, table, version).where((F.col("store_id") == first["store_id"]) & (F.col("product_id") == first["product_id"]))
            r.setdefault("single_series_history", []).append(measure(probe, lambda one=one: one.count()))
    out = {"date_sets": {k: [v[0], v[-1], len(v)] for k, v in sets.items()}, "repeats": repeats}
    for version, r in raw.items():
        summary = {}
        for k, vals in r.items():
            if isinstance(vals[0], dict):
                assert len({str(x["value"]) for x in vals}) == 1, f"{k}: result changed across repeats"
                summary[k] = {"median_seconds": round(statistics.median(x["seconds"] for x in vals), 4),
                              "files_read": vals[-1]["files_read"], "bytes_read": vals[-1]["bytes_read"], "result": vals[-1]["value"]}
            else:
                summary[k] = round(statistics.median(vals), 4)
        out["before" if version == before else "after"] = {"version": str(version), **summary}
    out["results_identical"] = all(out["before"][k]["result"] == out["after"][k]["result"]
                                   for k in out["before"] if isinstance(out["before"][k], dict))
    return out


def batches(spark, out_dir: Path, stage: Path, label: str) -> dict:
    inner = kr.make_batch_handler(spark, out_dir, f"bench-cmp-{label}")
    probe = Probe()
    rows = []

    def handle(df, batch_id):
        t = time.perf_counter()
        inner(df, batch_id)
        m = probe.snapshot()
        m.update(batch_id=batch_id, seconds=round(time.perf_counter() - t, 3))
        rows.append(m)
        print("BENCH_BATCH " + json.dumps(m), flush=True)

    cp = out_dir.parent / f"_bench_checkpoint_{label}"
    t0 = time.perf_counter()
    q = (spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(stage)).writeStream
         .foreachBatch(handle).option("checkpointLocation", str(cp)).trigger(availableNow=True).start())
    q.awaitTermination()
    wall = time.perf_counter() - t0
    b = spark.read.format("delta").load(str(out_dir / kr.BATCHES)).where(F.col("batch_id").isin([r["batch_id"] for r in rows]))
    b = b.orderBy(F.desc("processed_at")).limit(len(rows))
    tot = b.agg(F.sum("input").alias("i"), F.sum("inserted").alias("ins"), F.sum("already_committed").alias("a"),
                F.sum("rejected").alias("rej"), F.avg("date_partitions_read").alias("dp")).first()
    events = sum(json.loads((stage / "_STAGED.json").read_text())["events"] for _ in [0])
    return {"label": label, "batches": rows, "wall_seconds": round(wall, 3), "events": events,
            "events_per_second": round(events / wall, 1), "input": int(tot["i"]), "inserted": int(tot["ins"]),
            "already_committed": int(tot["a"]), "rejected": int(tot["rej"]), "mean_date_partitions": float(tot["dp"]),
            "median_batch_seconds": statistics.median(r["seconds"] for r in rows),
            "median_files_read": statistics.median(r["sql_files_read"] for r in rows),
            "median_bytes_read": statistics.median(r["sql_bytes_read"] for r in rows)}


def main(argv=None):
    from pipelines.batch.frn_real import spark_session
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("reads", "batches"))
    p.add_argument("--table", type=Path, help="replay_events table (reads)")
    p.add_argument("--before", type=int)
    p.add_argument("--after", type=int)
    p.add_argument("--table-before", type=Path, help="reads: uncompacted copy, latest snapshot")
    p.add_argument("--table-after", type=Path, help="reads: compacted copy, latest snapshot")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--out-dir", type=Path, help="replay output dir holding replay_events (batches)")
    p.add_argument("--stage", type=Path)
    p.add_argument("--label", required=True)
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args(argv)
    frn.require_real_data_runtime_clearance()
    spark = spark_session(f"stokora-bench-compaction-{a.label}", driver_memory="3g", append_only=False, conf=UI)
    try:
        if a.mode == "reads" and a.table_before:
            res = reads(spark, a.table_after, a.table_before, a.table_after, a.repeats)
        else:
            res = reads(spark, a.table, a.before, a.after, a.repeats) if a.mode == "reads" else batches(spark, a.out_dir, a.stage, a.label)
        res.update(mode=a.mode, label=a.label)
        a.report.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
        print("BENCH_COMPACTION " + json.dumps({k: v for k, v in res.items() if k not in ("batches", "before", "after")}, default=str), flush=True)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
