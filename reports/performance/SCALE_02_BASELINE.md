# SCALE-02 Performance, Scalability and Storage Baseline

**Milestone:** SCALE-02 (Incremental Silver/Gold Processing, Delta Storage Optimization & Scalability Qualification)
**Date:** 2026-12-08
**Branch:** `gemini/scale02` (branched from SCALE-01 local commit `eb59ff74c60a0b69fcea244d1c1d2d703f612f91` on `gemini/scale01`, uncommitted)
**Candidate Image:** `stokora-spark:scale02-s1` (`sha256:90ef152d32a7e7457dd8bdb4b24e868f1b48d40690280e25e61cf1563382a438`, `1,822,909,912` bytes) paired with Cycle 05 `f1` PostgreSQL (`sha256:25ab9d9a…`), Kafka (`sha256:7c92d732…`), and Connect (`sha256:47528011…`).
**Canonical Runtime:** `stokora-local` untouched on `stokora:local` (`b135920112d9`).

---

## 1. SCALE-01 Evidence Reconciliation

### 1.1 Image Identity Audit
- Earlier SCALE-01 logs (`after-scale01.log`, `after-scale01-2k-250k.log`) ran on intermediate image `sha256:8c14c9c1f89b370f4a6409d10c85a8210a90b1864219c5af17c23d6685c963a7` (before adding the 3 Spark SQL thread-pool caps of 16 to `pipelines/storage/bronze.py`).
- Final SCALE-01 image `stokora-spark:scale01-s1` is `sha256:dfb0c3ba6336cd000dd36ed0840568d6ca815591ba1764587a113aca120a4263`.
- **Fresh final-image 500,000-row benchmark (`reconcile-distributed-s1.log` on `sha256:dfb0c3ba…`):**
  - `250,000` CDC events (`500,000` CDC Bronze rows): **`PASS` in `30.50 s`**, **`8,196.7 events/s`**, **`7,377.2 accepted_sales/s`**, peak memory **`2,257,104,896 B` (`2,152.5 MiB`, `64.7%` of `3,328 MiB`)**.

### 1.2 Controlled Cold/Warm Small-Workload Comparison (`reconcile-legacy-f1.log` vs `reconcile-distributed-s1.log`)

Both runtimes executed identically under `--network none --memory 3328m --cpus 2 --read-only` (`1` cold + `3` warm trials per size):

| Metric | Legacy `f1` (`sha256:55f18102…`) | Distributed `scale01-s1` (`sha256:dfb0c3ba…`) | Interpretation |
|---|---:|---:|---|
| SparkSession init (`spark_init_s`) | 2.995 s | 3.219 s | Comparable JVM/Spark init |
| `2,000` events — cold | 4.639 s | 16.498 s | First Catalyst/Delta JIT compilation |
| `2,000` events — warm (`n=3` median) | **2.549 s** (`[2.851, 2.549, 2.148]`) | **10.079 s** (`[11.492, 10.079, 9.333]`) | Spark SQL fixed stage/union overhead |
| `5,000` events — cold | 3.211 s | 9.724 s | Warm JVM, new size |
| `5,000` events — warm (`n=3` median) | **2.256 s** (`[2.580, 2.256, 2.142]`) | **9.040 s** (`[9.222, 9.040, 8.816]`) | `~6.8 s` fixed Spark overhead on tiny fixtures |
| Warm 5k: `open_source` / collect | 0.499 s | 0.219 s | Distributed avoids driver `.collect()` |
| Warm 5k: reconciliation | 0.154 s (Python dict) | 2.862 s (Spark SQL DAG) | Window/shuffle planning cost |
| Warm 5k: quality validation (11 checks) | 0.110 s (pandas GX) | 0.328 s (Spark SQL) | Distributed 2-pass `agg` + `groupBy` |
| Warm 5k: counts + marts + Delta write | ~1.49 s | ~5.63 s | 4 `.count()` actions + multi-branch union |

**Honest conclusion:** On tiny `<= 5,000`-event fixtures, distributed Spark SQL is slower (`9.04 s` vs `2.26 s` warm median) due to Catalyst planning, Spark stage scheduling, and multi-mart union overhead. Its value is eliminating the `10,000`-row cliff and scaling cleanly to `500,000+` Bronze rows.

