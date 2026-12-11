"""Controlled, reproducible refit of the selected FreshRetailNet-LT forecasting model (cleared runtime only).

The model that issued the locked-week forecasts on 2026-12-10 was fitted in memory and not logged as an artifact; it
no longer exists. This job does NOT claim to restore it. It refits the selected method with the frozen configuration
of `pipelines.ml.frn_forecast` (same training cutoffs, features, parameters and seed), persists the model as an MLflow
artifact with checksums and full provenance, and compares its predictions with the issued `forecast_latest`:

- identical  -> the refit is recorded as a verified equivalent of the issued forecast;
- different  -> the issued forecast stays untouched; the refit is published as a new version
                (`forecast_latest_refit_v2`) and the differences are reported.

Locked evaluation split: NOT opened (no file read, no key read, no target read). Scope is reconciled transitively
from train data and the recorded profile (docs/data/FRESHRETAILNET_LT_SERIES_RECONCILIATION.md): the 10,000 eval
series all end on 2025-07-13 with the 42 preceding days complete, so they belong to the set of series complete over
those 42 days; if every such series has a forecast, every eval series has one. The exact key-level intersection is
part of the authorized final evaluation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import time

from pyspark.ml.regression import GBTRegressor, RandomForestRegressor
from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.batch.frn_real import spark_session
from pipelines.ml import frn_forecast as ff



def tree_sha256(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file() and not p.name.endswith(".crc")):
        h.update(f.relative_to(path).as_posix().encode())
        h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def frame_sha256(df, cols) -> str:
    rows = df.select(*cols).orderBy(*cols[:-1]).collect()
    return hashlib.sha256("\n".join("|".join(repr(r[c]) for c in cols) for r in rows).encode()).hexdigest()


def run(out: Path, mlflow_dir: Path, *, label: str, source_commit: str, image_ids: dict) -> dict:
    clearance = frn.require_real_data_runtime_clearance()
    report = json.loads((out / "_forecast_report.json").read_text(encoding="utf-8"))
    selected = report["selected_method"]
    t0 = time.perf_counter()
    spark = spark_session(f"stokora-frn-final-refit-{label}", driver_memory="3g", append_only=False)
    try:
        silver = spark.read.format("delta").load(str(out / imp.SILVER)).where(F.col("source_split") == "train").cache()
        first_obs = spark.read.format("delta").load(str(out / imp.GOLD / "series_lifecycle")).select(*ff.KEY, "first_observed", "lifecycle")
        calendar = silver.groupBy(F.col("business_date").alias("target_date")).agg(F.max("non_working_day_flag").alias("target_holiday"))
        last = ff.CONTRACT.history_end
        retrain_cuts = ff.cutoffs_for(last)
        tr = ff.attach_targets(ff.feature_frame(silver, first_obs, retrain_cuts), silver, calendar)
        tr = ff.model_input(tr.where(F.col("eligible") & F.col("actual").isNotNull() & (F.col("target_censored") == 0))).cache()
        train_rows = tr.count()
        params = ff.RF_PARAMS if selected == "mllib_rf" else ff.GBT_PARAMS
        est = (RandomForestRegressor if selected == "mllib_rf" else GBTRegressor)(labelCol="actual", featuresCol="features", **params)
        t_fit = time.perf_counter()
        model = est.fit(tr)
        fit_s = time.perf_counter() - t_fit
        feat_last = ff.baseline_predictions(ff.feature_frame(silver, first_obs, [last]).join(calendar, "target_date", "left")).where("eligible")
        refit = (model.transform(ff.model_input(feat_last)).select(*ff.KEY, "h", "target_date",
                 F.greatest(F.col("prediction"), F.lit(0.0)).alias("forecast")).cache())
        issued = spark.read.format("delta").load(str(out / imp.GOLD / "forecast_latest")).select(*ff.KEY, "h", "target_date", F.col("forecast").alias("issued"))
        cmp = refit.join(issued, [*ff.KEY, "h", "target_date"], "full_outer")
        c = cmp.agg(F.count(F.lit(1)).alias("n"),
                    F.sum(F.when(F.col("forecast").isNull() | F.col("issued").isNull(), 1).otherwise(0)).alias("unmatched"),
                    F.max(F.abs(F.col("forecast") - F.col("issued"))).alias("max_abs_diff"),
                    F.sum(F.when(F.abs(F.col("forecast") - F.col("issued")) > 0, 1).otherwise(0)).alias("diff_rows")).first()
        identical = int(c["unmatched"]) == 0 and int(c["diff_rows"] or 0) == 0
        cols = [*ff.KEY, "target_date", "forecast"]
        refit_sha = frame_sha256(refit.withColumn("target_date", F.col("target_date").cast("string")), cols)
        issued_sha = frame_sha256(issued.withColumnRenamed("issued", "forecast").withColumn("target_date", F.col("target_date").cast("string")), cols)
        version_table = None
        if not identical:
            version_table = "forecast_latest_refit_v2"
            (refit.withColumn("method", F.lit(selected)).withColumn("sales_unit", F.lit(frn.SALES_UNIT))
             .withColumn("status", F.lit("refit_v2_targets_locked")).withColumn("forecast_version", F.lit(2))
             .write.format("delta").mode("errorifexists").save(str(out / imp.GOLD / version_table)))
        model_dir = out / "_models" / f"final_refit_{selected}"
        model.write().overwrite().save(str(model_dir))
        model_sha = tree_sha256(model_dir)
        # ---- locked split: not opened. Transitive scope check from train Silver + recorded profile (see docstring).
        window_start = last - __import__("datetime").timedelta(days=41)
        complete42 = (silver.where((F.col("business_date") >= F.lit(window_start)) & (F.col("business_date") <= F.lit(last)))
                      .groupBy(*ff.KEY).agg(F.countDistinct("business_date").alias("days")).where("days = 42").select(*ff.KEY))
        fc_series = refit.select(*ff.KEY).distinct()
        n_complete = complete42.count()
        scope = {
            "locked_split_opened": False, "recorded_eval_rows": 70000, "recorded_eval_series": 10000,
            "recorded_eval_dates": [str(d) for d in ff.CONTRACT.locked_window()] if hasattr(ff.CONTRACT, "locked_window") else
                                   [str(ff.CONTRACT.locked_test.start), str(ff.CONTRACT.locked_test.end)],
            "recorded_eval_property": "all 10,000 eval series end on 2025-07-13 with the 42 preceding days complete",
            "train_series_complete_42_days_before_origin": n_complete,
            "complete_series_without_forecast": complete42.join(fc_series, ff.KEY, "left_anti").count(),
            "forecast_rows": refit.count(), "forecast_series": fc_series.count(),
            "forecast_dates": sorted(str(r[0]) for r in refit.select("target_date").distinct().collect()),
            "forecast_horizon_steps": sorted(int(r[0]) for r in refit.select("h").distinct().collect()),
        }
        scope["every_eval_series_has_a_forecast"] = (scope["complete_series_without_forecast"] == 0
                                                     and n_complete >= scope["recorded_eval_series"])
        result = {"label": label, "selected_method": selected, "params": params, "seed": ff.SEED, "features": ff.FEATURES,
                  "training_cutoffs": [str(c) for c in retrain_cuts], "forecast_origin": str(last),
                  "horizon_days": ff.CONTRACT.horizon_days, "train_rows_uncensored_labels": train_rows,
                  "fit_seconds": round(fit_s, 3), "model_dir": str(model_dir), "model_sha256": model_sha,
                  "refit_prediction_sha256": refit_sha, "issued_prediction_sha256": issued_sha,
                  "comparison": {"rows": int(c["n"]), "unmatched": int(c["unmatched"]), "rows_with_difference": int(c["diff_rows"] or 0),
                                 "max_abs_diff": float(c["max_abs_diff"] or 0.0), "identical": identical},
                  "published_version_table": version_table, "scope_vs_locked_split": scope,
                  "clearance": clearance, "source_commit": source_commit, "image_ids": image_ids,
                  "total_seconds": round(time.perf_counter() - t0, 3)}
    finally:
        spark.stop()
    # ---- MLflow: a new run, never a rewrite of the 2026-12-10 runs
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    import mlflow
    from mlflow.tracking import MlflowClient
    mlflow.set_tracking_uri(mlflow_dir.resolve().as_uri())
    exp = mlflow.set_experiment(f"stokora_frn_real_7d_{label}")
    bronze = json.loads((out / "_bronze_report.json").read_text(encoding="utf-8"))
    wm = json.loads((out / "_workload_manifest.json").read_text(encoding="utf-8"))
    with mlflow.start_run(run_name=f"final_refit_{selected}") as r:
        mlflow.set_tags({"dataset_identity": frn.DATASET_IDENTITY, "dataset_revision": frn.PINNED_REVISION,
                         "source_split": "train", "locked_test_read": "false", "is_simulated": "false",
                         "sales_unit": frn.SALES_UNIT, "method": selected, "fold": "final_refit",
                         "selection_status": "FINAL_REFIT", "refit_of_issued_forecast": "true",
                         "original_model_object": "not persisted on 2026-12-10; this is a controlled refit, not the original",
                         "refit_identical_to_issued": str(identical).lower(),
                         "source_train_sha256": next(f["sha256"] for f in bronze["source_files"] if f["split"] == "train"),
                         "workload_selection_sha256": wm["selection_sha256"], "source_commit": source_commit,
                         "spark_image_id": image_ids.get("spark", ""), "api_image_id": image_ids.get("api", ""),
                         "runtime_fingerprint": clearance["fingerprint"],
                         "execution_source_commit": clearance.get("execution_source_commit", ""),
                         "model_sha256": model_sha, "refit_prediction_sha256": refit_sha,
                         "issued_prediction_sha256": issued_sha})
        mlflow.log_params({"forecast_origin": result["forecast_origin"], "horizon_days": str(result["horizon_days"]),
                           "training_window": f"{retrain_cuts[0]}..{retrain_cuts[-1]}", "features": ",".join(ff.FEATURES),
                           "seed": str(ff.SEED), **{f"rf_{k}" if selected == "mllib_rf" else f"gbt_{k}": str(v) for k, v in params.items()}})
        mlflow.log_metrics({"train_rows_uncensored_labels": float(train_rows), "fit_seconds": float(fit_s),
                            "forecast_rows": float(scope["forecast_rows"]), "max_abs_diff_vs_issued": result["comparison"]["max_abs_diff"],
                            "rows_with_difference_vs_issued": float(result["comparison"]["rows_with_difference"])})
        mlflow.log_artifacts(str(model_dir), artifact_path="spark_model")
        mlflow.log_dict(result, "final_refit_report.json")
        run_id = r.info.run_id
    got = MlflowClient().get_run(run_id)
    result["mlflow"] = {"experiment_id": exp.experiment_id, "run_id": run_id,
                        "readback_tags_ok": got.data.tags.get("model_sha256") == model_sha,
                        "artifact_listed": any(a.path == "spark_model" for a in MlflowClient().list_artifacts(run_id))}
    result["gate"] = "PASS" if result["mlflow"]["readback_tags_ok"] and result["mlflow"]["artifact_listed"] else "FAIL"
    (out / "_final_refit_report.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--mlflow", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--source-commit", default="")
    p.add_argument("--spark-image-id", default="")
    p.add_argument("--api-image-id", default="")
    a = p.parse_args(argv)
    r = run(a.output, a.mlflow, label=a.label, source_commit=a.source_commit,
            image_ids={"spark": a.spark_image_id, "api": a.api_image_id})
    print("FINAL_REFIT " + json.dumps({k: r[k] for k in ("selected_method", "model_sha256", "gate")} | {"identical": r["comparison"]["identical"],
                                                                                                         "mlflow_run": r["mlflow"]["run_id"]}), flush=True)
    print(json.dumps(r, indent=2, default=str))
    return 0 if r["gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
