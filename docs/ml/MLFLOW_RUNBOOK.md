# STOKORA — Private Local MLflow Runbook (`STEP 08`)

**Package:** `mlflow-skinny==3.18.0` (hash-locked in `infra/docker/mlflow-py312.lock`, installed into `/opt/mlflow` in `stokora-spark:step08-s1` with zero new OS packages and zero new CVEs).  
**Tracking Architecture:** Private local file store (`file://<private_evidence_dir>/mlruns`, `MLFLOW_ALLOW_FILE_STORE=true`). **No public MLflow UI or tracking server is exposed.**

---

## 1. Logged Metadata & Model Lifecycle

Every P01 and P02 run records:
- **Identifiers:** `experiment_id`, `run_id`, `dataset_id`, `dataset_checksum_sha256`, `feature_contract_version`, `git_revision`.
- **Lifecycle Tag (`model_lifecycle_status`):** `EXPERIMENTAL` → `EVALUATED` → `SELECTED` / `REJECTED` / `UNAVAILABLE`. Training success alone never auto-promotes a model to production.
- **Parameters:** model hyperparameters, `seed=42`, chronological split boundaries (`train`, `validation`, `test`), `train_rows`, `feature_count`.
- **Metrics:** validation & test `MAE`, `RMSE`, `WAPE`, `MASE`, `bias`, `coverage`, `train_time_s`, `artifact_bytes`, `reload_max_abs_diff` (P01); `demand_mae`, `demand_rmse`, `uplift_mae`, `precision`, `recall`, `f1`, `pr_auc` (P02).
- **Artifacts:** Full Spark `PipelineModel` directory persisted under `spark_pipeline_model/` inside the private run artifact directory.

---

## 2. Security & Reproducibility Rules

- **Never** deserialize untrusted external model artifacts (`PipelineModel.load` only from verified local run artifact directories).
- **Never** commit `mlruns/` artifacts or credentials into Git (kept in local evidence directory).
- **Reload Verification:** Selected Spark `PipelineModel` is reloaded from disk and scored on the held-out test split, asserting `max_abs_diff < 1e-9` against in-memory predictions.
- **Future Drift & Retraining (Planned):** Automated drift monitoring and scheduled retraining are **not** implemented in STEP 08; future orchestration (STEP 11 Airflow) will trigger versioned runs and compare validation metrics against the active `SELECTED` model before human-approved promotion.
