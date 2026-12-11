# STOKORA — STEP 08 Model Evaluation (`P01` & `P02`)

**Milestone:** STEP 08 (Isolated Synthetic Predictive Intelligence with Spark MLlib & MLflow)
**Date:** 2026-12-08
**Dataset:** `simulator:sim-spec-v1-seasonal_ml-42` (`DATA-01`, `1,096` days, 3 annual cycles `2023-01-01..2025-12-31`, `is_simulated=true`, unit `each`, currency `MAD`)
**Runtime:** `stokora-spark:step08-s1` (`sha256:d4f5d2c37401674a6da25531fe0b9241ccd801922da7e1eced910e468fc34761`, Apache Spark `4.0.5`, Delta Lake, CPython `3.12.16`, OpenJDK `21.0.13.1`, `mlflow-skinny==3.18.0`)
**Evidence Source:** `${USERPROFILE}\Documents\STOKORA\docs\evidence\step-08\run\step08_results.json` (`10/10 PASS`, `errors=0`)

> **Governance Notice:** All results below apply strictly to **isolated synthetic development** authorized by the project owner. They do not validate real M5 data, do not change `SEC-01: PARTIAL`, and do not authorize canonical deployment or production release (`BLOCKED`).

---

## 1. Chronological Split & Zero-Leakage Verification (`STEP 08A`)

- **Feature Contract:** `step08-feat-v1.0` (`32` features: `28` numeric + `4` categorical; strictly `rowsBetween(-k, -1)` and `available_at <= origin_ts`; zero latent demand fields).
- **Split Integrity (no target-date overlap across partitions):**
  | Split | Min Origin | Max Origin | Max Target | Feature Rows | Scored Rows (non-null target) |
  |---|---|---|---|---:|---:|
  | Train | `2023-03-01` | `2023-12-25` | `2023-12-31` | `168,000` | `165,489` |
  | Validation | `2024-01-01` | `2024-12-25` | `2024-12-31` | `201,600` | `198,566` |
  | Held-Out Test (frozen) | `2025-01-01` | `2025-12-25` | `2025-12-31` | `201,040` | `197,984` |
- **Future Perturbation Leakage Test:** Adding `+99,999` units to all `2025` sales produced **`0` historical feature differences** (`historical_diffs=0`) across `2023–2024`.

---

## 2. P01 — 7-Day Daily Demand Forecasting (`STEP 08B`)

> *« Prédire la demande par produit et par site sur les 7 prochains jours »*

### 2.1 Overall Comparison on Identical Eligible Keys

All 4 baselines and 3 Spark MLlib `PipelineModel` contenders were evaluated on the exact same eligible keys (`198,566` validation rows, `197,984` held-out test rows, `100.0%` coverage). Model selection was performed strictly on **validation MAE** before scoring the locked 2025 test partition.

