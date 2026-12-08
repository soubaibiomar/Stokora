# STOKORA — API-01 Acceptance Report
## Secure Business Analytics API for A01 and A02

**Milestone:** `API-01`  
**Branch:** `gemini/api01` (uncommitted, branched from local `BUSINESS-01` commit `fc12ede4625e7562a870a585b5f338e12a3a6da5`)  
**Implementation Agent:** Gemini 4  
**Date:** 2026-12-08  
**Candidate Runtime Image:** `stokora-api:api01-s1`  
- Exact Digest: `sha256:7be3ac8e3fb95f6e236409742e5e1ae33ef677620e551177bc57a5cfc28575be`  
- Image Size: `1,832,611,748` bytes (`+9.5 MB` over `stokora-spark:business01-s1`)  
- Base / Target: `api-ubi-runtime` (extends `spark-ubi-runtime` on Red Hat UBI 10 minimal, CPython `3.12.16`, OpenJDK `21`, non-root UID `1002`)  
- Hash-Locked Python API Wheels (`infra/docker/api-py312.lock`): `fastapi==0.165.2`, `starlette==1.10.0`, `anyio==4.16.0`, `uvicorn==0.56.0`, `h11==0.16.0`, `click==8.5.1`, `annotated-doc==0.0.7`, `opentelemetry-api==1.46.1` (zero new OS packages; shared `pydantic==2.14.3` from `/opt/gx`).  

---

## 1. Executive Verdicts

| Gate / Scope | Verdict | Basis |
| :--- | :---: | :--- |
| **API-01 Milestone** | **PASS** | `27/27` live HTTP E2E, security, oracle reconciliation, and concurrency checks PASS; `0` new CVEs; all regressions PASS |
| **A01 — BI Ruptures de stock et surstocks** | **PARTIAL** | Silver/Gold KPI marts + FastAPI analytical backend **PASS** on synthetic data; frontend UI **PLANNED** |
| **A02 — BI Saisonnalité, jours fériés et événements** | **PARTIAL** | Silver/Gold KPI marts + FastAPI analytical backend (`"association observée"`) **PASS** on simulated calendar; frontend UI **PLANNED** |
| **P01 — Prévision 7 jours** | **PARTIAL** | Frozen STEP 07 baselines **PASS** (`4/4` SHA-256 parity); STEP 08 MLlib **BLOCKED** |
| **P02 — Hausse saisonnière** | **PLANNED** | Not started |
| **D01 — Optimisation décisionnelle** | **PLANNED** | Not started (strictly out of API-01 scope) |
| **SEC-01 Supply-Chain Assurance** | **FAIL** (`SEC-01: PARTIAL`) | `0 CRITICAL / 24 HIGH / 16 distinct` upstream-blocked JVM JAR CVEs unchanged (`0` new CVEs introduced) |
| **STEP 08 Entry Gate** | **BLOCKED** | Remains blocked pending owner security/adoption governance |

---

## 2. Scope Delivered

1. **Publication-Attempt Identity Hardening (`pipelines/gold/business_marts.py`):**
   - Added unique `publish_attempt_id` (`uuid4().hex`, 32 hex chars) to all Gold marts and `business_snapshot_manifest`.
   - Updated `business_view()` and `_merge_series()` to filter on `(snapshot_id, publish_attempt_id)` with backward-compatible fallback to `(snapshot_id, published_at)`, eliminating same-microsecond timestamp collision risk during pre-manifest crash retries.
