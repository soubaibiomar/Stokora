"""STEP 08D: Private local MLflow tracking, atomic Delta forecast publication, and D01 compatibility adapter."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
from uuid import uuid4

import mlflow
from pyspark.sql import DataFrame, functions as F

from pipelines.ml.step08 import FEATURE_CONTRACT_VERSION, P01_HORIZON_DAYS
from pipelines.ml.step08.features import SPLIT_BOUNDS
from pipelines.storage.bronze import writer_lock
from services.decision.models import ForecastInputRecord

FORECAST_MARTS = (
    "demand_forecasts_daily",
    "demand_forecasts_7d",
    "seasonal_demand_predictions",
    "model_evaluation_metrics",
)


def log_step08_mlflow_runs(
    mlflow_dir: Path,
    *,
    dataset_id: str,
    dataset_manifest: dict,
    git_rev: str,
    p01: dict,
    p02: dict | None = None,
    split_bounds=None,
) -> dict:
    """Log actual P01 & P02 experiments and artifacts to a private local MLflow file store."""
    mlflow_dir.mkdir(parents=True, exist_ok=True)
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    tracking_uri = mlflow_dir.resolve().as_uri()
    mlflow.set_tracking_uri(tracking_uri)

    ds_sha = hashlib.sha256(json.dumps(dataset_manifest.get("tables", {}), sort_keys=True).encode()).hexdigest()

    bounds = split_bounds or SPLIT_BOUNDS
    # 1. P01 Experiment
    exp_p01 = mlflow.set_experiment("stokora_step08_p01_7d_demand")
    p01_runs: dict[str, str] = {}
    for mname, info in p01["mllib_models"].items():
        sel_status = "SELECTED" if mname == p01["selected_model"] else "EVALUATED"
        with mlflow.start_run(run_name=mname) as run:
            mlflow.set_tags({
                "milestone": "STEP_08",
                "business_requirement": "P01",
                "model_lifecycle_status": sel_status,
                "dataset_id": dataset_id,
                "dataset_checksum_sha256": ds_sha,
                "feature_contract_version": FEATURE_CONTRACT_VERSION,
                "git_revision": git_rev,
                "forecast_target_type": "observed_fulfilled_sales",
                "is_simulated": "true",
            })
            mlflow.log_params({
                **{k: str(v) for k, v in info["params"].items()},
                "train_bounds": "..".join(bounds["train"]),
                "val_bounds": "..".join(bounds["validation"]),
                "test_bounds": "..".join(bounds["test"]),
                "train_rows": str(p01["split_counts"]["train_rows"]),
                "feature_count": str(p01["feature_count"]),
            })
            for split_lbl in ("validation", "test"):
                for mk, mv in info[split_lbl].items():
                    if isinstance(mv, (int, float)) and mv is not None:
                        mlflow.log_metric(f"{split_lbl}_{mk}", float(mv))
            mlflow.log_metric("train_time_s", float(info["train_time_s"]))
            mlflow.log_metric("artifact_bytes", float(info["artifact_bytes"]))
            if mname == p01["selected_model"]:
                mlflow.log_metric("reload_max_abs_diff", float(p01["reload_max_abs_diff"]))
            # Persist Spark PipelineModel metadata & directory into private MLflow artifacts
            mlflow.log_artifacts(info["artifact_path"], artifact_path="spark_pipeline_model")
            if p02 is None:
                mlflow.log_dict(p01["baselines_validation"], "validation_baselines.json")
            p01_runs[mname] = run.info.run_id

    if p02 is None:
        return {"tracking_uri": tracking_uri, "p01_experiment_id": exp_p01.experiment_id,
                "p01_run_ids": p01_runs}

    # 2. P02 Experiment
    exp_p02 = mlflow.set_experiment("stokora_step08_p02_seasonal_uplift")
    p02_runs: dict[str, str] = {}
    with mlflow.start_run(run_name="p02_rf_regressor") as run:
        mlflow.set_tags({
            "milestone": "STEP_08",
            "business_requirement": "P02",
            "model_lifecycle_status": "SELECTED",
            "dataset_id": dataset_id,
            "dataset_checksum_sha256": ds_sha,
            "git_revision": git_rev,
            "experimental_threshold": str(p02["experimental_threshold"]),
            "is_simulated": "true",
        })
        for mk, mv in p02["p02_rf_regressor"]["regression"].items():
            if isinstance(mv, (int, float)):
                mlflow.log_metric(f"test_{mk}", float(mv))
        for mk in ("precision", "recall", "f1", "coverage"):
            mv = p02["p02_rf_regressor"]["derived_classification"].get(mk)
            if isinstance(mv, (int, float)):
                mlflow.log_metric(f"test_cls_{mk}", float(mv))
        mlflow.log_artifacts(p02["p02_rf_regressor"]["artifact_path"], artifact_path="spark_pipeline_model")
        p02_runs["p02_rf_regressor"] = run.info.run_id

    for cname, cinfo in p02["classifiers"].items():
        with mlflow.start_run(run_name=cname) as run:
            mlflow.set_tags({
                "milestone": "STEP_08",
                "business_requirement": "P02",
                "model_lifecycle_status": "EVALUATED",
                "dataset_id": dataset_id,
                "git_revision": git_rev,
                "is_simulated": "true",
            })
            for mk in ("precision", "recall", "f1", "pr_auc", "coverage"):
                mv = cinfo["test"].get(mk)
                if isinstance(mv, (int, float)):
                    mlflow.log_metric(f"test_{mk}", float(mv))
            mlflow.log_artifacts(cinfo["artifact_path"], artifact_path="spark_pipeline_model")
            p02_runs[cname] = run.info.run_id

    return {
        "tracking_uri": tracking_uri,
        "p01_experiment_id": exp_p01.experiment_id,
        "p01_run_ids": p01_runs,
        "p02_experiment_id": exp_p02.experiment_id,
        "p02_run_ids": p02_runs,
    }


def publish_forecast_marts(
    spark,
    forecast_root: Path,
    *,
    dataset_id: str,
    source_snapshot_id: str,
    p01_daily_df: DataFrame,
    p01_7d_df: DataFrame,
    p02_seasonal_df: DataFrame,
    eval_metrics_rows: list[dict],
    p01_run_id: str,
    p02_run_id: str,
    before_manifest_commit=None,
) -> dict:
    """Atomically publish all 4 STEP 08 versioned forecast marts under writer_lock with manifest barrier."""
    f_root = Path(forecast_root)
    f_root.mkdir(parents=True, exist_ok=True)
    manifest_path = f_root / "forecast_snapshot_manifest"

    with writer_lock(f_root):
        identity = json.dumps([FEATURE_CONTRACT_VERSION, dataset_id, source_snapshot_id, p01_run_id, p02_run_id], sort_keys=True)
        snapshot_id = hashlib.sha256(identity.encode()).hexdigest()

        # Idempotent skip if already committed
        if (manifest_path / "_delta_log").exists():
            m_df = spark.read.format("delta").load(str(manifest_path)).where(
                (F.col("dataset") == dataset_id) & (F.col("snapshot_id") == snapshot_id) & (F.col("status") == "committed")
            )
            if not m_df.isEmpty():
                row = m_df.first()
                return {
                    "snapshot_id": snapshot_id,
                    "publish_attempt_id": row["publish_attempt_id"],
                    "written": False,
                    "mode": "idempotent_skip",
                }

        attempt_id = uuid4().hex
        now = datetime.now(timezone.utc)

        def _stamp(df: DataFrame, run_id: str) -> DataFrame:
            return (
                df.withColumn("snapshot_id", F.lit(snapshot_id))
                .withColumn("source_snapshot_id", F.lit(source_snapshot_id))
                .withColumn("publish_attempt_id", F.lit(attempt_id))
                .withColumn("mlflow_run_id", F.lit(run_id))
                .withColumn("published_at", F.lit(now))
                .withColumn("feature_contract_version", F.lit(FEATURE_CONTRACT_VERSION))
            )

        metrics_df = spark.createDataFrame(eval_metrics_rows)
        marts = {
            "demand_forecasts_daily": _stamp(p01_daily_df, p01_run_id),
            "demand_forecasts_7d": _stamp(p01_7d_df, p01_run_id),
            "seasonal_demand_predictions": _stamp(p02_seasonal_df, p02_run_id),
            "model_evaluation_metrics": _stamp(metrics_df, p01_run_id),
        }

        counts = {}
        for name, df in marts.items():
            cnt = df.count()
            parts = max(1, min(4, (cnt + 49_999) // 50_000))
            df.coalesce(parts).write.format("delta").mode("append").option("userMetadata", snapshot_id).save(str(f_root / name))
            counts[name] = cnt

        if before_manifest_commit:
            before_manifest_commit()

        manifest_row = spark.createDataFrame([{
            "snapshot_id": snapshot_id,
            "source_snapshot_id": source_snapshot_id,
            "publish_attempt_id": attempt_id,
            "dataset": dataset_id,
            "p01_mlflow_run_id": p01_run_id,
            "p02_mlflow_run_id": p02_run_id,
            "feature_contract_version": FEATURE_CONTRACT_VERSION,
            "status": "committed",
            "is_simulated": True,
            "mart_counts_json": json.dumps(counts, sort_keys=True),
            "published_at": now,
        }])
        manifest_row.coalesce(1).write.format("delta").mode("append").option("userMetadata", snapshot_id).save(str(manifest_path))

        return {
            "snapshot_id": snapshot_id,
            "publish_attempt_id": attempt_id,
            "written": True,
            "mode": "published",
            "counts": counts,
        }


def forecast_view(
    spark,
    forecast_root: Path,
    mart: str,
    *,
    tenant_id: str,
    dataset_id: str,
) -> DataFrame:
    """Authorized tenant-scoped reader pinned to the latest committed (snapshot_id, publish_attempt_id)."""
    if mart not in FORECAST_MARTS:
        raise ValueError(f"Unsupported forecast mart: {mart}")
    f_root = Path(forecast_root)
    manifest = (
        spark.read.format("delta")
        .load(str(f_root / "forecast_snapshot_manifest"))
        .where((F.col("dataset") == dataset_id) & (F.col("status") == "committed"))
        .orderBy(F.desc("published_at"))
        .first()
    )
    if manifest is None:
        raise RuntimeError(f"No committed forecast snapshot found for {dataset_id}")
    df = (
        spark.read.format("delta")
        .load(str(f_root / mart))
        .where(
            (F.col("dataset") == dataset_id)
            & (F.col("snapshot_id") == manifest["snapshot_id"])
            & (F.col("publish_attempt_id") == manifest["publish_attempt_id"])
        )
    )
    if "tenant_id" in df.columns:
        df = df.where(F.col("tenant_id") == tenant_id)
    return df


def to_d01_forecast_inputs(
    spark,
    forecast_root: Path,
    *,
    tenant_id: str,
    site_id: str,
    dataset_id: str,
    forecast_origin: str,
) -> tuple[ForecastInputRecord, ...]:
    """Typed compatibility adapter converting committed demand_forecasts_7d rows into D01 ForecastInputRecord."""
    df = (
        forecast_view(spark, forecast_root, "demand_forecasts_7d", tenant_id=tenant_id, dataset_id=dataset_id)
        .where((F.col("site_id") == site_id) & (F.col("forecast_origin") == F.lit(forecast_origin)))
        .orderBy("product_id")
    )
    rows = df.collect()
    records = []
    for r in rows:
        raw_av = r["available_at"]
        if hasattr(raw_av, "isoformat"):
            if raw_av.tzinfo is None:
                raw_av = raw_av.replace(tzinfo=timezone.utc)
            avail_iso = raw_av.isoformat()
        else:
            avail_iso = str(raw_av)
        records.append(
            ForecastInputRecord(
                tenant_id=r["tenant_id"],
                site_id=r["site_id"],
                product_id=r["product_id"],
                forecast_origin=str(r["forecast_origin"]),
                horizon_days=P01_HORIZON_DAYS,
                forecast_quantity=Decimal(str(r["predicted_7d_quantity"])),
                forecast_source=f"step08:{r['model_name']}:{r['mlflow_run_id']}",
                snapshot_id=r["snapshot_id"],
                is_simulated=bool(r["is_simulated"]),
                available_at=avail_iso,
            )
        )
    return tuple(records)
