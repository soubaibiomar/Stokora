"""SCALE-02D: Safe, non-destructive Delta Lake storage metrics and controlled compaction."""

import json
import os
from pathlib import Path
import time

from pyspark.sql import functions as F

from pipelines.storage.bronze import writer_lock


def storage_metrics(table_path):
    """Measure active vs total Parquet files, file size distribution, and Delta transaction log growth."""
    root = Path(table_path)
    log_dir = root / "_delta_log"
    if not log_dir.is_dir():
        raise ValueError("not_a_delta_table")

    active_rel = set()
    log_files = 0
    log_bytes = 0
    for entry in sorted(log_dir.iterdir()):
        if not entry.is_file():
            continue
        log_files += 1
        log_bytes += entry.stat().st_size
        if entry.suffix == ".json":
            for line in entry.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                act = json.loads(line)
                if "add" in act:
                    active_rel.add(act["add"]["path"])
                elif "remove" in act:
                    active_rel.discard(act["remove"]["path"])

    all_sizes = []
    active_sizes = []
    obsolete_sizes = []
    for dp, _, fns in os.walk(root):
        if "_delta_log" in dp.split(os.sep):
            continue
        for fn in fns:
            if not fn.endswith(".parquet"):
                continue
            fp = Path(dp) / fn
            rel = fp.relative_to(root).as_posix()
            sz = fp.stat().st_size
            all_sizes.append(sz)
            if rel in active_rel:
                active_sizes.append(sz)
            else:
                obsolete_sizes.append(sz)

    return {
        "active_files": len(active_sizes),
        "active_bytes": sum(active_sizes),
        "active_avg_bytes": round(sum(active_sizes) / len(active_sizes), 1) if active_sizes else 0.0,
        "active_min_bytes": min(active_sizes) if active_sizes else 0,
        "active_max_bytes": max(active_sizes) if active_sizes else 0,
        "obsolete_files": len(obsolete_sizes),
        "obsolete_bytes": sum(obsolete_sizes),
        "total_parquet_files": len(all_sizes),
        "total_parquet_bytes": sum(all_sizes),
        "delta_log_files": log_files,
        "delta_log_bytes": log_bytes,
    }


def _logical_digest(spark, table_path):
    """Compute a deterministic logical row count and content checksum for pre/post compaction parity."""
    df = spark.read.format("delta").load(str(table_path))
    row_count = df.count()
    cols = sorted(df.columns)
    row_hash = F.sha2(F.concat_ws("|", *[F.coalesce(F.col(c).cast("string"), F.lit("__NULL__")) for c in cols]), 256)
    # Order-independent XOR/sum over 64-bit hash prefix to avoid sorting huge tables on driver.
    agg = df.select(
        F.conv(F.substring(row_hash, 1, 15), 16, 10).cast("decimal(38,0)").alias("h1"),
        F.conv(F.substring(row_hash, 16, 15), 16, 10).cast("decimal(38,0)").alias("h2"),
    ).agg(F.sum("h1").cast("string").alias("s1"), F.sum("h2").cast("string").alias("s2")).first()
    return {"row_count": row_count, "checksum": f"{agg.s1}:{agg.s2}"}


def compact_table(spark, root, table_path, *, verify_parity=True):
    """Run non-destructive Delta OPTIMIZE compaction under writer_lock without VACUUM."""
    t_path = Path(table_path)
    if any(c in str(t_path) for c in ("`", "\r", "\n")):
        raise ValueError("invalid_delta_path")
    with writer_lock(Path(root)):
        before_metrics = storage_metrics(t_path)
        before_digest = _logical_digest(spark, t_path) if verify_parity else None
        t0 = time.perf_counter()
        opt_df = spark.sql(f"OPTIMIZE delta.`{t_path}`")
        opt_rows = [r.asDict(recursive=True) for r in opt_df.collect()]
        elapsed_s = round(time.perf_counter() - t0, 3)
        after_metrics = storage_metrics(t_path)
        after_digest = _logical_digest(spark, t_path) if verify_parity else None
        if verify_parity and before_digest != after_digest:
            raise RuntimeError(f"compaction_parity_mismatch: {before_digest} != {after_digest}")
    return {
        "elapsed_s": elapsed_s,
        "before": before_metrics,
        "after": after_metrics,
        "digest": after_digest,
        "optimize_result": opt_rows,
        "vacuum_executed": False,
    }
