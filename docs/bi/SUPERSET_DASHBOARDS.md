# STOKORA — Apache Superset BI Dashboards & Tenant RLS Isolation (STEP 11B)

## 1. Isolation & Database-Enforced Row-Level Security (RLS)
- **Image:** `stokora-superset:step11-s1` (pinned `apache/superset:4.1.1` + `psycopg2-binary==2.9.10` in `infra/docker/superset-step11.Dockerfile`).
- **Reporting Database:** Isolated PostgreSQL database `stokora_reporting` (`infra/sql/step11_reporting.sql`), populated atomically in a single ACID transaction by `pipelines/reporting/project_to_postgres.py` (rollback on pre-commit error preserves the previous committed snapshot).
- **Database-Layer RLS:** All 5 reporting tables enable `ROW LEVEL SECURITY`:
  - `superset_sim_a_ro` (`pol_sim_a`: `tenant_id = 'SIM_A'`, read-only `SELECT` only)
  - `superset_sim_b_ro` (`pol_sim_b`: `tenant_id = 'SIM_B'`, read-only `SELECT` only)
  - `DELETE`/`UPDATE`/`INSERT` are denied at PostgreSQL ACL level (`SQLSTATE 42501`), and Superset datasource flags enforce `allow_dml=False`, `allow_ctas=False`, `allow_cvas=False`.

## 2. Published French BI Dashboards (`infra/superset/dashboards/`)
All exported definitions are sanitized JSON files containing **zero credentials or secrets**:
1. **`stokora-a01-stock-performance.json`** — *STOKORA — A01 Performance & Risque Stock* (`reporting.stock_performance_a01`, `40` rows for `SIM_A` / `40` for `SIM_B`, `80` total)
2. **`stokora-a02-commercial-events.json`** — *STOKORA — A02 Événements Commerciaux* (`reporting.commercial_events_a02`, `64` rows for `SIM_A` / `64` for `SIM_B`, `128` total)
3. **`stokora-p01-p02-forecasts.json`** — *STOKORA — P01/P02 Prévisions 7 Jours & Saisonnières* (`reporting.forecasts_7d_p01` `519` `SIM_A` / `507` `SIM_B`; `reporting.seasonal_predictions_p02` `160` `SIM_A` / `160` `SIM_B`)
4. **`stokora-d01-decisions-summary.json`** — *STOKORA — D01 Synthèse Décisions Réapprovisionnement* (`reporting.decisions_summary_d01`, human-approval workflow only, no automatic purchase orders)
