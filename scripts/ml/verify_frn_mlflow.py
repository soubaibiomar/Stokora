"""Verify the FreshRetailNet-LT MLflow runs and reload the selected model in a fresh process (cleared runtime).

1. Every run of the three workload experiments is read back from the MLflow file store; logged metrics must equal
   the forecast report produced at training time, and the provenance tags must be present.
2. The selected full-workload model (fold B artifact) is loaded from its MLflow artifact directory in a new Spark
   session and re-scores the fold-B validation features; predictions must equal the published forecast_validation
   predictions for every scored row (exact float equality after the same clipping at zero).
No model is retrained. The locked evaluation split is not read.
Usage: python -m scripts.ml.verify_frn_mlflow --root /work --mlflow /work/mlflow
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from pyspark.sql import functions as F

WORKLOADS = {"A500": "A", "B1000": "B", "Cfull": "C"}
REQUIRED_TAGS = ("dataset_revision", "source_train_sha256", "workload_selection_sha256", "series_selection_seed",
                 "source_commit", "spark_image_id", "api_image_id", "runtime_fingerprint", "locked_test_read", "method", "fold")


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--root", type=Path, default=Path("/work"))
    p.add_argument("--mlflow", type=Path, default=Path("/work/mlflow"))
    a = p.parse_args(argv)
    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    import mlflow
    from mlflow.tracking import MlflowClient
    mlflow.set_tracking_uri(a.mlflow.resolve().as_uri())
    client = MlflowClient()
    out = {"runs": {}, "experiments": {}}
    total = ok = 0
    for label, folder in WORKLOADS.items():
        report = json.loads((a.root / folder / "_forecast_report.json").read_text(encoding="utf-8"))
        exp = client.get_experiment_by_name(f"stokora_frn_real_7d_{label}")
        runs = client.search_runs([exp.experiment_id], max_results=1000)
        out["experiments"][label] = {"experiment_id": exp.experiment_id, "runs_found": len(runs)}
        by_name = {r.info.run_name: r for r in runs}
        for key, run_id in report["mlflow"]["runs"].items():
            total += 1
            r = by_name.get(key)
            method, fold = key.rsplit("_fold", 1)
            expect = report["folds"][fold]["overall"][method]
            checks = {
                "found": r is not None and r.info.run_id == run_id,
                "finished": r is not None and r.info.status == "FINISHED",
                "metrics_equal": r is not None and all(abs(r.data.metrics[f"val_{k}"] - float(v)) <= 1e-12 * max(1.0, abs(float(v)))
                                                       for k, v in expect.items() if isinstance(v, (int, float))),
                "tags_present": r is not None and all(r.data.tags.get(t) for t in REQUIRED_TAGS),
                "locked_test_not_read": r is not None and r.data.tags.get("locked_test_read") == "false",
            }
            good = all(checks.values())
            ok += good
            out["runs"][f"{label}/{key}"] = {"run_id": run_id, **checks,
                                             "wape": r.data.metrics.get("val_wape") if r else None}
    out["runs_total"], out["runs_verified"] = total, ok

    # ---- fresh-process model reload and re-scoring of fold B (full workload)
    from pyspark.ml.regression import GBTRegressionModel, RandomForestRegressionModel
    from pipelines.batch import import_freshretailnet as imp
    from pipelines.batch.frn_real import spark_session
    from pipelines.ml import frn_forecast as ff
    report = json.loads((a.root / "C" / "_forecast_report.json").read_text(encoding="utf-8"))
    selected = report["selected_method"]
    run = client.get_run(report["mlflow"]["runs"][f"{selected}_foldB"])
    local = client.download_artifacts(run.info.run_id, "spark_model", str(Path("/tmp") / "frn_model"))
    spark = spark_session("stokora-verify-frn-model", driver_memory="3g")
    try:
        model = (RandomForestRegressionModel if selected == "mllib_rf" else GBTRegressionModel).load(local)
        root = a.root / "C"
        silver = spark.read.format("delta").load(str(root / imp.SILVER)).where(F.col("source_split") == "train")
        first_obs = spark.read.format("delta").load(str(root / imp.GOLD / "series_lifecycle")).select(*ff.KEY, "first_observed", "lifecycle")
        calendar = silver.groupBy(F.col("business_date").alias("target_date")).agg(F.max("non_working_day_flag").alias("target_holiday"))
        v = ff.CONTRACT.validation_cutoffs[1]
        feat = ff.attach_targets(ff.feature_frame(silver, first_obs, [v]), silver, calendar)
        scored = model.transform(ff.model_input(feat.where(F.col("scorable")))).select(
            *ff.KEY, "h", F.col("prediction").alias("reloaded"))
        published = spark.read.format("delta").load(str(root / imp.GOLD / "forecast_validation")).select(
            *ff.KEY, "h", F.col(f"pred_{selected}").alias("published"))
        joined = published.join(scored, [*ff.KEY, "h"], "full_outer")
        r = joined.agg(F.count(F.lit(1)).alias("n"), F.sum(F.when(F.col("reloaded").isNull() | F.col("published").isNull(), 1).otherwise(0)).alias("unmatched"),
                       F.max(F.abs(F.col("reloaded") - F.col("published"))).alias("max_abs_diff")).first()
        out["model_reload"] = {"method": selected, "run_id": run.info.run_id, "artifact": "spark_model",
                               "num_features": model.numFeatures, "expected_features": len(ff.FEATURES),
                               "rows_compared": int(r["n"]), "unmatched_rows": int(r["unmatched"]),
                               "max_abs_diff": float(r["max_abs_diff"] or 0.0)}
        out["model_reload"]["pass"] = (model.numFeatures == len(ff.FEATURES) and int(r["unmatched"]) == 0
                                       and float(r["max_abs_diff"] or 0.0) <= 1e-9)
    finally:
        spark.stop()
    out["gate"] = "PASS" if ok == total == 30 and out["model_reload"]["pass"] else "FAIL"
    print("MLFLOW_VERIFY " + json.dumps({k: out[k] for k in ("runs_total", "runs_verified", "gate")}), flush=True)
    print(json.dumps(out, indent=2, default=str))
    return 0 if out["gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
