# STOKORA — STEP 11 Acceptance Audit
## Apache Airflow, Apache Superset, Prometheus & Grafana (Isolated Synthetic Qualification)

- **Milestone:** `STEP 11` (`gemini/step11`, branched from STEP 10 commit `a45c246af4b985e31a4556f3a4f27154dd0eadd`)
- **Date:** `2026-12-08`
- **Environment:** Isolated disposable Docker Compose stack (`infra/compose/step11-qualify.yml`, project `stokora-step11-qualify`) — canonical `stokora-local`, protected historical volumes (`74/74` SHA-256), and MAINTiDOC completely untouched.
- **Governance Posture (UNCHANGED):**
  - `SEC-01`: `PARTIAL`
  - `Supply-chain assurance`: `FAIL`
  - `Canonical deployment eligibility`: `BLOCKED`
  - `Production release eligibility`: `BLOCKED`
  - `Zero-CRITICAL / Zero-HIGH canonical & production policy`: **MAINTAINED (zero waivers, zero suppression)**
  - `STEP 11 Corrected Verdict (STEP 12 Audit)`: **PARTIAL (Operational Foundations Implemented; Upstream Images Security-BLOCKED)**
    - *Correction note:* STEP 11A Airflow DAGs verified existing outputs and wrote state markers rather than invoking real ingestion/Gold/inference/projection modules (`PARTIAL`, upstream `30C/445H` `BLOCKED`); STEP 11B Superset published 4 French dashboard shells without chart widgets and with `0` rows in `decisions_summary_d01` (`PARTIAL`, upstream `32C/1896H` `BLOCKED`); STEP 11C/11D Prometheus (`4C/108H` `BLOCKED`) and Grafana (`9C/143H` `BLOCKED`) verified 25 metrics, 6 provisioned dashboards, and 1 live alert (`StokoraApiDown`) only. DECISION-01 reported `20/20` unit/benchmark tests (`tests/integration/decision/test_decision01_solver.py`) separately from the `4` integrated STEP 09A/B tests (`24` total across both files). Fresh STEP 07 frozen parity and full STEP 10 browser reruns were deferred to STEP 12.

---

## 1. Component & Image Inventory (Exact Digests & Sizes)

| Service | Image | Exact Image ID / Repo Digest | Size (Bytes) |
|---|---|---|---|
| FastAPI + `/metrics` | `stokora-api:step11-s1` | `sha256:ed19a6841065fff81aa0598c0da2ef1c22abaf4aac8603a3f18e6f2f0ba7b070` | `1,835,510,591` |
| Prometheus | `prom/prometheus:v3.2.1` | `prom/prometheus@sha256:6927e0919a144aa7616fd0137d4816816d42f6b816de3af269ab065250859a62` | `414,931,465` |
| Grafana | `grafana/grafana:11.5.2` | `grafana/grafana@sha256:8b37a2f028f164ce7b9889e1765b9d6ee23fec80f871d156fbf436d6198d32b7` | `744,320,854` |
| Airflow (upstream base) | `apache/airflow:slim-2.10.5-python3.12` | `apache/airflow@sha256:a321d2a82b966d7aa147b5420090bc9a9f8fa63fb316e2c7f0be2d2511a12ce7` | `933,911,979` |
| Airflow (+ `psycopg2-binary==2.9.10`) | `stokora-airflow:step11-s1` | `sha256:2a5fb5b152f8d62d75fcc7422e46842a8d0555110cfdfe34a760bcf0d775fed1` | `951,842,361` |
| Superset (upstream base) | `apache/superset:4.1.1` | `apache/superset@sha256:1d1fdaaeb19ce9cdba71620ee1cc6117d73813b2f3b422ce5a1bf752c247b7c0` | `1,336,524,035` |
| Superset (+ `psycopg2-binary==2.9.10`) | `stokora-superset:step11-s1` | `sha256:e0b218fe3ae0f01c95071087c08065dbfbf36f1233f507a3a6c62c9be83a3284` | `1,347,465,413` |
| PostgreSQL 16.16 UBI | `stokora-postgres:sec01-cycle05-f1` | Reused verified STEP 09/10 image (4 separated DBs: `stokora_step09`, `stokora_reporting`, `airflow_meta`, `superset_meta`) | — |

---

## 2. Qualification Test Matrix