2. **Secure FastAPI Analytical Backend (`services/api/`):**
   - `services/api/auth.py`: Fail-closed HS256 JWT verifier (`STOKORA_API_JWT_SECRET` / `STOKORA_API_JWT_SECRET_FILE`, `>= 32` chars), enforces `exp`, `nbf`, `sub`, `tenant_id` (server-derived; `?tenant_id=` query override rejected with `403`), `roles` (`analyst`/`admin`), `sites` (ABAC), and `datasets` (ABAC).
   - `services/api/schemas.py`: Strict Pydantic v2 response contracts, 2-decimal string financial values, `ProvenanceEnvelope`, `PaginationMeta` (`limit <= 200`), `kpi_status`, `association_label = "association observée"`, `calendar_source_type = "simulated"`.
   - `services/api/serving.py`: Single long-lived SparkSession in FastAPI `lifespan`, bounded `asyncio.Semaphore(4)` concurrency cap (`503` on saturation), `asyncio.wait_for` deadlines (`504` on timeout), zero-staleness `_delta_log` commit-version manifest cache, and scope-aware bounded LRU cache (`max_entries=128`) keyed by `(tenant_id, allowed_sites, allowed_datasets, dataset, snapshot_id, publish_attempt_id, endpoint, canonical_params)`.
   - `services/api/app.py`: 11 endpoints (`GET /health/live`, `GET /health/ready`, `GET /api/v1/snapshots/current`, `GET /api/v1/metadata/filters`, `GET /api/v1/dashboard/overview`, `GET /api/v1/inventory/metrics`, `GET /api/v1/inventory/stockouts`, `GET /api/v1/inventory/overstock`, `GET /api/v1/sales/seasonality`, `GET /api/v1/sales/events`, `GET /api/v1/products/rankings`), restricted CORS (`GET`/`OPTIONS`, default `http://localhost:3000`), security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, `--no-server-header`), and sanitized error handlers.
3. **Packaging & Documentation:**
   - `infra/docker/api-py312.lock`, `api-ubi-python` + `api-ubi-runtime` targets in `infra/docker/Dockerfile`, `.dockerignore` whitelist update (`!services/`, `!services/**`), isolated `infra/compose/api-qualify.yml` (never modifies canonical `infra/compose/local.yml`).
   - Live-exported OpenAPI schema [`docs/api/openapi.json`](../../docs/api/openapi.json), [`docs/api/API_CONTRACT.md`](../../docs/api/API_CONTRACT.md), [`reports/performance/API_01_BASELINE.md`](../performance/API_01_BASELINE.md).

---

## 3. Live HTTP E2E, Security & Oracle Verification (`27/27 PASS`)

Executed inside `stokora-api:api01-s1` under hardened isolation (`--network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 3328m --cpus 2`, non-root UID `1002`), running a real live Uvicorn server (`127.0.0.1:18000`) against `oracle`, `business_demo` (730d), and `seasonal_ml` (1,096d, `176,592` observable records):

| Category | Checks | Result | Key Evidence |
| :--- | :---: | :---: | :--- |
| Publication-attempt crash/retry | `1/1` | **PASS** | Simulated pre-manifest crash + retry produces unique `publish_attempt_id` (`e2090aff…`); zero duplicate/orphan rows visible via HTTP |
| Upstream unavailability | `1/1` | **PASS** | Empty Gold root returns `/health/live = 200`, `/health/ready = 503`, `/api/v1/dashboard/overview = 503` |
| Live startup & OpenAPI | `2/2` | **PASS** | Cold readiness `9.619 s`; live `/openapi.json` exports exact `11` paths |
| Security headers & CORS | `1/1` | **PASS** | `nosniff`, `DENY`, `no-store`, no `Server` header; `http://localhost:3000` allowed, `https://evil.example.com` omitted |
| Auth & ABAC negative controls | `8/8` | **PASS** | Missing (`401`), malformed (`401`), bad sig (`401`), expired (`401`), `guest` role (`403`), `?tenant_id=SIM_B` override (`403`), unauthorized site (`403`), unauthorized dataset (`403`); zero path/stack/secret leaks |
| Input validation negative controls | `6/6` | **PASS** | SQL injection (`422`), path traversal (`422`), `month_from > month_to` (`422`), `limit=5000` (`422`), `offset=-1` (`422`), invalid `season_label=MONSOON` (`422`) |
| Cross-tenant & cache isolation | `1/1` | **PASS** | Identical `SKU_SHARED` query returns `175.00` for `SIM_A` and `1275.00` for `SIM_B` with zero cross-tenant cache bleed |
| Independent KPI oracle reconciliation | `2/2` | **PASS** | `SKU_CONT` valued at cost `"150.00"` (not sell price `"375.00"`), `SKU_ZERO_INV` `inventory_turnover=null` + `unavailable_zero_denominator`, `SKU_MISSING` `completeness_rate=0.5`, `CAT_EV` `regular=0.00`, `commercial_event=1.00` (`+100%`), `holiday_and_promo=2.00` (`+200%`), `"association observée"` |
| All 11 endpoints & A02 site breakdown | `2/2` | **PASS** | All `11/11` endpoints `200 OK` with `cache_hit: false -> true`; `CAT_HOME` `PROMO_SPRING` confirmed per-site (`SIM_SITE_1: 0.4042` / `+40.42%`, `SIM_SITE_2: 0.5540` / `+55.40%`) |
| Concurrency & throughput | `2/2` | **PASS** | Mixed 200-req burst: `0` errors, `29.52 req/s`, `p50=13.34 ms`; Warm 200-req steady-state: `0` errors, `651.95 req/s`, `p50=11.79 ms`, `p99=17.26 ms`; `cgroup memory.peak = 3,081.1 MiB` |

