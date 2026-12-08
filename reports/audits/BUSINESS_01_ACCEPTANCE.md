# BUSINESS-01 Acceptance Audit — Silver/Gold Business Integration & Analytical Intelligence

**Milestone:** BUSINESS-01 (Silver/Gold Business Integration and Analytical Intelligence for A01 & A02)
**Date:** 2026-12-08
**Implementation Agent:** Gemini 4
**Branch:** `gemini/business01` (uncommitted, branched from DATA-01 local commit `e48d5d691cacf0144aa26601f9ae7f0a82ac7c1f` on `gemini/data01`)
**Candidate Spark Image:** `stokora-spark:business01-s1` (`sha256:c200506f520590612e64661b6b20aeb8bb9d55de9b4a9431cc544c3373148cb5`, `1,823,073,935` bytes)
**Baseline:** [BUSINESS_01_BASELINE.md](../performance/BUSINESS_01_BASELINE.md) · **KPI Dictionary:** [BUSINESS_KPI_DICTIONARY.md](../../docs/data/BUSINESS_KPI_DICTIONARY.md)

---

## 1. Executive Verdicts

| Gate / Requirement | Verdict | Scope & Justification |
|---|---|---|
| DATA-01 Local Commit Preservation | **PASS** | Committed locally at `e48d5d691cacf0144aa26601f9ae7f0a82ac7c1f` (`gemini/data01`, owner author, no AI co-author, not pushed). |
| Silver Business Integration (`pipelines/silver/business.py`) | **PASS** | All 7 observable tables integrated with Decimal(22,6) prices/costs/budgets, tenant-scoped FK checks, missing-observation preservation (`NULL`, never `0`), exact conservation, deduplication, and `silver_business_quarantine`. `sim_demand_ground_truth` strictly excluded. |
| Gold A01 & A02 Marts & Authorized Reader (`pipelines/gold/business_marts.py`) | **PASS** | 6 Gold KPI marts published atomically behind `business_snapshot_manifest` (`snapshot_id` + `published_at` attempt barrier), authorized `business_view()` reader, incremental fact-append recomputation + automatic `full_rebuild` fallback on dimension/calendar changes. |
| Independent KPI Oracles & Authorization Isolation | **PASS** | All 9 edge-case SKUs match independent hand-computed Python math; zero-denominator returns `NULL` + `unavailable_zero_denominator`; cross-tenant & dataset-mismatch denied (`PermissionError`); orphan FK quarantined; aborted pre-manifest crash leaves `0` visible rows. |
| **A01** (*ruptures / surstocks*) | **PARTIAL** (Analytical backend **PASS**; UI/API **PLANNED**) | Analytical Silver/Gold marts, KPI formulas (acquisition cost only), rankings, and authorized queries verified on synthetic data; FastAPI/Next.js dashboard and real commercial data remain future milestones. |
| **A02** (*saisons / jours fériés / événements*) | **PARTIAL** (Analytical backend **PASS**; UI/API **PLANNED**) | Analytical Silver/Gold marts, mutually exclusive event types (zero double-counting), `"association observée"` non-causal labeling, and seasonal rankings verified on simulated calendar; UI/API and real calendar data remain future milestones. |
| **BUSINESS-01 Milestone Verdict** | **PASS** | Full analytical backend for A01 & A02 implemented, independently verified, benchmarked, and regression-tested. |
| **SEC-01 / Supply-Chain** | **PARTIAL / FAIL** (unchanged) | Offline Trivy 0.77.0 on `business01-s1`: `0 CRITICAL / 24 HIGH / 16 distinct` (`0` new CVEs, `0` OS HIGH, `552` SBOM, scanner integrity `PASS`). |
| **STEP 08 Eligibility** | **BLOCKED** (unchanged) | Blocked on SEC-01 supply-chain clearance and owner runtime adoption / M5 or `sim-spec-v1` authorization. |

---

## 2. Sample Verified Analytical Outputs (`seasonal_ml`, `SIM_A`)

- **A01 Top Stockout-Impacted Products (`SIM_A` / `SIM_SITE_1`, `0.478 s`):**
  - Rank 1: `SKU_020` (`stockout_rate = 7.21%`, `overstock_rate = 1.73%`, `immobilized_value_overstock = 548.49 MAD`).
  - Rank 2: `SKU_015` (`stockout_rate = 5.84%`, `overstock_rate = 0.36%`, `immobilized_value_overstock = 36.09 MAD`).
  - Rank 3: `SKU_011` (`stockout_rate = 4.38%`, `overstock_rate = 0.00%`, `immobilized_value_overstock = 0.00 MAD`).
- **A02 Commercial-Event Association (`SIM_A`, `CAT_HOME`, `0.292 s`, labeled `"association observée"`):**
  - `PROMO_SPRING` (`30` days): `+40.42%` / `+55.40%` observed uplift vs `REGULAR_DAY` (`979` days) across `SIM_SITE_1`/`SIM_SITE_2`.
  - `PROMO_BACK_TO_SCHOOL` (`42` days): `+41.88%` / `+51.23%` observed uplift.

---

## 3. Verification Matrix (Fresh on `stokora-spark:business01-s1` `sha256:c200506f…`)

| Check | Result | Evidence |
|---|---|---|
| `tests/integration/lambda/test_business01_marts.py` | **PASS** (`EXIT=0`) | `docs/evidence/business-01/test-business01-marts.log` (`1,769.4 MiB` peak) |
| `tests/data/test_step02.py` & `tests/ops/test_cdc_health.py` | **PASS** (`18/18`, `15/15`) | Fresh on `stokora-spark:business01-s1` |
| Frozen STEP 07 4-hash parity (`qualify_r5.py frozen`) | **PASS** (`4/4` exact, `FROZEN_BIZ_EXIT=0`) | `docs/evidence/business-01/frozen-business01.log` |
| Offline Trivy 0.77.0 + `verify_scan.py` (2026-12-07 DB) | **PASS** integrity / **FAIL** zero-HIGH | `business01-s1 PASS C 0 H 24 distinct 16 sbom 552` |
| Protected historical hashes (`sha256sum -c`) | **PASS** (`74/74`) | `32/32` Bronze + `42/42` Stream intact |
| Gitleaks `v8.30.1` (worktree, history, evidence) | **PASS** (`0` leaks) | Verified post-doc updates |
| Compose config & canonical `stokora-local` | **PASS** | `COMPOSE_RC=0`; 4 canonical containers untouched on `stokora:local` |
