# STOKORA — Provisioned Grafana Dashboards (STEP 11D)

- **Image:** `grafana/grafana:11.5.2` (`read_only: true`, `cap_drop: ["ALL"]`, `no-new-privileges:true`, `GF_USERS_ALLOW_SIGN_UP=false`, `GF_AUTH_ANONYMOUS_ENABLED=false`).
- **Datasource Provisioning:** `infra/grafana/provisioning/datasources/prometheus.yml` (`uid: stokora-prometheus`, pointing to `http://step11-prometheus:9090`).
- **Dashboard Provisioning:** `infra/grafana/provisioning/dashboards/dashboards.yml` loading all 6 JSON dashboards into folder `STOKORA`.

## Provisioned Operational Dashboards (`infra/grafana/dashboards/`)

| # | UID | File | Title |
|---|---|---|---|
| 1 | `stokora-platform-overview` | `01-platform-overview.json` | STOKORA — Platform Overview |
| 2 | `stokora-data-pipeline-cdc` | `02-data-pipeline-cdc.json` | STOKORA — Data Pipeline & CDC |
| 3 | `stokora-airflow-data-quality` | `03-airflow-data-quality.json` | STOKORA — Airflow & Data Quality |
| 4 | `stokora-api-postgresql` | `04-api-postgresql.json` | STOKORA — API & PostgreSQL |
| 5 | `stokora-ml-optimization` | `05-ml-optimization.json` | STOKORA — ML & Optimization |
| 6 | `stokora-infrastructure-health` | `06-infrastructure-health.json` | STOKORA — Infrastructure & Runtime Health |

Verified via `/api/search` (all 6 dashboards + folder loaded) and real headless Chrome screenshots (`docs/evidence/step-11/screenshots/grafana_01_platform_overview.png`, `grafana_04_api_postgresql.png`).
