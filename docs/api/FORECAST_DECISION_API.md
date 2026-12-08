# STOKORA — Forecast & Decision API Contract (`STEP 09C`)

**OpenAPI Spec:** [openapi.json](openapi.json) (`23` paths total: `11` preserved A01/A02 + `12` new STEP 09 P01/P02/D01 routes)
**Service Image:** `stokora-api:step09-s1`
**Runtime Architecture:** Single long-lived SparkSession (`BusinessServingEngine` + `ForecastServingEngine`, `_delta_log` commit-version manifest cache, bounded LRU cache) + bounded `asyncio.to_thread` HiGHS MILP execution + bounded pure-Python `pg8000` PostgreSQL connection pool. Zero Spark JVMs launched per request.

---

## 1. New Versioned Endpoints (`12` routes)

| Method & Path | Role Required | Behavior & Guarantees |
|---|---|---|
| `GET /api/v1/forecasts/metadata` | `analyst`, `approver`, `admin` | Committed forecast snapshot ID, MLflow run IDs, latest complete origins, mart counts, experimental assumptions |
| `GET /api/v1/forecasts/daily` | `analyst`, `approver`, `admin` | Tenant/site-scoped daily forecasts (`h = 1..7`), `forecast_target_type`, `model_name`, `mlflow_run_id`, `available_at` |
| `GET /api/v1/forecasts/weekly` | `analyst`, `approver`, `admin` | Complete 7-day forecasts with `horizon_completeness="complete_7d"` & eligibility; returns **`422 incomplete_forecast_horizon`** if an incomplete `(site, product, origin)` is requested |
| `GET /api/v1/forecasts/seasonal` | `analyst`, `approver`, `admin` | Dual-model P02 predictions preserving `p02_rf_regressor` & `p02_logistic_classifier` identities, `probability_calibrated=false`, disagreement note |
| `GET /api/v1/forecasts/models` | `analyst`, `approver`, `admin` | Locked 2025 historical evaluation metrics (explicitly labeled historical synthetic evaluation, not production guarantee) |
| `POST /api/v1/decisions/scenarios` | `analyst`, `approver`, `admin` | Persists validated scenario + ensures shared `budget_allocations` row in PostgreSQL (`201`) |
| `POST /api/v1/decisions/optimize` | `analyst`, `approver`, `admin` | Runs time-aware HiGHS MILP in bounded threadpool, persists decision as `pending_human_approval` + creation audit log, supports `Idempotency-Key` & `X-Correlation-ID` (`201`; `422` if infeasible/unavailable) |
| `GET /api/v1/decisions` | `analyst`, `approver`, `admin` | Paginated tenant/site-scoped decision list filtered by `site_id` / `status` |
| `GET /api/v1/decisions/{decision_id}` | `analyst`, `approver`, `admin` | Full persisted recommendation, digests, solver status, optimality gap, and approval state (`403` cross-tenant/site) |
| `POST /api/v1/decisions/{decision_id}/approve` | **`approver`, `admin`** | Row-locked ACID transition `pending_human_approval -> approved`, snapshot & digest revalidation, shared-budget lock (`409` on duplicate, stale, or shared budget exceeded) |
| `POST /api/v1/decisions/{decision_id}/reject` | **`approver`, `admin`** | Row-locked ACID transition `pending_human_approval -> rejected` + audit entry |
| `GET /api/v1/decisions/{decision_id}/audit` | `analyst`, `approver`, `admin` | Chronological append-only audit trail (`audit_id ASC`) |

All 11 existing A01/A02 analytical endpoints (`/health/live`, `/health/ready`, `/api/v1/snapshots/current`, `/api/v1/metadata/filters`, `/api/v1/dashboard/overview`, `/api/v1/inventory/*`, `/api/v1/sales/*`, `/api/v1/products/rankings`) are preserved unchanged.
