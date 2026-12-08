# STOKORA — Pre-STEP 08 Final Qualification & Readiness Report

**Date:** 2026-12-08
**Implementation Agent:** Gemini 4
**Branch:** `gemini/pre-step08-final` (uncommitted, branched from SCALE-02 local commit `3d5d30c0c0ab922b514325422c0efff12b6de308` on `gemini/scale02`)
**Qualified Candidate Stack:**
- PostgreSQL: `stokora-postgres:sec01-cycle05-f1` (`sha256:25ab9d9a690aa8c5d2a2d7e026670d459cf597543291ea47f33ede0e96f444fd`, `0C / 0H`)
- Kafka: `stokora-kafka:sec01-cycle05-f1` (`sha256:7c92d732ce792590c231d92cbbc7ac0144654df1de6742742c3ea220a0bda5c8`, `0C / 0H`)
- Connect: `stokora-connect:sec01-cycle05-f1` (`sha256:475280119df2b98962d4bf8ffcad37cca0f4a4664673dc657c875fd1cdd95344`, `0C / 0H`)
- Spark: `stokora-spark:scale02-s1` (`sha256:90ef152d32a7e7457dd8bdb4b24e868f1b48d40690280e25e61cf1563382a438`, `0C / 24H / 16 distinct`)
**Canonical Runtime:** `stokora-local` untouched on `stokora:local` (`b135920112d9`).

---

## 1. Executive Gate Verdicts

| Gate / Workstream | Verdict | Evidence Basis |
|---|---|---|
| STEPS 01–07 Functional Scope (Synthetic) | **PASS** (`7/7`) | Retained + fresh `stokora-scale02-s1` 15-phase suite (`15/15 rc=0`), 18/18 contracts, frozen STEP 07 4-hash parity. |
| SCALE-01 & SCALE-02 Scalability & Storage | **PASS** | Local commits `eb59ff7` (SCALE-01) & `3d5d30c` (SCALE-02); incremental Gold (`2.15×` at 500k rows / `0.1%` delta), bit-for-bit oracle parity, Delta `OPTIMIZE` (`20 → 1` active files on `1.96M` rows). |
| Targeted CDC Performance & Thread-Pool Verification | **PASS** (fresh) | `diag_threads.py 20000` on `scale02-s1`: `21` bounded batches (`20,028` rows), `72.1 s` (incl. cold Spark start), peak **`346 / 512` PIDs**, **`337` JVM threads**, all 3 SQL thread pools capped strictly at **`16`**. |
| Remaining Security Remediation Investigation | **PARTIAL / BLOCKED upstream** (fresh) | Authoritative upstream check (2026-12-08) confirms no supported Spark 4.0.x / Hadoop 3.4.x / Parquet 1.15.x patch clears the 16 distinct HIGH CVEs without an unsupported split-version swap or Spark 4.1+/Delta 4.1+ migration. |
| Business Data Contracts (A01–D01) & Synthetic Spec | **PASS** (fresh) | Authored [contracts/business_kpis.md](../../contracts/business_kpis.md), [docs/data/SYNTHETIC_DATASET_SPEC.md](../../docs/data/SYNTHETIC_DATASET_SPEC.md), and [tests/data/test_business_contracts.py](../../tests/data/test_business_contracts.py) (`3/3 PASS`). |
| SEC-01 Security Gate | **PARTIAL** (unchanged) | `0 CRITICAL / 24 HIGH / 16 distinct` (`0` OS HIGH across all 4 candidate images; `552` SBOM components; scanner integrity `PASS`). |
| Supply-Chain Assurance | **FAIL** (unchanged) | 24 upstream-blocked JVM HIGH occurrences remain; zero exceptions granted. |
| **STEP 08 Entry Gate** | **BLOCKED** (unchanged) | Blocked on SEC-01 supply-chain clearance, owner canonical runtime adoption + TLS CA rotation, and M5 data rights / synthetic-spec authorization. |

---

## 2. Targeted CDC Performance Verification (Fresh)

Executed via `diag_threads.py` (`docs/evidence/pre-step08-final/cdc-perf/diag-20k.log`) on disposable `stokora-c04rdiag` using Cycle 05 `f1` PG/Kafka/Connect + `stokora-spark:scale02-s1` (`sha256:90ef152d…`):

| Metric | Fresh Measurement (`scale02-s1`) | Reference (`Cycle 05 f1` / `SCALE-02 backlog`) | Status |
|---|---|---|---|
| Workload | `20,028` Kafka records (`28` snapshot + `20,000` backlog) | `20,000` backlog | Matched |
| Micro-batches (`maxOffsetsPerTrigger=1000`) | `21` committed (`0..20`), `rc=0` | `20` drain batches (`0..21`), `rc=0` | PASS |
| Cold-start `consume_cdc --once` drain duration | `72.1 s` (`277.8 rows/s`, incl. cold Spark start) | `60.4 s` (`f1`) / `67.4 s` (`scale02-s1` warm) | PASS (within 2-CPU throttling variance) |
| Peak container PIDs (limit `512`) | **`346 / 512`** (`67.6%`, `166` PIDs headroom) | `348 / 512` (`f1`) | PASS |
| Peak JVM threads | **`337`** | `339` (`f1`) / `346` (`Cycle 04 s2`) | PASS |
| `broadcastExchange` / `shuffleExchange` / `resultQueryStage` thread pools | **`16` / `16` / `16`** | `16` / `16` / `16` | PASS |

---

## 3. Remaining Security Remediation Investigation (Fresh, 2026-12-08)

