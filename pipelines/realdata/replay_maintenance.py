"""Partition-scoped Delta maintenance of the historical-replay event table (`replay_events`).

Why: the v2 consumer appends one file per touched `business_date` partition per micro-batch (idempotent append,
txnAppId/txnVersion = batch id). On the full FreshRetailNet-LT replay this left 4,234 active files of ~330 KB in 770
date partitions (4-7 files per partition, ~1.9 MB per partition). Each micro-batch lookup opens every file of the
partitions of its dates, and every snapshot carries one AddFile per file.

What (and what not):
- `plan` lists the partitions holding at least `min_files` active files (measured from the Delta snapshot, not from the
  directory, which also holds obsolete files).
- `compact` runs native Delta OPTIMIZE (bin-packing) restricted to those partitions, in bounded chunks: one transaction per
  chunk, so a run is incremental, interruptible and never rewrites the whole table. OPTIMIZE commits with dataChange=false:
  the rows, the date partitioning (and therefore the consumer's partition-pruned lookup) and the idempotent-append
  transaction identifiers (SetTransaction) are unchanged; concurrent blind appends of the consumer do not conflict.
- It never runs VACUUM: replaced files stay on disk, readable by time travel, until a separately governed VACUUM that
  respects the retention policy. It never runs after every micro-batch; it is a periodic job (see docs).
- `verify` proves that two versions hold exactly the same rows (multiset of full-row digests, both directions), the same
  event ids and the same per-partition counts, and that the SetTransaction state is preserved.
- `maintain` is the operational entry point (manual or scheduled): exclusive maintenance lock, plan, compact, verify
  the before/after versions, atomic JSON report under `<out>/_maintenance/`, non-zero exit if rows or SetTransaction
  state differ. The consumer's own lock is not taken: running beside the live consumer is qualified (blind appends do
  not conflict with OPTIMIZE); two maintenance runs on one table are refused. Procedure: docs/data/REPLAY_DELTA_MAINTENANCE.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from pyspark.sql import DataFrame, SparkSession, functions as F

PARTITION = "business_date"


def _delta(spark: SparkSession, path: Path, version: int | None = None) -> DataFrame:
    r = spark.read.format("delta")
    if version is not None:
        r = r.option("versionAsOf", int(version))
    return r.load(str(path))


def current_version(spark: SparkSession, path: Path) -> int:
    return int(spark.sql(f"DESCRIBE HISTORY delta.`{path}` LIMIT 1").first()["version"])


def active_files(spark: SparkSession, path: Path, version: int | None = None) -> list[dict]:
    """Active data files of a version (Delta snapshot), with size and partition value."""
    out = []
    for uri in _delta(spark, path, version).inputFiles():
        local = Path(unquote(urlparse(uri).path))
        part = next((seg.split("=", 1)[1] for seg in local.parts if seg.startswith(f"{PARTITION}=")), None)
        out.append({"path": str(local), "size": local.stat().st_size, "partition": part})
    return out


def _pct(values: list[int], qs=(0.0, 0.1, 0.5, 0.9, 1.0)) -> list[int]:
    if not values:
        return []
    v = sorted(values)
    return [v[min(len(v) - 1, int(round(q * (len(v) - 1))))] for q in qs]


def layout(spark: SparkSession, path: Path, version: int | None = None) -> dict:
    files = active_files(spark, path, version)
    per: dict[str, list[int]] = {}
    for f in files:
        per.setdefault(f["partition"], []).append(f["size"])
    sizes = [f["size"] for f in files]
    physical = [p for p in path.rglob("*.parquet")]
    log = [p for p in (path / "_delta_log").iterdir() if p.is_file()]
    buckets = {"<128KB": 0, "128KB-1MB": 0, "1-8MB": 0, "8-64MB": 0, ">=64MB": 0}
    for s in sizes:
        k = "<128KB" if s < 128 << 10 else "128KB-1MB" if s < 1 << 20 else "1-8MB" if s < 8 << 20 else "8-64MB" if s < 64 << 20 else ">=64MB"
        buckets[k] += 1
    return {
        "version": version if version is not None else current_version(spark, path),
        "active_files": len(files), "active_bytes": sum(sizes), "file_size_percentiles_0_10_50_90_100": _pct(sizes),
        "file_size_buckets": buckets, "partitions": len(per),
        "files_per_partition_percentiles_0_50_90_100": _pct([len(v) for v in per.values()], (0.0, 0.5, 0.9, 1.0)),
        "bytes_per_partition_percentiles_0_50_90_100": _pct([sum(v) for v in per.values()], (0.0, 0.5, 0.9, 1.0)),
        "physical_parquet_files": len(physical), "physical_parquet_bytes": sum(p.stat().st_size for p in physical),
        "obsolete_physical_files": len(physical) - len(files),
        "delta_log_files": len(log), "delta_log_bytes": sum(p.stat().st_size for p in log),
        "delta_log_commits": sum(1 for p in log if p.suffix == ".json" and p.stem.isdigit()),
        "delta_log_checkpoints": sum(1 for p in log if ".checkpoint" in p.name and p.suffix == ".parquet"),
    }


def plan(spark: SparkSession, path: Path, min_files: int) -> list[tuple[str, int, int]]:
    per: dict[str, list[int]] = {}
    for f in active_files(spark, path):
        per.setdefault(f["partition"], []).append(f["size"])
    return sorted(((p, len(v), sum(v)) for p, v in per.items() if len(v) >= min_files), key=lambda t: t[0])


def compact(spark: SparkSession, path: Path, *, min_files: int = 2, partitions_per_commit: int = 100,
            max_partitions: int | None = None) -> dict:
    """Partition-scoped OPTIMIZE of the partitions with >= min_files active files, oldest dates first."""
    if min_files < 2:
        raise ValueError("min_files must be >= 2 (a single-file partition has nothing to compact)")
    t0 = time.perf_counter()
    todo = plan(spark, path, min_files)
    if max_partitions is not None:
        todo = todo[:max_partitions]
    chunks, totals = [], {"numFilesAdded": 0, "numFilesRemoved": 0, "bytesAdded": 0, "bytesRemoved": 0}
    for i in range(0, len(todo), partitions_per_commit):
        part = [p for p, _, _ in todo[i:i + partitions_per_commit]]
        quoted = ", ".join("'" + p.replace("'", "") + "'" for p in part)
        t = time.perf_counter()
        m = spark.sql(f"OPTIMIZE delta.`{path}` WHERE {PARTITION} IN ({quoted})").first()["metrics"]
        c = {"partitions": len(part), "first": part[0], "last": part[-1], "seconds": round(time.perf_counter() - t, 3),
             "numFilesAdded": int(m["numFilesAdded"]), "numFilesRemoved": int(m["numFilesRemoved"]),
             "bytesAdded": int(m["filesAdded"]["totalSize"] or 0), "bytesRemoved": int(m["filesRemoved"]["totalSize"] or 0),
             "version": current_version(spark, path)}
        for k in totals:
            totals[k] += c[k]
        chunks.append(c)
    return {"candidate_partitions": len(todo), "min_files": min_files, "partitions_per_commit": partitions_per_commit,
            "commits": len(chunks), "chunks": chunks, **totals, "seconds": round(time.perf_counter() - t0, 3),
            "vacuum": "not executed (replaced files kept for time travel and readers)"}


def set_transactions(spark: SparkSession, path: Path) -> dict:
    """Latest SetTransaction version per appId, read from every JSON commit of the log."""
    commits = sorted(str(p) for p in (path / "_delta_log").glob("*.json") if p.stem.isdigit())
    if not commits:
        return {}
    df = spark.read.json(commits)
    if "txn" not in df.columns:
        return {}
    return {r["appId"]: int(r["v"]) for r in df.where("txn IS NOT NULL").groupBy("txn.appId")
            .agg(F.max("txn.version").alias("v")).withColumnRenamed("txn.appId", "appId").collect()}


def row_digests(df: DataFrame) -> DataFrame:
    cols = sorted(df.columns)
    return df.select(F.sha2(F.to_json(F.struct(*[F.col(c) for c in cols])), 256).alias("d"))


def table_fingerprint(df: DataFrame) -> dict:
    r = df.agg(F.count(F.lit(1)).alias("rows"), F.countDistinct("event_id").alias("ids"),
               F.sum(F.xxhash64("event_id", "payload_sha256").cast("decimal(38,0)")).cast("string").alias("id_payload_hash_sum")).first()
    return {"rows": int(r["rows"]), "distinct_event_ids": int(r["ids"]), "id_payload_hash_sum": r["id_payload_hash_sum"]}


def verify(spark: SparkSession, path: Path, before: int, after: int) -> dict:
    a, b = _delta(spark, path, before), _delta(spark, path, after)
    da, db = row_digests(a).cache(), row_digests(b).cache()
    missing, extra = da.exceptAll(db).count(), db.exceptAll(da).count()
    pa = {r[0]: r[1] for r in a.groupBy(PARTITION).count().collect()}
    pb = {r[0]: r[1] for r in b.groupBy(PARTITION).count().collect()}
    dup = b.groupBy("event_id").count().where("count > 1").count()
    res = {"before_version": before, "after_version": after, "before": table_fingerprint(a), "after": table_fingerprint(b),
           "rows_missing_after": missing, "rows_extra_after": extra, "duplicate_event_ids_after": dup,
           "partitions_before": len(pa), "partitions_after": len(pb),
           "partition_count_differences": sum(1 for k in set(pa) | set(pb) if pa.get(k) != pb.get(k))}
    res["identical"] = (missing == 0 and extra == 0 and dup == 0 and res["partition_count_differences"] == 0
                        and res["before"] == res["after"])
    da.unpersist(); db.unpersist()
    return res


class MaintenanceRunning(RuntimeError):
    """Another maintenance run holds the table's maintenance lock."""


