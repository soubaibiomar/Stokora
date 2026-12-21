"""STEP 09C: Snapshot-aware, tenant-scoped forecast query serving reusing the single long-lived SparkSession."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from datetime import timezone
import json
from pathlib import Path
import threading
from typing import Any

from fastapi import HTTPException
from pyspark.sql import functions as F

from pipelines.ml.step09.forecast_serving import assess_forecast_eligibility
from services.api.auth import PrincipalContext, enforce_dataset_scope, enforce_product_scope


def _iso_utc(val) -> str:
    if hasattr(val, "isoformat"):
        if val.tzinfo is None:
            val = val.replace(tzinfo=timezone.utc)
        return val.isoformat()
    return str(val)


class ForecastServingEngine:
    """Serves committed STEP 08/09A Delta forecast marts via one shared SparkSession + bounded LRU cache."""

    def __init__(
        self,
        forecast_root: Path,
        *,
        spark_provider,
        max_concurrent: int = 4,
        query_timeout_s: float = 15.0,
        cache_size: int = 128,
    ):
        self.forecast_root = Path(forecast_root)
        self._spark_provider = spark_provider
        self._sem = asyncio.Semaphore(max_concurrent)
        self.query_timeout_s = query_timeout_s
        self.cache_size = cache_size
        self._cache: OrderedDict[tuple, dict] = OrderedDict()
        self._manifest_cache: dict[tuple[str, str], dict] = {}
        self._lock = threading.Lock()
        self.metrics = {"queries_executed": 0, "cache_hits": 0, "cache_misses": 0, "timeouts": 0}

    @staticmethod
    def _delta_log_token(log_dir: Path) -> str:
        if not log_dir.is_dir():
            return ""
        commits = [p.name for p in log_dir.iterdir() if p.name.endswith(".json")]
        if not commits:
            return ""
        latest = max(commits)
        st = (log_dir / latest).stat()
        return f"{latest}:{st.st_mtime_ns}:{st.st_size}"

    def current_manifest_sync(self, requested_dataset: str | None = None) -> dict[str, Any]:
        spark = self._spark_provider()
        if spark is None:
            raise HTTPException(status_code=503, detail={"code": "engine_unavailable", "message": "Forecast engine not ready"})
        manifest_path = self.forecast_root / "forecast_snapshot_manifest"
        log_token = self._delta_log_token(manifest_path / "_delta_log")
        if not log_token:
            raise HTTPException(status_code=503, detail={"code": "forecast_snapshot_unavailable", "message": "No committed forecast snapshot available"})
        mkey = (requested_dataset or "", log_token)
        with self._lock:
            cached = self._manifest_cache.get(mkey)
            if cached is not None:
                return dict(cached)
        df = spark.read.format("delta").load(str(manifest_path)).where(F.col("status") == "committed")
        if requested_dataset:
            df = df.where(F.col("dataset") == requested_dataset)
        row = df.orderBy(F.desc("published_at")).first()
        if row is None:
            raise HTTPException(status_code=503, detail={"code": "forecast_snapshot_unavailable", "message": "No committed forecast snapshot found"})
        res = {
            "dataset": row["dataset"],
            "snapshot_id": row["snapshot_id"],
            "source_snapshot_id": row["source_snapshot_id"],
            "publish_attempt_id": row["publish_attempt_id"],
            "p01_mlflow_run_id": row["p01_mlflow_run_id"],
            "p02_mlflow_run_id": row["p02_mlflow_run_id"],
            "feature_contract_version": row["feature_contract_version"],
            "is_simulated": bool(row["is_simulated"]),
            "mart_counts": json.loads(row["mart_counts_json"]) if row["mart_counts_json"] else {},
            "published_at": _iso_utc(row["published_at"]),
        }
        with self._lock:
            self._manifest_cache = {k: v for k, v in self._manifest_cache.items() if k[1] == log_token}
            self._manifest_cache[mkey] = dict(res)
        return res

    async def run_scoped_query(self, principal: PrincipalContext, endpoint: str, params: dict, fn, *, dataset: str | None = None) -> dict:
        enforce_product_scope(principal, params.get("product_id"))
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=self.query_timeout_s)
        except asyncio.TimeoutError:
            self.metrics["timeouts"] += 1
            raise HTTPException(status_code=503, detail={"code": "server_busy", "message": "Forecast query concurrency limit reached"})
        try:
            manifest = await asyncio.wait_for(
                asyncio.to_thread(self.current_manifest_sync, dataset),
                timeout=self.query_timeout_s,
            )
            enforce_dataset_scope(principal, manifest["dataset"])
            cache_key = (
                principal.tenant_id,
                principal.sub,
                principal.roles,
                principal.allowed_sites,
                principal.allowed_datasets,
                principal.allowed_products,
                manifest["dataset"],
                manifest["snapshot_id"],
                manifest["publish_attempt_id"],
                endpoint,
                json.dumps(params, sort_keys=True),
            )
            with self._lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._cache.move_to_end(cache_key)
                    self.metrics["cache_hits"] += 1
                    out = dict(cached)
                    out["cache_hit"] = True
                    return out

            self.metrics["cache_misses"] += 1
            self.metrics["queries_executed"] += 1
            res = await asyncio.wait_for(
                asyncio.to_thread(fn, self._spark_provider(), self.forecast_root, manifest, principal, params),
                timeout=self.query_timeout_s,
            )
            res["cache_hit"] = False
            with self._lock:
                self._cache[cache_key] = dict(res)
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
            return res
        except asyncio.TimeoutError:
            self.metrics["timeouts"] += 1
            raise HTTPException(status_code=504, detail={"code": "query_timeout", "message": "Forecast query exceeded deadline"})
        finally:
            self._sem.release()

    def load_daily_rows_for_decision_sync(
        self,
        *,
        principal: PrincipalContext,
        site_id: str,
        forecast_origin: str,
        dataset: str | None = None,
        product_ids: list[str] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        manifest = self.current_manifest_sync(dataset)
        enforce_dataset_scope(principal, manifest["dataset"])
        spark = self._spark_provider()
        df = _authorized_forecast_mart(spark, self.forecast_root, manifest, principal, "demand_forecasts_daily")
        df = df.where((F.col("site_id") == site_id) & (F.col("forecast_origin").cast("string") == forecast_origin))
        if product_ids:
            df = df.where(F.col("product_id").isin(*product_ids))
        rows = [r.asDict() for r in df.orderBy("product_id", "horizon_day").collect()]
        return manifest, rows


def _authorized_forecast_mart(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, mart: str):
    df = (
        spark.read.format("delta")
        .load(str(forecast_root / mart))
        .where(
            (F.col("dataset") == manifest["dataset"])
            & (F.col("snapshot_id") == manifest["snapshot_id"])
            & (F.col("publish_attempt_id") == manifest["publish_attempt_id"])
        )
    )
    df = df.where(F.col("tenant_id") == principal.tenant_id if "tenant_id" in df.columns else F.lit(False))
    if principal.allowed_sites is not None:
        df = df.where(F.col("site_id").isin(*principal.allowed_sites)
                      if principal.allowed_sites and "site_id" in df.columns else F.lit(False))
    if principal.allowed_products is not None:
        df = df.where(F.col("product_id").isin(*principal.allowed_products)
                      if principal.allowed_products and "product_id" in df.columns else F.lit(False))
    return df


def query_forecast_metadata(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, params: dict) -> dict:
    w_df = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "demand_forecasts_7d")
    origins = [str(r["forecast_origin"]) for r in w_df.select("forecast_origin").distinct().orderBy(F.desc("forecast_origin")).limit(30).collect()]
    sites = [str(r["site_id"]) for r in w_df.select("site_id").distinct().orderBy("site_id").collect()]
    if not sites:
        return {"dataset": manifest["dataset"], "available_sites": [], "latest_complete_origins": [], "mart_counts": {}}
    return {
        "dataset": manifest["dataset"],
        "tenant_id": principal.tenant_id,
        "snapshot_id": manifest["snapshot_id"],
        "source_snapshot_id": manifest["source_snapshot_id"],
        "publish_attempt_id": manifest["publish_attempt_id"],
        "p01_mlflow_run_id": manifest["p01_mlflow_run_id"],
        "p02_mlflow_run_id": manifest["p02_mlflow_run_id"],
        "feature_contract_version": manifest["feature_contract_version"],
        "forecast_target_type": "observed_fulfilled_sales",
        "is_simulated": manifest["is_simulated"],
        "published_at": manifest["published_at"],
        "available_sites": sites,
        "latest_complete_origins": origins,
        "mart_counts": {},  # Publication counts span multiple tenants.
        "experimental_assumptions": {
            "p01_target": "observed_fulfilled_sales",
            "p02_threshold": "experimental +20% uplift over 3 synthetic annual cycles",
        },
    }


def query_forecasts_daily(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, params: dict) -> dict:
    df = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "demand_forecasts_daily")
    if params.get("site_id"):
        df = df.where(F.col("site_id") == params["site_id"])
    if params.get("product_id"):
        df = df.where(F.col("product_id") == params["product_id"])
    if params.get("forecast_origin"):
        df = df.where(F.col("forecast_origin").cast("string") == params["forecast_origin"])
    total = df.count()
    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    rows = (
        df.orderBy(F.desc("forecast_origin"), "site_id", "product_id", "horizon_day")
        .limit(offset + limit)
        .collect()[offset:]
    )
    items = [
        {
            "dataset": r["dataset"],
            "tenant_id": r["tenant_id"],
            "site_id": r["site_id"],
            "product_id": r["product_id"],
            "category_id": r["category_id"],
            "forecast_origin": str(r["forecast_origin"]),
            "horizon_day": int(r["horizon_day"]),
            "target_date": str(r["target_date"]),
            "predicted_quantity": float(r["predicted_quantity"]),
            "forecast_target_type": r["forecast_target_type"],
            "model_name": r["model_name"],
            "mlflow_run_id": r["mlflow_run_id"],
            "snapshot_id": r["snapshot_id"],
            "available_at": _iso_utc(r["available_at"]),
            "is_simulated": bool(r["is_simulated"]),
        }
        for r in rows
    ]
    return {
        "dataset": manifest["dataset"],
        "snapshot_id": manifest["snapshot_id"],
        "is_simulated": manifest["is_simulated"],
        "total_count": total,
        "limit": limit,
        "offset": offset,
        "items": items,
    }


def query_forecasts_weekly(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, params: dict) -> dict:
    """Serve complete 7-day forecasts; explicitly flag incomplete horizons as unavailable if specifically requested."""
    w_df = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "demand_forecasts_7d")
    if params.get("site_id"):
        w_df = w_df.where(F.col("site_id") == params["site_id"])
    if params.get("product_id"):
        w_df = w_df.where(F.col("product_id") == params["product_id"])
    if params.get("forecast_origin"):
        w_df = w_df.where(F.col("forecast_origin").cast("string") == params["forecast_origin"])

    total = w_df.count()
    # If caller queried a specific (site_id, product_id, forecast_origin) and it's absent from complete 7d,
    # check daily table to distinguish incomplete_horizon from not_found!
    if total == 0 and params.get("site_id") and params.get("product_id") and params.get("forecast_origin"):
        d_df = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "demand_forecasts_daily").where(
            (F.col("site_id") == params["site_id"])
            & (F.col("product_id") == params["product_id"])
            & (F.col("forecast_origin").cast("string") == params["forecast_origin"])
        )
        cnt = d_df.count()
        if 0 < cnt < 7:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "incomplete_forecast_horizon",
                    "message": f"Forecast horizon incomplete ({cnt}/7 days present); partial sum is never returned as a complete 7-day forecast",
                    "horizon_days_present": cnt,
                    "horizon_completeness": "incomplete_horizon",
                },
            )

    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    rows = (
        w_df.orderBy(F.desc("forecast_origin"), "site_id", "product_id")
        .limit(offset + limit)
        .collect()[offset:]
    )
    items = []
    for r in rows:
        avail_iso = _iso_utc(r["available_at"])
        assess = assess_forecast_eligibility(
            horizon_days_present=int(r["horizon_days_present"]),
            distinct_horizons=int(r["horizon_days_present"]),
            date_span_days=6,
            forecast_origin=str(r["forecast_origin"]),
            available_at=avail_iso,
            decision_timestamp=avail_iso,
            snapshot_consistent=True,
            model_compatible=True,
        )
        items.append({
            "dataset": r["dataset"],
            "tenant_id": r["tenant_id"],
            "site_id": r["site_id"],
            "product_id": r["product_id"],
            "category_id": r["category_id"],
            "forecast_origin": str(r["forecast_origin"]),
            "horizon_days": 7,
            "horizon_days_present": int(r["horizon_days_present"]),
            "horizon_completeness": assess.horizon_completeness,
            "predicted_7d_quantity": float(r["predicted_7d_quantity"]),
            "forecast_target_type": r["forecast_target_type"],
            "model_name": r["model_name"],
            "mlflow_run_id": r["mlflow_run_id"],
            "snapshot_id": r["snapshot_id"],
            "eligibility_status": assess.eligibility_status,
            "available_at": avail_iso,
            "is_simulated": bool(r["is_simulated"]),
        })
    return {
        "dataset": manifest["dataset"],
        "snapshot_id": manifest["snapshot_id"],
        "is_simulated": manifest["is_simulated"],
        "total_count": total,
        "limit": limit,
        "offset": offset,
        "items": items,
    }


def query_forecasts_seasonal(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, params: dict) -> dict:
    df = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "seasonal_demand_predictions")
    if params.get("site_id"):
        df = df.where(F.col("site_id") == params["site_id"])
    if params.get("product_id"):
        df = df.where(F.col("product_id") == params["product_id"])
    if params.get("target_season"):
        df = df.where(F.col("target_season") == params["target_season"])
    if params.get("target_year"):
        df = df.where(F.col("target_year") == int(params["target_year"]))
    total = df.count()
    limit = int(params.get("limit", 50))
    offset = int(params.get("offset", 0))
    rows = df.orderBy(F.desc("predicted_uplift_pct"), "site_id", "product_id").limit(offset + limit).collect()[offset:]
    cols = set(df.columns)
    items = []
    for r in rows:
        reg_flag = bool(r["predicted_significant_increase"])
        cls_flag = bool(r["classification_increase_flag"]) if "classification_increase_flag" in cols and r["classification_increase_flag"] is not None else None
        cls_model = r["classification_model_name"] if "classification_model_name" in cols else None
        cls_run = r["classification_mlflow_run_id"] if "classification_mlflow_run_id" in cols else None
        cls_score = float(r["classification_raw_score"]) if "classification_raw_score" in cols and r["classification_raw_score"] is not None else None
        agree = (reg_flag == cls_flag) if cls_flag is not None else None
        items.append({
            "dataset": r["dataset"],
            "tenant_id": r["tenant_id"],
            "site_id": r["site_id"],
            "product_id": r["product_id"],
            "category_id": r["category_id"],
            "target_year": int(r["target_year"]),
            "target_season": str(r["target_season"]),
            "reference_demand_daily": None if r["prior_avg_daily"] is None else float(r["prior_avg_daily"]),
            "predicted_seasonal_demand_daily": None if r["predicted_seasonal_avg_daily"] is None else float(r["predicted_seasonal_avg_daily"]),
            "predicted_seasonal_uplift_pct": None if r["predicted_uplift_pct"] is None else float(r["predicted_uplift_pct"]),
            "experimental_threshold_pct": float(r["experimental_threshold"]),
            "regression_model_name": str(r["model_name"]),
            "regression_mlflow_run_id": str(r["mlflow_run_id"]),
            "regression_derived_increase_flag": reg_flag,
            "classification_model_name": cls_model,
            "classification_mlflow_run_id": cls_run,
            "classification_increase_flag": cls_flag,
            "classification_raw_score": cls_score,
            "probability_calibrated": False,
            "models_agree": agree,
            "disagreement_note": None if (agree is None or agree) else "regression_threshold_and_classifier_disagree",
            "snapshot_id": r["snapshot_id"],
            "is_simulated": bool(r["is_simulated"]),
        })
    return {
        "dataset": manifest["dataset"],
        "snapshot_id": manifest["snapshot_id"],
        "is_simulated": manifest["is_simulated"],
        "experimental_threshold_pct": 0.20,
        "annual_cycles_limitation": "3 synthetic annual cycles (2023-2025); experimental +20% threshold.",
        "total_count": total,
        "limit": limit,
        "offset": offset,
        "items": items,
    }


def query_forecast_models(spark, forecast_root: Path, manifest: dict, principal: PrincipalContext, params: dict) -> dict:
    """Score only paired observations. Archived global aggregates have no tenant key."""
    observed = params["observations"]
    result = {"dataset": manifest["dataset"], "snapshot_id": manifest["snapshot_id"],
              "observation_snapshot_id": observed["snapshot_id"], "is_simulated": manifest["is_simulated"], "items": []}
    if principal.allowed_products == ():
        return result
    if not (manifest["is_simulated"] and observed["is_simulated"] and observed["dataset"] == manifest["dataset"]):
        return result
    keys = ["dataset", "tenant_id", "site_id", "product_id", "target_date"]
    forecasts = _authorized_forecast_mart(spark, forecast_root, manifest, principal, "demand_forecasts_daily")
    forecasts = forecasts.where((F.col("mlflow_run_id") == manifest["p01_mlflow_run_id"])
                                & F.col("is_simulated") & F.col("predicted_quantity").isNotNull()
                                & F.col("horizon_day").between(1, 7))
    daily = (spark.read.format("delta").load(str(Path(params["gold_root"]) / "inventory_daily_metrics"))
             .where((F.col("tenant_id") == principal.tenant_id) & (F.col("dataset") == observed["dataset"])
                    & (F.col("snapshot_id") == observed["snapshot_id"])
                    & (F.col("publish_attempt_id") == observed["publish_attempt_id"])
                    & F.col("is_simulated") & ~F.col("is_missing_observation") & F.col("units_sold").isNotNull()))
    if principal.allowed_sites is not None:
        daily = daily.where(F.col("site_id").isin(*principal.allowed_sites) if principal.allowed_sites else F.lit(False))
    if principal.allowed_products is not None:
        daily = daily.where(F.col("product_id").isin(*principal.allowed_products))
    actual = daily.select(*keys[:-1], F.col("business_date").alias("target_date"), "units_sold")
    naive = daily.select(*keys[:-1], F.date_add("business_date", 7).alias("target_date"),
                         F.col("units_sold").alias("previous"))
    paired = forecasts.join(actual, keys).join(naive, keys)
    error = F.col("predicted_quantity") - F.col("units_sold")
    rows = paired.groupBy("model_name").agg(
        F.count("*").alias("n"), F.min("target_date").alias("start"), F.max("target_date").alias("end"),
        F.avg(F.abs(error)).alias("mae"), F.sqrt(F.avg(error * error)).alias("rmse"),
        F.sum(F.abs(error)).alias("absolute"), F.sum(F.abs("units_sold")).alias("volume"),
        F.avg(F.abs(F.col("previous") - F.col("units_sold"))).alias("baseline"),
    ).take(2)
    if len(rows) == 1:
        row = rows[0]
        result["items"].append({
            "business_requirement": "P01", "model_name": row.model_name, "model_role": "selected_7d_forecaster",
            "split": f"{row.start} au {row.end}", "sample_count": row.n, "mae": row.mae, "rmse": row.rmse,
            "baseline_mae": row.baseline, "wape": row.absolute / row.volume if row.volume else None,
            "mlflow_run_id": manifest["p01_mlflow_run_id"], "snapshot_id": manifest["snapshot_id"],
            "is_simulated": True, "evaluation_note": "Authorized synthetic observations with a weekly lag",
        })
    return result
