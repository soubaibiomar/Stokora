"""STEP 08 End-to-End Qualification Suite (STEP 08A -> 08B -> 08C -> 08D).

Executes inside the hardened isolated stokora-spark:step08-s1 container (--network none --read-only)
against the materialized DATA-01 seasonal_ml_s42 dataset.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.ml.step08 import FEATURE_CONTRACT_VERSION, P02_DEFAULT_EXPERIMENTAL_THRESHOLD
from pipelines.ml.step08.features import (
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    SPLIT_BOUNDS,
    build_p01_feature_frame,
)
from pipelines.ml.step08.p01_forecasting import run_p01_experiments
from pipelines.ml.step08.p02_seasonal import run_p02_experiments
from pipelines.ml.step08.publish import (
    forecast_view,
    log_step08_mlflow_runs,
    publish_forecast_marts,
    to_d01_forecast_inputs,
)
from pipelines.silver.business import build_silver_business, unpersist_silver
from pipelines.storage.bronze import spark_session
from services.decision import OptimizationScenario, SolverStatus, solve_replenishment
from services.decision.fixtures import load_data01_scenario_with_controlled_forecast


def main() -> int:
    t_all = time.perf_counter()
    work = Path(tempfile.mkdtemp(prefix="step08_e2e_", dir="/tmp"))
    out_dir = Path(os.environ.get("STEP08_OUT_DIR", str(work / "out")))
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = Path(os.environ.get("STEP08_DATASETS_DIR", "/datasets"))
    ds_dir = datasets_dir / "seasonal_ml_s42"
    git_rev = os.environ.get("STEP08_GIT_REV", "68b0a12")

    report: dict = {
        "python": sys.version.split()[0],
        "feature_contract_version": FEATURE_CONTRACT_VERSION,
        "split_bounds": SPLIT_BOUNDS,
        "checks": {},
        "step08a": {},
        "step08b": {},
        "step08c": {},
        "step08d": {},
        "errors": [],
    }

    def record(name: str, passed: bool, detail: str = "") -> None:
        report["checks"][name] = {"status": "PASS" if passed else "FAIL", "detail": detail}
        if not passed:
            report["errors"].append(f"{name}: {detail}")
        print(f"[{'PASS' if passed else 'FAIL'}] {name} — {detail}", flush=True)

    # =========================================================================
    # STEP 08A: Dataset verification, distributed features & leakage controls
    # =========================================================================
    manifest = json.loads((ds_dir / "manifest.json").read_text(encoding="utf-8"))
    dataset_id = str(manifest["dataset"])
    sha_ok = True
    for tname, tinfo in manifest["tables"].items():
        actual_sha = hashlib.sha256((ds_dir / tinfo["file"]).read_bytes()).hexdigest()
        if actual_sha != tinfo["sha256"]:
            sha_ok = False
    record("step08a_dataset_sha256_manifest", sha_ok, f"dataset={dataset_id} tables={len(manifest['tables'])}")

    no_latent_in_feats = all("latent" not in c and "ground_truth" not in c for c in (*NUMERIC_FEATURES, *CATEGORICAL_FEATURES))
    record("step08a_no_latent_demand_features", no_latent_in_feats, f"n_features={len(NUMERIC_FEATURES) + len(CATEGORICAL_FEATURES)}")

    spark = spark_session()
    try:
        bronze_root = work / "bronze"
        t_ing0 = time.perf_counter()
        ingest_business_sim(spark, ds_dir, bronze_root)
        silver = build_silver_business(spark, bronze_root, dataset_id)
        t_feat0 = time.perf_counter()
        feat_df = build_p01_feature_frame(silver).cache()
        total_feat_rows = feat_df.count()
        feat_s = round(time.perf_counter() - t_feat0, 3)

        # Verify zero boundary overlap across train / validation / test
        bounds_rows = (
            feat_df.where(F.col("split").isin("train", "validation", "test"))
            .groupBy("split")
            .agg(
                F.min("forecast_origin").alias("min_origin"),
                F.max("forecast_origin").alias("max_origin"),
                F.max("target_date").alias("max_target"),
                F.count("*").alias("rows"),
            )
            .collect()
        )
        split_summary = {
            r["split"]: {
                "min_origin": str(r["min_origin"]),
                "max_origin": str(r["max_origin"]),
                "max_target": str(r["max_target"]),
                "rows": int(r["rows"]),
            }
            for r in bounds_rows
        }
        split_ok = (
            split_summary["train"]["max_target"] <= "2023-12-31"
            and split_summary["validation"]["min_origin"] >= "2024-01-01"
            and split_summary["validation"]["max_target"] <= "2024-12-31"
            and split_summary["test"]["min_origin"] >= "2025-01-01"
            and split_summary["test"]["max_target"] <= "2025-12-31"
        )
        record("step08a_chronological_split_integrity", split_ok, json.dumps(split_summary))

        # Independent Leakage Negative Control: perturb ALL 2025 sales & inventory (+99999) and verify
        # ZERO feature vector differences on ALL 2023 & 2024 historical origins!
        pert_silver = dict(silver)
        pert_silver["sim_sales_daily"] = silver["sim_sales_daily"].withColumn(
            "units_sold",
            F.when(F.col("business_date") >= F.lit("2025-01-01"), F.col("units_sold") + F.lit(99999)).otherwise(F.col("units_sold")),
        )
        pert_silver["sim_inventory_daily"] = silver["sim_inventory_daily"].withColumn(
            "closing_inventory",
            F.when(F.col("business_date") >= F.lit("2025-01-01"), F.col("closing_inventory") + F.lit(99999)).otherwise(F.col("closing_inventory")),
        )
        pert_feat_df = build_p01_feature_frame(pert_silver)
        key_cols = ["dataset", "tenant_id", "site_id", "product_id", "forecast_origin", "horizon_day"]
        check_cols = ["lag_1", "lag_7", "lag_28", "roll_mean_7", "roll_mean_28", "last_closing_inventory", "hist_stockout_rate_28"]
        orig_hist = feat_df.where(F.col("split").isin("train", "validation")).select(*key_cols, *[F.col(c).alias(f"o_{c}") for c in check_cols])
        pert_hist = pert_feat_df.where(F.col("split").isin("train", "validation")).select(*key_cols, *[F.col(c).alias(f"p_{c}") for c in check_cols])
        joined = orig_hist.join(pert_hist, on=key_cols, how="inner")
        diff_cond = None
        for c in check_cols:
            cond = ~F.col(f"o_{c}").eqNullSafe(F.col(f"p_{c}"))
            diff_cond = cond if diff_cond is None else (diff_cond | cond)
        leak_diffs = joined.where(diff_cond).count()
        record("step08a_future_perturbation_zero_leakage", leak_diffs == 0, f"historical_diffs={leak_diffs}")

        report["step08a"] = {
            "ingest_time_s": round(t_feat0 - t_ing0, 3),
            "feature_gen_time_s": feat_s,
            "total_feature_rows": total_feat_rows,
            "splits": split_summary,
            "leakage_perturbation_diffs": leak_diffs,
        }

        # =====================================================================
        # STEP 08B: P01 7-day baselines & Spark MLlib models
        # =====================================================================
        p01_artifacts = work / "artifacts_p01"
        p01 = run_p01_experiments(feat_df, p01_artifacts)
        record(
            "step08b_p01_trained_and_selected",
            bool(p01["selected_model"]) and p01["reload_max_abs_diff"] < 1e-9,
            f"selected={p01['selected_model']} reload_diff={p01['reload_max_abs_diff']} val_mae={p01['mllib_models'].get(p01['selected_model'], {}).get('validation', {}).get('mae')}",
        )
        report["step08b"] = {
            k: v for k, v in p01.items() if k not in ("daily_preds_df", "agg_7d_df")
        }

        # =====================================================================
        # STEP 08C: P02 seasonal demand increase prediction
        # =====================================================================
        p02_artifacts = work / "artifacts_p02"
        p02 = run_p02_experiments(silver, p02_artifacts, uplift_threshold=P02_DEFAULT_EXPERIMENTAL_THRESHOLD)
        p02_cnt = p02["predictions_df"].count()
        record(
            "step08c_p02_seasonal_evaluated",
            p02_cnt > 0 and p02["p02_rf_regressor"]["regression"]["demand_mae"] is not None,
            f"selected={p02['selected_model']} preds={p02_cnt} demand_mae={p02['p02_rf_regressor']['regression']['demand_mae']} cls_f1={p02['p02_rf_regressor']['derived_classification']['f1']}",
        )
        report["step08c"] = {k: v for k, v in p02.items() if k != "predictions_df"}

        # =====================================================================
        # STEP 08D: MLflow tracking, atomic Delta publication & D01 bridge
        # =====================================================================
        mlflow_dir = out_dir / "mlruns"
        if mlflow_dir.exists():
            shutil.rmtree(mlflow_dir)
        mlf = log_step08_mlflow_runs(
            mlflow_dir,
            dataset_id=dataset_id,
            dataset_manifest=manifest,
            git_rev=git_rev,
            p01=p01,
            p02=p02,
        )
        record(
            "step08d_mlflow_runs_logged",
            len(mlf["p01_run_ids"]) == 3 and len(mlf["p02_run_ids"]) == 3,
            f"p01_exp={mlf['p01_experiment_id']} p01_runs={list(mlf['p01_run_ids'].values())} p02_exp={mlf['p02_experiment_id']}",
        )

        # Build evaluation metrics table rows for publication
        eval_rows = []
        for mname, info in p01["mllib_models"].items():
            eval_rows.append({
                "dataset": dataset_id,
                "requirement": "P01",
                "model_name": mname,
                "lifecycle_status": "SELECTED" if mname == p01["selected_model"] else "EVALUATED",
                "validation_mae": float(info["validation"]["mae"]),
                "test_mae": float(info["test"]["mae"]),
                "test_wape": float(info["test"]["wape"]),
                "test_coverage": float(info["test"]["coverage"]),
                "is_simulated": True,
            })

        forecast_root = work / "forecasts_delta"
        sel_p01_run = mlf["p01_run_ids"].get(p01["selected_model"], next(iter(mlf["p01_run_ids"].values())))
        sel_p02_run = mlf["p02_run_ids"]["p02_rf_regressor"]

        # Crash-before-manifest-commit test + clean retry + idempotent skip
        crashed = False
        try:
            def _boom():
                raise RuntimeError("simulated_pre_manifest_crash")
            publish_forecast_marts(
                spark, forecast_root,
                dataset_id=dataset_id, source_snapshot_id="seasonal_ml_s42",
                p01_daily_df=p01["daily_preds_df"], p01_7d_df=p01["agg_7d_df"],
                p02_seasonal_df=p02["predictions_df"], eval_metrics_rows=eval_rows,
                p01_run_id=sel_p01_run, p02_run_id=sel_p02_run,
                before_manifest_commit=_boom,
            )
        except RuntimeError:
            crashed = True

        pub1 = publish_forecast_marts(
            spark, forecast_root,
            dataset_id=dataset_id, source_snapshot_id="seasonal_ml_s42",
            p01_daily_df=p01["daily_preds_df"], p01_7d_df=p01["agg_7d_df"],
            p02_seasonal_df=p02["predictions_df"], eval_metrics_rows=eval_rows,
            p01_run_id=sel_p01_run, p02_run_id=sel_p02_run,
        )
        pub2 = publish_forecast_marts(
            spark, forecast_root,
            dataset_id=dataset_id, source_snapshot_id="seasonal_ml_s42",
            p01_daily_df=p01["daily_preds_df"], p01_7d_df=p01["agg_7d_df"],
            p02_seasonal_df=p02["predictions_df"], eval_metrics_rows=eval_rows,
            p01_run_id=sel_p01_run, p02_run_id=sel_p02_run,
        )
        record(
            "step08d_atomic_publish_crash_retry_idempotent",
            crashed and pub1["written"] is True and pub2["written"] is False and pub2["mode"] == "idempotent_skip",
            f"crashed={crashed} attempt={pub1['publish_attempt_id'][:8]} counts={pub1['counts']}",
        )

        # Tenant isolation verification on published forecast_view
        va = forecast_view(spark, forecast_root, "demand_forecasts_7d", tenant_id="SIM_A", dataset_id=dataset_id)
        vb = forecast_view(spark, forecast_root, "demand_forecasts_7d", tenant_id="SIM_B", dataset_id=dataset_id)
        ta_set = {r["tenant_id"] for r in va.select("tenant_id").distinct().collect()}
        tb_set = {r["tenant_id"] for r in vb.select("tenant_id").distinct().collect()}
        record(
            "step08d_forecast_tenant_isolation",
            ta_set == {"SIM_A"} and tb_set == {"SIM_B"} and va.count() > 0 and vb.count() > 0,
            f"SIM_A_rows={va.count()} SIM_B_rows={vb.count()}",
        )

        # Typed D01 Compatibility Bridge: feed committed STEP 08 7-day forecasts into services/decision solver!
        origin_for_d01 = "2025-12-25"
        d01_forecasts = to_d01_forecast_inputs(
            spark, forecast_root,
            tenant_id="SIM_A", site_id="SIM_SITE_1", dataset_id=dataset_id, forecast_origin=origin_for_d01,
        )
        base_sc = load_data01_scenario_with_controlled_forecast(ds_dir, tenant_id="SIM_A", site_id="SIM_SITE_1", scenario_id="BUDGET_CONSTRAINED")
        bridged_sc = OptimizationScenario(
            scenario_id="STEP08_D01_COMPAT_CHECK",
            dataset=base_sc.dataset,
            snapshot_id=d01_forecasts[0].snapshot_id,
            tenant_id="SIM_A",
            site_id="SIM_SITE_1",
            currency=base_sc.currency,
            budget_cap=base_sc.budget_cap,
            horizon_days=7,
            decision_timestamp=base_sc.decision_timestamp,
            is_simulated=True,
            products=base_sc.products,
            forecasts=d01_forecasts,
        )
        d01_res = solve_replenishment(bridged_sc)
        record(
            "step08d_d01_forecast_compatibility",
            len(d01_forecasts) == 20
            and d01_res.status == SolverStatus.OPTIMAL
            and d01_res.approval_status == "pending_human_approval",
            f"inputs={len(d01_forecasts)} solver={d01_res.status.value} exp={d01_res.total_expenditure}/{d01_res.total_budget} rec={d01_res.total_recommended_units}u",
        )

        report["step08d"] = {
            "mlflow": mlf,
            "publication": pub1,
            "d01_compat": {
                "forecast_origin": origin_for_d01,
                "inputs_count": len(d01_forecasts),
                "solver_status": d01_res.status.value,
                "total_budget": d01_res.total_budget,
                "total_expenditure": d01_res.total_expenditure,
                "total_recommended_units": d01_res.total_recommended_units,
                "approval_status": d01_res.approval_status,
            },
        }

        feat_df.unpersist()
        unpersist_silver(silver)
    finally:
        spark.stop()

    report["total_wall_s"] = round(time.perf_counter() - t_all, 3)
    for p in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        if Path(p).exists():
            try:
                report["cgroup_memory_peak_mib"] = round(int(Path(p).read_text().strip()) / (1024 * 1024), 1)
                break
            except Exception:
                pass

    (out_dir / "step08_results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    passed = sum(1 for v in report["checks"].values() if v["status"] == "PASS")
    total = len(report["checks"])
    print(f"STEP08_SUMMARY: {passed}/{total} PASS, errors={len(report['errors'])}, wall_s={report['total_wall_s']}", flush=True)
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
