# STOKORA — Unified Isolated Deployment Runbook

> **Scope:** Single consolidated Docker Compose project **`stokora`** (`infra/compose/stokora.yml`) managed by `scripts/stokora.ps1` (with `scripts/stokora-demo.ps1` delegating for backward compatibility). Canonical production release remains **BLOCKED** under `SEC-01: PARTIAL` and `Supply-chain assurance: FAIL`.

## 1. Consolidated Services (`name: stokora`)
- **Default Running Core (Security-Eligible Isolated Stack):**
  - `stokora-postgres` (`stokora-postgres:sec01-cycle05-f1`, `0C/0H`, persistent volume `stokora_app_pgdata`)
  - `stokora-api` (`stokora-api:step11-s1`, `0C/24H` existing Spark JVM under isolated dev scope)
  - `stokora-web` (`stokora-web:step10-s1`, `0C/0H`, loopback-only `http://127.0.0.1:3012`)
- **Profiled On-Demand Services:** `spark` (`stokora-spark`), `cdc` (`stokora-kafka`, `stokora-connect`).
- **Security-Blocked Optional Profiles (Refused with exit code `2`):** `airflow` (`6C/460H`), `superset` (`21C/876H`), `prometheus` (`0C/2H`), `grafana` (`0C/9H`).

## 2. Authoritative Commands (`scripts/stokora.ps1`)
```powershell
# Validate Compose & auth configuration (fail-closed)
.\scripts\stokora.ps1 -Action validate

# Start (idempotent; checks $LASTEXITCODE and readiness before printing [READY])
.\scripts\stokora.ps1 -Action start

# Check status / logs
.\scripts\stokora.ps1 -Action status
.\scripts\stokora.ps1 -Action logs

# Stop or restart (preserves persistent volume stokora_app_pgdata)
.\scripts\stokora.ps1 -Action stop
.\scripts\stokora.ps1 -Action restart

# Logical backup / API recovery / reporting projection
.\scripts\stokora.ps1 -Action backup
.\scripts\stokora.ps1 -Action recover
.\scripts\stokora.ps1 -Action refresh-reporting

# Remove STOKORA containers & bridge network (preserves named volumes)
.\scripts\stokora.ps1 -Action cleanup
```
