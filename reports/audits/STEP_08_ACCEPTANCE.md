# STOKORA — STEP 08 Acceptance Report

**Milestone:** STEP 08 — Predictive Intelligence with Spark MLlib and MLflow (`STEP 08A`–`STEP 08D`)
**Date:** 2026-12-08
**Implementation Agent:** Gemini 4
**Branch:** `gemini/step08` (uncommitted, branched from `DECISION-01` local commit `68b0a1282104129c6f2cae06c1d8c351da4d8e0c`)
**Candidate Runtime Image:** `stokora-spark:step08-s1` (`sha256:d4f5d2c37401674a6da25531fe0b9241ccd801922da7e1eced910e468fc34761`, `1,933,431,343` bytes)

---

## 1. Governance Separation & Status Summary

Per explicit project-owner authorization, **isolated synthetic development eligibility** is separated from **canonical deployment eligibility** and **production release eligibility**:

| Gate / Scope | Status | Evidence / Rationale |
|---|---|---|
| **STEP 08A** (Features, Chronological Splits & Leakage Controls) | **PASS** | `32` leak-free Spark SQL Window features, `613,760` feature rows, `historical_diffs=0` on `+99,999` 2025 perturbation |
| **STEP 08B** (P01 7-Day Baselines & Spark MLlib Models) | **PASS** | 4 baselines + 3 Spark MLlib PipelineModels on `197,984` test rows; `mllib_gbt_regressor` MAE `3.0578` (`-16.47%` vs best baseline), reload diff `0.0` |
| **STEP 08C** (P02 Seasonal Demand Increase Models) | **PASS** | `baseline_seasonal_naive` + `p02_rf_regressor` + 2 classifiers on `320` 2025 seasonal rows; `p02_logistic_classifier` F1 `0.8312`, `p02_rf_classifier` PR-AUC `0.9139`, `p02_rf_regressor` demand MAE `1.3356` |
| **STEP 08D** (MLflow Tracking, Atomic Delta Marts & D01 Compatibility) | **PASS** | 6 MLflow `3.18.0` runs (`file://`, `--network none`), pre-barrier crash + idempotent retry, `SIM_A`/`SIM_B` isolation, live D01 HiGHS `OPTIMAL` solve (`160u`, `6,623.70/80,724.81 MAD`, `pending_human_approval`) |
| **Overall STEP 08 (Isolated Synthetic Development)** | **PASS** | `10/10` E2E checks PASS (`wall_s=170.142`, peak `2,026.1 MiB`), `0` new CVEs, all prior regressions & frozen parity PASS |
| **P01 Business Requirement** | **PARTIAL** | Isolated synthetic MLlib/MLflow/Delta marts PASS; API/UI integration & real data rights PLANNED/BLOCKED |
| **P02 Business Requirement** | **PARTIAL** | Isolated synthetic seasonal models/marts PASS; business threshold calibration, API/UI & real data rights PLANNED/BLOCKED |
| **SEC-01 Security Gate** | **PARTIAL** | Unchanged: `0` CRITICAL / `24` HIGH / `16` distinct (all upstream-blocked Spark/Hadoop/Parquet JARs; `0` new CVEs from MLflow) |
| **Supply-Chain Assurance** | **FAIL** | Unchanged: zero-CRITICAL / zero-HIGH policy retained without waivers |
| **Canonical Deployment Eligibility** | **BLOCKED** | Unchanged: canonical `stokora-local` untouched on `stokora:local` |
| **Production Release Eligibility** | **BLOCKED** | Unchanged: real M5 data rights, IdP, and supply-chain clearance remain blocked |

---

## 2. Deliverables & Architecture

1. **Hash-Locked MLflow Runtime (`infra/docker/mlflow-py312.lock`, `infra/docker/Dockerfile`):**
   - Added `ml-ubi-python` and `ml-ubi-runtime` stages extending `api-ubi-runtime` with `mlflow-skinny==3.18.0` + 20 SHA-256 hash-locked Linux `cp312` x86_64 wheels in `/opt/mlflow` (non-root UID `1002`, zero OS packages added, zero Flask/SQLAlchemy/pyarrow bloat).
   - Added `services/web/` to `.dockerignore`, reducing Spark Docker build context by `805 MB`.
