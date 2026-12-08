# SCALE-01 Acceptance Audit

**Milestone:** SCALE-01 — Distributed Data Pipeline Scalability & Performance Remediation (STEPS 01–07)
**Date:** 2026-12-08
**Implementation Agent:** Gemini 4
**Branch:** `gemini/scale01` (uncommitted, branched from Cycle 05 local commit `e5cf54c1da7828711f36a6248468c4787c7c2b51` on `claude/sec01-cycle05`)
**Baseline Report:** [SCALE_01_BASELINE.md](../performance/SCALE_01_BASELINE.md)

---

## 1. Executive Verdicts

| Gate / Scope | Verdict | Notes |
|---|---|---|
| SEC-01 Cycle 05 Local Commit Preservation | **PASS** | Committed locally at `e5cf54c` (`claude/sec01-cycle05`, owner author, no AI co-author, not pushed). |
| SCALE-01A — Distributed Gold Processing | **PASS** | Driver `take(10001)` removed; Spark SQL Silver/Gold scales to **500,000 CDC Bronze rows** (`7,064.1 events/s`, `2,146.7 MiB` peak); explicit bound `STOKORA_GOLD_MAX_SOURCE_ROWS=1_000_000` fails closed. |
| SCALE-01B — Distributed Quality Validation | **PASS** | Spark-native 11-expectation gate (`validate_spark`) matches legacy pandas GX on all 11 negative controls and exact failure strings. |
| SCALE-01C — Incremental Processing Feasibility | **PARTIAL** (Evaluated & Documented) | Architectural feasibility evaluated; full-rebuild distributed oracle intentionally retained in SCALE-01 to preserve exact equivalence across late arrivals, date moves, calendar/price corrections, and overlap approvals. |
| SCALE-01D — Delta Storage Efficiency | **PASS** (Measured & Bounded) | 5-snapshot growth measured; adaptive output coalescing (`2..8` files) implemented; zero destructive `VACUUM` on protected volumes. |
| Full 15-Phase Regression & Frozen STEP 07 Parity | **PASS** | `scale01-s2`: 15/15 phases `rc=0`; 18/18 contracts; Gold `6 → 4 → 6`; CDC-to-forecast oracle; all 4 frozen STEP 07 SHA-256 hashes identical; 20,000-row backlog `0` missing/`0` unexpected. |
| Security Gate (SEC-01) | **PARTIAL** (Unchanged) | `stokora-spark:scale01-s1` scans `0 CRITICAL / 24 HIGH` (`16` distinct upstream CVEs, `0` new, `0` OS HIGH, `552` SBOM components, scanner integrity `PASS`). |
| Supply-Chain Assurance | **FAIL** (Unchanged) | 24 upstream-blocked JAR HIGH occurrences remain in Hadoop 3.4.3 (13), Parquet Jackson 1.15.2 (8), Spark Core 4.0.5 (2), Spark Network Common 4.0.5 (1). |
| STEP 08 Entry | **BLOCKED** (Unchanged) | Blocked on SEC-01 supply-chain clearance and owner runtime adoption decision. |

---

## 2. Code Changes Implemented (Uncommitted on `gemini/scale01`)

| File | Change |
|---|---|
| `pipelines/silver/distributed.py` (new) | Distributed Spark SQL implementations of `cdc_sales_df`, `batch_sales_df`, and `reconcile_df` with null-safe predicates (`F.coalesce`), broadcast calendar/manifest joins, Spark SQL window deduplication, transition validation, and grain-conflict checks. |
| `pipelines/quality/silver.py` | Added distributed Spark SQL `validate_spark(df)` evaluating all 11 expectations in 1 `agg()` pass + 1 `groupBy().count()` uniqueness pass; retained `validate_pandas(facts)` for Python-list callers and equivalence testing. |
| `pipelines/gold/publish.py` | Replaced `read_source()` (`take(10001)`) with `open_source()` enforcing explicit distributed bound `STOKORA_GOLD_MAX_SOURCE_ROWS` (`1_000_000` default, fails closed with `gold_source_row_limit_exceeded`); moved snapshot idempotency check ahead of reconciliation; added DataFrame caching + `finally: unpersist()`; added adaptive output coalescing (`2..8` files). |
| `pipelines/storage/bronze.py` | Applied the three Spark SQL thread-pool caps of 16 (`broadcastExchange`, `shuffleExchange`, `resultQueryStage`) to `spark_session()` so multi-rebuild distributed Gold sessions stay within `pids_limit: 512`. |
| `tests/integration/lambda/test_scale01_distributed.py` (new) | Automated tests covering all 11 quality negative controls (Spark vs pandas GX), exact equivalence vs legacy driver oracle (accepted + CDC rejects + batch rejects), workload bound negative control, and 12,000-Bronze-row distributed Gold (`SIM_A`/`SIM_B` sums + idempotency). |

