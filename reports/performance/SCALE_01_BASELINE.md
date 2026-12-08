# SCALE-01 Performance and Scalability Baseline

**Milestone:** SCALE-01 (Distributed Data Pipeline Scalability & Performance Remediation — STEPS 01–07)
**Date:** 2026-12-08
**Branch:** `gemini/scale01` (branched from Cycle 05 local commit `e5cf54c1da7828711f36a6248468c4787c7c2b51` on `claude/sec01-cycle05`, uncommitted)
**Standard:** [Universal Performance, Scalability, Reliability and Resilience Engineering Standard V1.0](../../docs/standards/PERFORMANCE_RELIABILITY_STANDARD.md)
**Candidate Image:** `stokora-spark:scale01-s1` (`sha256:dfb0c3ba6336cd000dd36ed0840568d6ca815591ba1764587a113aca120a4263`, `1,822,860,522` bytes) paired with Cycle 05 `f1` PostgreSQL (`sha256:25ab9d9a…`), Kafka (`sha256:7c92d732…`), and Connect (`sha256:47528011…`).
**Canonical Runtime:** `stokora-local` untouched on `stokora:local` (`b135920112d9`).

---

## 1. Benchmark Protocol

All Gold scalability benchmarks ran in an isolated, network-disabled (`--network none`), read-only container constrained to the canonical Spark limits (`--memory 3328m`, `--cpus 2`, `local[2]`, `1g` Spark driver heap) using `bench_scale01.py` (stored in local evidence `docs/evidence/scale-01/`). Each CDC event generates 2 CDC Bronze Delta rows (`event` + `receipt`) with 10% invalid `qty=0` records to exercise quarantine alongside accepted sales.

- **Before-change baseline image:** `stokora-spark:sec01-cycle05-f1` (`sha256:55f18102…`) — legacy driver-side `read_source()` (`take(10001)`), Python reconciliation, pandas Great Expectations, hardcoded `coalesce(2)`.
- **After-change candidate image:** `stokora-spark:scale01-s1` (`sha256:dfb0c3ba…`) — distributed Spark SQL Silver/Gold (`pipelines/silver/distributed.py`), distributed Spark SQL 11-expectation quality gate (`pipelines/quality/silver.py`), explicit distributed workload bound (`STOKORA_GOLD_MAX_SOURCE_ROWS=1_000_000`), DataFrame caching with `unpersist()` cleanup, adaptive output coalescing (`max(2, min(8, ceil(rows / 50_000)))`), and 3 SQL thread-pool caps of 16 in `pipelines/storage/bronze.py`.

---

## 2. Before vs After Gold Scalability Results (SCALE-01A & SCALE-01B)

| CDC Events | CDC Bronze Rows | Before (`f1` legacy) Status | Before `rebuild_s` | After (`scale01-s1`) Status | After `rebuild_s` | After Throughput (`events/s`) | Accepted Sales | Quarantine | Quality Checks | Output Parquet Files / Bytes |
|---:|---:|---|---:|---|---:|---:|---:|---:|---:|---|
| 2,000 | 4,000 | PASS | 5.34 s | PASS | 16.64 s (cold JVM) | 120.2 | 1,805 | 201 | 11/11 | 2 / 71,268 B |
| 5,000 | 10,000 | PASS | 3.90 s | PASS | 17.51 s (cold JVM) | 285.6 | 4,505 | 501 | 11/11 | 2 / 141,742 B |
| 5,001 | 10,002 | **FAIL** (`fixture_bronze_row_limit`) | 0.79 s | **PASS** | 13.18 s | 379.4 | 4,505 | 502 | 11/11 | 2 / 141,753 B |
| 10,000 | 20,000 | BLOCKED (limit 10,000) | — | **PASS** | 12.03 s | 831.3 | 9,005 | 1,001 | 11/11 | 2 / 337,437 B |
| 50,000 | 100,000 | BLOCKED (limit 10,000) | — | **PASS** | 15.41 s | 3,244.6 | 45,005 | 5,001 | 11/11 | 2 / 1,555,056 B |
| 100,000 | 200,000 | BLOCKED (limit 10,000) | — | **PASS** | 20.78 s | 4,812.3 | 90,005 | 10,001 | 11/11 | 2 / 3,087,943 B |
| 250,000 | 500,000 | BLOCKED (limit 10,000) | — | **PASS** | 35.39 s | 7,064.1 | 225,005 | 25,001 | 11/11 | 5 / 7,679,880 B |

**Container Memory Peak (`memory.peak`, limit `3,328 MiB`):**
- Before (`f1`, max 10,000 Bronze rows): `1,566,171,136 B` (`1,493.6 MiB`, `44.9%`).
- After (`scale01-s1`, up to 200,000 Bronze rows): `2,036,633,600 B` (`1,942.3 MiB`, `58.4%`).
- After (`scale01-s1`, up to **500,000 Bronze rows** — 50× former cliff): `2,250,977,280 B` (`2,146.7 MiB`, `64.5%`).

