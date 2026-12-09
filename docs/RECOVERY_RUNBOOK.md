# STOKORA — Recovery, Backup & Resilience Runbook (STEP 12E)

> **Important:** No off-host disaster recovery (DR), RPO, or RTO production SLA is claimed. All procedures below were verified in isolated local Docker qualification environments only.

## 1. Verified Local Recovery Scenarios
| Failure Scenario | Verification Method | Measured Outcome |
|---|---|---|
| **API Container Restart** | `docker restart stokora-step12-api` | Recovered to `GET /health/ready 200` in **`13.56s`**; all committed PostgreSQL decisions & audit records preserved. |
| **Reporting Projection Mid-Transaction Failure** | `STOKORA_REPORTING_INJECT_FAIL=true` | ACID `ROLLBACK` executed; `100%` of previously committed reporting rows (`80, 128, 1026, 320`) preserved without partial visibility. |
| **Airflow Data Quality Gate Failure** | `inject_quality_failure=true` (STEP 11) | `validate_bronze_and_quality_gate` failed (`ValueError`); downstream snapshot publication blocked. |
| **Monitoring Target Down (`StokoraApiDown`)** | `docker stop` -> `docker start` `stokora-step11-api` (STEP 11) | Alert fired within `<= 25s` and resolved cleanly (`[]`) within `<= 20s` after recovery. |

## 2. Verified Disposable PostgreSQL Logical Backup & Restore
Executed in STEP 12E against `stokora-step12-postgres`:
1. Logical backup: `pg_dump -h /tmp -U stokora_admin -d stokora_step09 > /tmp/step12_backup.sql` (`165,341` bytes).
2. Disposable restore: `CREATE DATABASE stokora_step09_restore_check;` + `psql -d stokora_step09_restore_check -f /tmp/step12_backup.sql`.
3. Parity verification: **`decisions = 32/32`**, **`decision_audit_log = 34/34`** (100% exact row parity).

## 3. Protected Historical Volumes
Canonical `stokora-local` and historical Bronze/Stream volumes (`74/74` SHA-256 verified) are strictly read-only in all qualification scripts; `VACUUM` and destructive resets are prohibited.