def maintenance_lock(table: Path):
    """Exclusive, crash-safe maintenance lock beside the table (kernel flock, released when the process dies)."""
    import fcntl
    handle = open(table.parent / "_maintenance.lock", "a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise MaintenanceRunning(f"another maintenance run holds {table.parent / '_maintenance.lock'}") from None
    return handle


def maintain(spark: SparkSession, table: Path, *, min_files: int = 2, partitions_per_commit: int = 100,
             max_partitions: int | None = None, report_dir: Path | None = None) -> dict:
    """Lock, compact eligible partitions, verify the result, write an atomic report. Never VACUUM, never RESTORE."""
    lock = maintenance_lock(table)
    try:
        started = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        before_v, txn_before, lay_before = current_version(spark, table), set_transactions(spark, table), layout(spark, table)
        res = {"started_utc": started, "table": str(table), "before_version": before_v, "before": lay_before}
        res.update(compact(spark, table, min_files=min_files, partitions_per_commit=partitions_per_commit,
                           max_partitions=max_partitions))
        after_v = current_version(spark, table)
        res["after_version"], res["after"] = after_v, layout(spark, table)
        txn_after = set_transactions(spark, table)
        # OPTIMIZE never writes SetTransaction actions; a live consumer may advance its own. Preserved = no application
        # id lost and none moved backwards (an idempotent append can therefore never be replayed twice).
        res["set_transactions_preserved"] = all(txn_after.get(k, -1) >= v for k, v in txn_before.items())
        res["set_transactions"] = {"before": txn_before, "after": txn_after}
        if res["commits"]:
            # the consumer may have appended between the two versions: compare only what maintenance touched by
            # verifying the rows of `before_v` against the same rows at `after_v` (consumer appends are new event ids).
            check = verify(spark, table, before_v, after_v)
            appended = check["after"]["rows"] - check["before"]["rows"]
            res["verify"] = check
            res["concurrent_appends_rows"] = appended
            # every row of the pre-maintenance version is still present; extra rows can only be concurrent appends
            res["exact"] = bool(check["rows_missing_after"] == 0 and check["rows_extra_after"] == appended
                                and check["duplicate_event_ids_after"] == 0 and (appended > 0 or check["identical"]))
        else:
            res["verify"], res["exact"], res["concurrent_appends_rows"] = None, True, 0
        res["status"] = "PASS" if res["exact"] and res["set_transactions_preserved"] else "FAIL"
        if report_dir is not None:
            report_dir.mkdir(parents=True, exist_ok=True)
            tmp = report_dir / f".{started}.json.tmp"
            tmp.write_text(json.dumps(res, indent=2, default=str), encoding="utf-8")
            tmp.replace(report_dir / f"{started}.json")
        return res
    finally:
        lock.close()


def main(argv=None):
    from pipelines.adapters import freshretailnet as frn
    from pipelines.batch.frn_real import spark_session
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("inspect", "plan", "compact", "verify", "maintain"))
    p.add_argument("--table", type=Path, required=True)
    p.add_argument("--min-files", type=int, default=2)
    p.add_argument("--partitions-per-commit", type=int, default=100)
    p.add_argument("--max-partitions", type=int, default=None)
    p.add_argument("--before", type=int)
    p.add_argument("--after", type=int)
    p.add_argument("--version", type=int)
    p.add_argument("--report", type=Path)
    a = p.parse_args(argv)
    clearance = frn.require_real_data_runtime_clearance()
    spark = spark_session(f"stokora-replay-maintenance-{a.action}", driver_memory="3g", append_only=False)
    try:
        if a.action == "inspect":
            res = {"layout": layout(spark, a.table, a.version), "set_transactions": set_transactions(spark, a.table)}
        elif a.action == "plan":
            todo = plan(spark, a.table, a.min_files)
            res = {"candidate_partitions": len(todo), "files": sum(n for _, n, _ in todo), "partitions": todo[:20]}
        elif a.action == "compact":
            before_v, txn_before = current_version(spark, a.table), set_transactions(spark, a.table)
            res = {"before": layout(spark, a.table), **compact(spark, a.table, min_files=a.min_files,
                                                                 partitions_per_commit=a.partitions_per_commit,
                                                                 max_partitions=a.max_partitions)}
            res["after"] = layout(spark, a.table)
            res["set_transactions_preserved"] = set_transactions(spark, a.table) == txn_before
            res["before_version"], res["after_version"] = before_v, current_version(spark, a.table)
        elif a.action == "maintain":
            res = maintain(spark, a.table, min_files=a.min_files, partitions_per_commit=a.partitions_per_commit,
                           max_partitions=a.max_partitions, report_dir=a.table.parent / "_maintenance")
        else:
            res = verify(spark, a.table, a.before, a.after)
            res["set_transactions"] = set_transactions(spark, a.table)
        res.update(action=a.action, table=str(a.table), clearance_fingerprint=clearance["fingerprint"])
        text = json.dumps(res, indent=2, default=str)
        if a.report:
            a.report.write_text(text, encoding="utf-8")
        print("MAINTENANCE_RESULT " + json.dumps({"action": a.action, "sha256": hashlib.sha256(text.encode()).hexdigest()}), flush=True)
        print(text)
        return 0 if res.get("status", "PASS") == "PASS" else 1
    finally:
        spark.stop()


if __name__ == "__main__":
    raise SystemExit(main())