### 1.3 Grain Accounting Reconciliation (250,000 Input Events)
- **CDC Bronze rows:** `500,000` (`250,000` `event` + `250,000` `receipt` rows).
- **CDC business events:** `225,000` accepted (`silver_cdc`) + `25,000` invalid `qty=0` (`quarantine`, `dataset=cdc:...`) = `250,000`.
- **Batch `m5_fixture` sales cells:** `2` CSV rows × `3` days = `6` cells → `5` accepted (`silver_batch`) + `1` empty cell `d_2` (`quarantine`, `dataset=m5_fixture`).
- **Published Silver totals:** `silver_sales` (`accepted_sales`) = `225,000 + 5 = 225,005`; `quarantine` = `25,000 + 1 = 25,001`.

---

## 2. SCALE-02 Comparative Benchmarks: Incremental vs Full Rebuild (`bench-scale02.log`)

Executed on `stokora-spark:scale02-s1` (`sha256:90ef152d…`) under `--network none --memory 3328m --cpus 2 --read-only`:

| Base Bronze Rows | Change Ratio | Delta Bronze Rows | Incremental Mode | Incremental (`s`) | Full Rebuild (`s`) | Speedup (`full / inc`) | Committed Accepted Sales |
|---:|---:|---:|---|---:|---:|---:|---:|
| 20,000 | 0% (no change) | 0 | idempotent skip | **0.681 s** | — | — | 9,005 |
| 20,000 | 0.1% | 20 | `cdc_append_delta` | 10.06 s | 10.98 s | 1.09× | 9,014 |
| 20,000 | 1.0% | 200 | `cdc_append_delta` | 8.89 s | 10.96 s | 1.23× | 9,104 |
| 20,000 | 10.0% | 2,000 | `cdc_append_delta` | 8.36 s | 10.27 s | 1.23× | 10,004 |
| 100,000 | 0% (no change) | 0 | idempotent skip | **0.573 s** | — | — | 45,005 |
| 100,000 | 0.1% | 100 | `cdc_append_delta` | **9.41 s** | 14.73 s | **1.57×** | 45,050 |
| 100,000 | 1.0% | 1,000 | `cdc_append_delta` | **9.77 s** | 14.39 s | **1.47×** | 45,500 |
| 100,000 | 10.0% | 10,000 | `cdc_append_delta` | **10.28 s** | 14.71 s | **1.43×** | 50,000 |
| 500,000 | 0% (no change) | 0 | idempotent skip | **0.503 s** | — | — | 225,005 |
| 500,000 | 0.1% | 500 | `cdc_append_delta` | **14.17 s** | 30.52 s | **2.15×** | 225,230 |
| 500,000 | 1.0% | 5,000 | `cdc_append_delta` | **15.02 s** | 31.02 s | **2.07×** | 227,480 |
| 500,000 | 10.0% | 50,000 | `cdc_append_delta` | **19.08 s** | 32.97 s | **1.73×** | 249,980 |

- **Peak memory across all runs + 500k compaction (`memory.peak`):** `2,420,793,344 B` (`2,308.6 MiB`, `69.4%` of `3,328 MiB`).
- **Maximum successfully tested workload:** `555,500` CDC Bronze rows (`277,750` cumulative CDC events, `249,980` accepted sales) and `1,958,905` total snapshot rows in `lambda_snapshot` during compaction. (`1,000,000` Bronze rows remains the configured guardrail `STOKORA_GOLD_MAX_SOURCE_ROWS`, NOT claimed as verified capacity.)

---

## 3. Delta Storage Compaction (`OPTIMIZE`) Results (SCALE-02D)

- **Small multi-snapshot table (`test_scale02_incremental.py`):** `active_files` reduced **`10 → 1`**; logical parity `True`; `vacuum_executed=False`; historical snapshots readable; post-compaction incremental update `PASS`.
- **500k multi-snapshot table (`bench-scale02.log`, `1,958,905` rows across 4 cumulative snapshots):**
  - `OPTIMIZE` duration: **`10.31 s`**
  - `active_files`: **`20 → 1`** (`30.49 MB` → `30.86 MB` single compacted file)
  - `obsolete_files_retained`: `20` (`vacuum_executed=False`, zero destructive deletion)
  - Logical row count & content checksum parity: **`100%` match (`1,958,905` rows)**.

---

## 4. 20,000-Row CDC Backlog Regression (`docs/evidence/scale-02/backlog/run.log`)

- `db_rows=20,000`, `bronze_distinct=20,000`, **`0` missing / `0` unexpected**, Delta versions `0..21`, drain `67.4 s` (`296.7 rows/s`, Spark peak `1,449.0 MiB`, `nr_throttled=718`, `throttled_usec=44.09 s`).