| Model | Validation MAE | Validation RMSE | Validation WAPE | Validation MASE | Validation Bias | Test MAE | Test RMSE | Test WAPE | Test MASE | Test Bias | Δ Test MAE vs Best Baseline |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_naive_lag1` | `4.7592` | `6.8547` | `36.15%` | `0.9976` | `+0.0036` | `4.8310` | `6.9977` | `36.60%` | `0.9963` | `-0.0027` | `+31.98%` |
| `baseline_seasonal_naive_lag7` | `4.8475` | `6.9320` | `36.82%` | `1.0161` | `-0.0019` | `4.9221` | `7.0816` | `37.29%` | `1.0151` | `-0.0011` | `+34.46%` |
| `baseline_moving_avg_7d` | `3.6445` | `5.1902` | `27.68%` | `0.7639` | `+0.0092` | `3.7029` | `5.2906` | `28.05%` | `0.7637` | `+0.0083` | `+1.16%` |
| `baseline_historical_28d` (Best Baseline) | `3.6164` | `5.1273` | `27.47%` | `0.7580` | `+0.0086` | `3.6606` | `5.2202` | `27.73%` | `0.7549` | `+0.0065` | `0.00%` |
| `mllib_linear_regression` (`regParam=0.1`) | `3.4105` | `4.7729` | `25.91%` | `0.7149` | `-0.4308` | `3.4470` | `4.8621` | `26.11%` | `0.7109` | `-0.4274` | `-5.83%` |
| `mllib_random_forest` (`40 trees, depth=8`) | `3.0493` | `4.3228` | `23.16%` | `0.6392` | `-0.0633` | `3.0774` | `4.4363` | `23.31%` | `0.6347` | `-0.0874` | `-15.93%` |
| **`mllib_gbt_regressor` (`35 iter, depth=5`) — SELECTED** | **`3.0304`** | **`4.2719`** | **`23.02%`** | **`0.6352`** | **`-0.0475`** | **`3.0578`** | **`4.3756`** | **`23.17%`** | **`0.6306`** | **`-0.0933`** | **`-16.47%`** |

- **Reload Reproducibility:** Serializing `mllib_gbt_regressor` (`137,253` bytes) to disk and reloading via `PipelineModel.load()` yielded `reload_max_abs_diff = 0.0` (exact bit-for-bit prediction parity).
- **Non-Negative Clipping:** Predictions are clipped at `0.0` (`negative_rate = 0.0%`).

### 2.2 Held-Out Test Segmented Breakdown (`mllib_gbt_regressor`)

#### By Forecast Horizon (`h = 1..7`)
| Horizon | Scored Rows | MAE | RMSE | WAPE | Bias |
|---|---:|---:|---:|---:|---:|
| `h = 1` | `28,285` | `3.0351` | `4.3257` | `23.00%` | `-0.0935` |
| `h = 2` | `28,284` | `3.0483` | `4.3625` | `23.09%` | `-0.0837` |
| `h = 3` | `28,284` | `3.0494` | `4.3761` | `23.08%` | `-0.0966` |
| `h = 4` | `28,283` | `3.0581` | `4.3886` | `23.15%` | `-0.0828` |
| `h = 5` | `28,284` | `3.0639` | `4.3910` | `23.21%` | `-0.0840` |
| `h = 6` | `28,282` | `3.0685` | `4.3902` | `23.27%` | `-0.1025` |
| `h = 7` | `28,282` | `3.0816` | `4.3948` | `23.37%` | `-0.1101` |

Error degrades smoothly and monotonically from `h=1` (`MAE 3.0351`) to `h=7` (`MAE 3.0816`).

#### By Tenant, Site, Category, and Stockout-Censoring Flag
| Segment Group | Segment Value | Scored Rows | MAE | RMSE | WAPE | Bias |
|---|---|---:|---:|---:|---:|---:|
| Tenant | `SIM_A` | `99,025` | `2.9670` | `4.2504` | `24.33%` | `-0.0912` |
| Tenant | `SIM_B` | `98,959` | `3.1487` | `4.4974` | `22.17%` | `-0.0954` |
| Site | `SIM_SITE_1` | `99,005` | `3.1522` | `4.5316` | `22.84%` | `-0.0989` |
| Site | `SIM_SITE_2` | `98,979` | `2.9635` | `4.2139` | `23.53%` | `-0.0877` |
| Category | `CAT_BEV` | `49,523` | `3.5485` | `4.7104` | `19.98%` | `-0.2365` |
| Category | `CAT_DRY` | `49,498` | `2.5918` | `3.5078` | `24.30%` | `+0.0235` |
| Category | `CAT_FRESH` | `49,470` | `3.2508` | `4.4089` | `22.56%` | `-0.1408` |
| Category | `CAT_HOME` | `49,493` | `2.8402` | `4.7594` | `28.51%` | `-0.0194` |
| Censoring | `stockout_censored = 0` (uncensored) | `194,381` | `2.9181` | `3.9823` | `21.97%` | `-0.2712` |
| Censoring | `stockout_censored = 1` (censored) | `3,603` | `10.5988` | `14.0180` | `119.73%` | `+9.5058` |

### 2.3 Failure Mode & Censoring Analysis (P01)

- **Stock-out Censoring Bias:** On the `3,603` test rows (`1.82%`) where a stock-out occurred on the target day, observed `units_sold` is truncated by available inventory while the model forecasts near-unconstrained demand (`bias = +9.5058`, `WAPE = 119.73%`). This confirms the documented distinction between observed sales and true unconstrained demand (`docs/ml/FEATURE_CONTRACT.md`).
- **Category Dispersion:** `CAT_HOME` exhibits higher relative error (`WAPE 28.51%`) due to lower baseline volume and steeper promotional/holiday spikes, whereas `CAT_BEV` has lower relative error (`WAPE 19.98%`) despite higher unit volume.

---

## 3. P02 — Seasonal Demand Increase Prediction (`STEP 08C`)

> *« Identifier les produits susceptibles de connaître une hausse significative de la demande lors d'une période saisonnière donnée »*

### 3.1 Formulation & Experimental Threshold

- **Grain:** `(tenant_id, site_id, product_id, target_year, target_season)`
- **Target:** Forward-looking uplift `(target_season_avg_daily_demand - prior_window_avg_daily_demand) / prior_window_avg_daily_demand` (null-safe when denominator is `0`).
- **Experimental Significant-Increase Threshold:** `>= +20.0%` (`0.20`), explicitly parameterized as an experimental threshold pending business-owner calibration.
- **Chronological Splits:** Train `2023` (`240` rows) + Validation `2024` (`320` rows) → Development `560` rows; Locked Held-Out Test `2025` (`320` rows, positive prevalence `26.25%` = `84/320`, `100.0%` coverage).

### 3.2 Held-Out Test Comparison (`2025`, `N = 320`)

| Model | Role | Precision | Recall | F1 | PR-AUC | TP | FP | FN | TN | Demand MAE | Uplift MAE |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_seasonal_naive` (prior-year uplift) | Baseline | `0.7849` | `0.8690` | `0.8249` | N/A | `73` | `20` | `11` | `216` | N/A | N/A |
| `p02_rf_regressor` (quantitative + derived flag) | Regression + Derived Flag | `0.7473` | `0.8095` | `0.7771` | N/A | `68` | `23` | `16` | `213` | `1.3356` | `0.1280` |
| `p02_logistic_classifier` | Direct Classifier | **`0.9143`** | `0.7619` | **`0.8312`** | `0.8725` | `64` | `6` | `20` | `230` | N/A | N/A |
| `p02_rf_classifier` | Direct Classifier | `0.8649` | `0.7619` | `0.8101` | **`0.9139`** | `64` | `10` | `20` | `226` | N/A | N/A |