Outstanding inventory across all 4 candidate images (`0 CRITICAL / 24 HIGH / 16 distinct CVEs`, `0 OS HIGH`):
- `hadoop-client-runtime-3.4.3.jar`: `13` HIGH occurrences.
- `parquet-jackson-1.15.2.jar`: `8` HIGH occurrences.
- `spark-core_2.13-4.0.5.jar`: `2` HIGH occurrences.
- `spark-network-common_2.13-4.0.5.jar`: `1` HIGH occurrence.

**Authoritative upstream assessment (2026-12-08):**
- **Hadoop 3.4.x:** `3.4.3` remains the latest 3.4 release (no `3.4.4`). `3.5.0` (released 2026-04-02) was already probed in Cycle 03 and does not clear the Spark/Parquet shaded CVEs on Spark 4.0.5.
- **Parquet:** `parquet-jackson 1.17.1` exists on Maven Central, but swapping a single shaded Parquet module against Spark `4.0.5`'s bundled `parquet-hadoop`/`parquet-column 1.15.2` is an unsupported split-version combination.
- **Apache Spark / Delta Lake:** No `4.0.6` release clears the 3 Spark 4.0.5 HIGH occurrences; Delta `4.1.x` supports Spark `4.1.x`, but Cycle 03 already found Spark `4.1.2` introduced a new CRITICAL.
- **Decision:** Preserve exact `0C / 24H / 16 distinct` blocker register; do not repeat rejected swaps; do not grant security exceptions or weaken the zero-HIGH gate.

---

## 4. Business Data Contracts & Synthetic Dataset Specification (Fresh)

- **[contracts/business_kpis.md](../../contracts/business_kpis.md):** Formal data contracts for **A01, A02, P01, P02, and D01** preserving all 5 verbatim French business questions, mandatory `tenant_id`/`site_id`/`snapshot_id`/`is_simulated` scoping, explicit separation of `unit_acquisition_cost` vs `sell_price`, `status="unavailable"` rule for missing inputs, `"association observée"` non-causal labeling for A02, and `pending_human_approval` / `purchase_order_approved` human-in-the-loop enforcement for D01.
- **[docs/data/SYNTHETIC_DATASET_SPEC.md](../../docs/data/SYNTHETIC_DATASET_SPEC.md):** Deterministic `sim-spec-v1` specification covering `730 days` (2 full annual cycles for P02), strict `is_simulated = true` boundary distinct from real M5, `available_at` point-in-time timestamps, and 6 synthetic tables (`sim_sales_daily`, `sim_calendar_events`, `sim_product_catalog`, `sim_inventory_daily`, `sim_supplier_constraints`, `sim_budget_scenarios`).
- **[tests/data/test_business_contracts.py](../../tests/data/test_business_contracts.py):** Automated verification (`3/3 PASS` in `0.008 s`).
- All 5 business requirement implementation statuses remain honestly unchanged: `A01 PARTIAL`, `A02 PARTIAL`, `P01 PARTIAL`, `P02 PLANNED`, `D01 PLANNED`.

---

## 5. Final Entry-Gate Verification Summary

| Check | Verdict | Evidence |
|---|---|---|
| `test_business_contracts.py` (5 verbatim French questions + invariants + synthetic spec) | **PASS** (`3/3`, fresh) | `Ran 3 tests in 0.008s — OK` |
| Targeted 20k CDC throughput & PID/thread profiling (`diag_threads.py`) | **PASS** (fresh) | `diag-20k.log`: `rc=0`, `346/512` PIDs, `337` JVM threads, `16/16/16` caps |
| SCALE-02 15-phase suite & frozen STEP 07 4-hash parity (`stokora-spark:scale02-s1`) | **PASS** (retained from commit `3d5d30c`, same image `sha256:90ef152d…`) | `15/15 rc=0`; all 4 SHA-256 hashes exact |
| Offline Trivy 0.77.0 scan on `stokora-spark:scale02-s1` (`sha256:90ef152d…`) | **PASS** integrity / **FAIL** zero-HIGH (retained from `3d5d30c`, DB 2026-12-07 within 72 h) | `0C / 24H / 16 distinct`, `552` SBOM |
| Protected historical volume hashes (`sha256sum -c`) | **PASS** (`74/74`, fresh) | `32/32` Bronze + `42/42` Stream intact |
| Gitleaks `v8.30.1` (worktree, history `7fd0c11..gemini/pre-step08-final`, evidence) | **PASS** (`0` leaks, fresh) | Verified post-doc updates |
| Compose validation & canonical `stokora-local` | **PASS** (fresh) | `COMPOSE_RC=0`; 4 canonical containers untouched on `stokora:local` |
| Future UI/UX & GSAP requirements | **PASS** (preserved) | Intact in `AGENTS.md`; no frontend built |

---

## 6. Owner Decisions Required to Unblock STEP 08

1. Authorize local commit of `gemini/pre-step08-final` (and any GitHub push).
2. Decide on canonical `stokora-local` adoption of the UBI 10 candidate stack (`f1` PG/Kafka/Connect + `scale02-s1` Spark) + TLS CA rotation (`docs/runbooks/POSTGRES_TRIXIE_MIGRATION.md`, `docs/runbooks/TLS_CA_ROTATION.md`).
3. Decide on SEC-01 supply-chain gate: wait for an aligned upstream Spark/Hadoop/Parquet release clearing the 16 distinct JVM HIGH CVEs, or establish a formal owner-signed security policy before STEP 08.
4. Authorize either real M5 data acquisition rights or implementation of the `sim-spec-v1` synthetic generator ([SYNTHETIC_DATASET_SPEC.md](../../docs/data/SYNTHETIC_DATASET_SPEC.md)) for STEP 08+ MLlib training.