2. **STEP 08 Pipeline Modules (`pipelines/ml/step08/`):**
   - `features.py` (STEP 08A): distributed Spark SQL Window feature generator (`step08-feat-v1.0`, `32` features, strict `available_at <= origin_ts`, chronological splits `2023` / `2024` / `2025`, zero latent demand features).
   - `p01_forecasting.py` (STEP 08B): 4 baselines + 3 Spark MLlib PipelineModels (`LinearRegression`, `RandomForestRegressor`, `GBTRegressor`), segmented evaluation, reload parity check, daily + 7d aggregated forecasts.
   - `p02_seasonal.py` (STEP 08C): forward-looking seasonal uplift target (configurable experimental `+20%` threshold), prior-year seasonal naive baseline, `RandomForestRegressor`, `LogisticRegression`, `RandomForestClassifier`, Precision/Recall/F1/PR-AUC/Confusion Matrix.
   - `publish.py` (STEP 08D): private local MLflow `3.18.0` tracking (`MLFLOW_ALLOW_FILE_STORE=true`), atomic Delta publication of 4 marts (`demand_forecasts_daily`, `demand_forecasts_7d`, `seasonal_demand_predictions`, `model_evaluation_metrics`) + `forecast_snapshot_manifest` barrier with `publish_attempt_id`, `forecast_view()` tenant isolation, and typed `to_d01_forecast_inputs()` adapter.
3. **Documentation:**
   - [FEATURE_CONTRACT.md](../../docs/ml/FEATURE_CONTRACT.md)
   - [MODEL_EVALUATION.md](../../docs/ml/MODEL_EVALUATION.md)
   - [FORECAST_PUBLICATION_CONTRACT.md](../../docs/ml/FORECAST_PUBLICATION_CONTRACT.md)
   - [MLFLOW_RUNBOOK.md](../../docs/ml/MLFLOW_RUNBOOK.md)
   - [STEP_08_BASELINE.md](../performance/STEP_08_BASELINE.md)

---

## 3. Verification Matrix (`tests/integration/ml/test_step08_e2e.py`)

Executed standalone in an isolated `--network none --read-only --cap-drop ALL --security-opt no-new-privileges:true --memory 3328m --cpus 2` container on `stokora-spark:step08-s1`:

| # | Check | Status | Observed Evidence |
|---|---|---|---|
| 1 | `step08a_dataset_sha256_manifest` | **PASS** | `dataset=simulator:sim-spec-v1-seasonal_ml-42`, `8` tables SHA-256 verified |
| 2 | `step08a_no_latent_demand_features` | **PASS** | `n_features=32`, zero forbidden latent/target columns |
| 3 | `step08a_chronological_split_integrity` | **PASS** | Train `168,000` (`2023-03-01..2023-12-25`), Val `201,600` (`2024-01-01..2024-12-25`), Test `201,040` (`2025-01-01..2025-12-25`) |
| 4 | `step08a_future_perturbation_zero_leakage` | **PASS** | `historical_diffs=0` under `+99,999` 2025 sales perturbation |
| 5 | `step08b_p01_trained_and_selected` | **PASS** | `selected=mllib_gbt_regressor`, `val_mae=3.030357`, `test_mae=3.057842`, `reload_diff=0.0` |
| 6 | `step08c_p02_seasonal_evaluated` | **PASS** | `selected=p02_rf_regressor`, `preds=320`, `demand_mae=1.33562`, `cls_f1=0.777143`, `p02_logistic_classifier` F1 `0.831169` |
| 7 | `step08d_mlflow_runs_logged` | **PASS** | `p01_exp=590574904508071409` (3 runs), `p02_exp=302650104258813682` (3 runs) |
| 8 | `step08d_atomic_publish_crash_retry_idempotent` | **PASS** | `crashed=True` pre-barrier rejected; retry `attempt=5e92494e` published (`197,984` daily, `25,824` 7d, `320` seasonal, `3` metrics); duplicate call skipped idempotently |
| 9 | `step08d_forecast_tenant_isolation` | **PASS** | `SIM_A=12,951` rows, `SIM_B=12,873` rows, cross-tenant zero bleed |
| 10 | `step08d_d01_forecast_compatibility` | **PASS** | `20` inputs from `2025-12-25` forecast mart → D01 HiGHS `OPTIMAL`, `6,623.70 / 80,724.81 MAD`, `160u`, `pending_human_approval` |

---

## 4. Security, Supply-Chain & Non-Regression Evidence

- **Offline Trivy `0.77.0` Scan (`step08-s1-final` on `sha256:d4f5d2c3…`):** `verify_scan.py` **PASS** integrity; **`0` CRITICAL / `24` HIGH / `16` distinct** (`581` SBOM components; `0` new CVEs introduced by `mlflow-skinny==3.18.0` + 20 wheels).
- **Non-Regressions & Integrity:** Verified in the companion regression run (business contracts `3/3`, STEP 02 contracts `18/18`, CDC health `15/15`, DECISION-01 solver `24/24`, frozen STEP 07 4-hash parity, `74/74` protected historical hashes, Gitleaks `v8.30.1` `0` leaks, canonical `stokora-local` untouched).
