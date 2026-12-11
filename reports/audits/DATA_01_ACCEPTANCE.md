# DATA-01 Acceptance Audit — Synthetic Business Dataset Implementation & Qualification

**Milestone:** DATA-01 (Separate Synthetic Business Dataset Implementation & Qualification)
**Date:** 2026-12-08
**Implementation Agent:** Gemini 4
**Branch:** `gemini/data01` (uncommitted, branched from PRE-STEP 08 local commit `93d95c7576bd9be5bc3cf683da3ca229659178f8` on `gemini/pre-step08-final`)
**Candidate Spark Image:** `stokora-spark:data01-s1` (`sha256:a8ca8ae13e5e68fbf8dd9f7c5796453ff5f8aa77d37afe8395d6ace78d620ff4`, `1,822,991,136` bytes)
**Data Dictionary:** [DATA_01_DICTIONARY.md](../../docs/data/DATA_01_DICTIONARY.md) · **Specification:** [SYNTHETIC_DATASET_SPEC.md](../../docs/data/SYNTHETIC_DATASET_SPEC.md) · **KPI Contracts:** [business_kpis.md](../../contracts/business_kpis.md)

---

## 1. Executive Verdicts

| Gate / Scope | Verdict | Notes |
|---|---|---|
| PRE-STEP 08 Local Commit Preservation | **PASS** | Committed locally at `93d95c7576bd9be5bc3cf683da3ca229659178f8` (`gemini/pre-step08-final`, owner author, no AI co-author, not pushed). |
| Deterministic Generator & 4 Named Profiles | **PASS** | `pipelines/generators/business_dataset.py` (`sim-spec-v1.0`): `ci_small` (120d), `business_demo` (730d), `seasonal_ml` (1,096d / 3 cycles), `scale_rep` (1,096d / 350k rows); bit-for-bit reproducible SHA-256 manifests. |
| Inventory Conservation, Cost Separation & Tenant Isolation | **PASS** | 100% of rows satisfy `closing == opening + receipts + adjustments - fulfilled`, `closing >= 0`, `0 < unit_acquisition_cost < sell_price`, overlapping SKUs across `SIM_A`/`SIM_B` isolated with distinct demand & costs. |
| Temporal Leakage & Negative Controls | **PASS** | Perturbing future rows leaves `available_at <= origin_ts` features bit-for-bit unchanged; `sim_demand_ground_truth` excluded from observable Bronze; manifest tamper fails closed; `3/3` malformed records quarantined in `sim_bronze_quarantine`. |
| Batch Delta Bronze Ingestion & Idempotency | **PASS** | `pipelines/batch/import_business_sim.py`: `business_demo` (`10.38 s`, `576.5 KiB` Delta) & `seasonal_ml` (`10.05 s`, `784.1 KiB` Delta, `17,575` rows/s), `0` unexpected quarantine, 2nd run skips all 7 observable tables (`0.26–0.38 s`), peak memory `1,509.9 MiB`. |
| Business Data Readiness (A01–D01 Oracles) | **PASS** (data readiness only) | Independent deterministic oracles verify A01, A02, P01, P02 (3 full cycles), and D01 (feasible/constrained/infeasible budgets, `pending_human_approval`) inputs. Business requirements themselves remain `PARTIAL/PLANNED` until BI/ML/optimization implementations exist. |
| Frozen STEP 07 4-Hash Parity & Existing Regressions | **PASS** | `stokora-spark:data01-s1`: all 4 STEP 07 SHA-256 hashes exact (`FROZEN_EXIT=0`), `18/18` STEP 02 contracts, `3/3` business contracts, `15/15` CDC health tests. |
| Security Gate (SEC-01) & Supply-Chain | **PARTIAL / FAIL** (unchanged) | Offline Trivy 0.77.0 on `data01-s1`: `PASS` integrity at `0 CRITICAL / 24 HIGH / 16 distinct` (`0` new CVEs, `0` OS HIGH, `552` SBOM). |
| **DATA-01 Milestone Verdict** | **PASS** | All generated artifacts, quality checks, negative controls, Bronze ingestion, and regressions verified. |
| **STEP 08 Eligibility** | **BLOCKED** (unchanged) | Blocked on SEC-01 supply-chain clearance and owner runtime adoption / data-source decisions. |

