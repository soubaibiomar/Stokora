"""Scoped, verified historical (time-travel) reads for append-only Delta tables (RD2-SEC-01, Delta 4.4).

Delta 4.4 refuses `versionAsOf` reads older than `delta.deletedFileRetentionDuration` (7 days by default)
because VACUUM may have deleted the files backing those versions. STOKORA pins frozen versions of append-only
tables (STEP 07 benchmark, as-of validation), whose files can never have been removed. The previous fix disabled
the guard for every session; this module replaces it:

1. A normal read is always tried first, with the guard enforced.
2. Only if Delta refuses for the retention reason, the table's transaction log is audited from the file system:
   complete JSON history from version 0, `delta.appendOnly=true` on every metadata action, no `remove` action,
   no VACUUM/DELETE/UPDATE/MERGE/OPTIMIZE/RESTORE operation, and every data file added up to the pinned
   version present on disk.
3. Only an eligible table is read, and the guard is relaxed on an isolated child session
   (`SparkSession.newSession()`: own SQL conf, shared SparkContext). The caller's session and every other
   session keep the guard. Ineligible tables fail with `HistoricalReadRefused` (controlled, reason code).
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import unquote, urlparse

GUARD = "spark.databricks.delta.vacuum.enforceTimeTravelWithinDeletedFileRetentionDuration"
RETENTION_ERROR = "DELTA_UNSUPPORTED_TIME_TRAVEL_BEYOND_DELETED_FILE_RETENTION_DURATION"
MUTATING_OPERATIONS = {"VACUUM START", "VACUUM END", "DELETE", "UPDATE", "MERGE", "OPTIMIZE", "RESTORE",
                       "REPLACE TABLE", "CREATE OR REPLACE TABLE AS SELECT", "TRUNCATE"}


class HistoricalReadRefused(RuntimeError):
    def __init__(self, code: str, detail: str):
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


def _local_path(path: str) -> Path:
    parsed = urlparse(str(path))
    return Path(unquote(parsed.path) if parsed.scheme == "file" else str(path))


def audit_history(path: str, version: int) -> dict:
    """Pure file-system audit of the Delta log; raises HistoricalReadRefused when the table is ineligible."""
    root = _local_path(path)
    log = root / "_delta_log"
    if not log.is_dir():
        raise HistoricalReadRefused("NOT_A_DELTA_TABLE", "missing _delta_log")
    commits = sorted(int(p.stem) for p in log.glob("*.json") if p.stem.isdigit())
    if not commits:
        raise HistoricalReadRefused("INCOMPLETE_HISTORY", "no JSON commit")
    latest = commits[-1]
    if commits != list(range(0, latest + 1)):
        raise HistoricalReadRefused("INCOMPLETE_HISTORY", f"JSON commits are not contiguous from 0 (have {len(commits)}, latest {latest})")
    if version < 0 or version > latest:
        raise HistoricalReadRefused("VERSION_OUT_OF_RANGE", f"version {version} not in [0, {latest}]")
    adds, metadata_seen, operations = [], 0, []
    for v in commits:
        for line in (log / f"{v:020d}.json").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            action = json.loads(line)
            if "remove" in action:
                raise HistoricalReadRefused("REMOVE_ACTION", f"version {v} removes a data file")
            if "metaData" in action:
                metadata_seen += 1
                conf = action["metaData"].get("configuration") or {}
                if str(conf.get("delta.appendOnly", "false")).lower() != "true":
                    raise HistoricalReadRefused("NOT_APPEND_ONLY", f"metadata at version {v} lacks delta.appendOnly=true")
            if "commitInfo" in action:
                op = str(action["commitInfo"].get("operation", ""))
                operations.append(op)
                if op.upper() in MUTATING_OPERATIONS:
                    raise HistoricalReadRefused("MUTATING_OPERATION", f"version {v} operation {op}")
            if "add" in action and v <= version:
                adds.append(action["add"]["path"])
    if metadata_seen == 0:
        raise HistoricalReadRefused("NOT_APPEND_ONLY", "no metadata action")
    missing = []
    for rel in adds:
        target = _local_path(rel) if "://" in rel else root / unquote(rel)
        if not target.is_file():
            missing.append(rel)
    if missing:
        raise HistoricalReadRefused("MISSING_DATA_FILE", f"{len(missing)} data file(s) of version {version} absent")
    return {"path": str(root), "version": version, "latest_version": latest, "commits_audited": len(commits),
            "data_files_checked": len(adds), "remove_actions": 0, "append_only": True,
            "operations": sorted(set(operations))}


def read_version(spark, path: str, version: int):
    """DataFrame of `path` at `version`. Returns (df, evidence). The guard is relaxed only after a passing audit."""
    try:
        df = spark.read.format("delta").option("versionAsOf", int(version)).load(str(path))
        df.schema  # forces analysis, where Delta applies the retention guard
        return df, {"mode": "standard", "version": int(version)}
    except Exception as error:  # pyspark AnalysisException; matched on the stable Delta error class
        if RETENTION_ERROR not in str(error):
            raise
    evidence = audit_history(str(path), int(version))
    scoped = spark.newSession()
    scoped.conf.set(GUARD, "false")
    df = scoped.read.format("delta").option("versionAsOf", int(version)).load(str(path))
    df.schema
    evidence["mode"] = "audited_append_only_scoped_session"
    return df, evidence
