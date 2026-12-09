# STOKORA — Final Acceptance Classification

> **No single completion percentage is reported.** Each gate below is evaluated independently from inspectable local execution evidence.

| Gate | Verdict | Evidence Basis |
|---|---|---|
| **Functional Implementation (A01, A02, P01, P02, D01)** | **PASS** | All five approved French business questions are implemented end-to-end across synthetic data (`DATA-01`), Silver/Gold marts (`BUSINESS-01`), Spark MLlib + MLflow (`STEP 08`), HiGHS MILP + transactional PostgreSQL approval/audit (`STEP 09`), FastAPI (`API-01`/`STEP 09C`/`11C`), and Next.js + GSAP (`UI-01`/`STEP 10`). |
| **Synthetic Academic Demonstration (Eligible Core)** | **PASS** | Reproducible isolated stack (`infra/compose/step12-demo.yml`, `scripts/stokora-demo.ps1`) passes fail-closed startup auth validation & blocked-profile negative controls (`airflow`/`prometheus` refused), starts in `26–32s` (`878 MiB` RAM), passes full authenticated Chrome end-to-end QA across all 5 business objectives (A01, A02, P01, P02, D01) with 13 authenticated screenshots, 6 responsive viewports (`360–1920` px), and actual reduced-motion verification. |
| **Complete Integrated Runtime Qualification (incl. Airflow/Superset/Prometheus/Grafana)** | **BLOCKED / PARTIAL** | Cannot pass while upstream Prometheus (`0C/2H`), Grafana (`0C/9H`), Airflow (`6C/460H`), and Superset (`21C/876H`) remain blocked under the zero-CRITICAL/zero-HIGH policy. |
| **Visual Conformity & Owner Visual Approval** | **NOT VERIFIED** | Five original external visual references (Inventa, Lavender, Master Minds, Orbix, Maglo) were unavailable for side-by-side comparison. Functional UI and 6-viewport responsive layout are verified. |
| **Performance Qualification (16 GiB Host Synthetic Scope)** | **PASS** | `N=30` measured API `p95` latencies (`health 10.17ms`, `overview 12.64ms`, `forecasts 9.37ms`, `optimize 732.27ms`); cold start `32.1s`; API restart recovery `13.56s`; STEP 07 parity `cold 13.42s / warm 1.55s`. |
| **Security Qualification (`SEC-01` & Supply-Chain)** | **PARTIAL / FAIL** | Application security controls (JWT, ABAC/RBAC, tenant isolation, PostgreSQL RLS, read-only containers, zero secrets) PASS; supply-chain scanning FAILS due to upstream CVEs (24 existing Spark JVM HIGH + upstream Airflow/Superset/Grafana/Prometheus CVEs). |
| **Canonical Deployment Eligibility** | **BLOCKED** | Blocked by `SEC-01: PARTIAL` and `Supply-chain assurance: FAIL`. Canonical `stokora-local` remains untouched. |
| **Production Release Eligibility** | **BLOCKED** | Blocked by zero-CRITICAL/zero-HIGH policy, synthetic-only dataset scope, and unverified external production gates (IdP, off-host DR, real M5/commercial data rights). |

---

## Final Delivery Verification Addendum (`2026-12-09`)
- **Fail-Closed PostgreSQL Backup/Restore Content Parity (`psql -v ON_ERROR_STOP=1`, non-empty canonical digests):**
  - `step09.decisions` (`2/2` rows, `457` B): `orig == restored == sha256:6952167ea7e7201f77b15157e2f86c6b6a3b2f0f0eb9973704419a11e037adc1`
  - `step09.decision_audit_log` (`4/4` rows, `889` B): `orig == restored == sha256:466e43a187a04cc2d59d595e93c6da7b4a437b6aaddf0729345b5fcc24c631e1`
  - `step09.budget_allocations` (`2/2` rows, `107` B): `orig == restored == sha256:09100c5905e6d35f9092c7e7ee1e5871d1dfacfa1982a9c24c6546caa634fc07`
  - Off-host DR remains `NOT TESTED`; no RPO/RTO SLA claimed.
- **STEP 07 Parity Clarification:**
  - **Logical Data Parity (excluding `run_id`):** **PASS** — `34,452/34,452` rows (`features 783`, `forecasts 16,443`, `labels 783`, `coverage 16,443`) verified bit-for-bit identical against the archived `ce12a62d…` reference.
  - **Exact Artifact Hash Parity (including `run_id`):** **DIFFERED** (`fresh run_id=4dd620c8…` vs `archived run_id=ce12a62d…` due to Windows CRLF bytes on `pipelines/ml/run_baselines.py`). Original reference hashes (`features: 9c25b92a…`, `forecasts: 3ed2d8ba…`, `labels: 31fa84e3…`, `coverage: c8f57cbd…`) are preserved untouched in the archived volume.
- **Test Layer Coverage Reconciliation (No Over-Claiming):**
  - **Real Chrome UI Navigation & Rendering:** Unauthenticated `/connexion` redirect, all 10 authenticated French pages rendered & screenshotted (`13` PNGs), 6 responsive viewports (`360–1920` px, `0` overflow), actual `prefers-reduced-motion: reduce` (`0` stalled elements, `0` running animations), post-logout redirect.
  - **Browser-Context BFF API Calls (`fetch` inside Chrome with HttpOnly + `x-stokora-csrf` cookies):** Invalid login `401`, analyst/approver login `200`, A01/A02/P01/P02 BFF `200`, CSRF rejection `403`, D01 scenario/optimize `201/201`, analyst approve `403`, approver approve `200`, rejection `200`, stale `409`, duplicate `409`, shared-budget `409`, audit `200`, cross-tenant `403`.
  - **Integration & Unit Tests:** `36/36` unit/contract/CDC, `20/20` `test_decision01_solver.py`, `6/6` `test_step09ab_forecast_and_solver.py` (incomplete horizon, stale snapshot, censoring eligibility, P02 model disagreement), STEP 11 Airflow `2025-12-28` missing calendar.
- **Mermaid Rendering (`mermaid@11` via headless Chrome):** **`18/18` PASS** (fixed semicolon syntax error in `step12_decision_approval_sequence.mmd`; all 18 SVGs saved in `docs/evidence/step-12-final/diagrams_svg/`).