---

## 2. Generated Dataset Profiles & Storage Measurements (Fresh, Seed `42`)

| Profile | Days | Date Range | Daily Sales / Inv / Truth Rows (each) | Total CSV Bytes | Delta Bronze Bytes (7 observable tables) | Gen (`s`) | Ingest (`s`) | Idempotent Skip (`s`) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| `ci_small` | 120 | `2024-01-01..2024-04-29` | 2,880 | 1,012,002 B | 124,752 B (49 files) | 0.050 s | 28.513 s (cold) | 1.064 s |
| `business_demo` | 730 | `2024-01-01..2025-12-30` | 58,400 | 21,016,276 B | 576,520 B (53 files) | 1.231 s | 10.379 s | 0.379 s |
| `seasonal_ml` | 1,096 | `2023-01-01..2025-12-31` | 87,680 | 31,014,873 B | 784,102 B (53 files) | 3.558 s | 10.048 s | 0.257 s |

- Supporting table row counts (`business_demo` / `seasonal_ml`): `sim_sites=4`, `sim_product_catalog=40`, `sim_calendar_events=730 / 1,096`, `sim_supplier_constraints=80`, `sim_budget_scenarios=12` (`feasible`, `constrained`, `infeasible` × 2 tenants × 2 sites).
- Materialized local artifacts: `${USERPROFILE}\Documents\STOKORA\docs\evidence\data-01\datasets\business_demo_s42` and `seasonal_ml_s42` (excluded from Git).
- Streaming path note: CDC streaming (`PostgreSQL → Debezium → Kafka → Spark Structured Streaming → Bronze`) remains qualified on the existing `sales_events` operational schema (SCALE-02 / Pre-STEP 08); no unsupported synthetic CDC adapter was fabricated.

---

## 3. Verification Matrix (Fresh on `stokora-spark:data01-s1` `sha256:a8ca8ae1…`)

| Check | Result | Evidence |
|---|---|---|
| `tests/data/test_data01_business_dataset.py` | **PASS** (`3/3`, `8.801 s`) | Reproducibility, FK, conservation, cost separation, isolation, leakage, A01–D01 oracles |
| `tests/integration/lambda/test_data01_bronze_ingestion.py` | **PASS** (`EXIT=0`) | `docs/evidence/data-01/test-data01-bronze-ingestion.log` (`1,509.9 MiB` peak, `3/3` quarantine, tamper fail-closed) |
| `tests/data/test_step02.py` & `test_business_contracts.py` & `test_cdc_health.py` | **PASS** (`18/18`, `3/3`, `15/15`) | Fresh on `data01-s1` / repo checkout |
| Frozen STEP 07 4-hash parity (`qualify_r5.py frozen`) | **PASS** (`4/4` exact, `FROZEN_EXIT=0`) | `docs/evidence/data-01/frozen-data01.log` |
| Offline Trivy 0.77.0 + `verify_scan.py` (2026-12-07 DB) | **PASS** integrity / **FAIL** zero-HIGH | `data01-s1 PASS C 0 H 24 distinct 16 sbom 552` |
| Protected historical hashes (`sha256sum -c`) | **PASS** (`74/74`) | `32/32` Bronze + `42/42` Stream intact |
| Gitleaks `v8.30.1` (worktree, history, evidence) | **PASS** (`0` leaks) | Verified post-doc updates |
| Compose config & canonical `stokora-local` | **PASS** | `COMPOSE_RC=0`; 4 canonical containers untouched on `stokora:local` |
