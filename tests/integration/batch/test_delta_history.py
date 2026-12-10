"""Regression for the scoped Delta historical read (RD2-SEC-01, Delta 4.4 retention guard). Synthetic data.

Run inside the Spark runtime image:  python -m tests.integration.batch.test_delta_history <workdir>
Commit files are back-dated by 30 days so that Delta 4.4 enforces the 7-day deleted-file retention guard.
"""

import os
from pathlib import Path
import shutil
import sys
import time

from pipelines.storage.bronze import spark_session
from pipelines.storage.delta_history import GUARD, RETENTION_ERROR, HistoricalReadRefused, audit_history, read_version

OLD = time.time() - 30 * 86400
RESULTS = []


def check(name, condition, detail=""):
    RESULTS.append((name, bool(condition)))
    print(f"{'PASS' if condition else 'FAIL'} {name} {detail}".rstrip(), flush=True)


def backdate(table):
    for p in (Path(table) / "_delta_log").iterdir():
        os.utime(p, (OLD, OLD))


def write_commits(spark, table, n, append_only=True):
    for i in range(n):
        df = spark.createDataFrame([(i, f"v{i}", True)], "commit_no INT, label STRING, is_simulated BOOLEAN")
        writer = df.write.format("delta").mode("append")
        if i == 0:
            writer = writer.option("delta.appendOnly", "true" if append_only else "false")
        writer.save(table)


def refused(fn):
    try:
        fn()
    except HistoricalReadRefused as error:
        return error.code
    except Exception as error:  # noqa: BLE001 - any other failure is reported, not hidden
        return f"OTHER:{type(error).__name__}:{str(error)[:160]}"
    return None


def main(work):
    work = Path(work)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    spark = spark_session()
    try:
        check("guard_enforced_on_shared_session", spark.conf.get(GUARD, "true").lower() != "false",
              spark.conf.get(GUARD, "<default>"))

        eligible = str(work / "append_only")
        write_commits(spark, eligible, 3)
        backdate(eligible)
        code = refused(lambda: spark.read.format("delta").option("versionAsOf", 0).load(eligible).schema)
        check("standard_read_refused_by_delta_guard", code and RETENTION_ERROR in code, code or "")
        df, ev = read_version(spark, eligible, 1)
        rows = sorted(r.commit_no for r in df.collect())
        check("eligible_append_only_read_succeeds", ev["mode"] == "audited_append_only_scoped_session", str(ev))
        check("point_in_time_v1_exact", rows == [0, 1], str(rows))
        check("shared_session_guard_unchanged_after_read", spark.conf.get(GUARD, "true").lower() != "false")
        other = spark.newSession()
        check("unrelated_session_still_refuses",
              RETENTION_ERROR in (refused(lambda: other.read.format("delta").option("versionAsOf", 0).load(eligible).schema) or ""))
        fresh = str(work / "fresh")
        write_commits(spark, fresh, 2)
        _df, ev = read_version(spark, fresh, 0)
        check("recent_version_uses_standard_guarded_read", ev["mode"] == "standard", str(ev))

        mutable = str(work / "mutable")
        write_commits(spark, mutable, 3, append_only=False)
        spark.sql(f"DELETE FROM delta.`{mutable}` WHERE commit_no = 1")
        backdate(mutable)
        code = refused(lambda: read_version(spark, mutable, 0))
        check("mutable_table_refused", code in ("NOT_APPEND_ONLY", "REMOVE_ACTION"), str(code))  # first failing rule wins

        not_ao = str(work / "not_append_only_no_remove")
        write_commits(spark, not_ao, 2, append_only=False)
        backdate(not_ao)
        code = refused(lambda: read_version(spark, not_ao, 0))
        check("table_without_append_only_refused", code == "NOT_APPEND_ONLY", str(code))

        missing = str(work / "missing_file")
        write_commits(spark, missing, 3)
        victim = sorted(Path(missing).glob("*.parquet"), key=lambda q: q.stat().st_mtime)[0]  # commit 0's file
        victim.unlink()
        backdate(missing)
        code = refused(lambda: read_version(spark, missing, 1))
        check("missing_historical_file_refused", code == "MISSING_DATA_FILE", str(code))
        code = refused(lambda: spark.read.format("delta").load(missing).collect())  # count() is answered from log stats
        check("missing_file_latest_read_fails_not_silent", code is not None and code.startswith("OTHER:"), str(code)[:120])

        incomplete = str(work / "incomplete_history")
        write_commits(spark, incomplete, 12)
        (Path(incomplete) / "_delta_log" / f"{0:020d}.json").unlink()
        backdate(incomplete)
        code = refused(lambda: read_version(spark, incomplete, 0))
        check("cleaned_version_refused_by_delta", code is not None and "DELTA_VERSION_NOT_FOUND" in code, str(code)[:120])
        code = refused(lambda: read_version(spark, incomplete, 10))
        check("incomplete_history_refused", code == "INCOMPLETE_HISTORY", str(code))
        check("out_of_range_refused", refused(lambda: audit_history(eligible, 99)) == "VERSION_OUT_OF_RANGE")
    finally:
        spark.stop()
    passed = sum(ok for _, ok in RESULTS)
    print(f"DELTA_HISTORY_SUMMARY passed={passed} total={len(RESULTS)}")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/delta_history"))
