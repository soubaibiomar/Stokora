# Delta Lake Storage Maintenance Runbook

**Scope:** Non-destructive Delta Lake storage inspection and compaction (`OPTIMIZE`) for STOKORA Delta tables (`lambda_snapshot`, `m5_bronze`, `cdc_bronze`) using Delta Lake `4.0.1` (`pipelines/storage/maintenance.py`).
**Policy:** Destructive `VACUUM` is **prohibited** on protected historical volumes and requires explicit owner authorization, verified backup, and retention-window approval before ever being executed on non-protected storage.

---

## 1. Inspect Storage Health (Read-Only)

Run `storage_metrics(table_path)` inside the Spark container to inspect active vs obsolete Parquet files, size distribution, and `_delta_log` growth:

```python
from pipelines.storage.maintenance import storage_metrics
print(storage_metrics("/gold/lambda_snapshot"))
```

Key indicators:
- `active_files` / `active_avg_bytes`: small-file pressure (`active_files >= 20` with `active_avg_bytes < 16 MiB` indicates compaction benefit).
- `obsolete_files` / `obsolete_bytes`: historical files retained for Delta time-travel and snapshot reproducibility (do NOT delete without owner approval).
- `delta_log_files` / `delta_log_bytes`: transaction log growth.

---

## 2. Controlled Non-Destructive Compaction (`OPTIMIZE`)

`compact_table(spark, root, table_path, verify_parity=True)` executes:
1. Acquires `writer_lock(root)` to prevent concurrent writers during maintenance.
2. Captures pre-compaction `storage_metrics` and deterministic logical row count + SHA-256 content checksum (`_logical_digest`).
3. Runs native Delta SQL `OPTIMIZE delta.\`<table_path>\``.
4. Captures post-compaction `storage_metrics` and verifies exact logical row-count and content-checksum parity (raises `RuntimeError("compaction_parity_mismatch")` on any mismatch).
5. **Never executes `VACUUM`** (`vacuum_executed: False`); all historical Delta versions and Gold snapshots remain readable.

```python
from pipelines.storage.bronze import spark_session
from pipelines.storage.maintenance import compact_table

spark = spark_session()
try:
    report = compact_table(spark, "/gold", "/gold/lambda_snapshot", verify_parity=True)
    print(report)
finally:
    spark.stop()
```

### Important Interaction with Incremental Gold (`SCALE-02A`)
- Compacting **`lambda_snapshot` (Gold)** is completely transparent to incremental Gold: subsequent incremental runs read `base_snapshot` cleanly and pass exact parity (`test_scale02_incremental.py`).
- Compacting **`cdc_bronze` (Bronze)** writes `remove` actions in `_delta_log`. `plan_incremental()` detects `remove` actions and automatically falls back to `full_rebuild` (`mode_reason="non_append_cdc_history"`) for the single transition crossing the compaction commit, then resumes incremental processing on subsequent append commits.

---

## 3. Retention and `VACUUM` Governance

- Protected historical volumes (`stokora-processing_bronze_data`, `stokora-streaming_stream_data`) are **immutable** (`74/74` SHA-256 hashes verified).
- Never lower `delta.logRetentionDuration` or `delta.deletedFileRetentionDuration` without explicit owner sign-off.
- Before any future `VACUUM` on a non-protected operational volume: take a verified offline backup, verify no pinned forecast/audit snapshots depend on expired versions, and obtain written owner approval.
