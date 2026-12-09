# STOKORA — Final Performance & Resilience Baseline

- **Date:** `2026-12-09`
- **Host:** 16 GiB RAM Windows / WSL2 Docker Desktop (synthetic isolated workloads — **not production SLOs**).

## 1. API Latency Distribution (`N=30` Samples per Endpoint, `stokora-api:step11-s1`)

| Endpoint / Workload | Samples (`N`) | `p50` (ms) | `p95` (ms) | `p99` (ms) |
|---|---|---|---|---|
| `GET /health/ready` | `30` | `7.26` | `10.17` | `11.37` |
| `GET /api/v1/dashboard/overview` (A01/A02 Gold cache) | `30` | `8.02` | `12.64` | `13.35` |
| `GET /api/v1/forecasts/weekly` (P01 Delta cache) | `30` | `8.14` | `9.37` | `13.13` |
| `POST /api/v1/decisions/optimize` (HiGHS MILP + PG write) | `30` | `495.53` | `732.27` | `741.55` |

## 2. Batch, Solver, Startup & Recovery Measurements

| Operation | Measured Result |
|---|---|
| Unified Eligible Stack Cold Startup (`demo-postgres` + `demo-api` + `demo-web`) | `32.1s` to full dependency-aware readiness |
| Eligible Stack Memory Footprint (`docker stats`) | `878.0 MiB` total (`postgres 143.2 MiB`, `api 654.5 MiB`, `web 80.3 MiB`) |
| API Controlled Restart Recovery (`docker restart` -> `/health/ready 200`) | `13.56s` |
| Frozen STEP 07 Parity (`stokora-spark:step09-s1`) | `cold 13.42s`, `warm 1.55s`, `elapsed 20.21s`, `peak 1,299,169,280 B` |
| HiGHS Standalone Benchmarks (`DECISION-01`) | `n=30: 20.5ms`, `n=80: 60.4ms`, `n=200: 101.3ms` (`gap=0.0`) |
| Atomic Reporting Projection (`1,554` rows, Spark -> PG ACID) | `~26s` (incl. Spark cold start), `100%` row-count reconciliation |
| Disposable PostgreSQL Backup & Restore (`pg_dump` -> `psql`) | `165,341 B` dump; `decisions=32/32`, `audit=34/34` exact parity |
