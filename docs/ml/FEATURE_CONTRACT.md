# STOKORA — STEP 08 Feature Contract (`step08-feat-v1.0`)

**Scope:** Distributed Spark SQL feature engineering for **P01** (7-day daily demand forecasting) and **P02** (seasonal demand increase prediction) on `simulator:sim-spec-v1-seasonal_ml-42` (`2023-01-01` – `2025-12-31`, `1,096` days, `80` series across `SIM_A` & `SIM_B`).  
**Implementation:** [`pipelines/ml/step08/features.py`](../../pipelines/ml/step08/features.py) · [`pipelines/ml/step08/p02_seasonal.py`](../../pipelines/ml/step08/p02_seasonal.py)

---

## 1. End-to-End Predictive Architecture

```mermaid
flowchart LR
  Bronze["Bronze Delta (seasonal_ml_s42)"] --> Silver["Silver Business (validated, quarantined)"]
  Silver --> Feat["STEP 08A: Distributed Window Features (rowsBetween -k..-1)"]
  Feat --> Split["Chronological Splits: Train 2023 / Val 2024 / Test 2025"]
  Split --> P01["STEP 08B: P01 Baselines + LR / RF / GBT"]
  Silver --> P02["STEP 08C: P02 Seasonal Uplift (RF Reg + LR/RF Cls)"]
  P01 --> MLflow["STEP 08D: Private Local MLflow 3.18.0"]
  P02 --> MLflow
  P01 --> Pub["Atomic Delta Forecast Marts + Manifest Barrier"]
  P02 --> Pub
  Pub --> D01["Typed D01 Adapter (ForecastInputRecord -> pending_human_approval)"]
```

---

## 2. Target Distinction (Observed Sales vs Latent Demand)

- **Observable Target (`y_observed_units`):** `sim_sales_daily.units_sold` on `target_date` (NULL when `is_missing_observation = true`; genuine zero sales stay `0.0`).
- **Target Label:** `forecast_target_type = "observed_fulfilled_sales"` — **never** labeled as verified unconstrained demand.
- **Latent Ground Truth Prohibition:** `sim_demand_ground_truth.csv` (`latent_demand_units`, `unfulfilled_demand_units`) is **strictly excluded** from all observable feature vectors and training tables.

---

## 3. P01 Feature Inventory (32 Features: 28 Numeric + 4 Categorical)

Grain: `(dataset, tenant_id, site_id, product_id, forecast_origin, horizon_day)` with `horizon_day ∈ {1..7}` and `target_date = forecast_origin + horizon_day - 1`.

| Group | Features | Point-in-Time Rule |
| :--- | :--- | :--- |
| **Historical Sales** (13) | `lag_1`, `lag_7`, `lag_14`, `lag_28`, `lag_56`, `roll_mean_7`, `roll_mean_14`, `roll_mean_28`, `roll_std_28`, `roll_min_28`, `roll_max_28`, `demand_trend_7_28`, `zero_rate_28` | Strictly `business_date < forecast_origin` (`rowsBetween(-k, -1)`) |
| **Inventory & Censoring** (5) | `hist_stockout_rate_28`, `hist_missing_rate_28`, `hist_avg_coverage_7`, `last_closing_inventory`, `last_stockout_censored` | Strictly prior to `forecast_origin` |
| **Target Calendar** (8 + 1 cat) | `horizon_day`, `target_dow`, `target_month`, `target_quarter`, `target_sin_woy`, `target_cos_woy`, `target_is_weekend`, `target_holiday_flag`, `target_commercial_event_flag`, `target_season_label` | Event/holiday flags gated by `cal_available_at <= origin_ts` |
| **Product / Site** (1 + 3 cat) | `sell_price_num` (gated by `cat_available_at <= origin_ts`), `tenant_id`, `site_id`, `category_id` | Point-in-time catalog availability enforced |

---

## 4. Chronological Splits & Leakage Controls

| Split | Origin Window | Max Target Date | Overlap Risk |
| :--- | :---: | :---: | :---: |
| **Train** | `2023-03-01 .. 2023-12-25` | `2023-12-31` | None (56-day warmup before `2023-03-01`) |
| **Validation** | `2024-01-01 .. 2024-12-25` | `2024-12-31` | None |
| **Final Test** (untouched during selection) | `2025-01-01 .. 2025-12-25` | `2025-12-31` | None |

- **Perturbation Negative Control (`test_step08_e2e.py`):** Adding `+99,999` to all `2025` sales and inventory rows produces **`0` differences** across all `369,600` historical (`train` + `validation`) feature vectors.
- **Fit Boundary:** `Imputer`, `StringIndexer`, `OneHotEncoder`, `VectorAssembler`, and Estimators are fitted **exclusively** on `train`.
