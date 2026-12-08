# STOKORA — Integrated Forecast & Time-Aware Decision Contract (`STEP 09`)

**Contract Version:** `step09-elig-v1.0` / `d01-milp-v1.1-timephased`
**Date:** 2026-12-08
**Scope:** Owner-authorized isolated synthetic development (`gemini/step09`). Canonical deployment and production release remain `BLOCKED`.

---

## 1. Horizon Completeness & Cardinality Reconciliation (`STEP 09A`)

Published STEP 08 locked 2025 test predictions on `simulator:sim-spec-v1-seasonal_ml-42`:

| Metric | Exact Count | Accounting |
|---|---:|---|
| Total daily scored forecast rows (`demand_forecasts_daily`) | `197,984` | `180,768 + 17,216` |
| Total `(tenant, site, product, origin)` groups | `28,720` | `359` origins × `80` series |
| **Complete 7-day horizons (`demand_forecasts_7d`)** | **`25,824`** | `25,824 × 7 = 180,768` daily rows (`0` duplicates, `0` continuity violations) |
| **Excluded incomplete horizons** | **`2,896`** | `160` groups with `5` days + `2,736` groups with `6` days (`17,216` daily rows) |

- **Strict Rule:** A partial sum (`< 7` distinct contiguous horizon days) is **never** published or served as a complete 7-day forecast. Requesting an incomplete `(site, product, origin)` returns HTTP `422 incomplete_forecast_horizon` / solver `UNAVAILABLE`.
- **Forward-Looking Inference (`run_forward_inference`):** Reloads the persisted `mllib_gbt_regressor` `PipelineModel` without requiring future target observations (`y_observed_units`), yielding `560` daily / `80` complete 7-day rows for `2025-12-24` (zero dropped), and returning explicit `unavailable (known_future_calendar_unavailable)` for `2025-12-28` where 2026 calendar events do not exist. True `generated_at` UTC is stored separately from simulated business date `forecast_origin`.

---

## 2. Decision-Time Forecast Eligibility & Stock-Out Censoring Contract

Evaluated strictly from information available at `decision_timestamp` (never future realized stockouts or errors):

| Check | Rule | Outcome on Violation |
|---|---|---|
| Horizon completeness | `7` distinct contiguous days `1..7` | `unavailable` (`incomplete_horizon`) |
| Temporal leakage | `available_at <= decision_timestamp` | `ineligible` (`future_forecast_leakage`) |
| Freshness | `(decision_date - origin_date) <= max_forecast_age_days` (`7d`) | `ineligible` (`stale_forecast`) |
| Provenance & model | Matches committed `snapshot_id` & compatible `model_name` | `ineligible` (`snapshot_mismatch`) |
| Cold-start & missingness | `has_sufficient_history=True`, `hist_missing_rate_28 <= 0.25` | `ineligible` |
| Severe censoring | `hist_stockout_rate_28 >= 0.30` | `ineligible` (`severe_historical_stockout_censoring`) |
| Moderate censoring | `0 < hist_stockout_rate_28 < 0.30` or `last_stockout_censored == 1` | `eligible_with_censoring_warning` |

- **Censoring Notice:** STEP 08 measured uncensored MAE `2.9181` vs stockout-censored MAE `10.5988` (WAPE `119.73%`). Replenishment optimization operates on **controlled synthetic observed fulfilled sales** and is **never** labeled verified unconstrained-demand optimization. Zero uncalibrated confidence scores or invented prediction intervals are emitted.

---

## 3. P02 Dual-Model Seasonal Contract (`step09-p02-dual-v1.0`)

- Preserves both model identities side-by-side:
  - Regression (`p02_rf_regressor`, `e36d5eb6…`): `predicted_seasonal_demand_daily`, `predicted_seasonal_uplift_pct`, `regression_derived_increase_flag` (at experimental `+20%` threshold).
  - Classification (`p02_logistic_classifier`, `525939d2…`): `classification_increase_flag`, `classification_raw_score` (`probability_calibrated = False`).
- Disagreement between thresholded regression and direct classification is flagged explicitly (`models_agree = False`, `disagreement_note = "regression_threshold_and_classifier_disagree"`).

---

## 4. Revised Time-Aware Mathematical Formulation (`d01-milp-v1.1-timephased`)

For each product $i$ with daily ceiling-rounded forecast $d_{i,1}, \dots, d_{i,H}$, opening inventory $I_{i,0}$, expected receipts $r_{i,1}, \dots, r_{i,H}$ (when receipt dates are missing and $R_i > 0$, conservatively placed at day $\min(H, \max(1, L_i))$ with `receipt_schedule_missing_conservative_treatment`), safety stock $S_i$, lead time $L_i$, MOQ $M_i$, order multiple $k_i$, and exact integer minor-unit cost $c_i$:

1. **Pre-Arrival Balance ($t = 1, \dots, \min(L_i, H)$):**
   $$I_{i,t} = \max(0, I_{i,t-1} + r_{i,t} - d_{i,t}), \qquad s_{i,\text{pre}} = \sum_{t=1}^{\min(L_i, H)} \max(0, d_{i,t} - (I_{i,t-1} + r_{i,t}))$$
   $s_{i,\text{pre}}$ is explicitly reported as `pre_arrival_unpreventable_shortage` (procurement cannot prevent shortages before `earliest_arrival_day` $= L_i + 1$).
2. **Actionable Post-Arrival Net Requirement ($L_i < H$):**
   $$N_i = \max\!\left(0,\; \sum_{t=L_i+1}^{H} d_{i,t} + S_i - I_{i,L_i} - \sum_{t=L_i+1}^{H} r_{i,t}\right)$$
   If $L_i \ge H$, `earliest_arrival_day = None` and the product is excluded (`lead_time_exceeds_horizon`).
3. **MILP Constraints & Objective:**
   - Binary order indicator $y_i \in \{0,1\}$, integer lots $z_i \in \mathbb{Z}_{\ge 0}$, order quantity $q_i = k_i z_i$, uncovered units $u_i \in [0, N_i]$:
   - Exact integer budget: $\sum_i c_i k_i z_i \le B_{\text{minor}}$
   - MOQ & bounds: $z_{i,\min} y_i \le z_i \le z_{i,\max} y_i$, $u_i + k_i z_i \ge N_i$
   - Strictly scaled lexicographic objective: $\min \sum_i (W \cdot w_i + \varepsilon_{\text{tie}} \cdot i) u_i + \varepsilon_{\text{cost}} \sum_i c_i k_i z_i$ with verified invariant $\text{max\_secondary} < 0.01 \cdot W \cdot \min_i w_i$.
   - When $q_i > N_i$ due to MOQ/multiple, `moq_overstock_units` $= q_i - N_i$ is explicitly exposed.
   - `optimality_gap` is reported with explicit `optimality_gap_unit = "relative_fraction"` (`1.0` = `100%`, never `1%`).
