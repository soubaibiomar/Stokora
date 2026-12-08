# STOKORA — STEP 08 Forecast Publication & D01 Compatibility Contract

**Implementation:** [`pipelines/ml/step08/publish.py`](../../pipelines/ml/step08/publish.py)  
**Feature Contract:** `step08-feat-v1.0`

---

## 1. Atomic Publication Architecture

```mermaid
flowchart TD
  Preds["P01 Daily / 7d + P02 Seasonal + Eval Metrics"] --> Lock["Acquire writer_lock(forecast_root)"]
  Lock --> Idem{"snapshot_id already committed?"}
  Idem -->|Yes| Skip["idempotent_skip (written=False)"]
  Idem -->|No| Write["Append 4 Delta Marts stamped with (snapshot_id, publish_attempt_id, mlflow_run_id)"]
  Write --> Barrier["Commit forecast_snapshot_manifest LAST (status=committed)"]
  Barrier --> Reader["forecast_view(tenant_id, dataset_id) pinned to latest (snapshot_id, publish_attempt_id)"]
  Reader --> D01["to_d01_forecast_inputs() -> ForecastInputRecord"]
```

---

## 2. Published Versioned Delta Marts

| Delta Table | Grain | Key Fields |
| :--- | :--- | :--- |
| `demand_forecasts_daily` | `(dataset, tenant_id, site_id, product_id, forecast_origin, horizon_day)` | `target_date`, `predicted_quantity`, `forecast_target_type`, `model_name`, `mlflow_run_id`, `snapshot_id`, `publish_attempt_id`, `available_at`, `is_simulated` |
| `demand_forecasts_7d` | `(dataset, tenant_id, site_id, product_id, forecast_origin)` | `predicted_7d_quantity` (exact sum of `h=1..7`), `horizon_days_present == 7`, `model_name`, `mlflow_run_id`, `snapshot_id`, `publish_attempt_id`, `available_at` |
| `seasonal_demand_predictions` | `(dataset, tenant_id, site_id, product_id, target_year, target_season_label)` | `issuance_date`, `reference_avg_daily_units`, `predicted_seasonal_demand`, `predicted_uplift_ratio`, `predicted_significant_increase`, `experimental_threshold`, `model_name`, `mlflow_run_id` |
| `model_evaluation_metrics` | `(dataset, requirement, model_name)` | `lifecycle_status`, `validation_mae`, `test_mae`, `test_wape`, `test_coverage`, `snapshot_id`, `publish_attempt_id` |
| `forecast_snapshot_manifest` | `(dataset, snapshot_id, publish_attempt_id)` | Atomic commit barrier (`status="committed"`), `p01_mlflow_run_id`, `p02_mlflow_run_id`, `mart_counts_json`, `published_at` |

---

## 3. Crash Recovery, Replay & Authorization Guarantees

- **Pre-manifest crash isolation:** Orphan rows written before a crash carry a distinct `publish_attempt_id` (`uuid4().hex`) and are invisible to `forecast_view()`, which filters strictly by the latest committed `(snapshot_id, publish_attempt_id)`.
- **Idempotency:** Re-running publication for an already-committed `(feature_contract_version, dataset_id, source_snapshot_id, p01_run_id, p02_run_id)` returns `mode="idempotent_skip"` (`written=False`) without duplicating rows.
- **Tenant Isolation:** `forecast_view()` binds `tenant_id` server-side before returning any DataFrame.
- **D01 Compatibility:** `to_d01_forecast_inputs()` maps `demand_forecasts_7d` (aggregated 7-day demand, never single-day rows) to typed `services.decision.models.ForecastInputRecord` objects with UTC `available_at`, preserving `approval_status = "pending_human_approval"`.


## 5. STEP 09 Horizon Completeness, Eligibility & Dual-Model P02 Extensions (2026-12-08)

- **Horizon Reconciliation:** Exact STEP 08 locked 2025 accounting: `197,984` daily scored rows = `25,824` complete 7-day horizons (`180,768` rows) + `2,896` excluded incomplete horizons (`160` with 5 days + `2,736` with 6 days = `17,216` rows; `0` duplicates, `0` continuity violations). Partial sums are never published or served as complete 7-day forecasts (`422 incomplete_forecast_horizon`).
- **Forward-Looking Inference (`pipelines/ml/step09/forecast_serving.py`):** Reloads persisted `mllib_gbt_regressor` without requiring future targets (`2025-12-24` → `560` daily / `80` complete 7d rows; `2025-12-28` → explicit `unavailable` due to missing 2026 calendar), separating true `generated_at` UTC from simulated `forecast_origin`.
- **P02 Dual-Model Mart:** Preserves both `p02_rf_regressor` (`e36d5eb6…`) and `p02_logistic_classifier` (`525939d2…`) identities, `probability_calibrated = False`, and explicit disagreement flagging. See [INTEGRATED_DECISION_CONTRACT.md](../optimization/INTEGRATED_DECISION_CONTRACT.md).
