"""Frozen final evaluation of FreshRetailNet-LT forecasts on the locked publisher split (2025-07-14..20).

Two strictly separated modes:

prepare   (no access to the locked split) — freezes, from train data only, the forecasts to be evaluated at origin
          2025-07-13: the issued model forecast (gold `forecast_latest`) and the three deterministic baselines
          (naive J-1, seasonal naive J-7, 28-day moving average) for the same eligible series; writes
          `gold/forecast_final_frozen` and `_final_evaluation_package.json` with SHA-256 of the frozen forecasts, of the
          model artifact, of this module and of the evaluation contract, plus source checksums and runtime identity.

execute   — scores the frozen forecasts against the locked targets. Refused unless
          contracts/evaluation/frn_locked_evaluation_authorization.json is AUTHORIZED by the owner for exactly the
          package digest being evaluated (any change to forecasts, model or code invalidates the authorization).
          Metrics: MAE, RMSE, WAPE, bias, MASE (per-series lag-7 scale from train <= origin, invalid denominators
          counted); all targets and the uncensored subset; per lifecycle class. A locked row without a frozen forecast,
          or a frozen forecast without a locked row, is counted, never imputed. Never used for tuning or selection.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.batch.frn_real import spark_session
from pipelines.ml import frn_forecast as ff

ROOT = Path(__file__).resolve().parents[2]
AUTH = ROOT / "contracts" / "evaluation" / "frn_locked_evaluation_authorization.json"
FROZEN = "forecast_final_frozen"
METHODS = ("selected", "naive", "seasonal_naive", "moving_average_28")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_sha(path: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(p for p in path.rglob("*") if p.is_file() and not p.name.endswith(".crc")):
        h.update(f.relative_to(path).as_posix().encode()); h.update(hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def _frame_sha(df) -> str:
    cols = [*ff.KEY, "h", "target_date", *[f"forecast_{m}" for m in METHODS]]
    rows = df.select(*cols).orderBy(*ff.KEY, "h").collect()
    return hashlib.sha256("\n".join("|".join(repr(r[c]) for c in cols) for r in rows).encode()).hexdigest()


def prepare(out: Path) -> dict:
    clearance = frn.require_real_data_runtime_clearance()
    spark = spark_session("stokora-frn-final-eval-prepare", driver_memory="3g", append_only=False)
    try:
        silver = spark.read.format("delta").load(str(out / imp.SILVER)).where(F.col("source_split") == "train").cache()
        first_obs = spark.read.format("delta").load(str(out / imp.GOLD / "series_lifecycle")).select(*ff.KEY, "first_observed", "lifecycle")
        calendar = silver.groupBy(F.col("business_date").alias("target_date")).agg(F.max("non_working_day_flag").alias("target_holiday"))
        origin = ff.CONTRACT.history_end
        base = ff.baseline_predictions(ff.feature_frame(silver, first_obs, [origin]).join(calendar, "target_date", "left")).where("eligible")
        issued = spark.read.format("delta").load(str(out / imp.GOLD / "forecast_latest")).select(*ff.KEY, "h", "target_date", F.col("forecast").alias("forecast_selected"))
        frozen = (issued.join(base.select(*ff.KEY, "h", "lifecycle",
                                          *[F.greatest(F.col(f"pred_{m}"), F.lit(0.0)).alias(f"forecast_{m}") for m in METHODS[1:]]),
                              [*ff.KEY, "h"], "full_outer")
                  .withColumn("sales_unit", F.lit(frn.SALES_UNIT)).withColumn("forecast_origin", F.lit(str(origin))))
        missing = frozen.where(F.col("forecast_selected").isNull() | F.col("forecast_naive").isNull()).count()
        if missing:
            raise ValueError(f"{missing} frozen rows lack a model or baseline forecast: the package would not be comparable")
        frozen.write.format("delta").mode("errorifexists").save(str(out / imp.GOLD / FROZEN))
        frozen = spark.read.format("delta").load(str(out / imp.GOLD / FROZEN))
        report = json.loads((out / "_forecast_report.json").read_text(encoding="utf-8"))
        refit = json.loads((out / "_final_refit_report.json").read_text(encoding="utf-8")) if (out / "_final_refit_report.json").exists() else {}
        bronze = json.loads((out / "_bronze_report.json").read_text(encoding="utf-8"))
        package = {
            "package_version": 1, "dataset_identity": frn.DATASET_IDENTITY, "dataset_revision": frn.PINNED_REVISION,
            "source_files": bronze["source_files"], "forecast_origin": str(origin), "horizon_days": ff.CONTRACT.horizon_days,
            "locked_window": [str(ff.CONTRACT.locked_test.start), str(ff.CONTRACT.locked_test.end)],
            "selected_method": report["selected_method"], "selection_metric": report["selection_metric"],
            "model": {"issued_by": "frn_forecast refit on 2026-12-10 (not persisted)",
                      "controlled_refit_model_sha256": refit.get("model_sha256"),
                      "controlled_refit_mlflow_run": (refit.get("mlflow") or {}).get("run_id"),
                      "controlled_refit_identical_to_issued": (refit.get("comparison") or {}).get("identical")},
            "frozen_table": FROZEN, "frozen_rows": frozen.count(), "frozen_series": frozen.select(*ff.KEY).distinct().count(),
            "frozen_forecasts_sha256": _frame_sha(frozen), "frozen_delta_tree_sha256": _tree_sha(out / imp.GOLD / FROZEN),
            "methods": list(METHODS), "baseline_definitions": {"naive": "sales on origin day (lag 1)",
                                                               "seasonal_naive": "sales on target day - 7",
                                                               "moving_average_28": "mean of observed sales over the 28 days to origin"},
            "metrics": ["mae", "rmse", "wape", "bias", "mase"], "mase_scale": "per-series mean |y_t - y_(t-7)| on train <= origin",
            "eligibility": "series eligible at origin (present on origin day, tenure >= 28 days, 28 observed days in lookback)",
            "missing_target_rule": "locked rows without a frozen forecast and frozen forecasts without a locked row are counted, never imputed",
            "censoring_rule": "metrics reported on all targets and on targets with no business-window stockout hour",
            "code_sha256": {"frn_final_evaluation.py": _sha(Path(__file__)),
                            "frn_forecast.py": _sha(Path(ff.__file__)),
                            "evaluation_contract": _sha(ROOT / "pipelines" / "realdata" / "evaluation.py")},
            "runtime": {"image_id": clearance["image_id"], "fingerprint": clearance["fingerprint"],
                        "execution_source_commit": clearance.get("execution_source_commit")},
            "locked_split_opened": False,
        }
        package["package_sha256"] = hashlib.sha256(json.dumps(package, sort_keys=True, default=str).encode()).hexdigest()
        (out / "_final_evaluation_package.json").write_text(json.dumps(package, indent=2, default=str), encoding="utf-8")
        return package
    finally:
        spark.stop()


def authorization(package_sha: str) -> dict:
    try:
        auth = json.loads(AUTH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PermissionError("locked evaluation authorization record unreadable") from None
    if auth.get("status") != "AUTHORIZED" or not auth.get("authorized_by") or not auth.get("authorization_date"):
        raise PermissionError(f"locked evaluation not authorized (status={auth.get('status')})")
    if auth.get("package_sha256") != package_sha:
        raise PermissionError("authorization is bound to another package digest")
    return auth


def execute(out: Path, dataset: Path) -> dict:
    package = json.loads((out / "_final_evaluation_package.json").read_text(encoding="utf-8"))
    claimed = package.pop("package_sha256")
    if hashlib.sha256(json.dumps(package, sort_keys=True, default=str).encode()).hexdigest() != claimed:
        raise PermissionError("evaluation package manifest was modified")
    auth = authorization(claimed)  # before ANY access to the locked split
    clearance = frn.require_real_data_runtime_clearance()
    spark = spark_session("stokora-frn-final-eval-execute", driver_memory="3g", append_only=False)
    try:
        frozen = spark.read.format("delta").load(str(out / imp.GOLD / FROZEN))
        if _frame_sha(frozen) != package["frozen_forecasts_sha256"]:
            raise PermissionError("frozen forecasts differ from the authorized package")
        locked = (spark.read.parquet(str(dataset / "parquet" / "eval" / "eval.parquet"))
                  .select("store_id", "product_id", F.to_date("dt").alias("target_date"), F.col("sale_amount").alias("actual"),
                          (F.size(F.filter(F.slice("hours_stock_status", frn.BUSINESS_WINDOW[0] + 1, frn.BUSINESS_HOURS), lambda x: x == frn.STOCKOUT_VALUE)) > 0)
                          .cast("int").alias("target_censored")))
        j = frozen.join(locked, [*ff.KEY, "target_date"], "full_outer")
        coverage = j.agg(F.sum(F.when(F.col("actual").isNull(), 1).otherwise(0)).alias("forecast_without_target"),
                         F.sum(F.when(F.col("forecast_selected").isNull(), 1).otherwise(0)).alias("target_without_forecast"),
                         F.count(F.lit(1)).alias("rows")).first().asDict()
        scored = j.where(F.col("actual").isNotNull() & F.col("forecast_selected").isNotNull())
        silver = spark.read.format("delta").load(str(out / imp.SILVER)).where(F.col("source_split") == "train")
        scale = ff.mase_scales(silver, ff.CONTRACT.history_end)
        res = {"coverage": coverage, "overall": {}, "uncensored": {}, "by_lifecycle": {}}
        for m in METHODS:
            d = scored.withColumn(f"pred_{m}", F.col(f"forecast_{m}"))
            res["overall"][m] = ff.metrics(d, m, scale)
            res["uncensored"][m] = ff.metrics(d.where("target_censored = 0"), m)
        result = {"package_sha256": claimed, "authorization": {k: auth.get(k) for k in ("authorized_by", "authorization_date", "reference")},
                  "clearance_fingerprint": clearance["fingerprint"], "results": res,
                  "note": "final controlled assessment; results must not be used for model selection or tuning"}
        (out / "_final_evaluation_result.json").write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        return result
    finally:
        spark.stop()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "execute"))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--dataset", type=Path, default=Path("/dataset"))
    a = p.parse_args(argv)
    r = prepare(a.output) if a.mode == "prepare" else execute(a.output, a.dataset)
    print("FINAL_EVAL " + json.dumps({"mode": a.mode, "package_sha256": r.get("package_sha256")}), flush=True)
    print(json.dumps(r, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
