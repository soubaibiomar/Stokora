# STOKORA — Prometheus Alerting Runbook (STEP 11D)

- **Config:** `infra/prometheus/prometheus.yml` (10s scrape interval) and `infra/prometheus/alerts.yml`.
- **Classification:** Provisional development alert rules calibrated for isolated synthetic qualification.

## Active Alert Rules (6)

| Alert Name | Condition | Severity | Operator Response |
|---|---|---|---|
| `StokoraApiDown` | `up{job="stokora_api"} == 0` for `10s` | `critical` | Inspect `docker logs stokora-step11-api`, verify PostgreSQL connectivity, restart container. **(Live-tested: fired on `docker stop`, resolved on `docker start`.)** |
| `StokoraApiHighErrorRate` | 5xx error ratio `> 5%` | `warning` | Check API logs & upstream Gold/PostgreSQL availability. |
| `StokoraApiHighP95Latency` | API p95 latency `> 1.5s` | `warning` | Inspect active requests, DB query times, and HiGHS solver load. |
| `StokoraAirflowDagFailed` | `stokora_airflow_last_dag_success == 0` | `warning` | Inspect failing task logs in Airflow; verify quality gate or missing model/calendar cause. |
| `StokoraSolverTimeouts` | Increase in `stokora_query_timeouts_total` | `warning` | Check scenario SKU count (`n > 200` budget) and CPU contention. |
| `StokoraDbRollbacksSpike` | Increase in `stokora_db_tx_rollbacks_total` | `warning` | Inspect decision approval conflicts (`409`) or reporting projection rollback logs. |

CDC has no Prometheus rule because no service exports CDC metrics. Run `python scripts/ops/cdc_health.py --project stokora-compliance-cdc --kafka` instead: exit code `2` means `STALLED` or `FAILED`. Inspect the Debezium connector state and Kafka broker health; never reset offsets blindly.
