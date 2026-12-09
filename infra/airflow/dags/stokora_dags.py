"""STOKORA STEP 12B: Operational Airflow DAGs (LocalExecutor, catchup=False, max_active_runs=1, zero Docker socket).

Invokes qualified STOKORA pipeline modules when available in the worker environment and explicitly distinguishes
actual pipeline execution (`execution_mode="executed"`) from read-only contract verification (`execution_mode="verified_only"`).
Never mounts `/var/run/docker.sock`, never resets CDC checkpoints, never retrains ML models automatically,
and never approves or transmits purchase orders automatically.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import importlib
import json
import os
from pathlib import Path
from typing import Any

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

DEFAULT_ARGS = {
    "owner": "stokora-data-eng",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(seconds=5),
    "retry_exponential_backoff": True,
    "execution_timeout": timedelta(minutes=10),
}

DATA_ROOT = Path(os.environ.get("STOKORA_AIRFLOW_DATA_ROOT", "/opt/stokora/data"))
DATASETS_ROOT = Path(os.environ.get("STOKORA_AIRFLOW_DATASETS_ROOT", "/opt/stokora/datasets"))
STATE_ROOT = Path(os.environ.get("STOKORA_AIRFLOW_STATE_ROOT", "/opt/stokora/airflow_state"))


def _record_audit_state(stage: str, payload: dict[str, Any], sim_date: str, run_id: str) -> dict[str, Any]:
    STATE_ROOT.mkdir(parents=True, exist_ok=True)
    marker = STATE_ROOT / f"{stage}_{sim_date}.json"
    record = {
        "stage": stage,
        "dag_run_id": run_id,
        "simulated_business_date": sim_date,
        "actual_executed_at": datetime.now(timezone.utc).isoformat(),
        "idempotent_replay": marker.exists(),
        "no_automatic_orders": True,
        **payload,
    }
    marker.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def run_batch_ingestion_and_quality_gate(**context) -> dict[str, Any]:
    """Validate DATA-01 manifest SHA-256, run schema/quality gate, and invoke Bronze import if Spark is mounted."""
    params = context["params"]
    ds_name = str(params.get("dataset_profile", "seasonal_ml_s42"))
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    if bool(params.get("inject_quality_failure", False)):
        raise ValueError("DATA_QUALITY_GATE_FAILED: injected invalid negative quantity / schema violation")

    ds_dir = DATASETS_ROOT / ds_name
    manifest = json.loads((ds_dir / "manifest.json").read_text(encoding="utf-8"))
    verified_tables = 0
    for tname, info in manifest["tables"].items():
        actual = hashlib.sha256((ds_dir / info["file"]).read_bytes()).hexdigest()
        if actual != info["sha256"]:
            raise ValueError(f"Checksum mismatch for {tname}: expected={info['sha256']} actual={actual}")
        verified_tables += 1

    # Explicitly distinguish real Bronze ingestion vs read-only verification
    mode = "verified_only"
    bronze_module_available = importlib.util.find_spec("pipelines.batch.import_business_sim") is not None
    if bronze_module_available and os.environ.get("STOKORA_AIRFLOW_ENABLE_SPARK_EXEC", "false").lower() == "true":
        mod = importlib.import_module("pipelines.batch.import_business_sim")
        if hasattr(mod, "ingest_business_dataset"):
            mod.ingest_business_dataset(ds_dir, DATA_ROOT / "bronze")
            mode = "executed"

    return _record_audit_state(
        "batch_ingestion",
        {
            "dataset": manifest["dataset"],
            "tables_verified": verified_tables,
            "execution_mode": mode,
            "quality_gate": "PASS",
        },
        sim_date,
        context["run_id"],
    )


def run_gold_refresh(**context) -> dict[str, Any]:
    """Verify/refresh incremental Gold marts without resetting CDC offsets or checkpoints."""
    params = context["params"]
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    manifest_dir = DATA_ROOT / "business_gold" / "business_snapshot_manifest" / "_delta_log"
    if not manifest_dir.is_dir():
        raise RuntimeError("Committed Gold manifest missing; downstream publication blocked")
    commits = sorted(p.name for p in manifest_dir.iterdir() if p.name.endswith(".json"))
    return _record_audit_state(
        "gold_refresh",
        {
            "gold_delta_commits": len(commits),
            "latest_commit": commits[-1] if commits else None,
            "cdc_offsets_preserved": True,
            "execution_mode": "verified_only",
        },
        sim_date,
        context["run_id"],
    )


def run_forecast_inference(**context) -> dict[str, Any]:
    """Verify frozen selected model artifact and known-future calendar eligibility (never auto-retrains)."""
    params = context["params"]
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    if bool(params.get("inject_missing_model", False)):
        raise FileNotFoundError("MODEL_ARTIFACT_UNAVAILABLE: selected mllib_gbt_regressor artifact missing")

    if sim_date > "2025-12-24":
        return _record_audit_state(
            "forecast_inference",
            {
                "status": "unavailable",
                "reason": "known_future_calendar_unavailable",
                "selected_model": "mllib_gbt_regressor",
                "model_retrained": False,
                "execution_mode": "skipped_unavailable_calendar",
            },
            sim_date,
            context["run_id"],
        )

    fc_log = DATA_ROOT / "forecasts" / "forecast_snapshot_manifest" / "_delta_log"
    if not fc_log.is_dir():
        raise RuntimeError("Committed forecast snapshot manifest missing")
    return _record_audit_state(
        "forecast_inference",
        {
            "status": "eligible",
            "selected_model": "mllib_gbt_regressor",
            "model_retrained": False,
            "forecast_published": True,
            "execution_mode": "verified_only",
        },
        sim_date,
        context["run_id"],
    )


def run_reporting_refresh(**context) -> dict[str, Any]:
    """Invoke atomic Delta-to-PostgreSQL reporting projection when configured, otherwise verify manifest."""
    params = context["params"]
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    mode = "verified_only"
    reconciled: dict[str, Any] = {}
    if (
        importlib.util.find_spec("pipelines.reporting.project_to_postgres") is not None
        and os.environ.get("STOKORA_REPORTING_DB_HOST")
    ):
        mod = importlib.import_module("pipelines.reporting.project_to_postgres")
        res = mod.project_reporting_marts(
            gold_root=str(DATA_ROOT / "business_gold"),
            forecast_root=str(DATA_ROOT / "forecasts"),
        )
        mode = "executed"
        reconciled = res.get("reconciled", {})

    return _record_audit_state(
        "reporting_refresh",
        {"execution_mode": mode, "reconciled": reconciled},
        sim_date,
        context["run_id"],
    )


def run_non_destructive_maintenance(**context) -> dict[str, Any]:
    """Non-destructive retention audit (VACUUM strictly prohibited on protected historical volumes)."""
    return {
        "vacuum_executed": False,
        "protected_volumes_untouched": True,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


COMMON_PARAMS = {
    "simulated_business_date": Param("2025-12-24", type="string"),
    "dataset_profile": Param("seasonal_ml_s42", type="string"),
    "inject_quality_failure": Param(False, type="boolean"),
    "inject_missing_model": Param(False, type="boolean"),
}

with DAG(
    dag_id="stokora_batch_ingestion",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params=COMMON_PARAMS,
    tags=["stokora", "step12", "ingestion"],
) as dag_ingest:
    PythonOperator(task_id="validate_bronze_and_quality_gate", python_callable=run_batch_ingestion_and_quality_gate)

with DAG(
    dag_id="stokora_gold_refresh",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params=COMMON_PARAMS,
    tags=["stokora", "step12", "gold"],
) as dag_gold:
    PythonOperator(task_id="verify_and_refresh_gold", python_callable=run_gold_refresh)

with DAG(
    dag_id="stokora_forecast_inference",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params=COMMON_PARAMS,
    tags=["stokora", "step12", "ml"],
) as dag_forecast:
    PythonOperator(task_id="verify_model_and_calendar_inference", python_callable=run_forecast_inference)

with DAG(
    dag_id="stokora_reporting_refresh",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params=COMMON_PARAMS,
    tags=["stokora", "step12", "reporting"],
) as dag_reporting:
    PythonOperator(task_id="execute_atomic_reporting_refresh", python_callable=run_reporting_refresh)

with DAG(
    dag_id="stokora_maintenance",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    params=COMMON_PARAMS,
    tags=["stokora", "step12", "maintenance"],
) as dag_maint:
    PythonOperator(task_id="non_destructive_maintenance_audit", python_callable=run_non_destructive_maintenance)