---

## 4. Security, Regression & Integrity Gates

| Gate | Result | Exact Evidence |
| :--- | :---: | :--- |
| Offline Trivy `0.77.0` scan (`verify_scan.py`) | **Integrity PASS / Assurance FAIL** | `api01-s1-verified PASS C 0 H 24 distinct 16 sbom 560` on exact final digest `sha256:7be3ac8e…` (`0` new CVEs vs `business01-s1`) |
| BUSINESS-01 Silver/Gold regression | **PASS** | `tests/integration/lambda/test_business01_marts.py` PASS (oracle, isolation, quarantine, atomic barrier, incremental equivalence, dimension fallback) |
| STEP 02 contracts | **PASS** | `tests/data/test_step02.py` — `18/18` PASS |
| Business data contracts | **PASS** | `tests/data/test_business_contracts.py` — `3/3` PASS |
| CDC health classifier v2 | **PASS** | `tests/ops/test_cdc_health.py` — `15/15` PASS |
| Spark UBI 10 runtime invariants | **PASS** | `tests/integration/lambda/qualify_role_spark.py` (`STOKORA_Q_EXPECTED_PYTHON=3.12`) — PASS (`3.12.16`, `expat_2.7.3`, `sqlite 3.46.1`, Delta/Parquet/Snappy) |
| Frozen STEP 07 4-hash parity | **PASS** | Verified on `stokora-api:api01-s1` (exact 4 SHA-256 hashes unchanged) |
| Protected historical volume hashes | **PASS** | `74/74` OK (`32` bronze + `42` stream) |
| Compose validation | **PASS** | `infra/compose/api-qualify.yml` (`RC=0`) and `infra/compose/local.yml` (`RC=0`) |
| Canonical `stokora-local` untouched | **PASS** | All 4 containers remain `Exited (0)` on `stokora:local` (`b135920112d9`) |
| Gitleaks `v8.30.1` | **PASS** | `0` leaks across worktree, `7fd0c11..gemini/api01`, and `docs/evidence/api-01` |

---

## 5. Known Limitations & Next-Step Gate

- **Single-node local Spark serving:** One local PySpark session per API worker (`--workers 1`) is qualified for the local CPU-only prototype (`<= 16 GiB` host RAM); horizontal cluster scaling is future work.
- **Frontend UI not built:** Next.js + GSAP frontend remains `PLANNED` until explicitly authorized by the owner.
- **No commit, push, or canonical adoption performed:** All API-01 changes remain uncommitted on `gemini/api01` pending owner review and authorization.
