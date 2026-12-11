# STOKORA — API-01 Performance & Latency Baseline

**Milestone:** `API-01` (Secure Business Analytics API for A01 and A02)  
**Candidate Image:** `stokora-api:api01-s1` (`sha256:7be3ac8e3fb95f6e236409742e5e1ae33ef677620e551177bc57a5cfc28575be`, `1,832,611,748` bytes)  
**Test Protocol:** Live Uvicorn (`0.56.0`, `--workers 1 --no-server-header`) serving FastAPI (`0.165.2`) + one single long-lived local PySpark `4.0.5` / Delta `4.0.1` session inside an isolated hardened container (`--network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 3328m --cpus 2`, non-root UID `1002`).  
**Datasets Loaded Simultaneously:** `oracle` (multi-tenant fixture), `business_demo` (730d), and `seasonal_ml` (1,096d, `176,592` observable daily records across 80 SKUs × 2 sites).  
**Evidence Source:** `${USERPROFILE}\Documents\STOKORA\docs\evidence\api-01\e2e\api01_e2e_results.json`

---

## 1. Startup, Readiness & Resource Footprint

| Metric | Measured Value | Limit / Budget | Status |
| :--- | :---: | :---: | :---: |
| Cold container + Uvicorn + SparkSession readiness (`/health/ready == 200`) | **9.619 s** | `< 30 s` (`start_period`) | PASS |
| Container cgroup memory peak (`memory.peak`, prep + live server + 400 concurrent reqs) | **3,081.1 MiB** | `3,328 MiB` container / `16 GiB` host | PASS |
| Unauthenticated / error leaks during benchmark | **0** | `0` | PASS |
| HTTP errors across 400 concurrent requests (200 mixed + 200 warm) | **0 / 400 (0.0%)** | `0%` | PASS |

---

## 2. Per-Endpoint Latency & Payload Size (`seasonal_ml`, 1,096 days)

| Endpoint | HTTP | First Request (Cache Miss) | Warm Request (Cache Hit) | Payload Size (bytes) |
| :--- | :---: | :---: | :---: | :---: |
| `GET /health/live` | `200` | `1.15 ms` | `0.72 ms` | `70` |
| `GET /health/ready` | `200` | `0.86 ms` | `0.74 ms` | `73` |
| `GET /api/v1/snapshots/current` | `200` | `1.43 ms` | `1.20 ms` | `365` |
| `GET /api/v1/metadata/filters` | `200` | `2,321.69 ms` | `1.64 ms` | `1,081` |
| `GET /api/v1/dashboard/overview` | `200` | `2,637.49 ms` | `2.79 ms` | `8,600` |
| `GET /api/v1/inventory/metrics?limit=50` | `200` | `569.64 ms` | `2.32 ms` | `26,932` |
| `GET /api/v1/inventory/stockouts?limit=20` | `200` | `489.46 ms` | `2.12 ms` | `8,230` |
| `GET /api/v1/inventory/overstock?limit=20` | `200` | `463.11 ms` | `1.64 ms` | `8,189` |
| `GET /api/v1/sales/seasonality?limit=50` | `200` | `514.36 ms` | `2.05 ms` | `17,341` |
| `GET /api/v1/sales/events?category_id=CAT_HOME&limit=50` | `200` | `482.45 ms` | `1.88 ms` | `6,550` |
| `GET /api/v1/products/rankings?season_label=winter&limit=20` | `200` | `740.40 ms` | `1.63 ms` | `5,450` |

*Observations:*
- Every single analytical endpoint responds in **`463 ms – 2,637 ms`** on a cold Spark/Delta cache miss (reading 1,096-day Gold marts without starting a new SparkSession) and **`1.63 ms – 2.79 ms`** on a warm tenant/snapshot-scoped cache hit.
- All response payloads remain compact (`70 B – 26.9 KB`) due to mandatory pagination (`limit <= 200`).

---

## 3. Concurrency & Throughput Benchmarks (8 Concurrent Clients)

| Workload | Requests | Threads | Errors | Wall Time | Throughput | p50 | p95 | p99 | Max |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Mixed Cold+Warm Burst** (8 paths incl. 4 uncached filter/dataset combos) | `200` | `8` | `0` | `6.774 s` | **29.52 req/s** | `13.34 ms` | `1,558.31 ms` | `4,793.49 ms` | `6,255.14 ms` |
| **Warm Steady-State** (same 8 paths, tenant/snapshot LRU cache warm) | `200` | `8` | `0` | `0.307 s` | **651.95 req/s** | `11.79 ms` | `15.90 ms` | `17.26 ms` | `18.51 ms` |

---

## 4. Measured Optimization Impact (`_delta_log` Manifest Version Caching)

During API-01 qualification, initial profiling showed warm cache hits taking `101–157 ms` (`p50 = 621.92 ms`, `9.01 req/s` on the 200-request mixed burst) because `_current_manifest_sync()` executed a Spark Delta read on `business_snapshot_manifest` on every request prior to the LRU cache lookup.

Implementing zero-staleness `_delta_log` commit-version keying (`latest *.json` filename + `mtime_ns` + `size` stat check in `< 0.1 ms`, immediately invalidating whenever a new Delta manifest commit lands):

| Metric | Before Optimization | After Optimization | Improvement |
| :--- | :---: | :---: | :---: |
| Warm hit latency (`/api/v1/dashboard/overview`) | `126.68 ms` | `2.79 ms` | **45.4× faster** |
| Mixed 200-req burst `p50` | `621.92 ms` | `13.34 ms` | **46.6× faster** |
| Mixed 200-req burst throughput | `9.01 req/s` | `29.52 req/s` | **3.28× higher** |
| Warm steady-state throughput | N/A | `651.95 req/s` (`p99 = 17.26 ms`) | Sub-20 ms p99 |
