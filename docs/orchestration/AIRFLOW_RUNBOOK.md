# STOKORA — Apache Airflow Operational Runbook (STEP 11A)

## 1. Architecture & Security Posture
- **Image:** `stokora-airflow:step11-s1` (built from pinned `apache/airflow:slim-2.10.5-python3.12` + `psycopg2-binary==2.9.10` in `infra/docker/airflow-step11.Dockerfile`).
- **Executor & Metadata DB:** `LocalExecutor` backed by isolated PostgreSQL database `airflow_meta` (`airflow_user`).
- **Hardening:** `cap_drop: ["ALL"]`, `no-new-privileges:true`, `AIRFLOW__WEBSERVER__EXPOSE_CONFIG=False`, `AIRFLOW__CORE__LOAD_EXAMPLES=False`, **zero Docker socket (`/var/run/docker.sock`) mounted**, read-only mounts for DAGs and DATA-01/Gold snapshots.

## 2. Managed DAGs (`infra/airflow/dags/stokora_dags.py`)
All DAGs enforce `catchup=False`, `max_active_runs=1`, bounded retries with exponential backoff, `execution_timeout`, and explicit `simulated_business_date` parameterization.

1. **`stokora_batch_ingestion`** — Verifies DATA-01 manifest integrity, runs the data quality gate (`inject_quality_failure=true` fails `validate_bronze_and_quality_gate` and blocks downstream `record_ingestion_snapshot`), and writes an idempotent state marker.
2. **`stokora_gold_refresh`** — Verifies committed Gold snapshots (`A01`, `A02`, `P01`, `P02`) without resetting CDC offsets or triggering destructive replays.
3. **`stokora_forecast_inference`** — Verifies the frozen selected `mllib_gbt_regressor` artifact, evaluates calendar eligibility (`<= 2025-12-24` returns `eligible`; `> 2025-12-24` returns explicit `unavailable`), and fails cleanly if the model artifact is missing. **Never retrains automatically.**
4. **`stokora_reporting_refresh`** — Coordinates atomic reporting publication (`pipelines/reporting/project_to_postgres.py`) and verifies snapshot alignment.
5. **`stokora_maintenance`** — Non-destructive retention & storage audit (`vacuum_executed=False`, `protected_volumes_untouched=True`).

## 3. Standard Operator Commands
```bash
# Verify DAG parsing and zero import errors
docker exec stokora-step11-airflow airflow dags list
docker exec stokora-step11-airflow airflow dags list-import-errors

# Execute an explicit business-date run
docker exec stokora-step11-airflow airflow dags test stokora_batch_ingestion 2025-12-24 --conf '{"simulated_business_date":"2025-12-24"}'
```
