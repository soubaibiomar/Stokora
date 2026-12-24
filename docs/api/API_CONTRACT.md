# STOKORA — Business Analytics API Contract (v1)

**Milestone:** `API-01` (Secure Business Analytics API for A01 and A02)  
**OpenAPI Specification:** [`docs/api/openapi.json`](openapi.json) (exported from live FastAPI `0.165.2` `/openapi.json`)  
**Runtime Image Candidate:** `stokora-api:api01-s1` (`api-ubi-runtime`, Red Hat UBI 10, Python `3.12.16`, non-root UID `1002`)  
**Scope:** Read-only analytical serving of validated Gold marts for **A01** (ruptures de stock et surstocks) and **A02** (saisonnalité, jours fériés et événements commerciaux). Does **not** include MLlib forecasts (`P01`/`P02`) or replenishment optimization (`D01`).

---

## 1. Authentication, Authorization & Multi-Tenant Isolation

Every `/api/v1/*` endpoint requires a valid `Authorization: Bearer <JWT>` header verified server-side (`services/api/auth.py`):

- **Algorithm:** `HS256` (constant-time HMAC-SHA256 verification via stdlib `hmac.compare_digest`).
- **Signing Secret:** Loaded exclusively from `STOKORA_API_JWT_SECRET` or `STOKORA_API_JWT_SECRET_FILE` (minimum 32 characters; fail-closed startup if missing or short). Never hardcoded, never logged.
- **Required Claims:**
  - `sub` (non-empty string): authenticated subject identifier.
  - `tenant_id` (non-empty string): authoritative server-derived tenant scope. **Client-supplied `?tenant_id=` query overrides are explicitly rejected with `403 Forbidden` (`tenant_override_forbidden`).**
  - `roles` (non-empty string list): must intersect `{"analyst", "admin"}` (`403 role_denied` otherwise).
  - `exp` (integer UNIX timestamp): strictly enforced (`401 token_expired` if `<= now`). Optional `nbf` enforced (`401 token_not_active`).
- **Optional ABAC Scopes:**
  - `sites` (string list): when non-empty, restricts queries and rejects any `?site_id=` outside the list with `403 site_scope_denied`.
  - `datasets` (string list): when non-empty, rejects any resolved `dataset` outside the list with `403 dataset_scope_denied`.
- **Serving-Layer Enforcement:** Every analytical query routes through `pipelines.gold.business_marts.business_view()`, binding `tenant_id`, `dataset`, `snapshot_id`, and `publish_attempt_id` server-side before returning any rows.

---

## 2. Security Headers, CORS & Error Contract

- **Response Headers (all endpoints):**
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Cache-Control: no-store`
  - Server banner suppressed (`uvicorn --no-server-header`).
- **CORS:** Restricted to `GET` and `OPTIONS`, headers `Authorization` and `Accept`, `allow_credentials=False`, explicit origin allowlist via `STOKORA_API_CORS_ORIGINS` (default `http://localhost:3000`).
- **Sanitized Error Payload:**
  ```json
  {"error": {"code": "string", "message": "string"}}
  ```
  Stack traces, internal filesystem paths, SQL/Delta expressions, and secrets are never returned.
- **Status Codes:**
  - `200 OK` — valid analytical or health response.
  - `401 Unauthorized` — missing, malformed, bad-signature, expired, or not-yet-valid bearer token.
  - `403 Forbidden` — unauthorized role, tenant override attempt, unauthorized site, or unauthorized dataset.
  - `422 Unprocessable Entity` — query parameter regex, range (`month_from > month_to`), or pagination bound violation (`limit` must be `1..200`, `offset` `0..50000`).
  - `503 Service Unavailable` — committed Gold snapshot unavailable or bounded query concurrency semaphore saturated.
  - `504 Gateway Timeout` — analytical query exceeded configured `query_timeout_s` deadline.

---

## 3. Provenance Envelope & KPI Semantics

All analytical endpoints inherit `ProvenanceEnvelope`:
- `dataset`: exact dataset identifier (e.g., `simulator:sim-spec-v1-seasonal_ml-42`).
- `tenant_id`: server-derived tenant identifier.
- `snapshot_id`: SHA-256 deterministic snapshot identity over `(kpi_version, dataset, bronze_versions)`.
- `publish_attempt_id`: unique 32-hex UUID per publication attempt (prevents pre-manifest crash orphan rows from ever leaking into reads).
- `kpi_version`: `"business-kpi-v1.0"`.
- `is_simulated`: boolean (`true` for all DATA-01 synthetic datasets).
- `unit`: `"each"`.
- `cache_hit`: boolean indicating whether served from the tenant/site/dataset/snapshot-scoped LRU cache.

