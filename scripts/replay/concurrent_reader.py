"""Reader that runs while replay_events is being compacted (cleared runtime; read-only mount).

Repeatedly reads the LATEST snapshot and records version, row count, distinct ids and the id/payload hash sum, until
`--stop-file` exists (written by the harness once maintenance has finished) or `--max-iterations`. PASS when every read
succeeded and every fingerprint equals the first one (compaction must be invisible to readers).
"""
import argparse
import json
import time
from pathlib import Path

from pipelines.adapters import freshretailnet as frn
from pipelines.realdata import replay_maintenance as rm


def main(argv=None):
    from pipelines.batch.frn_real import spark_session
    p = argparse.ArgumentParser()
    p.add_argument("--table", type=Path, required=True)
    p.add_argument("--stop-file", type=Path, required=True)
    p.add_argument("--max-iterations", type=int, default=200)
    a = p.parse_args(argv)
    frn.require_real_data_runtime_clearance()
    spark = spark_session("stokora-replay-concurrent-reader", driver_memory="2g", append_only=False)
    reads, errors = [], []
    try:
        for i in range(a.max_iterations):
            t = time.perf_counter()
            try:
                v = rm.current_version(spark, a.table)
                fp = rm.table_fingerprint(spark.read.format("delta").option("versionAsOf", v).load(str(a.table)))
                reads.append({"i": i, "version": v, "seconds": round(time.perf_counter() - t, 3), **fp})
                print("READ " + json.dumps(reads[-1]), flush=True)
            except Exception as exc:  # a failed read is a FAIL, never retried silently
                errors.append(f"{type(exc).__name__}: {exc}"[:300])
                print("READ_ERROR " + errors[-1], flush=True)
            if a.stop_file.exists():
                break
        base = {k: reads[0][k] for k in ("rows", "distinct_event_ids", "id_payload_hash_sum")} if reads else None
        same = all({k: r[k] for k in base} == base for r in reads) if base else False
        res = {"reads": len(reads), "errors": errors, "versions_seen": sorted({r["version"] for r in reads}),
               "fingerprint": base, "all_identical": same, "verdict": "PASS" if reads and same and not errors else "FAIL"}
        print("CONCURRENT_READER " + json.dumps(res), flush=True)
        return 0 if res["verdict"] == "PASS" else 1
    finally:
        spark.stop()


if __name__ == "__main__":
    raise SystemExit(main())
