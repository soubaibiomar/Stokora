# STOKORA — STEP 11 Performance & Resource Baseline

- **Date:** `2026-12-08`
- **Host Budget:** 16 GiB RAM Windows/WSL2 Docker Desktop host (profiled Compose qualification in `infra/compose/step11-qualify.yml`).
- **Protocol:** Phased service activation (`base`: Postgres + API + Prometheus + Grafana; `--profile airflow`; `--profile superset`) measured via `docker stats --no-stream` and live execution wall-clock timings.

## 1. Measured Container Resource Footprint

| Profile / Service | Memory Limit | Measured Memory (`docker stats`) | Measured CPU | Notes |
|---|---|---|---|---|
| `stokora-step11-postgres` (during Airflow) | `512 MiB` | `136.7 MiB` | `1.62%` | Hosts 4 separated DBs (`stokora_step09`, `stokora_reporting`, `airflow_meta`, `superset_meta`) |
| `stokora-step11-airflow` (`LocalExecutor`) | `1024 MiB` | `908.1 MiB` | `10.25%` | Active `airflow standalone` + `airflow dags test` |
| `stokora-step11-postgres` (during Superset) | `512 MiB` | `121.1 MiB` | `2.95%` | Active RLS queries from Superset SQL Lab |
| `stokora-step11-superset` | `1024 MiB` | `223.7 MiB` | `0.02%` | Gunicorn + REST API + 4 French dashboards |
| `stokora-step11-prometheus` | `256 MiB` | Bounded `< 256 MiB` (`tmpfs` TSDB 2h) | `0.5 CPU` cap | 10s scrape interval, 25 `stokora_*` series |
| `stokora-step11-grafana` | `384 MiB` | Bounded `< 384 MiB` (`tmpfs` state) | `0.5 CPU` cap | 6 provisioned JSON dashboards |

## 2. Measured Operational Timings

| Operation | Measured Duration | Result |
|---|---|---|
| Atomic Reporting Projection (Spark Gold -> PostgreSQL ACID commit + reconciliation) | ~26s (including PySpark JVM cold start) | `1,554` total rows reconciled (`100%` exact match) |
| Airflow 9-scenario DAG qualification suite | `76s` total (~8.4s/run avg) | `9/9` expected outcomes |
| Live Failure Injection (`StokoraApiDown` detection) | `<= 25s` from `docker stop` to `state=firing` | Verified via `/api/v1/alerts` |
| Live Alert Recovery (`StokoraApiDown` resolution) | `<= 20s` from `docker start` to `[]` | Verified via `/api/v1/alerts` |
| Unit / Contract / CDC Regression (`36/36`) | `0.569s` | `36/36` PASS |
| DECISION-01 Mathematical Solver Benchmarks (`20/20`) | `n=30: 20.5 ms`, `n=80: 60.4 ms`, `n=200: 101.3 ms` | `20/20` PASS |