### Financial & Missing-Data Rules
- Financial amounts (`avg_inventory_value_at_cost`, `immobilized_value_overstock`, `revenue_total`, `avg_daily_revenue`, `raw_revenue_total`, `total_avg_inventory_value_at_cost`, `total_immobilized_value_overstock`) are serialized as **exact 2-decimal strings** (e.g., `"150.00"`), valued strictly at `unit_acquisition_cost` (never `sell_price`).
- Zero-denominator KPIs (`inventory_turnover` when `avg_inventory_units == 0`) return `null` with `kpi_status = "unavailable_zero_denominator"`.
- Missing observation days are preserved explicitly (`observed_days`, `missing_days`, `completeness_rate`) — never silently zero-filled.
- Aggregate ratios in `/api/v1/dashboard/overview` are recomputed from summed numerators and denominators (never mean-of-ratios).

### Clarification on A02 Event Uplift Granularity (`sales/events`)
In `sales_event_metrics` (exposed by `GET /api/v1/sales/events`), rows are grouped by **`(site_id, category_id, event_type, event_name)`**. Consequently, querying `category_id=CAT_HOME` across all sites returns **one row per site** for the same event (for example, in `seasonal_ml`, `PROMO_SPRING` shows `comparable_uplift_pct = 0.4042` (`+40.42%`) on `SIM_SITE_1` and `0.5540` (`+55.40%`) on `SIM_SITE_2`). Both use the exact same KPI formula `(avg_daily_units - regular_avg_daily_units) / regular_avg_daily_units` (expressed as a fractional ratio per `contracts/business_kpis.md`, where `1.0` = `+100%`), evaluated against each site's own regular baseline. Every event row carries `association_label = "association observée"` and `calendar_source_type = "simulated"` to prevent causal over-claiming.

---

## 4. Endpoint Inventory (11 Endpoints)

| Method & Path | Auth | Purpose | Business Req |
| :--- | :--- | :--- | :--- |
| `GET /health/live` | Public | Process liveness probe | Ops |
| `GET /health/ready` | Public | Readiness of the Gold snapshot and of the decision database, reported separately in `components` (`200` ready, database may be `not_configured` / `503` snapshot `warming` during the startup warmup, snapshot unavailable or database unreachable) | Ops |
| `GET /api/v1/snapshots/current` | Bearer | Current committed Gold snapshot metadata (`snapshot_id`, `publish_attempt_id`, `published_at`) | Governance |
| `GET /api/v1/metadata/filters` | Bearer | Tenant-scoped filter values (`sites`, `categories`, `products`, `seasons`, `event_types`, `period_months`) | A01 / A02 |
| `GET /api/v1/dashboard/overview` | Bearer | Executive KPI summary (ratio-of-sums aggregates, top stockouts, top overstocks, event associations) | A01 / A02 |
| `GET /api/v1/inventory/metrics` | Bearer | Monthly inventory KPIs (`stockout_rate`, `overstock_rate`, `availability_rate`, `inventory_turnover`, `avg_coverage_days`, `completeness_rate`, cost valuation) | A01 |
| `GET /api/v1/inventory/stockouts` | Bearer | Ranked product-site stockout exposure (`stockout_rank`, `stockout_days`, `stockout_rate`) | A01 |
| `GET /api/v1/inventory/overstock` | Bearer | Ranked product-site overstock & immobilized value (`overstock_rank`, `overstock_days`, `immobilized_value_overstock`) | A01 |
| `GET /api/v1/sales/seasonality` | Bearer | Seasonal sales performance (`seasonal_demand_index`, `yoy_growth_pct`, `avg_daily_units`, `revenue_total`) | A02 |
| `GET /api/v1/sales/events` | Bearer | Holiday & commercial event observed associations (`comparable_uplift_pct`, `regular_avg_daily_units`, `association_label`) | A02 |
| `GET /api/v1/products/rankings` | Bearer | Seasonal product demand rankings (`seasonal_rank`, `seasonal_demand_index`, `revenue_total`) | A02 |

---

## 5. Query Parameter Validation Rules

- Identifier parameters (`site_id`, `product_id`, `category_id`, `event_name`, `dataset`): `^[A-Za-z0-9_:-]{1,64}$`.
- Month parameters (`period_month`, `month_from`, `month_to`): `^[0-9]{4}-(0[1-9]|1[0-2])$` with `month_from <= month_to`.
- `season_label`: `^(winter|spring|summer|autumn)$`.
- `event_type`: `^(regular|holiday|commercial_event|holiday_and_promo)$`.
- Pagination: `limit` `1..200` (defaults: `50` on list views, `20` on rankings), `offset` `0..50000`.
