# STOKORA — STEP 08 Performance & Resource Baseline

**Milestone:** STEP 08 (Predictive Intelligence with Spark MLlib and MLflow)
**Date:** 2026-12-08
**Candidate Image:** `stokora-spark:step08-s1` (`sha256:d4f5d2c37401674a6da25531fe0b9241ccd801922da7e1eced910e468fc34761`)
**Container Limits:** `--memory 3328m --cpus 2 --network none --read-only --tmpfs /tmp:size=1024m`
**Host Context:** 16 GiB RAM Windows host (Docker Desktop WSL2; run standalone without concurrent Trivy/Spark workloads)
**Dataset:** `simulator:sim-spec-v1-seasonal_ml-42` (`1,096` days, `613,760` feature rows, `197,984` test forecast rows)

---

## 1. Image Size & Dependency Footprint

| Image | Exact Digest | Size (Bytes) | Size (MB) | Delta vs `business01-s1` |
|---|---|---:|---:|---:|
| `stokora-spark:step08-s1` | `sha256:d4f5d2c37401674a6da25531fe0b9241ccd801922da7e1eced910e468fc34761` | `1,933,431,343` | `1,933.4 MB` | `+mlflow-skinny==3.18.0` + 20 wheels (`581` SBOM components) |

---

## 2. Stage-by-Stage Execution Latency (`n = 1` standalone qualification run)

| Stage | Operation | Wall Time (s) | Throughput / Output |
|---|---|---:|---|
| STEP 08A | Bronze/Silver ingestion (`seasonal_ml`, 8 tables) | `20.193` | `1,096` days × 20 series |
| STEP 08A | Distributed Spark SQL Window feature generation | `9.620` | `613,760` rows × `32` features (`63,800` rows/s) |
| STEP 08B | 4 P01 baselines (validation + test) | `3.023` | `198,566` val + `197,984` test rows |
| STEP 08B | `mllib_linear_regression` (train / val / test) | `6.759` / `2.796` / `2.729` | Artifact `20,103` B |
| STEP 08B | `mllib_random_forest` (train / val / test) | `12.007` / `3.281` / `2.827` | Artifact `894,863` B |
| STEP 08B | `mllib_gbt_regressor` (train / val / test) | `16.129` / `2.207` / `2.071` | Artifact `137,253` B |
| STEP 08B | Selected model batch inference (daily + 7d) | `6.462` | `197,984` daily + `25,824` 7d rows (`30,638` rows/s) |
| STEP 08C | `p02_rf_regressor` train | `1.342` | `560` dev / `320` test rows |
| STEP 08C | `p02_logistic_classifier` train | `2.132` | `560` dev / `320` test rows |
| STEP 08C | `p02_rf_classifier` train | `1.756` | `560` dev / `320` test rows |
| **Full E2E** | **All 10 checks (incl. leakage test, MLflow, crash/retry Delta publish, tenant isolation, D01 MILP)** | **`170.142`** | **`10/10 PASS`, `errors=0`** |

---

## 3. Memory & Operational Envelope

- **Measured Container Peak Memory (`cgroup_memory_peak_mib`):** **`2,026.1 MiB`** (`60.9%` of the `3,328 MiB` container ceiling).
- **Host Contention Note (Observed):** Running an offline Trivy SBOM/vulnerability scan simultaneously with a `3,328 MiB` Spark MLlib container on the 16 GiB host (alongside 16 unrelated containers) caused a transient `java.io.IOException: Cannot allocate memory` during CSV read. Running Spark MLlib standalone completed cleanly with `1,302 MiB` headroom inside the container. **Operational rule:** Run offline Trivy scans and Spark MLlib training sequentially on 16 GiB hosts.
- **No Formal Numeric Budget Yet:** Per Performance Standard V1.0 §1.2, these figures constitute the initial measured STEP 08 baseline (`I3`); formal SLO budgets require owner approval.
