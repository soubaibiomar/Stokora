# STOKORA — DECISION-01 Acceptance Report
## Standalone Budget-Constrained Replenishment Optimization Engine

**Milestone:** `DECISION-01`  
**Branch:** `gemini/decision01` (uncommitted, branched from local `UI-01` commit `342dff478cd21b44a6d88c38838456d00986db66`)  
**Implementation Agent:** Gemini 4  
**Date:** 2026-12-08  
**Model Version:** `d01-milp-v1.0`  
**Solver:** `scipy.optimize.milp` (HiGHS, `scipy==1.15.3`, BSD-3/MIT, already hash-locked in `infra/docker/spark-gx-py312.lock` — **0 new dependencies, 0 new CVEs**).

---

## 1. Executive Verdicts

| Gate / Scope | Verdict | Basis |
| :--- | :---: | :--- |
| **DECISION-01 — Standalone D01 Optimization Engine** | **PASS** | `24/24` exhaustive brute-force oracles, monetary precision, supplier constraints, negative controls, DATA-01 scenarios, and scale benchmarks PASS; `0` new dependencies/CVEs |
| **D01 — Optimisation décisionnelle** | **PARTIAL** | Standalone MILP optimization engine & oracles **PASS** on controlled synthetic forecast fixtures; **not** integrated with STEP 08 MLlib forecasts, FastAPI endpoints, or Next.js UI (**PLANNED / BLOCKED on STEP 08**) |
| **STEP 09 Formal Completion** | **NOT CLAIMED** | DECISION-01 is a standalone mathematical foundation only; formal STEP 09 requires integrated STEP 08 forecasts, API endpoints, and approval workflow |
| **A01 & A02** | **PARTIAL** | Unchanged (synthetic Gold + API + UI PASS; real data rights & production IdP pending) |
| **SEC-01 Supply-Chain Assurance** | **FAIL** (`SEC-01: PARTIAL`) | Unchanged `0 CRITICAL / 24 HIGH / 16 distinct` upstream-blocked JVM JAR CVEs in Spark/API; `0` CVEs in `stokora-web:ui01-s1`; `0` new dependencies added by DECISION-01 |
| **STEP 08 Entry Gate** | **BLOCKED** | Remains blocked pending owner security/adoption governance |

---

## 2. Implemented Deliverables

- **Mathematical Formulation & Contract:** [`docs/optimization/DECISION_MODEL.md`](../../docs/optimization/DECISION_MODEL.md)
- **Standalone Optimization Package (zero Spark/MLlib imports):**
  - `services/decision/__init__.py`
  - `services/decision/models.py`: typed `ForecastInputRecord` (MLlib-independent STEP 08 boundary), `ProductReplenishmentInput`, `OptimizationScenario`, `ProductRecommendation`, `OptimizationResult`, `SolverStatus` (`OPTIMAL`, `FEASIBLE`, `INFEASIBLE`, `TIME_LIMIT`, `INVALID_INPUT`, `UNAVAILABLE`), and exact integer minor-unit monetary converters (`to_minor_units`, `minor_to_str`, rejecting binary floats).
  - `services/decision/solver.py`: HiGHS MILP formulation (`solve_replenishment`), bounded concurrency semaphore (`4`), exact integer budget cap + post-solve integer reconciliation, MOQ & order-multiple coupling, lead-time horizon eligibility, anti-overstock upper bound, deterministic lexicographical tie-breaking, and mandatory `approval_status = "pending_human_approval"`.
  - `services/decision/fixtures.py`: controlled synthetic forecast fixture generator (`controlled_fixture:d01-sim-v1`) and DATA-01 CSV loader (never touching `sim_demand_ground_truth.csv` or future observed sales).
- **Automated Verification Suite:** `tests/integration/decision/test_decision01_solver.py` (`24/24 PASS`).
- **Performance Baseline:** [`reports/performance/DECISION_01_BASELINE.md`](../performance/DECISION_01_BASELINE.md).

---

## 3. Verification Summary (`24/24 PASS`)

| Category | Checks | Result | Key Evidence |
| :--- | :---: | :---: | :--- |
| Exhaustive brute-force oracles | `6/6` | **PASS** | Exact match on limited budget (`180.00/195.00 MAD`, `SKU_D` blocked by `lead_time 10d > 7d`), zero budget (`OPTIMAL` with `0` units), sufficient budget (`330.00 MAD`, zero excess), centime boundary (`0.30` → 2 units vs `0.29` → 1 unit), deterministic tie-break, sufficient inventory & expected receipts |
| Negative controls & isolation | `9/9` | **PASS** | Missing cost (`UNAVAILABLE`), missing inventory (`UNAVAILABLE`), binary float cost (`INVALID_INPUT`), negative inventory (`INVALID_INPUT`), currency mismatch `EUR != MAD` (`INVALID_INPUT`), cross-tenant product (`INVALID_INPUT`), future `available_at` leakage (`INVALID_INPUT`), mandatory floor > budget (`INFEASIBLE`), `time_limit_s=1e-6` (`TIME_LIMIT`, never `OPTIMAL`) |
| DATA-01 controlled scenarios | `4/4` | **PASS** | `business_demo_s42` & `seasonal_ml_s42` (`BUDGET_CONSTRAINED` & `BUDGET_FEASIBLE`): all `OPTIMAL` in `2.07–2.42 ms`, exact budget & MOQ/multiple compliance, `pending_human_approval` |
| Scale benchmarks (`N=30..1000`) | `5/5` | **PASS** | `N=30` `22.0 ms` (`OPTIMAL`), `N=80` `63.7 ms` (`OPTIMAL`), `N=200` `114.9 ms` (`OPTIMAL`), `N=500` `5.01 s` (`TIME_LIMIT`, gap `0.0078%`), `N=1000` `5.02 s` (`TIME_LIMIT`, budget respected) |

---

## 4. Regressions, Security & Environment Safety

- **Zero New Dependencies / Zero Image Rebuild Needed:** Reuses existing hash-locked `scipy==1.15.3` inside `stokora-api:api01-s1` (`0 CRITICAL / 24 HIGH / 16 distinct`).
- **Relevant Regressions:** `tests/data/test_business_contracts.py` (`3/3 PASS`), `tests/data/test_step02.py` (`18/18 PASS`), `tests/ops/test_cdc_health.py` (`15/15 PASS`), frozen STEP 07 4-hash parity unchanged.
- **Protected Historical Volume Hashes:** `74/74` OK (`32` bronze + `42` stream).
- **Canonical `stokora-local`:** Untouched (4 `Exited (0)` containers on `stokora:local`).
- **Gitleaks `v8.30.1`:** `0` leaks on `7fd0c11..HEAD` and tracked/untracked source files.
- **No public optimization API endpoint, no frontend D01 enablement, no commit/push/canonical adoption performed.**
