"""Benchmark the historical-replay consumer (frozen v1 baseline vs optimized v2) on identical micro-batches.

Stages `--batches` files of `--batch-size` replay events built from a workload's Silver (global sequence order,
i.e. the date-major order each Kafka partition receives from the producer), then runs the chosen handler through a
file stream (one file per micro-batch). After every batch the Spark REST API (loopback only) gives the new jobs,
stage input bytes/records, shuffle bytes and SQL "files read" metrics. Query plans of the duplicate lookup are
captured for both implementations. Cleared runtime only; no Kafka needed; synthetic broker semantics are not claimed.

Usage: python -m scripts.replay.bench_consumer --workload /work/C --stage /work/bench/stage_C --out /work/bench/v2_C
       --impl v2 --batch-size 40000 --batches 40 --label C40
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import time
import urllib.request
from pathlib import Path

from pyspark.sql import functions as F, types as T

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.realdata import kafka_replay as kr

SOURCE = T.StructType([T.StructField("value", T.StringType()), T.StructField("partition", T.IntegerType()),
                       T.StructField("offset", T.LongType()), T.StructField("timestamp", T.TimestampType())])
REST = "http://127.0.0.1:4040/api/v1"


def rest(path: str):
    with urllib.request.urlopen(REST + path, timeout=30) as r:
        return json.loads(r.read())


def num(text) -> float:
    m = re.match(r"[\d,.]+", str(text).replace(" ", ""))
    if not m:
        return 0.0
    v = float(m.group(0).replace(",", ""))
    unit = str(text).upper()
    for suffix, mult in (("KIB", 1024), ("MIB", 1024 ** 2), ("GIB", 1024 ** 3), ("KB", 1e3), ("MB", 1e6), ("GB", 1e9)):
        if suffix in unit:
            return v * mult
    return v


class Probe:
    def __init__(self):
        self.app = rest("/applications")[0]["id"]
        self.seen_jobs, self.seen_stages, self.seen_sql = set(), set(), -1
        self.snapshot()

    def snapshot(self):
        jobs = rest(f"/applications/{self.app}/jobs")
        stages = rest(f"/applications/{self.app}/stages")
        sql = rest(f"/applications/{self.app}/sql?details=true&planDescription=false&length=100000")
        new_jobs = [j for j in jobs if j["jobId"] not in self.seen_jobs]
        new_stages = [s for s in stages if (s["stageId"], s["attemptId"]) not in self.seen_stages and s["status"] == "COMPLETE"]
        new_sql = [e for e in sql if e["id"] > self.seen_sql]
        files = size = 0.0
        for e in new_sql:
            for node in e.get("nodes", []):
                for m in node.get("metrics", []):
                    if m["name"] == "number of files read":
                        files += num(m["value"])
                    elif m["name"] == "size of files read":
                        size += num(m["value"])
        out = {"jobs": len(new_jobs), "stages": len(new_stages),
               "input_bytes": sum(s.get("inputBytes", 0) for s in new_stages),
               "input_records": sum(s.get("inputRecords", 0) for s in new_stages),
               "shuffle_read_bytes": sum(s.get("shuffleReadBytes", 0) for s in new_stages),
               "shuffle_write_bytes": sum(s.get("shuffleWriteBytes", 0) for s in new_stages),
               "sql_files_read": int(files), "sql_bytes_read": int(size)}
        self.seen_jobs |= {j["jobId"] for j in jobs}
        self.seen_stages |= {(s["stageId"], s["attemptId"]) for s in stages if s["status"] == "COMPLETE"}
        self.seen_sql = max([e["id"] for e in sql] + [self.seen_sql])
        return out


def stage_files(spark, workload: Path, stage: Path, batch_size: int, batches: int) -> dict:
    marker = stage / "_STAGED.json"
    if marker.exists():
        return json.loads(marker.read_text())
    tmp = stage.parent / (stage.name + "_tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    stage.mkdir(parents=True, exist_ok=True)
    ev = kr.build_events(spark.read.format("delta").load(str(workload / imp.SILVER)))
    ev = (ev.where(F.col("sequence") <= batch_size * batches)
          .withColumn("file_idx", ((F.col("sequence") - 1) / batch_size).cast("int"))
          .withColumn("partition", F.pmod(F.xxhash64("key"), F.lit(4)).cast("int"))
          .withColumn("offset", F.col("sequence"))
          .withColumn("timestamp", F.current_timestamp()))
    ev.select("file_idx", "value", "partition", "offset", "timestamp").write.mode("overwrite").partitionBy("file_idx").json(str(tmp))
    total = 0
    for i in range(batches):
        parts = sorted((tmp / f"file_idx={i}").glob("part-*.json"))
        if not parts:
            break
        with open(stage / f"b{i:05d}.json", "wb") as dst:
            for p in parts:
                dst.write(p.read_bytes())
        total += sum(1 for _ in open(stage / f"b{i:05d}.json", "rb"))
        time.sleep(0.02)  # strictly increasing mtimes: the file source orders new files by modification time
    shutil.rmtree(tmp, ignore_errors=True)
    info = {"batches": len(list(stage.glob("b*.json"))), "events": total, "batch_size": batch_size}
    marker.write_text(json.dumps(info))
    return info


def lookup_plans(spark, out: Path, dates: list[str]) -> dict:
    target = spark.read.format("delta").load(str(out / kr.EVENTS))
    probe = target.limit(1000).select("event_id", "payload_sha256")
    v1 = probe.join(target.select("event_id", F.col("payload_sha256").alias("t_sha")), "event_id", "left")
    v2 = probe.join(target.where(F.col("business_date").isin(dates)).select("event_id", F.col("payload_sha256").alias("t_sha")),
                    "event_id", "left")
    plan = lambda df: df._jdf.queryExecution().explainString(spark._jvm.org.apache.spark.sql.execution.ExplainMode.fromString("formatted"))  # noqa: E731
    return {"v1_lookup_plan": plan(v1), "v2_lookup_plan": plan(v2)}


def main(argv=None):
    from pipelines.batch.frn_real import spark_session
    p = argparse.ArgumentParser()
    p.add_argument("--workload", type=Path, required=True)
    p.add_argument("--stage", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--impl", choices=("v1", "v2"), required=True)
    p.add_argument("--batch-size", type=int, default=40000)
    p.add_argument("--batches", type=int, default=40)
    p.add_argument("--label", required=True)
    a = p.parse_args(argv)
    frn.require_real_data_runtime_clearance()
    spark = spark_session(f"stokora-bench-{a.impl}-{a.label}", driver_memory="3g", append_only=False,
                          conf={"spark.ui.enabled": "true", "spark.ui.port": "4040", "spark.ui.retainedJobs": "100000",
                                "spark.ui.retainedStages": "100000", "spark.sql.ui.retainedExecutions": "100000"})
    try:
        staged = stage_files(spark, a.workload, a.stage, a.batch_size, a.batches)
        if a.impl == "v1":
            from scripts.replay.consumer_v1_baseline import make_batch_handler_v1 as factory
        else:
            factory = kr.make_batch_handler
        inner = factory(spark, a.out, f"bench-{a.impl}")
        probe = Probe()
        rows = []

        def handle(df, batch_id):
            t = time.perf_counter()
            inner(df, batch_id)
            m = probe.snapshot()
            m.update(batch_id=batch_id, seconds=round(time.perf_counter() - t, 3))
            rows.append(m)
            print("BENCH_BATCH " + json.dumps(m), flush=True)

        stream = spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(a.stage))
        t0 = time.perf_counter()
        q = (stream.writeStream.foreachBatch(handle).option("checkpointLocation", str(a.out / "_checkpoint"))
             .trigger(availableNow=True).start())
        q.awaitTermination()
        wall = time.perf_counter() - t0
        events = spark.read.format("delta").load(str(a.out / kr.EVENTS))
        n = events.count()
        dates = sorted(r[0] for r in events.select("business_date").distinct().orderBy(F.desc("business_date")).limit(2).collect())
        plans = lookup_plans(spark, a.out, dates)
        result = {"impl": a.impl, "label": a.label, "staged": staged, "committed_events": n,
                  "distinct_event_ids": events.select("event_id").distinct().count(), "wall_seconds": round(wall, 3),
                  "events_per_second": round(staged["events"] / wall, 1), "batches": rows, **plans}
        (a.out.parent / f"bench_{a.impl}_{a.label}.json").write_text(json.dumps(result, indent=2))
        print("BENCH_RESULT " + json.dumps({k: result[k] for k in ("impl", "label", "committed_events",
                                                                   "distinct_event_ids", "wall_seconds", "events_per_second")}))
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
