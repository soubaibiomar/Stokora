# STOKORA — Prometheus Metrics Catalog (STEP 11C)

- **Endpoint:** `GET /metrics` on `stokora-api:step11-s1` (`include_in_schema=False`, `text/plain; version=0.0.4`, internal Docker network only — not exposed on host).
- **Implementation:** Zero-dependency thread-safe registry in `services/api/metrics.py`.
- **Cardinality Policy:** All HTTP paths are normalized to route templates (`/api/v1/decisions/{decision_id}/approve`) so high-cardinality identifiers (`decision_id`, `product_id`, `user_id`) **never** appear as Prometheus labels.

## Exposed `stokora_*` Metric Families (25 Live Series Verified)

| Category | Metric Name | Type | Purpose |
|---|---|---|---|
| **HTTP API** | `stokora_api_requests_total` | Counter | Total HTTP requests by method, normalized route, status class |
| **HTTP API** | `stokora_api_errors_total` | Counter | Total 4xx/5xx API errors |
| **HTTP API** | `stokora_api_active_requests` | Gauge | In-flight HTTP requests |
| **HTTP API** | `stokora_api_request_duration_seconds_{bucket,count,sum}` | Histogram | Request latency distribution (11 buckets) |
| **HTTP API** | `stokora_api_uptime_seconds` | Gauge | API process uptime |
| **Optimization (D01)** | `stokora_solver_duration_seconds_{bucket,count,sum}` | Histogram | HiGHS MILP solver execution latency |
| **Cache & DB** | `stokora_cache_hits_total`, `stokora_cache_misses_total` | Counter | Forecast/Gold read cache effectiveness |
| **Cache & DB** | `stokora_db_queries_total`, `stokora_db_tx_commits_total`, `stokora_db_tx_rollbacks_total`, `stokora_query_timeouts_total` | Counter | PostgreSQL transaction & timeout telemetry |
| **CDC & Orchestration** | `stokora_cdc_healthy_idle`, `stokora_cdc_stalled`, `stokora_airflow_last_dag_success` | Gauge | Streaming CDC & Airflow DAG health |
| **ML & Reporting** | `stokora_p01_locked_test_mae`, `stokora_p01_locked_test_wape`, `stokora_p02_locked_test_f1`, `stokora_forecast_complete_7d_total`, `stokora_forecast_incomplete_7d_total`, `stokora_reporting_projection_rows` | Gauge | Locked ML quality metrics & reporting projection row counts |
