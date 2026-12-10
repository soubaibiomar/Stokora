"""FreshRetailNet-LT 7-day forecasting on Spark MLlib with MLflow tracking (cleared real-data runtime only).

Protocol (pipelines.realdata.evaluation.CONTRACTS["freshretailnet_lt"]): lookback 28 days, horizon 7, validation
cutoffs A = 2025-06-29 and B = 2025-07-06, locked test = publisher eval split 2025-07-14..20 (never read here).

- Features at cutoff C use only rows with business_date <= C (FEATURE_CONTRACT in pipelines.realdata.features).
  Missing days stay missing (never zero); target-day discount/activity are NOT used (unknown at C); the target-day
  holiday flag is a calendar attribute (constant per date on the train split) and is used.
- Eligibility follows forecast_eligibility (present at C, tenure >= 28 days, 28 observed days in the lookback).
  A (series, cutoff) is scored only if its 7 target days are observed (scoring_eligibility).
- Stockout-aware training: target days with >= 1 business-window stockout hour are censored demand (lower bound)
  and are excluded from model labels; evaluation is reported on all scored targets and on the uncensored subset.
- Training cutoffs for a validation cutoff V: V - 7k, k = 1..16 (all targets <= V). Hyper-parameters are fixed in
  advance (no tuning). Model choice uses fold A WAPE only; fold B is the confirmation fold.
- Units: normalized sales index (publisher-normalized, unknown coefficient): not quantities, not revenue.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from pyspark.ml.feature import VectorAssembler
from pyspark.ml.regression import GBTRegressor, RandomForestRegressor
from pyspark.sql import DataFrame, Window, functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.batch.frn_real import CONTRACT, KEY, spark_session
from pipelines.realdata.features import FEATURE_CONTRACT, LOOKBACK, MIN_UNCENSORED_DAYS

TRAIN_WEEKS = 16
SEED = 42
GBT_PARAMS = {"maxIter": 60, "maxDepth": 5, "stepSize": 0.1, "subsamplingRate": 0.8, "seed": SEED}
RF_PARAMS = {"numTrees": 60, "maxDepth": 8, "subsamplingRate": 0.8, "seed": SEED, "featureSubsetStrategy": "onethird"}
BASELINES = ("naive", "seasonal_naive", "moving_average_28")
FEATURES = ["h", "target_dow", "target_holiday", "lag_1", "lag_7", "lag_14", "lag_1_censored", "lag_7_censored",
            "lag_14_censored", "censored_days_28", "mean_observed_28", "mean_uncensored_28",
            "mean_uncensored_missing", "stockout_hour_share_28", "censored_zero_days_28", "seasonal_value"]


def cutoffs_for(validation: dt.date) -> list[dt.date]:
    return [validation - dt.timedelta(days=7 * k) for k in range(TRAIN_WEEKS, 0, -1)]


def feature_frame(silver: DataFrame, first_obs: DataFrame, cutoffs: list[dt.date]) -> DataFrame:
    """One row per (series, cutoff, h). Only rows with business_date <= C contribute to features."""
    for c in cutoffs:
        CONTRACT.guard_selection_dates([c])
    s = silver.select(*KEY, "business_date", F.col("sales_normalized").alias("y"),
                      (F.col("stockout_hours_business") > 0).cast("int").alias("cens"), "stockout_hours_business")
    lits = F.array(*[F.lit(c).cast("date") for c in cutoffs])
    d = F.col("business_date")
    rows = s.withColumn("cutoff", F.explode(F.filter(lits, lambda c: (c >= d) & (c <= F.date_add(d, LOOKBACK - 1)))))
    c = F.col("cutoff")
    def at(offset, col):
        return F.max(F.when(d == F.date_sub(c, offset), F.col(col)))
    unc = F.col("cens") == 0
    agg = rows.groupBy(*KEY, "cutoff").agg(
        F.count(F.lit(1)).alias("observed_days_28"), F.sum("cens").alias("censored_days_28"),
        F.avg("y").alias("mean_observed_28"),
        F.sum(F.when(unc, 1).otherwise(0)).alias("uncensored_days_28"), F.avg(F.when(unc, F.col("y"))).alias("mu"),
        (F.sum("stockout_hours_business") / (F.lit(frn.BUSINESS_HOURS) * F.count(F.lit(1)))).alias("stockout_hour_share_28"),
        F.sum(F.when((F.col("y") == 0) & (F.col("cens") == 1), 1).otherwise(0)).alias("censored_zero_days_28"),
        at(0, "y").alias("lag_1"), at(6, "y").alias("lag_7"), at(13, "y").alias("lag_14"),
        at(0, "cens").alias("lag_1_censored"), at(6, "cens").alias("lag_7_censored"), at(13, "cens").alias("lag_14_censored"),
        *[at(7 - h, "y").alias(f"sn_{h}") for h in range(1, 8)])
    agg = (agg.withColumn("mean_uncensored_28", F.when(F.col("uncensored_days_28") >= MIN_UNCENSORED_DAYS, F.col("mu")))
              .drop("mu").join(first_obs, KEY, "inner"))
    reasons = F.array_compact(F.array(
        F.when(F.col("lag_1").isNull(), F.lit("ABSENT_AT_CUTOFF")),
        F.when(F.datediff(c, "first_observed") + 1 < LOOKBACK, F.lit("SHORT_TENURE")),
        F.when(F.col("observed_days_28") < LOOKBACK, F.lit("INSUFFICIENT_OBSERVED_HISTORY"))))
    agg = agg.withColumn("eligibility_reasons", reasons).withColumn("eligible", F.size("eligibility_reasons") == 0)
    horizon = agg.withColumn("h", F.explode(F.sequence(F.lit(1), F.lit(CONTRACT.horizon_days))))
    sn = F.element_at(F.array(*[F.col(f"sn_{h}") for h in range(1, 8)]), F.col("h"))
    return (horizon.withColumn("target_date", F.date_add("cutoff", F.col("h")))
            .withColumn("seasonal_value", sn).drop(*[f"sn_{h}" for h in range(1, 8)])
            .withColumn("target_dow", F.dayofweek("target_date")))


def attach_targets(feat: DataFrame, silver: DataFrame, calendar: DataFrame) -> DataFrame:
    tgt = silver.select(*KEY, F.col("business_date").alias("target_date"), F.col("sales_normalized").alias("actual"),
                        (F.col("stockout_hours_business") > 0).cast("int").alias("target_censored"))
    out = feat.join(tgt, [*KEY, "target_date"], "left").join(calendar, "target_date", "left")
    w = F.sum(F.when(F.col("actual").isNotNull(), 1).otherwise(0)).over(Window.partitionBy(*KEY, "cutoff"))
    return (out.withColumn("targets_observed", w)
            .withColumn("scorable", F.col("eligible") & (F.col("targets_observed") == CONTRACT.horizon_days)))


def baseline_predictions(df: DataFrame) -> DataFrame:
    return (df.withColumn("pred_naive", F.col("lag_1"))
              .withColumn("pred_seasonal_naive", F.col("seasonal_value"))
              .withColumn("pred_moving_average_28", F.col("mean_observed_28")))


def model_input(df: DataFrame) -> DataFrame:
    filled = df.withColumn("mean_uncensored_missing", F.col("mean_uncensored_28").isNull().cast("int"))
    for c in FEATURES:
        filled = filled.withColumn(c, F.coalesce(F.col(c).cast("double"), F.lit(-1.0)))
    return VectorAssembler(inputCols=FEATURES, outputCol="features").transform(filled)


def metrics(df: DataFrame, method: str, mase_scale: DataFrame | None = None) -> dict:
    p = F.greatest(F.col(f"pred_{method}"), F.lit(0.0))
    e = F.col("actual") - p
    r = df.agg(F.count(F.lit(1)).alias("n"), F.avg(F.abs(e)).alias("mae"), F.sqrt(F.avg(e * e)).alias("rmse"),
               F.sum(F.abs(e)).alias("sae"), F.sum(F.abs("actual")).alias("sa"), F.avg(e).alias("bias")).first()
    out = {"n": int(r["n"]), "mae": r["mae"], "rmse": r["rmse"], "bias": r["bias"],
           "wape": (r["sae"] / r["sa"]) if r["sa"] else None}
    if mase_scale is not None:
        per = (df.groupBy(*KEY).agg(F.avg(F.abs(e)).alias("mae_s")).join(mase_scale, KEY, "left"))
        m = per.agg(F.avg(F.when(F.col("scale") > 0, F.col("mae_s") / F.col("scale"))).alias("mase"),
                    F.sum(F.when(F.col("scale").isNull() | (F.col("scale") <= 0), 1).otherwise(0)).alias("invalid"),
                    F.count(F.lit(1)).alias("series")).first()
        out.update(mase=m["mase"], mase_series=int(m["series"]), mase_invalid_denominator=int(m["invalid"] or 0))
    return out


def mase_scales(silver: DataFrame, cutoff: dt.date) -> DataFrame:
    """In-sample seasonal-naive (lag 7) mean absolute difference on observed pairs with dates <= cutoff."""
    s = silver.where(F.col("business_date") <= F.lit(cutoff)).select(*KEY, "business_date", F.col("sales_normalized").alias("y"))
    prev = s.select(*KEY, F.date_add("business_date", 7).alias("business_date"), F.col("y").alias("y7"))
    return s.join(prev, [*KEY, "business_date"]).groupBy(*KEY).agg(F.avg(F.abs(F.col("y") - F.col("y7"))).alias("scale"))


def run(out: Path, mlflow_dir: Path, *, label: str, image_ids: dict, source_commit: str) -> dict:
    clearance = frn.require_real_data_runtime_clearance()
    import mlflow
    from mlflow.tracking import MlflowClient

    t_start = time.perf_counter()
    spark = spark_session(f"stokora-frn-forecast-{label}", driver_memory="3g", append_only=False)
    try:
        silver = (spark.read.format("delta").load(str(out / imp.SILVER)).where(F.col("source_split") == "train"))
        CONTRACT.guard_selection_dates([silver.agg(F.max("business_date")).first()[0]])
        silver = silver.cache()
        lifecycle = spark.read.format("delta").load(str(out / imp.GOLD / "series_lifecycle"))
        first_obs = lifecycle.select(*KEY, "first_observed", "lifecycle")
        bands = spark.read.format("delta").load(str(out / "workload_series")).select(*KEY, "zero_sales_band", "stockout_band")
        calendar = silver.groupBy(F.col("business_date").alias("target_date")).agg(
            F.max("non_working_day_flag").alias("target_holiday"))
        folds = {"A": CONTRACT.validation_cutoffs[0], "B": CONTRACT.validation_cutoffs[1]}
        results, preds_b, models_b = {}, None, {}
        for fold, v in folds.items():
            t_fold = time.perf_counter()
            train_cuts = cutoffs_for(v)
            feat = attach_targets(feature_frame(silver, first_obs, train_cuts + [v]), silver, calendar)
            feat = baseline_predictions(feat).cache()
            eligibility = {r["k"]: int(r["n"]) for r in feat.where("h = 1").select(
                F.explode(F.when(F.size("eligibility_reasons") == 0, F.array(F.lit("ELIGIBLE"))).otherwise(
                    F.col("eligibility_reasons"))).alias("k")).groupBy("k").agg(F.count(F.lit(1)).alias("n")).collect()}
            train = model_input(feat.where((F.col("cutoff") < F.lit(v)) & F.col("eligible") & F.col("actual").isNotNull()
                                           & (F.col("target_censored") == 0)))
            valid = model_input(feat.where((F.col("cutoff") == F.lit(v)) & F.col("scorable")))
            train_rows = train.count()
            fitted = {}
            for name, est in (("mllib_gbt", GBTRegressor(labelCol="actual", featuresCol="features", **GBT_PARAMS)),
                              ("mllib_rf", RandomForestRegressor(labelCol="actual", featuresCol="features", **RF_PARAMS))):
                t0 = time.perf_counter()
                model = est.fit(train)
                fitted[name] = (model, round(time.perf_counter() - t0, 3))
                valid = model.transform(valid).withColumnRenamed("prediction", f"pred_{name}")
            valid = valid.join(bands, KEY, "left").cache()  # lifecycle already comes with first_obs in feature_frame
            scale = mase_scales(silver, v).cache()
            methods = list(BASELINES) + list(fitted)
            fold_out = {"validation_cutoff": v.isoformat(), "training_cutoffs": [c.isoformat() for c in train_cuts],
                        "train_rows_uncensored_labels": train_rows, "eligibility_at_h1": eligibility,
                        "validation_rows": valid.count(),
                        "validation_series": valid.select(*KEY).distinct().count(),
                        "fit_seconds": {k: v2[1] for k, v2 in fitted.items()},
                        "overall": {m: metrics(valid, m, scale) for m in methods},
                        "uncensored_targets": {m: metrics(valid.where("target_censored = 0"), m) for m in methods},
                        "by_lifecycle": {}, "by_zero_sales_band": {}}
            for col, key in (("lifecycle", "by_lifecycle"), ("zero_sales_band", "by_zero_sales_band")):
                for grp in sorted(r[0] for r in valid.select(col).distinct().collect() if r[0] is not None):
                    sub = valid.where(F.col(col) == grp)
                    fold_out[key][grp] = {m: metrics(sub, m) for m in methods}
            fold_out["seconds"] = round(time.perf_counter() - t_fold, 3)
            results[fold] = fold_out
            if fold == "B":
                preds_b, models_b = valid, fitted
            feat.unpersist()
        wape_a = {m: results["A"]["overall"][m]["wape"] for m in results["A"]["overall"]}
        best_baseline = min(BASELINES, key=lambda m: wape_a[m])
        selected = min(wape_a, key=lambda m: wape_a[m])
        wape_b = {m: results["B"]["overall"][m]["wape"] for m in results["B"]["overall"]}
        ml_better_both = {m: wape_a[m] < wape_a[best_baseline] and wape_b[m] < wape_b[best_baseline]
                          for m in ("mllib_gbt", "mllib_rf")}
        # publication: fold B validation predictions + selected-method forecasts for the locked week (no actuals read)
        gold = out / imp.GOLD
        keep = [*KEY, "cutoff", "h", "target_date", "actual", "target_censored", "lifecycle",
                *[f"pred_{m}" for m in list(BASELINES) + list(models_b)]]
        preds_b.select(*keep).withColumn("sales_unit", F.lit(frn.SALES_UNIT)).write.format("delta").mode("overwrite") \
            .option("overwriteSchema", "true").save(str(gold / "forecast_validation"))
        last = CONTRACT.history_end
        feat_last = baseline_predictions(feature_frame(silver, first_obs, [last]).join(calendar, "target_date", "left"))
        feat_last = feat_last.where("eligible")
        if selected in models_b:
            retrain_cuts = cutoffs_for(last)
            tr = attach_targets(feature_frame(silver, first_obs, retrain_cuts), silver, calendar)
            tr = model_input(tr.where(F.col("eligible") & F.col("actual").isNotNull() & (F.col("target_censored") == 0)))
            est = GBTRegressor(labelCol="actual", featuresCol="features", **GBT_PARAMS) if selected == "mllib_gbt" else \
                RandomForestRegressor(labelCol="actual", featuresCol="features", **RF_PARAMS)
            final_model = est.fit(tr)
            latest = final_model.transform(model_input(feat_last)).withColumnRenamed("prediction", "forecast")
        else:
            latest = feat_last.withColumn("forecast", F.col(f"pred_{selected}"))
        latest = (latest.select(*KEY, "cutoff", "h", "target_date", F.greatest("forecast", F.lit(0.0)).alias("forecast"))
                  .withColumn("method", F.lit(selected)).withColumn("sales_unit", F.lit(frn.SALES_UNIT))
                  .withColumn("status", F.lit("forecast_issued_targets_locked")))
        latest.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(gold / "forecast_latest"))
        latest_rows = spark.read.format("delta").load(str(gold / "forecast_latest")).count()
        summary = {"label": label, "clearance": clearance, "contract": {
                       "lookback_days": LOOKBACK, "horizon_days": CONTRACT.horizon_days,
                       "validation_cutoffs": [c.isoformat() for c in CONTRACT.validation_cutoffs],
                       "locked_test": [CONTRACT.locked_test.start.isoformat(), CONTRACT.locked_test.end.isoformat()],
                       "locked_test_read": False},
                   "features": FEATURES, "feature_contract": FEATURE_CONTRACT, "gbt_params": GBT_PARAMS,
                   "rf_params": RF_PARAMS, "folds": results, "selection_metric": "wape (fold A)",
                   "best_baseline_fold_a": best_baseline, "selected_method": selected,
                   "ml_beats_best_baseline_on_both_folds": ml_better_both, "forecast_latest_rows": latest_rows,
                   "sales_unit": frn.SALES_UNIT, "total_seconds": round(time.perf_counter() - t_start, 3)}
        # ---------------------------------------------------------------- MLflow (private local file store)
        os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
        mlflow_dir.mkdir(parents=True, exist_ok=True)
        mlflow.set_tracking_uri(mlflow_dir.resolve().as_uri())
        exp = mlflow.set_experiment(f"stokora_frn_real_7d_{label}")
        wm = json.loads((out / "_workload_manifest.json").read_text(encoding="utf-8"))
        bronze_rep = json.loads((out / "_bronze_report.json").read_text(encoding="utf-8"))
        common_tags = {"dataset_identity": frn.DATASET_IDENTITY, "dataset_revision": frn.PINNED_REVISION,
                       "source_split": "train", "locked_test_read": "false", "is_simulated": "false",
                       "sales_unit": frn.SALES_UNIT, "source_train_sha256": next(
                           f["sha256"] for f in bronze_rep["source_files"] if f["split"] == "train"),
                       "workload_label": label, "workload_selection_sha256": wm["selection_sha256"],
                       "workload_series": str(wm["selected"]), "series_selection_seed": str(wm["seed"]),
                       "series_selection_strategy": "stratified lifecycle x stockout band x zero-sales band, xxhash64 rank",
                       "source_commit": source_commit, "spark_image_id": image_ids.get("spark", ""),
                       "api_image_id": image_ids.get("api", ""), "runtime_fingerprint": clearance["fingerprint"],
                       "clearance_issue": "RD2-SEC-01"}
        runs = {}
        for fold, res in results.items():
            for m, met in res["overall"].items():
                with mlflow.start_run(run_name=f"{m}_fold{fold}") as r:
                    mlflow.set_tags({**common_tags, "method": m, "fold": fold,
                                     "selection_status": "SELECTED" if m == selected else "EVALUATED"})
                    params = {"training_window": f"{res['training_cutoffs'][0]}..{res['validation_cutoff']}",
                              "validation_cutoff": res["validation_cutoff"], "horizon_days": "7", "lookback_days": "28",
                              "features": ",".join(FEATURES), "seed": str(SEED), "train_weeks": str(TRAIN_WEEKS)}
                    if m == "mllib_gbt":
                        params.update({f"gbt_{k}": str(v) for k, v in GBT_PARAMS.items()})
                    if m == "mllib_rf":
                        params.update({f"rf_{k}": str(v) for k, v in RF_PARAMS.items()})
                    mlflow.log_params(params)
                    logged = {f"val_{k}": float(v) for k, v in met.items() if isinstance(v, (int, float)) and v is not None}
                    logged.update({f"val_uncensored_{k}": float(v) for k, v in res["uncensored_targets"][m].items()
                                   if isinstance(v, (int, float)) and v is not None})
                    logged["fold_seconds"] = float(res["seconds"])
                    if m in res["fit_seconds"]:
                        logged["fit_seconds"] = float(res["fit_seconds"][m])
                    mlflow.log_metrics(logged)
                    if fold == "B" and m in models_b:
                        path = out / "_models" / m
                        models_b[m][0].write().overwrite().save(str(path))
                        mlflow.log_artifacts(str(path), artifact_path="spark_model")
                    runs[f"{m}_fold{fold}"] = {"run_id": r.info.run_id, "logged": logged}
        client = MlflowClient()
        readback = {}
        for key, info in runs.items():
            got = client.get_run(info["run_id"]).data.metrics
            readback[key] = all(abs(got[k] - v) <= 1e-9 * max(1.0, abs(v)) for k, v in info["logged"].items())
        summary["mlflow"] = {"experiment_id": exp.experiment_id, "experiment": exp.name,
                             "runs": {k: v["run_id"] for k, v in runs.items()}, "readback_identical": readback,
                             "artifacts_logged": [k for k in runs if k.endswith("foldB") and k.split("_fold")[0] in models_b]}
        summary["gate"] = "PASS" if all(readback.values()) and latest_rows > 0 else "FAIL"
        (out / "_forecast_report.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
        return summary
    finally:
        spark.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mlflow", type=Path, required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--spark-image-id", default="")
    parser.add_argument("--api-image-id", default="")
    parser.add_argument("--source-commit", default="")
    args = parser.parse_args(argv)
    result = run(args.output, args.mlflow, label=args.label, source_commit=args.source_commit,
                 image_ids={"spark": args.spark_image_id, "api": args.api_image_id})
    print("FRN_RESULT " + json.dumps({"label": result["label"], "gate": result["gate"]}), flush=True)
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["gate"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