### 3.3 Honest Trade-off & Limitations (P02)

- **Quantitative vs. Classification Trade-off:** `p02_rf_regressor` is published to `seasonal_demand_predictions` because it supplies continuous `predicted_seasonal_avg_daily` (`MAE = 1.3356`, `RMSE = 1.8596`, `bias = +0.2022`) and `predicted_uplift_pct` (`MAE = 0.1280`) alongside the thresholded flag. However, its thresholded classification F1 (`0.7771`) trails both `baseline_seasonal_naive` (`0.8249`) and `p02_logistic_classifier` (`0.8312`).
- **Small Sample Size:** With 3 annual cycles across `20` synthetic product×site×tenant series, each year yields `320` seasonal rows (`84` positives in test). Precision/recall calibration and threshold selection should be revisited once longer history or wider SKU catalogs are approved.

---

## 4. MLflow Experiment Lineage (`STEP 08D`)

| Experiment | Experiment ID | Model Name | MLflow Run ID | Artifact Size |
|---|---|---|---|---:|
| `stokora_step08_p01_7d_demand` | `590574904508071409` | `mllib_linear_regression` | `8c42dbd3b37841ff9e326a562c95a763` | `20,103 B` |
| `stokora_step08_p01_7d_demand` | `590574904508071409` | `mllib_random_forest` | `03a23750341b4461b448e4e881318ce8` | `894,863 B` |
| `stokora_step08_p01_7d_demand` | `590574904508071409` | `mllib_gbt_regressor` | `ddec81fcf1e24dcbb641f9b351a5087f` | `137,253 B` |
| `stokora_step08_p02_seasonal_uplift` | `302650104258813682` | `p02_rf_regressor` | `e36d5eb6e64d4dad9950dff0a5b8fd59` | — |
| `stokora_step08_p02_seasonal_uplift` | `302650104258813682` | `p02_logistic_classifier` | `525939d226c54af6b25ac4fa3f95ec4a` | — |
| `stokora_step08_p02_seasonal_uplift` | `302650104258813682` | `p02_rf_classifier` | `ea743b82aa184ee9a85c9a751635bac8` | — |

All runs were logged to private local storage (`file:///out/mlruns`, `MLFLOW_ALLOW_FILE_STORE=true`) with `--network none` and zero credentials or raw datasets in logs/artifacts.