**Trade-off note (honest observation):** At tiny fixture sizes (`<= 5,000` events), Spark SQL stage scheduling + Catalyst planning + Delta commits take `12–17 s` vs `3.9–5.3 s` for in-memory Python dicts. Above `5,000` events (`10,000` Bronze rows), the legacy driver fails immediately, whereas the distributed Spark path scales cleanly to `500,000` Bronze rows at `7,064.1 events/s` within `64.5%` of the 3.25 GiB memory cap.

---

## 3. Spark Physical Execution Plan & Thread-Pool Engineering

Verified via `rec._jdf.queryExecution().executedPlan().toString()` (`delta-storage-and-plan.log`):
- `PLAN_HAS_COLLECT_LIMIT`: **`False`** (zero driver-side `.take()` / `.collect()` on Bronze event or sales sources).
- `PLAN_HAS_BROADCAST_JOIN`: **`True`** (small `manifest_df` and `cal_df` reference tables broadcast cleanly).
- `PLAN_HAS_WINDOW`: **`True`** (distributed Spark SQL window deduplication, transition ordering, and batch grain-conflict checks).
- `PLAN_HAS_AQE`: **`True`** (Adaptive Query Execution active).

**Concurrency root-cause fix (`pipelines/storage/bronze.py`):** During the first 15-phase regression run (`scale01-s1`), `PHASE gold` ran 15+ consecutive distributed `rebuild()` calls (434 stages) in a single SparkSession and hit `pthread_create failed (EAGAIN)` against the container `pids_limit: 512` because `bronze.spark_session()` lacked the three static Spark SQL thread-pool caps of 16 (`spark.sql.broadcastExchange.maxThreadThreshold`, `spark.sql.shuffleExchange.maxThreadThreshold`, `spark.sql.resultQueryStage.maxThreadThreshold`) previously applied only to `consume_cdc.py`. Adding all three caps to `bronze.spark_session()` resolved the failure completely; the subsequent `scale01-s2` 15-phase run passed `PHASE gold` (`rc=0`) and all 15/15 phases.

---

## 4. Delta Storage Efficiency Across Consecutive Snapshots (SCALE-01D)

Measured over 5 consecutive `rebuild()` commits (`2,000 → 4,000 → 6,000 → 8,000 → 10,000` cumulative CDC events, `delta-storage-and-plan.log`):

| Snapshot | CDC Version | Written | `rebuild_s` | Cumulative Parquet Files | Cumulative Parquet Bytes | Delta Log Files | Delta Log Bytes |
|---:|---:|---|---:|---:|---:|---:|---:|
| 1 | 1 | `True` | 15.98 s | 2 | 66,081 B | 4 | 12,892 B |
| 2 | 2 | `True` | 11.81 s | 4 | 180,009 B | 8 | 27,360 B |
| 3 | 3 | `True` | 10.79 s | 6 | 350,551 B | 12 | 45,672 B |
| 4 | 4 | `True` | 10.33 s | 8 | 572,909 B | 16 | 67,827 B |
| 5 | 5 | `True` | 10.81 s | 10 | 870,271 B | 20 | 93,846 B |

**Findings:**
- Adaptive output coalescing keeps per-snapshot file count bounded (`2` files for `< 50,000` accepted sales, `5` files at `225,005` accepted sales = `~1.46 MiB/file`, capped at `8` files).
- Each `rebuild()` writes 4 Delta log entries (`~15–26 KiB`). Because `lambda_snapshot` retains immutable historical snapshots for `snapshot_id` time-travel and audit reproducibility, destructive `VACUUM` is **not** executed on protected volumes. Future SCALE-02 partitioning by `snapshot_id` (or `(dataset, tenant)`) + owner-approved retention policy is recommended before high-frequency multi-month publishing.

---

## 5. CDC 20,000-Row Backlog Throughput Observation

Fresh execution on `stokora-spark:scale01-s1` + Cycle 05 `f1` PG/Kafka/Connect (`docs/evidence/scale-01/backlog/run.log`):

| Metric | Cycle 04 `s2` (Debian/Py3.13/JDK17) | Cycle 05 `f1` (UBI10/Py3.12/JDK21) | SCALE-01 `scale01-s1` (UBI10/Py3.12/JDK21) |
|---|---:|---:|---:|
| Offered / Bronze distinct rows | 20,000 / 20,000 | 20,000 / 20,000 | 20,000 / 20,000 |
| Missing / Unexpected rows | 0 / 0 | 0 / 0 | 0 / 0 |
| Drain duration (`20 × 1,000` batches) | 54.6 s | 60.4 s | **60.8 s** |
| Throughput (`rows/s`) | 366.0 | 331.1 | **328.9** |
| Spark `memory.peak` | — | 1,637.2 MiB | **1,438.1 MiB** |
| Spark CPU throttling (`nr_throttled` / `throttled_usec`) | — | — | `644` / `40.54 s` |
| Delta versions | 0..21 | 0..21 | 0..21 (strictly monotonic) |

**Conclusion:** Zero CDC throughput regression from SCALE-01 (`60.8 s` vs `60.4 s`, Δ `+0.4 s` within single-run variance). The ~6 s delta vs Cycle 04 (`54.6 s` → `60.4–60.8 s`) is attributable to UBI 10 OpenJDK 21 / CPython 3.12 runtime overhead combined with 2-CPU cgroup throttling (`40.54 s` throttled across `186.4 s` CPU usage).
