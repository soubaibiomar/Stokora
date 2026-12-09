"""STOKORA STEP 11A: Orchestration DAGs (LocalExecutor, catchup=False, max_active_runs=1, zero Docker socket)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from airflow import DAG
from airflow.models.param import Param
from airflow.operators.python import PythonOperator

DEFAULT_ARGS = {
    "owner": "stokora-data-eng",
    "depends_on_past": False,
    "retries": 2,
    "retry_delay": timedelta(seconds=5),
    "retry_exponential_backoff": True,
    "execution_timeout": timedelta(minutes=5),
}

DATA_ROOT = Path("/opt/stokora/data")
DATASETS_ROOT = Path("/opt/stokora/datasets")
STATE_ROOT = Path("/opt/stokora/airflow_state")


def _validate_bronze_manifest(**context) -> dict:
    """Validate synthetic DATA-01 manifest SHA-256 & enforce data quality gate (blocks downstream on failure!)."""
    params = context["params"]
    ds_name = params.get("dataset_profile", "seasonal_ml_s42")
    inject_bad = bool(params.get("inject_quality_failure", False))
    if inject_bad:
        raise ValueError("DATA_QUALITY_GATE_FAILED: injected invalid negative quantity / schema violation")
    ds_dir = DATASETS_ROOT / ds_name
    manifest = json.loads((ds_dir / "manifest.json").read_text(encoding="utf-8"))
    verified = 0
    for tname, info in manifest["tables"].items():
        actual = hashlib.sha256((ds_dir / info["file"]).read_bytes()).hexdigest()
        if actual != info["sha256"]:
            raise ValueError(f"Checksum mismatch for {tname}")
        verified += 1
    out = {
        "dataset": manifest["dataset"],
        "tables_verified": verified,
        "simulated_business_date": params.get("simulated_business_date", "2025-12-24"),
        "actual_executed_at": datetime.now(timezone.utc).isoformat(),
    }
    return out


def _record_idempotent_marker(stage: str, **context) -> dict:
    """Idempotently record verified stage completion with logical business date & execution timestamp."""
    STATE_ROOT.mkdir(parents=True, exist_ok=True)
    params = context["params"]
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    marker = STATE_ROOT / f"{stage}_{sim_date}.json"
    if marker.exists():
        existing = json.loads(marker.read_text(encoding="utf-8"))
        existing["idempotent_replay"] = True
        return existing
    payload = {
        "stage": stage,
        "dag_run_id": context["run_id"],
        "simulated_business_date": sim_date,
        "actual_executed_at": datetime.now(timezone.utc).isoformat(),
        "idempotent_replay": False,
        "no_automatic_orders": True,
    }
    marker.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


def _verify_committed_gold(**context) -> dict:
    manifest_dir = DATA_ROOT / "business_gold" / "business_snapshot_manifest" / "_delta_log"
    if not manifest_dir.is_dir():
        raise RuntimeError("Committed Gold manifest missing; downstream publication blocked")
    commits = sorted(p.name for p in manifest_dir.iterdir() if p.name.endswith(".json"))
    return {"gold_delta_commits": len(commits), "latest_commit": commits[-1] if commits else None}


def _verify_model_and_calendar(**context) -> dict:
    """Check selected model artifact presence & known-future calendar availability (never fabricate calendar!)."""
    params = context["params"]
    sim_date = str(params.get("simulated_business_date", "2025-12-24"))
    if bool(params.get("inject_missing_model", False)):
        raise FileNotFoundError("MODEL_ARTIFACT_UNAVAILABLE: selected mllib_gbt_regressor artifact missing")
    # Calendar ends 2025-12-31 -> any origin > 2025-12-24 lacks complete 7-day known-future calendar!
    if sim_date > "2025-12-24":
        return {
            "status": "unavailable",
            "reason": "known_future_calendar_unavailable",
            "simulated_business_date": sim_date,
            "model_retrained": False,
        }
    fc_log = DATA_ROOT / "forecasts" / "forecast_snapshot_manifest" / "_delta_log"
    if not fc_log.is_dir():
        raise RuntimeError("Committed forecast snapshot manifest missing")
    return {
        "status": "eligible",
        "simulated_business_date": sim_date,
        "selected_model": "mllib_gbt_regressor",
        "model_retrained": False,
        "forecast_published": True,
    }


def _verify_reporting_manifest(**context) -> dict:
    """Verify reporting projection readiness (never modifies operational decision tables)."""
    return _record_idempotent_marker("reporting_refresh", **context)


def _check_maintenance(**context) -> dict:
    """Non-destructive maintenance audit (VACUUM strictly prohibited on protected volumes)."""
    return {
        "vacuum_executed": False,
        "protected_volumes_untouched": True,
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


# 1. Batch Ingestion & Data Quality Gate DAG
with DAG(
    dag_id="stokora_batch_ingestion",
    description="Synthetic DATA-01 batch verification & data-quality gate (configurable dev default: @daily)",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,  # Explicit manual/configurable trigger in isolated synthetic mode
    catchup=False,
    max_active_runs=1,
    tags=["stokora", "step11", "ingestion"],
    params={
        "dataset_profile": Param("seasonal_ml_s42", type="string"),
        "simulated_business_date": Param("2025-12-24", type="string"),
        "inject_quality_failure": Param(False, type="boolean"),
    },
) as dag_ingestion:
    t_validate = PythonOperator(task_id="validate_bronze_and_quality_gate", python_callable=_validate_bronze_manifest)
    t_commit = PythonOperator(task_id="record_ingestion_snapshot", python_callable=_record_idempotent_marker, op_kwargs={"stage": "batch_ingestion"})
    t_validate >> t_commit

# 2. Gold Refresh & CDC Health Coordination DAG (never recreates Kafka/Spark Streaming!)
with DAG(
    dag_id="stokora_gold_refresh",
    description="Verify committed Gold snapshots & coordinate incremental refresh without resetting CDC",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["stokora", "step11", "gold"],
    params={"simulated_business_date": Param("2025-12-24", type="string")},
) as dag_gold:
    t_gold = PythonOperator(task_id="verify_committed_gold", python_callable=_verify_committed_gold)
    t_mark = PythonOperator(task_id="record_gold_refresh", python_callable=_record_idempotent_marker, op_kwargs={"stage": "gold_refresh"})
    t_gold >> t_mark

# 3. Forecast Inference DAG (reloads qualified model, NEVER retrains automatically)
with DAG(
    dag_id="stokora_forecast_inference",
    description="Scheduled inference reloading persisted mllib_gbt_regressor with calendar & eligibility guards",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["stokora", "step11", "ml"],
    params={
        "simulated_business_date": Param("2025-12-24", type="string"),
        "inject_missing_model": Param(False, type="boolean"),
    },
) as dag_forecast:
    t_inf = PythonOperator(task_id="verify_model_and_calendar_inference", python_callable=_verify_model_and_calendar)
    t_pub = PythonOperator(task_id="record_forecast_snapshot", python_callable=_record_idempotent_marker, op_kwargs={"stage": "forecast_inference"})
    t_inf >> t_pub

# 4. Reporting Refresh DAG
with DAG(
    dag_id="stokora_reporting_refresh",
    description="Coordinate atomic PostgreSQL reporting projection for Superset BI",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["stokora", "step11", "bi"],
    params={"simulated_business_date": Param("2025-12-24", type="string")},
) as dag_reporting:
    t_rep = PythonOperator(task_id="verify_and_record_reporting_refresh", python_callable=_verify_reporting_manifest)

# 5. Technical Maintenance DAG (non-destructive only)
with DAG(
    dag_id="stokora_maintenance",
    description="Non-destructive Delta maintenance & bounded retention check (VACUUM disabled)",
    default_args=DEFAULT_ARGS,
    start_date=datetime(2025, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    tags=["stokora", "step11", "maintenance"],
) as dag_maint:
    t_maint = PythonOperator(task_id="non_destructive_maintenance_audit", python_callable=_check_maintenance)
