"""Frozen final evaluation v2 of FreshRetailNet-LT forecasts on the locked publisher split (2025-07-14..20).

Why a v2 package (owner decision, 2026-12-11, before any access to the locked split): the v1 package
(`_final_evaluation_package.json`, digest d460e869...557b) froze only the forecast issued on 2026-12-10 by a refitted model
that was not persisted. The reproducible refit logged to MLflow (run 16a7342b...) produced a different forecast
(`forecast_latest_refit_v2`). v1 also announced a per-lifecycle breakdown that its scoring code never computed. The v1
package and module are kept unchanged and unexecuted; this module freezes BOTH forecast versions side by side, declared
before the split is opened, so that neither can be chosen after seeing the targets.

prepare   (no access to the locked split) — derives `gold_frn/forecast_final_frozen_v2` from the verified v1 frozen table
          (same keys, same three baselines, same lifecycle) and the verified `forecast_latest_refit_v2`; writes
          `_final_evaluation_package_v2.json` with the frozen-forecast and Delta-tree digests, the model artifact digest
          and MLflow run, the code digests of this module, `frn_forecast` and the evaluation contract, the pinned source
          checksums, the runtime identity, the primary method and the segmentations, all declared in advance.

execute   — refused unless contracts/evaluation/frn_locked_evaluation_authorization_v2.json is AUTHORIZED for exactly this
          package digest, the running code matches the package code digests, the runtime image and fingerprint match the
          package, and no completed v2 result exists (the first valid evaluation is final; a rerun is only possible after
          a failed attempt, with a written justification, and never after a completed result). The locked source file is
          checked against its pinned SHA-256 before it is parsed. Metrics: MAE, RMSE, WAPE, bias, MASE (per-series lag-7
          scale from train <= origin; invalid denominators counted), on all targets, on uncensored targets, per lifecycle
          class and per horizon step. Missing or extra forecast keys are counted, never imputed. Only aggregates are
          written; no locked target value leaves the volume. Never used for selection, tuning or thresholds.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.batch.frn_real import spark_session
from pipelines.ml import frn_final_evaluation as v1
from pipelines.ml import frn_forecast as ff

ROOT = Path(__file__).resolve().parents[2]
AUTH = ROOT / "contracts" / "evaluation" / "frn_locked_evaluation_authorization_v2.json"
FROZEN = "forecast_final_frozen_v2"
PACKAGE = "_final_evaluation_package_v2.json"
RESULT = "_final_evaluation_v2_result.json"
ATTEMPTS = "_final_evaluation_v2_attempts.jsonl"
REFIT_TABLE = "forecast_latest_refit_v2"
METHODS = ("refit_v2", "issued_v1", "naive", "seasonal_naive", "moving_average_28")
PRIMARY = "refit_v2"
# Digests established before this package existed (v1 package and controlled refit report, both verified 2026-12-11).
V1_PACKAGE_SHA256 = "d460e869bc98566ab21a7d6f629971bdb1eb709e7481c0f986d879e83a1c557b"
V1_FROZEN_FORECASTS_SHA256 = "90530537e6290f2f59ba6e78be6d24c2909fb072864117ffe868e5304008ce89"
ISSUED_V1_PREDICTION_SHA256 = "b02f49a648242441fdf54bafe8aeb419f33b0c46f4ee9e0d2e25a492e7a78fb6"
REFIT_V2_PREDICTION_SHA256 = "851ef30a7d5f94fd66c935c12f7e52efc46571128a60b141e32eff1fbd7f261e"
REFIT_V2_MODEL_SHA256 = "ef19501ff288a1467aa78547c15b1ecdd2b0c1f954d55bc3574159d87148df23"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _file_sha_streaming(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _digest(manifest: dict) -> str:
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, default=str).encode()).hexdigest()


def _frame_sha(df) -> str:
    cols = [*ff.KEY, "h", "target_date", *[f"forecast_{m}" for m in METHODS]]
    rows = df.select(*cols).orderBy(*ff.KEY, "h").collect()
    return hashlib.sha256("\n".join("|".join(repr(r[c]) for c in cols) for r in rows).encode()).hexdigest()


def _prediction_sha(df) -> str:
    """Same digest as frn_final_model.frame_sha256 over (KEY, target_date as string, forecast)."""
    from pipelines.ml.frn_final_model import frame_sha256
    return frame_sha256(df.select(*ff.KEY, "target_date", "forecast").withColumn("target_date", F.col("target_date").cast("string")),
                        [*ff.KEY, "target_date", "forecast"])


def code_digests() -> dict:
    return {"frn_final_evaluation_v2.py": _sha(Path(__file__)),
            "frn_forecast.py": _sha(Path(ff.__file__)),
            "evaluation_contract": _sha(ROOT / "pipelines" / "realdata" / "evaluation.py")}


def prepare(out: Path) -> dict:
    if (out / PACKAGE).exists():
        raise FileExistsError(f"{PACKAGE} already exists: a frozen package is never regenerated")
    clearance = frn.require_real_data_runtime_clearance()
    v1_pkg = json.loads((out / "_final_evaluation_package.json").read_text(encoding="utf-8"))
    claimed = v1_pkg.pop("package_sha256")
    if claimed != V1_PACKAGE_SHA256 or _digest(v1_pkg) != claimed:
        raise PermissionError("v1 package is not the reviewed package d460e869...")
    refit = json.loads((out / "_final_refit_report.json").read_text(encoding="utf-8"))
    if refit.get("model_sha256") != REFIT_V2_MODEL_SHA256 or refit.get("refit_prediction_sha256") != REFIT_V2_PREDICTION_SHA256:
        raise PermissionError("controlled refit report does not match the logged reproducible model")
    from pipelines.ml.frn_final_model import tree_sha256
    model_dir = out / "_models" / "final_refit_mllib_rf"
    if tree_sha256(model_dir) != REFIT_V2_MODEL_SHA256:
        raise PermissionError("persisted refit model differs from its recorded digest")
    spark = spark_session("stokora-frn-final-eval-v2-prepare", driver_memory="3g", append_only=False)
    try:
        g = out / imp.GOLD
        v1f = spark.read.format("delta").load(str(g / v1.FROZEN))
        if v1._frame_sha(v1f) != V1_FROZEN_FORECASTS_SHA256:
            raise PermissionError("v1 frozen table differs from the reviewed package")
        issued = spark.read.format("delta").load(str(g / "forecast_latest"))
        if _prediction_sha(issued) != ISSUED_V1_PREDICTION_SHA256:
            raise PermissionError("issued forecast v1 differs from its recorded digest")
        r2 = spark.read.format("delta").load(str(g / REFIT_TABLE))
        if _prediction_sha(r2) != REFIT_V2_PREDICTION_SHA256:
            raise PermissionError("reproducible forecast v2 differs from its recorded digest")
        frozen = (v1f.select(*ff.KEY, "h", "target_date", "lifecycle", "sales_unit", "forecast_origin",
                             F.col("forecast_selected").alias("forecast_issued_v1"),
                             "forecast_naive", "forecast_seasonal_naive", "forecast_moving_average_28")
                  .join(r2.select(*ff.KEY, "h", "target_date", F.col("forecast").alias("forecast_refit_v2")),
                        [*ff.KEY, "h", "target_date"], "full_outer"))
        bad = frozen.where(" OR ".join(f"forecast_{m} IS NULL" for m in METHODS) + " OR lifecycle IS NULL").count()
        if bad:
            raise ValueError(f"{bad} frozen rows lack a forecast version or a baseline: the package would not be comparable")
        frozen.write.format("delta").mode("errorifexists").save(str(g / FROZEN))
        frozen = spark.read.format("delta").load(str(g / FROZEN))
        bronze = json.loads((out / "_bronze_report.json").read_text(encoding="utf-8"))
        package = {
            "package_version": 2, "supersedes_unexecuted": {"package_sha256": V1_PACKAGE_SHA256,
                                                            "status": "retained unchanged, never executed",
                                                            "reason": "v1 froze only the issued forecast of a non-persisted model "
                                                                      "and did not compute its announced lifecycle breakdown"},
            "dataset_identity": frn.DATASET_IDENTITY, "dataset_revision": frn.PINNED_REVISION,
            "source_files": bronze["source_files"], "forecast_origin": str(ff.CONTRACT.history_end),
            "horizon_days": ff.CONTRACT.horizon_days,
            "locked_window": [str(ff.CONTRACT.locked_test.start), str(ff.CONTRACT.locked_test.end)],
            "selected_method": "mllib_rf", "selection_metric": "wape (fold A)",
            "primary_method": PRIMARY,
            "forecast_versions": {
                "refit_v2": {"description": "reproducible controlled refit, persisted and logged to MLflow",
                             "prediction_sha256": REFIT_V2_PREDICTION_SHA256, "table": REFIT_TABLE,
                             "model_sha256": REFIT_V2_MODEL_SHA256, "mlflow_run": (refit.get("mlflow") or {}).get("run_id"),
                             "params": refit.get("params"), "seed": refit.get("seed"), "features": refit.get("features"),
                             "training_cutoffs": refit.get("training_cutoffs"),
                             "train_rows_uncensored_labels": refit.get("train_rows_uncensored_labels")},
                "issued_v1": {"description": "forecast issued on 2026-12-10 by a refitted model that was not persisted",
                              "prediction_sha256": ISSUED_V1_PREDICTION_SHA256, "table": "forecast_latest",
                              "model_sha256": None},
                "relation": refit.get("comparison")},
            "acceptance_criteria": "none predefined for FreshRetailNet-LT forecasts; results are reported descriptively "
                                   "against the three baselines and none is introduced after the split is opened",
            "frozen_table": FROZEN, "frozen_rows": frozen.count(), "frozen_series": frozen.select(*ff.KEY).distinct().count(),
            "frozen_forecasts_sha256": _frame_sha(frozen), "frozen_delta_tree_sha256": v1._tree_sha(g / FROZEN),
            "methods": list(METHODS), "baseline_definitions": {"naive": "sales on origin day (lag 1)",
                                                               "seasonal_naive": "sales on target day - 7",
                                                               "moving_average_28": "mean of observed sales over the 28 days to origin"},
            "metrics": ["mae", "rmse", "wape", "bias", "mase"],
            "mase_scale": "per-series mean |y_t - y_(t-7)| on train <= origin; series with a zero or missing scale are counted "
                          "as invalid denominators and excluded from MASE only",
            "segmentations": ["overall", "uncensored", "by_lifecycle", "by_horizon"],
            "lifecycle_source": "gold_frn.series_lifecycle (train only), carried by the frozen table",
            "eligibility": "series eligible at origin (present on origin day, tenure >= 28 days, 28 observed days in lookback)",
            "missing_target_rule": "locked rows without a frozen forecast and frozen forecasts without a locked row are counted, "
                                   "never imputed; locked rows with a null actual are counted and not scored",
            "censoring_rule": "metrics on all targets and on targets with no business-window stockout hour",
            "negative_forecast_rule": "forecasts are clipped at 0 before scoring (as in validation)",
            "code_sha256": code_digests(),
            "runtime": {"image_id": clearance["image_id"], "fingerprint": clearance["fingerprint"],
                        "execution_source_commit": clearance.get("execution_source_commit")},
            "locked_split_opened": False,
        }
        package["package_sha256"] = _digest(package)
        (out / PACKAGE).write_text(json.dumps(package, indent=2, default=str), encoding="utf-8")
        return package
    finally:
        spark.stop()


def authorization(package_sha: str, record: Path | None = None) -> dict:
    record = record or AUTH
    try:
        auth = json.loads(record.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PermissionError("locked evaluation v2 authorization record unreadable") from None
    if auth.get("status") != "AUTHORIZED" or not auth.get("authorized_by") or not auth.get("authorization_date"):
        raise PermissionError(f"locked evaluation v2 not authorized (status={auth.get('status')})")
    if auth.get("package_sha256") != package_sha:
        raise PermissionError("authorization is bound to another package digest")
    return auth


def _ledger(out: Path, entry: dict) -> None:
    with (out / ATTEMPTS).open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"at": dt.datetime.now(dt.timezone.utc).isoformat(), **entry}, default=str) + "\n")


def _gate(out: Path, rerun_reason: str | None) -> tuple[dict, str, dict]:
    """Every check that must pass before the locked split is touched. Returns (package, digest, authorization)."""
    package = json.loads((out / PACKAGE).read_text(encoding="utf-8"))
    claimed = package.pop("package_sha256")
    if _digest(package) != claimed:
        raise PermissionError("evaluation package v2 manifest was modified")
    auth = authorization(claimed)
    if package["code_sha256"] != code_digests():
        raise PermissionError("running evaluation code differs from the authorized package")
    if (out / RESULT).exists():
        raise PermissionError("a completed v2 evaluation exists: the first valid evaluation is final")
    previous = [json.loads(l) for l in (out / ATTEMPTS).read_text(encoding="utf-8").splitlines() if l.strip()] \
        if (out / ATTEMPTS).exists() else []
    if any(p.get("event") == "started" for p in previous) and not (rerun_reason and rerun_reason.strip()):
        raise PermissionError("a previous attempt exists: a rerun of the unchanged package requires --rerun-reason")
    return package, claimed, auth


def _segment(df, method: str, scale=None) -> dict:
    d = df.withColumn(f"pred_{method}", F.col(f"forecast_{method}"))
    return ff.metrics(d, method, scale)


def execute(out: Path, dataset: Path, rerun_reason: str | None = None) -> dict:
    package, claimed, auth = _gate(out, rerun_reason)  # before ANY access to the locked split
    clearance = frn.require_real_data_runtime_clearance()
    if clearance["image_id"] != package["runtime"]["image_id"] or clearance["fingerprint"] != package["runtime"]["fingerprint"]:
        raise PermissionError("runtime differs from the authorized package runtime")
    eval_src = next(s for s in package["source_files"] if s["split"] == "eval")
    eval_path = dataset / "parquet" / "eval" / "eval.parquet"
    _ledger(out, {"event": "started", "package_sha256": claimed, "rerun_reason": rerun_reason,
                  "execution_source_commit": clearance.get("execution_source_commit")})
    observed = _file_sha_streaming(eval_path)
    if observed != eval_src["sha256"]:
        _ledger(out, {"event": "refused", "reason": "locked source checksum mismatch", "observed": observed})
        raise PermissionError("locked source file differs from its pinned SHA-256")
    spark = spark_session("stokora-frn-final-eval-v2-execute", driver_memory="3g", append_only=False)
    try:
        frozen = spark.read.format("delta").load(str(out / imp.GOLD / FROZEN))
        if _frame_sha(frozen) != package["frozen_forecasts_sha256"]:
            raise PermissionError("frozen forecasts differ from the authorized package")
        lo, hi = ff.CONTRACT.final_evaluation_window(model_frozen=True)
        bw = frn.BUSINESS_WINDOW[0] + 1
        locked = (spark.read.parquet(str(eval_path))
                  .select("store_id", "product_id", F.to_date("dt").alias("target_date"), F.col("sale_amount").alias("actual"),
                          (F.size(F.filter(F.slice("hours_stock_status", bw, frn.BUSINESS_HOURS), lambda x: x == frn.STOCKOUT_VALUE)) > 0)
                          .cast("int").alias("target_censored"))).cache()
        lk = locked.agg(F.count(F.lit(1)).alias("rows"), F.countDistinct(*ff.KEY).alias("series"),
                        F.countDistinct(*ff.KEY, "target_date").alias("distinct_keys"),
                        F.min("target_date").alias("min_date"), F.max("target_date").alias("max_date"),
                        F.sum(F.when(F.col("actual").isNull(), 1).otherwise(0)).alias("null_actual"),
                        F.sum("target_censored").alias("censored_rows")).first().asDict()
        outside = locked.where((F.col("target_date") < F.lit(lo)) | (F.col("target_date") > F.lit(hi))).count()
        j = frozen.withColumn("_f", F.lit(1)).join(locked.withColumn("_l", F.lit(1)), [*ff.KEY, "target_date"], "full_outer").cache()
        cov = j.agg(F.count(F.lit(1)).alias("joined_rows"),
                    F.sum(F.when(F.col("_f").isNotNull() & F.col("_l").isNotNull(), 1).otherwise(0)).alias("matched_keys"),
                    F.sum(F.when(F.col("_f").isNull(), 1).otherwise(0)).alias("missing_forecast_keys"),
                    F.sum(F.when(F.col("_l").isNull(), 1).otherwise(0)).alias("extra_forecast_keys")).first().asDict()
        scored = j.where(F.col("_f").isNotNull() & F.col("_l").isNotNull() & F.col("actual").isNotNull()).cache()
        cov["scored_rows"] = scored.count()
        cov["scored_series"] = scored.select(*ff.KEY).distinct().count()
        eval_series = locked.select(*ff.KEY).distinct()
        cov["unscored_eval_series"] = eval_series.join(scored.select(*ff.KEY).distinct(), ff.KEY, "left_anti").count()
        cov["frozen_series_without_eval_rows"] = frozen.select(*ff.KEY).distinct().join(eval_series, ff.KEY, "left_anti").count()
        cov["coverage_of_eval_rows"] = cov["scored_rows"] / lk["rows"] if lk["rows"] else None
        cov["scored_censored_rows"] = scored.where("target_censored = 1").count()
        cov["scored_horizons"] = sorted(int(r[0]) for r in scored.select("h").distinct().collect())
        silver = spark.read.format("delta").load(str(out / imp.SILVER)).where(F.col("source_split") == "train")
        scale = ff.mase_scales(silver, ff.CONTRACT.history_end).cache()
        res = {"overall": {}, "uncensored": {}, "by_lifecycle": {}, "by_horizon": {}}
        lifecycles = sorted(r[0] for r in scored.select("lifecycle").distinct().collect())
        horizons = cov["scored_horizons"]
        for m in METHODS:
            res["overall"][m] = _segment(scored, m, scale)
            res["uncensored"][m] = _segment(scored.where("target_censored = 0"), m, scale)
            res["by_lifecycle"][m] = {lc: _segment(scored.where(F.col("lifecycle") == lc), m, scale) for lc in lifecycles}
            res["by_horizon"][m] = {str(h): _segment(scored.where(F.col("h") == h), m) for h in horizons}
        actual_mean = scored.agg(F.avg("actual"), F.sum("actual")).first()
        result = {"package_sha256": claimed, "package_version": 2, "primary_method": package["primary_method"],
                  "forecast_versions": {k: v.get("prediction_sha256") for k, v in package["forecast_versions"].items() if isinstance(v, dict) and "prediction_sha256" in v},
                  "model_sha256": package["forecast_versions"]["refit_v2"]["model_sha256"],
                  "mlflow_run": package["forecast_versions"]["refit_v2"]["mlflow_run"],
                  "authorization": {k: auth.get(k) for k in ("authorized_by", "authorization_date", "reference")},
                  "dataset_revision": package["dataset_revision"], "eval_source_sha256_verified": observed,
                  "clearance_fingerprint": clearance["fingerprint"], "runtime_image_id": clearance["image_id"],
                  "execution_source_commit": clearance.get("execution_source_commit"),
                  "sales_unit": frn.SALES_UNIT, "locked_profile": {**lk, "rows_outside_window": outside},
                  "coverage": cov, "scored_actual_mean": actual_mean[0], "scored_actual_sum": actual_mean[1],
                  "results": res, "rerun_reason": rerun_reason,
                  "note": "final controlled assessment; results must not be used for model selection, tuning or thresholds"}
        tmp = out / (RESULT + ".tmp")
        tmp.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
        os.replace(tmp, out / RESULT)
        _ledger(out, {"event": "completed", "package_sha256": claimed, "result_sha256": _sha(out / RESULT)})
        return result
    except Exception as exc:
        _ledger(out, {"event": "failed", "error": f"{type(exc).__name__}: {exc}"[:500]})
        raise
    finally:
        spark.stop()


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("prepare", "execute"))
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--dataset", type=Path, default=Path("/dataset"))
    p.add_argument("--rerun-reason", default=None)
    a = p.parse_args(argv)
    r = prepare(a.output) if a.mode == "prepare" else execute(a.output, a.dataset, a.rerun_reason)
    print("FINAL_EVAL_V2 " + json.dumps({"mode": a.mode, "package_sha256": r.get("package_sha256")}), flush=True)
    print(json.dumps(r, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
