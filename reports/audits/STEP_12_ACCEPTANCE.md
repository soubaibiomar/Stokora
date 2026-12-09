# STOKORA — STEP 12 Acceptance Audit
## Final Integrated Qualification, Security Remediation & Academic Delivery

- **Milestone:** `STEP 12` (`gemini/step12`, branched from STEP 11 checkpoint commit `ccc6bc644062694fe48e051ff4a1654f3ed14320`)
- **Date:** `2026-12-09`
- **Overall Governance Posture (UNCHANGED):**
  - `SEC-01`: `PARTIAL`
  - `Supply-chain assurance`: `FAIL`
  - `Canonical deployment eligibility`: `BLOCKED`
  - `Production release eligibility`: `BLOCKED`
  - `Zero-CRITICAL / Zero-HIGH canonical & production policy`: **MAINTAINED (zero waivers, zero suppression)**

## Substep Verdicts

| Substep | Scope | Verdict | Rationale |
|---|---|---|---|
| **STEP 12A** | Targeted supply-chain remediation (Prometheus `v3.16.0`, Grafana `13.4.0`, Airflow `slim-3.4.0`, Superset `6.1.0`) | **PARTIAL (Remediation Measured; All 4 Remain Security-BLOCKED)** | Dramatic CVE reductions (`Prometheus`: `4C/108H -> 0C/2H`, `Grafana`: `9C/143H -> 0C/9H`, `Airflow`: `30C/445H -> 6C/460H`, `Superset`: `32C/1896H -> 21C/876H`), but none reached `0C/0H`. Zero waivers granted; affected images were NOT executed. |
| **STEP 12B** | Complete operational functionality (Airflow real module hooks, Superset SQL chart definitions, Grafana 30/30 panel metric audit) | **PARTIAL (Code & Static Verification PASS; Blocked Images Not Re-run)** | Airflow DAGs upgraded with explicit `executed` vs `verified_only` execution modes; 4 Superset JSON exports enriched with real SQL charts; all 30 Grafana panels verified against `services/api/metrics.py`. |
| **STEP 12C** | Unified isolated Docker deployment (`infra/compose/step12-demo.yml` + `scripts/stokora-demo.ps1`) | **PASS (Eligible Isolated Core; Blocked Optional Profiles Separated)** | `validate` + `start` reached full dependency-aware readiness in `32.1s` (`878 MiB` total RAM); `stop` cleanly removed disposable resources while keeping `stokora-local` untouched. |
| **STEP 12D** | Complete business (A01, A02, P01, P02, D01), ML, decision & authenticated Chrome browser qualification | **PASS (Eligible Isolated Core)** | Auth config defect fixed (`STOKORA_DEMO_AUTH_ENABLED: "true"`, `STOKORA_API_INTERNAL_URL: http://demo-api:8000`, `sites`/`datasets` fields). Live Chrome verified: unauth redirect (`/connexion`), invalid login `401`, analyst/approver login `200`, all 6 BFF routes `200`, CSRF `403`, analyst approve `403`, approver approve `200`, browser rejection `200`, stale `409`, duplicate `409`, shared-budget `409`, cross-tenant `403`, audit `200`, logout redirect, 13 authenticated screenshots (`360, 390, 768, 1024, 1440, 1920` px, `0` overflow), actual reduced-motion (`0` stalled elements, `0` running animations). |
| **STEP 12E** | Regressions, fresh STEP 07 parity, performance (`N=30`), failure recovery, backup/restore & `74/74` hashes | **PASS** | Fresh STEP 07 parity exact metrics (`Naive 0.86125`, `Seasonal Naive 0.03000`, `Moving Avg 0.73806`); `36/36` unit/contract/CDC; `20/20` DECISION-01; `N=30` latency (`overview p95=12.64ms`, `optimize p95=732.27ms`); API restart recovery `13.56s`; PostgreSQL `pg_dump`/`pg_restore` `decisions=32/32`, `audit=34/34`; `74/74` protected hashes MATCH; `0` Gitleaks leaks on STEP 12 paths. |
| **STEP 12F** | Academic EMSI French technical dossier, 16 editable `.mmd` diagrams, runbooks & demo guide | **PASS** | All required deliverables, 16 Mermaid `.mmd` diagrams, and updated governance matrices produced with honest evidence separation. |