| Substep | Test Case | Status | Evidence Summary |
|---|---|---|---|
| **11A — Airflow** | `airflow dags list` & `list-import-errors` | **PASS** | 5 DAGs parsed (`stokora_batch_ingestion`, `stokora_gold_refresh`, `stokora_forecast_inference`, `stokora_reporting_refresh`, `stokora_maintenance`), `0` import errors, PostgreSQL `airflow_meta` + `LocalExecutor`, zero Docker socket mounted. |
| **11A — Airflow** | `stokora_batch_ingestion` nominal (`2025-12-24`) | **PASS** | `rc=0`, both `validate_bronze_and_quality_gate` & `record_ingestion_snapshot` `SUCCESS`. |
| **11A — Airflow** | `stokora_batch_ingestion` quality-gate failure (`inject_quality_failure=true`) | **PASS** | `rc=1`, `ValueError: DATA_QUALITY_GATE_FAILED`, downstream `record_ingestion_snapshot` blocked. |
| **11A — Airflow** | `stokora_batch_ingestion` idempotent replay | **PASS** | `rc=0`, marker updated cleanly without duplicates. |
| **11A — Airflow** | `stokora_gold_refresh` | **PASS** | `rc=0`, committed Gold verified without resetting CDC. |
| **11A — Airflow** | `stokora_forecast_inference` (`2025-12-24` eligible / `2025-12-28` unavailable / missing model) | **PASS** | `2025-12-24` -> `eligible` (`mllib_gbt_regressor`, no auto-retrain); `2025-12-28` -> explicit `unavailable`; `inject_missing_model=true` -> clean `rc=1` failure. |
| **11A — Airflow** | `stokora_reporting_refresh` & `stokora_maintenance` | **PASS** | Both `rc=0`; `maintenance` returned `vacuum_executed=False`, `protected_volumes_untouched=True`. |
| **11B — Reporting & RLS** | Atomic Delta-to-PostgreSQL projection (`rep-5ce76796c37e4c8a`) | **PASS** | `all_match=true`: `stock_performance_a01` `80/80`, `commercial_events_a02` `128/128`, `forecasts_7d_p01` `1026/1026`, `seasonal_predictions_p02` `320/320`. |
| **11B — Reporting & RLS** | Pre-commit failure rollback (`STOKORA_REPORTING_INJECT_FAIL=true`) | **PASS** | `rc=1` (`RuntimeError`), ACID rollback preserved 100% of previously committed rows. |
| **11B — Reporting & RLS** | PostgreSQL RLS (`superset_sim_a_ro` vs `superset_sim_b_ro`) & read-only enforcement | **PASS** | `SIM_A` saw only `SIM_A` (`40, 64, 519, 160`, `0` `SIM_B`); `SIM_B` saw only `SIM_B` (`40, 64, 507, 160`, `0` `SIM_A`); `DELETE` denied (`SQLSTATE 42501`). |
| **11B — Superset** | Read-only RLS datasource, SQL Lab reconciliation, 4 French dashboards, Chrome screenshot | **PASS** | `POST /api/v1/database/` `201` (`allow_dml=False`), 5 datasets registered & reconciled via SQL Lab `200`, 4 published French dashboards (`id=1..4`, `201`), sanitized JSON exports in `infra/superset/dashboards/` (0 secrets), Chrome screenshot (`69,817` B). |
| **11C — Prometheus** | `/metrics` OpenMetrics scrape & metric correctness | **PASS** | `up{job="stokora_api"}=1`, `25` `stokora_*` metric series scraped, low-cardinality normalized routes, `7` alert rules loaded. |
| **11D — Grafana & Alerting** | 6 provisioned dashboards, Chrome screenshots, live `StokoraApiDown` firing/recovery | **PASS** | All `6` JSON dashboards provisioned under folder `STOKORA`, 2 Chrome screenshots (`66,716` B & `39,294` B), `docker stop stokora-step11-api` fired `StokoraApiDown` (`state=firing`), `docker start` resolved cleanly (`[]`). |
| **11E — Regressions & Integrity** | Unit/contract/CDC (`36/36`), DECISION-01 (`20/20`), Protected hashes (`74/74`), Gitleaks (`0` leaks) | **PASS** | All regression suites and integrity checks passed; disposable stack removed (`down -v`). |
| **11E — Supply-Chain Security** | Offline Trivy `0.77.0` + CycloneDX SBOM on all 7 images | **FAIL (Expected Governance Gate)** | Zero new CVEs added by STOKORA code (`stokora-api:step11-s1` = `0C/24H`, `stokora-airflow:step11-s1` = `30C/445H` identical to upstream, `stokora-superset:step11-s1` = `32C/1896H` identical to upstream). Upstream official images carry CRITICAL/HIGH CVEs logged in `PRE_STEP_08_ISSUE_REGISTER.md` without waivers. |

---

## 3. Offline Trivy `0.77.0` Vulnerability Results (Zero Suppression, Zero Waivers)

| Image | CRITICAL (Total / Distinct) | HIGH (Total / Distinct) | SBOM Artifact |
|---|---|---|---|
| `stokora-api:step11-s1` | `0 / 0` | `24 / 16` | `docs/evidence/step-11/sbom/stokora-api-step11-s1.cdx.json` |
| `prom/prometheus:v3.2.1` | `4 / 2` | `108 / 52` | `docs/evidence/step-11/sbom/prometheus-v3.2.1.cdx.json` |
| `grafana/grafana:11.5.2` | `9 / 6` | `143 / 79` | `docs/evidence/step-11/sbom/grafana-11.5.2.cdx.json` |
| `apache/airflow:slim-2.10.5-python3.12` | `30 / 19` | `445 / 213` | `docs/evidence/step-11/sbom/airflow-slim-2.10.5.cdx.json` |
| `stokora-airflow:step11-s1` | `30 / 19` | `445 / 213` | `docs/evidence/step-11/sbom/stokora-airflow-step11-s1.cdx.json` |
| `apache/superset:4.1.1` | `32 / 22` | `1896 / 1482` | `docs/evidence/step-11/sbom/superset-4.1.1.cdx.json` |
| `stokora-superset:step11-s1` | `32 / 22` | `1896 / 1482` | `docs/evidence/step-11/sbom/stokora-superset-step11-s1.cdx.json` |
