# STOKORA — STEP 09 Performance & Concurrency Baseline

**Milestone:** STEP 09 — Integrated Predictive & Decision Intelligence (`STEP 09A–09E`)
**Date:** 2026-12-08
**Environment:** Isolated Docker Compose (`infra/compose/step09-qualify.yml`): `stokora-postgres:sec01-cycle05-f1` (`512 MiB`, `1 CPU`) + `stokora-api:step09-s1` (`3,072 MiB`, `2 CPUs`, `pids_limit=512`, single long-lived SparkSession, pure-Python `pg8000` pool size `8`) on a 16 GiB RAM Windows host.
**Evidence:** `${USERPROFILE}\Documents\STOKORA\docs\evidence\step-09\run\step09e_live_results.json`

---

## 1. Live HTTP + PostgreSQL Latency Measurements

| Operation / Endpoint | Mode | Measured Latency (ms) | Sample Count / Notes |
|---|---|---:|---|
| `GET /api/v1/forecasts/metadata` | Cold / Warm (LRU) | `2,909.05` / `9.60` | `n = 1` each; warm `303×` faster |
| `GET /api/v1/forecasts/weekly` (20 rows) | Cold / Warm (LRU) | `974.23` / `7.73` | `n = 1` each; warm `126×` faster |
| `GET /api/v1/forecasts/daily` (50 rows) | Cold | `1,267.02` | `n = 1` |
| `GET /api/v1/forecasts/seasonal` (20 rows) | Cold | `1,205.55` | `n = 1`, dual-model join |
| `POST /api/v1/decisions/scenarios` | PostgreSQL write | `52.54` | `n = 1` (upsert allocation + insert scenario) |
| `POST /api/v1/decisions/optimize` (5 SKUs) | End-to-end / HiGHS internal | `1,294.89` / `6.891` | Includes Delta read + HiGHS `OPTIMAL` + ACID PG insert + audit |
| `GET /api/v1/decisions/{id}` | PostgreSQL indexed read | `3.72` | `n = 1` |
| `POST /api/v1/decisions/{id}/approve` | Row-locked ACID tx | `15.24` | `4` concurrent calls: `1 × 200`, `3 × 409` (`0` errors) |
| Binding-budget D01 (`20` SKUs, `45%` cap) | Standalone HiGHS MILP | `7.952` | `OPTIMAL`, gap `0.0`, spent `19,086.65 / 19,132.94 MAD` |

## 2. Warm Concurrent Read & Approval Contention

- **Warm Concurrent Forecast Reads (`20` requests, `4` parallel workers on `/api/v1/forecasts/weekly`):**
  - Throughput: **`294.6 req/s`**
  - Median (`p50`): **`11.99 ms`**, `p95`: **`15.25 ms`**, Errors: **`0/20`**
- **Concurrent Approval Contention (`4` parallel approvers on same `decision_id`):** `[200, 409, 409, 409]` (zero double-approval).
- **Shared Budget Contention (`2` parallel approvals exceeding shared `2,500.00 MAD` cap):** `[200, 409]` (`shared_budget_exceeded`, zero oversubscription).
- **Solver Scale Limits Preserved:** `N = 500` (`TIME_LIMIT` at `5.0 s`, relative gap `0.00007806` = `0.0078%`) and `N = 1,000` (`TIME_LIMIT` at `5.0 s`, relative gap `1.0` = `100%`, explicitly labeled `optimality_gap_unit = "relative_fraction"`). Warm-cache benchmarks do not represent uncached production capacity.