---

## 3. SCALE-01C Incremental Processing Feasibility Assessment

Full incremental Silver/Gold mart updates were evaluated and **deliberately deferred to a future SCALE-02 milestone** rather than partially implemented without proof of equivalence:

- **Why full-rebuild distributed Gold is retained in SCALE-01:** STOKORA's Gold contract supports (1) late-arriving CDC events modifying historical `business_date` partitions, (2) CDC `u`/`d` mutations that move an event from one `business_date` to another (requiring decrementing the old day and incrementing the new day), (3) pinned Bronze version switches for M5 `calendar.csv` or `sell_price` corrections (`6 → 4 → 6` test), and (4) time-bounded overlap approvals (`overlap_policy.authorize`).
- **Measured headroom:** With SCALE-01A/B distributed Spark SQL, a full rebuild of **500,000 CDC Bronze rows** completes in `35.39 s` within `64.5%` of the 3.25 GiB memory cap, eliminating the immediate operational need for complex incremental state merging at V1 volumes.
- **Conditions required for safe incremental updates (future SCALE-02):** Delta Change Data Feed (CDF) enabled on Bronze, partition-level recomputation by `(dataset, tenant, business_date)` for affected dates only, automatic fallback to full rebuild whenever `calendar`/`prices` Bronze version or `mapping` changes, and a differential equivalence test proving bit-for-bit parity against full rebuild across date moves and late arrivals.

---

## 4. Verification Evidence Matrix (Fresh on `stokora-spark:scale01-s1` `sha256:dfb0c3ba…`)

| Check | Result | Evidence |
|---|---|---|
| `test_scale01_distributed.py` (11 quality neg controls, oracle equiv, bound neg control, 12k Bronze rows) | **PASS** (`EXIT=0`) | `docs/evidence/scale-01/test-scale01-distributed.log` |
| After-change scale benchmarks (`2k`–`250k` events / `4k`–`500k` Bronze rows) | **PASS** (`EXIT=0`) | `after-scale01.log`, `after-scale01-2k-250k.log` |
| Spark physical plan & 5-snapshot Delta storage growth | **PASS** (`EXIT=0`) | `delta-storage-and-plan.log` (`CollectLimit=False`, `BroadcastHashJoin=True`, `Window=True`, `AQE=True`) |
| `tests/ops/test_cdc_health.py` | **PASS** (`15/15`, `0.001 s`) | Fresh run on `stokora-spark:scale01-s1` |
| `qualify_role_spark.py` (`STOKORA_Q_EXPECTED_PYTHON=3.12`) | **PASS** (`EXIT=0`) | Python 3.12.16, expat_2.7.3, SQLite 3.46.1, PyArrow False |
| Offline Trivy 0.77.0 + `verify_scan.py` (2026-12-07 DB) | **PASS** (integrity) / **FAIL** (zero-HIGH) | `scale01-s2 PASS C 0 H 24 distinct 16 sbom 552` |
| 15-phase isolated suite (`stokora-scale01-s2`) | **PASS** (`15/15 rc=0`) | `docs/evidence/scale-01/runs/scale01-s2/timings.txt` |
| Frozen STEP 07 4-hash parity (`features`, `forecasts`, `labels`, `coverage`) | **PASS** (4/4 exact) | `runs/scale01-s2/frozen.txt` (`ce12a62d…`, naive `0.86125`, seasonal `0.03`, MA `0.73806`) |
| 20,000-row CDC backlog regression (`resilience.py backlog`) | **PASS** (`EXIT=0`) | `backlog/run.log`: `60.8 s`, `328.9 rows/s`, `0` missing/`0` unexpected, `1,438.1 MiB` peak |
| Protected historical volumes (`sha256sum -c`) | **PASS** (`74/74`) | `32/32` Bronze + `42/42` Stream hashes intact |
| Gitleaks v8.30.1 (worktree, history `7fd0c11..gemini/scale01`, evidence) | **PASS** (`0` leaks) | `GL_WT=0`, `GL_HIST=0`, `GL_EV=0` |
| Compose config & canonical `stokora-local` | **PASS** (`rc=0`) | `COMPOSE_RC=0`; 4 canonical containers untouched on `stokora:local` |
