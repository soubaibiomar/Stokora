# STOKORA — Isolated Deployment Runbook (STEP 12C)

> **Scope:** Isolated synthetic academic demonstration ONLY (`project: stokora-step12-demo`). Canonical `stokora-local` and production deployment remain **BLOCKED** under `SEC-01: PARTIAL` and `Supply-chain assurance: FAIL`.

## 1. Prerequisites
- Docker Desktop (WSL2 backend) on a 16 GiB RAM host.
- Pre-built eligible images: `stokora-postgres:sec01-cycle05-f1` (`0C/0H`), `stokora-api:step11-s1` (`0C/24H` existing Spark JVM), `stokora-web:step10-s1` (`0C/0H`).
- Committed synthetic Gold & Forecast data directory (`C:/Users/omar/Documents/STOKORA/docs/evidence/step-09/data`).

## 2. Standard Lifecycle Commands (`scripts/stokora-demo.ps1`)
```powershell
# 1. Validate Compose config & generate ephemeral runtime secrets outside Git
.\scripts\stokora-demo.ps1 -Action validate

# 2. Start eligible isolated core (dependency-aware healthchecks, ~32s cold start)
.\scripts\stokora-demo.ps1 -Action start

# 3. Check container health & status
.\scripts\stokora-demo.ps1 -Action status

# 4. Run atomic Delta-to-PostgreSQL reporting projection (RLS enabled)
.\scripts\stokora-demo.ps1 -Action refresh-reporting

# 5. Perform disposable logical PostgreSQL backup
.\scripts\stokora-demo.ps1 -Action backup

# 6. Recover API after simulated restart
.\scripts\stokora-demo.ps1 -Action recover

# 7. Clean teardown (removes disposable containers & network; canonical stokora-local untouched)
.\scripts\stokora-demo.ps1 -Action stop
```

## 3. Security-Blocked Optional Services
Prometheus (`v3.16.0`: `0C/2H`), Grafana (`13.4.0`: `0C/9H`), Apache Airflow (`slim-3.4.0`: `6C/460H`), and Apache Superset (`6.1.0`: `21C/876H`) are **intentionally excluded** from the default stack because they do not satisfy the zero-CRITICAL / zero-HIGH policy.
