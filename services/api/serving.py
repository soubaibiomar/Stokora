"""Reusable Spark query-serving layer with concurrency bounds, deadlines, and scope-aware LRU cache."""

import asyncio
from collections import OrderedDict
from decimal import Decimal
import json
from pathlib import Path
import threading

from fastapi import HTTPException
from pyspark.sql import Window, functions as F

from pipelines.gold.business_marts import business_view
from pipelines.storage.bronze import spark_session
from services.api.auth import PrincipalContext, enforce_dataset_scope, enforce_product_scope


def _fmt_dec(val) -> str:
    if val is None:
        return "0.00"
    return f"{Decimal(str(val)).quantize(Decimal('0.01')):.2f}"


class BusinessServingEngine:
    """Holds one long-lived SparkSession, bounded semaphore, and tenant/snapshot-scoped LRU cache."""

    def __init__(self, gold_root: Path, *, max_concurrent: int = 4, query_timeout_s: float = 15.0, cache_size: int = 128):
        self.gold_root = Path(gold_root)
        self.max_concurrent = max_concurrent
        self.query_timeout_s = query_timeout_s
        self.cache_size = cache_size
        self.spark = None
        self._sem = asyncio.Semaphore(max_concurrent)
        self._cache: OrderedDict[tuple, dict] = OrderedDict()
        self._manifest_cache: dict[tuple[str, str], dict] = {}
        self._cache_lock = threading.Lock()
        self.metrics = {"queries_executed": 0, "cache_hits": 0, "cache_misses": 0, "timeouts": 0}

    def start(self):
        if self.spark is None:
            self.spark = spark_session()

    def stop(self):
        if self.spark is not None:
            self.spark.stop()
            self.spark = None

    @staticmethod
    def _delta_log_token(log_dir: Path) -> str:
        commits = [p.name for p in log_dir.iterdir() if p.name.endswith(".json")]
        if not commits:
            return ""
        latest = max(commits)
        st = (log_dir / latest).stat()
        return f"{latest}:{st.st_mtime_ns}:{st.st_size}"

    def _current_manifest_sync(self, requested_dataset: str | None = None) -> dict:
        if self.spark is None:
            raise HTTPException(status_code=503, detail={"code": "engine_unavailable", "message": "Analytical engine not ready"})
        manifest_path = self.gold_root / "business_snapshot_manifest"
        log_dir = manifest_path / "_delta_log"
        if not log_dir.is_dir():
            raise HTTPException(status_code=503, detail={"code": "snapshot_unavailable", "message": "No committed business snapshot available"})
        log_token = self._delta_log_token(log_dir)
        if not log_token:
            raise HTTPException(status_code=503, detail={"code": "snapshot_unavailable", "message": "No committed business snapshot available"})
        mkey = (requested_dataset or "", log_token)
        with self._cache_lock:
            cached_m = self._manifest_cache.get(mkey)
            if cached_m is not None:
                return dict(cached_m)
        df = self.spark.read.format("delta").load(str(manifest_path)).where(F.col("status") == "committed")
        if requested_dataset:
            df = df.where(F.col("dataset") == requested_dataset)
        row = df.orderBy(F.desc("published_at")).first()
        if row is None:
            raise HTTPException(status_code=503, detail={"code": "snapshot_unavailable", "message": "No committed snapshot found"})
        res = {
            "dataset": row.dataset,
            "snapshot_id": row.snapshot_id,
            "publish_attempt_id": getattr(row, "publish_attempt_id", "") or "",
            "kpi_version": row.kpi_version,
            "is_simulated": bool(row.is_simulated),
            "published_at": row.published_at.isoformat(),
            "processing_mode": row.processing_mode,
            "mode_reason": row.mode_reason,
        }
        with self._cache_lock:
            self._manifest_cache = {k: v for k, v in self._manifest_cache.items() if k[1] == log_token}
            self._manifest_cache[mkey] = dict(res)
        return res

    def is_ready_sync(self) -> bool:
        try:
            self._current_manifest_sync()
            return True
        except Exception:
            return False

    async def run_scoped_query(self, principal: PrincipalContext, endpoint: str, params: dict, fn, *, dataset: str | None = None) -> dict:
        enforce_product_scope(principal, params.get("product_id"))
        try:
            await asyncio.wait_for(self._sem.acquire(), timeout=self.query_timeout_s)
        except asyncio.TimeoutError:
            self.metrics["timeouts"] += 1
            raise HTTPException(status_code=503, detail={"code": "server_busy", "message": "Analytical query concurrency limit reached"})
        try:
            manifest = await asyncio.wait_for(
                asyncio.to_thread(self._current_manifest_sync, dataset),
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
            with self._cache_lock:
                cached = self._cache.get(cache_key)
                if cached is not None:
                    self._cache.move_to_end(cache_key)
                    self.metrics["cache_hits"] += 1
                    res = dict(cached)
                    res["cache_hit"] = True
                    return res

            self.metrics["cache_misses"] += 1
            self.metrics["queries_executed"] += 1
            result = await asyncio.wait_for(
                asyncio.to_thread(fn, self.spark, self.gold_root, manifest, principal, params),
                timeout=self.query_timeout_s,
            )
            result["cache_hit"] = False
            with self._cache_lock:
                self._cache[cache_key] = dict(result)
                self._cache.move_to_end(cache_key)
                while len(self._cache) > self.cache_size:
                    self._cache.popitem(last=False)
            return result
        except asyncio.TimeoutError:
            self.metrics["timeouts"] += 1
            raise HTTPException(status_code=504, detail={"code": "query_timeout", "message": "Analytical query exceeded deadline"})
        finally:
            self._sem.release()


def _authorized_mart(spark, gold_root: Path, manifest: dict, principal: PrincipalContext, mart: str, filters: dict | None = None):
    grants = {principal.sub: (principal.tenant_id,)}
    df = business_view(
        spark, gold_root, mart, manifest["snapshot_id"],
        principal=principal.sub, grants=grants, tenant=principal.tenant_id,
        dataset=manifest["dataset"], filters=filters,
    )
    if principal.allowed_sites is not None:
        df = df.where(F.col("site_id").isin(*principal.allowed_sites)
                      if principal.allowed_sites and "site_id" in df.columns else F.lit(False))
    if principal.allowed_products is not None:
        df = df.where(F.col("product_id").isin(*principal.allowed_products)
                      if principal.allowed_products and "product_id" in df.columns else F.lit(False))
    return df


def _envelope(manifest: dict, principal: PrincipalContext) -> dict:
    return {
        "dataset": manifest["dataset"],
        "tenant_id": principal.tenant_id,
        "snapshot_id": manifest["snapshot_id"],
        "publish_attempt_id": manifest["publish_attempt_id"],
        "kpi_version": manifest["kpi_version"],
        "is_simulated": manifest["is_simulated"],
        "unit": "each",
    }


def query_filters(spark, gold_root, manifest, principal, params) -> dict:
    inv = _authorized_mart(spark, gold_root, manifest, principal, "inventory_period_metrics")
    ev = _authorized_mart(spark, gold_root, manifest, principal, "sales_event_metrics")
    seas = _authorized_mart(spark, gold_root, manifest, principal, "sales_seasonal_metrics")
    return {
        **_envelope(manifest, principal),
        "sites": sorted(r.site_id for r in inv.select("site_id").distinct().collect()),
        "categories": sorted(r.category_id for r in inv.select("category_id").distinct().collect()),
        "products": sorted(r.product_id for r in inv.select("product_id").distinct().collect()),
        "seasons": sorted(r.season_label for r in seas.select("season_label").distinct().collect()),
        "event_types": sorted(r.event_type for r in ev.select("event_type").distinct().collect()),
        "period_months": sorted(r.period_month for r in inv.select("period_month").distinct().collect()),
    }


# UI-REDESIGN: presentation-only sort whitelist (no KPI definition is changed).
INVENTORY_SORT_COLUMNS = (
    "period_month", "product_id", "site_id", "stockout_rate", "overstock_rate", "availability_rate",
    "inventory_turnover", "avg_inventory_value_at_cost", "units_sold_total", "completeness_rate",
)


def query_inventory_metrics(spark, gold_root, manifest, principal, params) -> dict:
    flt = {k: params[k] for k in ("site_id", "product_id", "category_id", "period_month") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "inventory_period_metrics", flt)
    if params.get("month_from"):
        df = df.where(F.col("period_month") >= F.lit(params["month_from"]))
    if params.get("month_to"):
        df = df.where(F.col("period_month") <= F.lit(params["month_to"]))
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    sort_by = params.get("sort_by") or "period_month"
    if sort_by not in INVENTORY_SORT_COLUMNS:
        sort_by = "period_month"
    sort_col = F.col(sort_by).desc_nulls_last() if params.get("sort_dir") == "desc" else F.col(sort_by).asc_nulls_last()
    order = [sort_col] + [F.col(c).asc() for c in ("period_month", "site_id", "product_id") if c != sort_by]
    rows = df.orderBy(*order).limit(offset + limit).collect()[offset:offset + limit]
    items = [
        {
            "site_id": r.site_id, "product_id": r.product_id, "category_id": r.category_id,
            "period_month": r.period_month, "total_days": int(r.total_days),
            "observed_days": int(r.observed_days), "missing_days": int(r.missing_days),
            "completeness_rate": round(float(r.completeness_rate), 6),
            "units_sold_total": int(r.units_sold_total), "stockout_days": int(r.stockout_days),
            "overstock_days": int(r.overstock_days), "zero_closing_days": int(r.zero_closing_days),
            "stockout_rate": round(float(r.stockout_rate), 6), "overstock_rate": round(float(r.overstock_rate), 6),
            "availability_rate": round(float(r.availability_rate), 6),
            "avg_inventory_units": round(float(r.avg_inventory_units), 4),
            "inventory_turnover": (round(float(r.inventory_turnover), 6)
                                   if r.kpi_status == "available" and r.inventory_turnover is not None else None),
            "avg_coverage_days": round(float(r.avg_coverage_days), 4) if r.avg_coverage_days is not None else None,
            "avg_inventory_value_at_cost": _fmt_dec(r.avg_inventory_value_at_cost),
            "immobilized_value_overstock": _fmt_dec(r.immobilized_value_overstock),
            "currency": r.currency, "kpi_status": r.kpi_status,
        }
        for r in rows
    ]
    return {**_envelope(manifest, principal), "pagination": {"limit": limit, "offset": offset, "total_count": total}, "items": items}


def query_stock_risk(spark, gold_root, manifest, principal, params) -> dict:
    flt = {k: params[k] for k in ("site_id", "category_id") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "stock_risk_product_site", flt)
    dim = params["ranking_dimension"]
    if principal.allowed_products is not None:
        by_site = Window.partitionBy("site_id")
        df = df.withColumn("stockout_rank", F.dense_rank().over(by_site.orderBy(
            F.desc("stockout_rate"), F.desc("stockout_days"), "product_id"
        ))).withColumn("overstock_rank", F.dense_rank().over(by_site.orderBy(
            F.desc("overstock_rate"), F.desc("immobilized_value_overstock"), "product_id"
        )))
    order_col = "stockout_rank" if dim == "stockout" else "overstock_rank"
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    rows = df.orderBy(order_col, "site_id", "product_id").limit(offset + limit).collect()[offset:offset + limit]
    items = [
        {
            "site_id": r.site_id, "product_id": r.product_id, "category_id": r.category_id,
            "total_days": int(r.total_days), "stockout_days": int(r.stockout_days),
            "overstock_days": int(r.overstock_days), "units_sold_total": int(r.units_sold_total),
            "stockout_rate": round(float(r.stockout_rate), 6), "overstock_rate": round(float(r.overstock_rate), 6),
            "availability_rate": round(float(r.availability_rate), 6),
            "avg_inventory_units": round(float(r.avg_inventory_units), 4),
            "avg_inventory_value_at_cost": _fmt_dec(r.avg_inventory_value_at_cost),
            "immobilized_value_overstock": _fmt_dec(r.immobilized_value_overstock),
            "currency": r.currency, "stockout_rank": int(r.stockout_rank), "overstock_rank": int(r.overstock_rank),
        }
        for r in rows
    ]
    return {**_envelope(manifest, principal), "ranking_dimension": dim, "pagination": {"limit": limit, "offset": offset, "total_count": total}, "items": items}


def query_seasonality(spark, gold_root, manifest, principal, params) -> dict:
    flt = {k: params[k] for k in ("site_id", "product_id", "category_id", "season_label") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "sales_seasonal_metrics", flt)
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    rows = df.orderBy("year", "season_label", "site_id", "product_id").limit(offset + limit).collect()[offset:offset + limit]
    items = [
        {
            "site_id": r.site_id, "product_id": r.product_id, "category_id": r.category_id,
            "year": int(r.year), "season_label": r.season_label, "observed_days": int(r.observed_days),
            "units_sold_total": int(r.units_sold_total), "revenue_total": _fmt_dec(r.revenue_total),
            "avg_daily_units": round(float(r.avg_daily_units), 4), "avg_daily_revenue": _fmt_dec(r.avg_daily_revenue),
            "seasonal_demand_index": round(float(r.seasonal_demand_index), 6) if r.seasonal_demand_index is not None else None,
            "yoy_growth_pct": round(float(r.yoy_growth_pct), 6) if r.yoy_growth_pct is not None else None,
            "currency": r.currency, "calendar_source_type": r.calendar_source_type,
        }
        for r in rows
    ]
    return {**_envelope(manifest, principal), "pagination": {"limit": limit, "offset": offset, "total_count": total}, "items": items}


def query_events(spark, gold_root, manifest, principal, params) -> dict:
    flt = {k: params[k] for k in ("site_id", "category_id", "event_type") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "sales_event_metrics", flt)
    if params.get("event_name"):
        df = df.where(F.col("event_name") == F.lit(params["event_name"]))
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    rows = df.orderBy("site_id", "category_id", "event_type", "event_name").limit(offset + limit).collect()[offset:offset + limit]
    items = [
        {
            "site_id": r.site_id, "category_id": r.category_id, "event_type": r.event_type,
            "event_name": r.event_name, "event_days": int(r.event_days),
            "observed_sku_days": int(r.observed_sku_days), "raw_units_total": int(r.raw_units_total),
            "raw_revenue_total": _fmt_dec(r.raw_revenue_total),
            "avg_daily_units": round(float(r.avg_daily_units), 4),
            "regular_avg_daily_units": round(float(r.regular_avg_daily_units), 4) if r.regular_avg_daily_units is not None else None,
            "comparable_uplift_pct": round(float(r.comparable_uplift_pct), 6) if r.comparable_uplift_pct is not None else None,
            "currency": r.currency, "calendar_source_type": r.calendar_source_type,
            "association_label": r.association_label,
        }
        for r in rows
    ]
    return {**_envelope(manifest, principal), "pagination": {"limit": limit, "offset": offset, "total_count": total}, "items": items}


def query_product_rankings(spark, gold_root, manifest, principal, params) -> dict:
    flt = {k: params[k] for k in ("season_label", "category_id") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "product_seasonal_rankings", flt)
    if principal.allowed_products is not None:
        ranking = Window.partitionBy("season_label").orderBy(F.desc("units_sold_total"), "product_id")
        df = df.withColumn("seasonal_rank", F.dense_rank().over(ranking))
    total = df.count()
    limit, offset = params["limit"], params["offset"]
    rows = df.orderBy("season_label", "seasonal_rank", "product_id").limit(offset + limit).collect()[offset:offset + limit]
    items = [
        {
            "season_label": r.season_label, "product_id": r.product_id, "category_id": r.category_id,
            "units_sold_total": int(r.units_sold_total), "revenue_total": _fmt_dec(r.revenue_total),
            "avg_daily_units": round(float(r.avg_daily_units), 4),
            "seasonal_demand_index": round(float(r.seasonal_demand_index), 6) if r.seasonal_demand_index is not None else None,
            "seasonal_rank": int(r.seasonal_rank), "currency": r.currency, "calendar_source_type": r.calendar_source_type,
        }
        for r in rows
    ]
    return {**_envelope(manifest, principal), "pagination": {"limit": limit, "offset": offset, "total_count": total}, "items": items}


def query_dashboard_overview(spark, gold_root, manifest, principal, params) -> dict:
    """Grouped A01+A02 dashboard overview: recomputes aggregate ratios strictly from numerators/denominators."""
    flt = {k: params[k] for k in ("site_id", "category_id") if params.get(k)}
    inv = _authorized_mart(spark, gold_root, manifest, principal, "inventory_period_metrics", flt)
    agg = inv.agg(
        F.coalesce(F.sum("total_days"), F.lit(0)).alias("total_sku_days"),
        F.coalesce(F.sum("observed_days"), F.lit(0)).alias("observed_sku_days"),
        F.coalesce(F.sum("units_sold_total"), F.lit(0)).alias("total_units_sold"),
        F.coalesce(F.sum("stockout_days"), F.lit(0)).alias("stockout_days"),
        F.coalesce(F.sum("overstock_days"), F.lit(0)).alias("overstock_days"),
        F.coalesce(F.sum("avg_inventory_value_at_cost"), F.lit(0.0)).alias("val_cost"),
        F.coalesce(F.sum("immobilized_value_overstock"), F.lit(0.0)).alias("val_immob"),
        F.first("currency").alias("currency"),
    ).first()
    tot_days = int(agg.total_sku_days)
    obs_days = int(agg.observed_sku_days)
    so_rate = round(int(agg.stockout_days) / tot_days, 6) if tot_days > 0 else None
    ov_rate = round(int(agg.overstock_days) / tot_days, 6) if tot_days > 0 else None
    av_rate = round(1.0 - so_rate, 6) if so_rate is not None else None

    top_so = query_stock_risk(spark, gold_root, manifest, principal, {**flt, "ranking_dimension": "stockout", "limit": 5, "offset": 0})["items"]
    top_ov = query_stock_risk(spark, gold_root, manifest, principal, {**flt, "ranking_dimension": "overstock", "limit": 5, "offset": 0})["items"]
    ev_items = query_events(spark, gold_root, manifest, principal, {**flt, "limit": 10, "offset": 0})["items"]
    return {
        **_envelope(manifest, principal),
        "currency": agg.currency or "MAD",
        "total_sku_days": tot_days,
        "observed_sku_days": obs_days,
        "completeness_rate": round(obs_days / tot_days, 6) if tot_days > 0 else 0.0,
        "total_units_sold": int(agg.total_units_sold),
        "aggregate_stockout_rate": so_rate,
        "aggregate_overstock_rate": ov_rate,
        "aggregate_availability_rate": av_rate,
        "total_avg_inventory_value_at_cost": _fmt_dec(agg.val_cost),
        "total_immobilized_value_overstock": _fmt_dec(agg.val_immob),
        "top_stockout_products": top_so,
        "top_overstock_products": top_ov,
        "event_associations": ev_items,
    }


# ---------------------------------------------------------------------------------------------------------
# UI-REDESIGN narrow aggregate endpoints.
# Both read the same authorized, snapshot-pinned Gold marts as the existing endpoints (_authorized_mart enforces
# tenant + site scope) and only SUM existing additive columns; rates are recomputed as ratio of sums, exactly as
# query_dashboard_overview does. No KPI definition is introduced or modified.
# ---------------------------------------------------------------------------------------------------------
_SEASON_ORDER = {"winter": 0, "spring": 1, "summer": 2, "autumn": 3}


def query_sales_summary(spark, gold_root, manifest, principal, params) -> dict:
    """Full-population A02 sales aggregates for the authorized filter scope (never a single page)."""
    flt = {k: params[k] for k in ("site_id", "category_id", "season_label") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "sales_seasonal_metrics", flt)

    def _agg(frame, keys):
        return frame.groupBy(*keys).agg(
            F.coalesce(F.sum("units_sold_total"), F.lit(0)).alias("units"),
            F.sum("revenue_total").alias("revenue"),
            F.coalesce(F.sum("observed_days"), F.lit(0)).alias("obs"),
        )

    def _row(r, keys):
        obs = int(r.obs)
        out = {k: (int(getattr(r, k)) if k == "year" else getattr(r, k)) for k in keys}
        out.update({
            "units_sold_total": int(r.units),
            "revenue_total": _fmt_dec(r.revenue),
            "observed_sku_days": obs,
            "avg_daily_units": round(int(r.units) / obs, 4) if obs > 0 else None,
        })
        return out

    tot = df.agg(
        F.coalesce(F.sum("units_sold_total"), F.lit(0)).alias("units"),
        F.sum("revenue_total").alias("revenue"),
        F.coalesce(F.sum("observed_days"), F.lit(0)).alias("obs"),
        F.count("*").alias("rows"),
        F.first("currency").alias("currency"),
        F.first("calendar_source_type").alias("calendar_source_type"),
    ).first()
    by_period = sorted(
        (_row(r, ("year", "season_label")) for r in _agg(df, ["year", "season_label"]).collect()),
        key=lambda x: (x["year"], _SEASON_ORDER.get(x["season_label"], 9)),
    )
    by_year = sorted((_row(r, ("year",)) for r in _agg(df, ["year"]).collect()), key=lambda x: x["year"])
    by_category = sorted((_row(r, ("category_id",)) for r in _agg(df, ["category_id"]).collect()), key=lambda x: x["category_id"])
    by_site = sorted((_row(r, ("site_id",)) for r in _agg(df, ["site_id"]).collect()), key=lambda x: x["site_id"])
    top = (
        _agg(df, ["product_id", "category_id"])
        .orderBy(F.desc("revenue"), F.asc("product_id"))
        .limit(10)
        .collect()
    )
    obs_tot = int(tot.obs)
    return {
        **_envelope(manifest, principal),
        "currency": tot.currency or "MAD",
        "calendar_source_type": tot.calendar_source_type or "simulated",
        "source_row_count": int(tot.rows),
        "totals": {
            "units_sold_total": int(tot.units),
            "revenue_total": _fmt_dec(tot.revenue),
            "observed_sku_days": obs_tot,
            "avg_daily_units": round(int(tot.units) / obs_tot, 4) if obs_tot > 0 else None,
        },
        "by_period": by_period,
        "by_year": by_year,
        "by_category": by_category,
        "by_site": by_site,
        "top_products_by_revenue": [_row(r, ("product_id", "category_id")) for r in top],
    }


def query_inventory_trend(spark, gold_root, manifest, principal, params) -> dict:
    """Monthly A01 trend for the authorized scope: ratio of summed numerators / denominators per month."""
    flt = {k: params[k] for k in ("site_id", "category_id") if params.get(k)}
    df = _authorized_mart(spark, gold_root, manifest, principal, "inventory_period_metrics", flt)
    if params.get("month_from"):
        df = df.where(F.col("period_month") >= F.lit(params["month_from"]))
    if params.get("month_to"):
        df = df.where(F.col("period_month") <= F.lit(params["month_to"]))
    rows = (
        df.groupBy("period_month")
        .agg(
            F.coalesce(F.sum("total_days"), F.lit(0)).alias("total_days"),
            F.coalesce(F.sum("observed_days"), F.lit(0)).alias("observed_days"),
            F.coalesce(F.sum("stockout_days"), F.lit(0)).alias("stockout_days"),
            F.coalesce(F.sum("overstock_days"), F.lit(0)).alias("overstock_days"),
            F.coalesce(F.sum("units_sold_total"), F.lit(0)).alias("units"),
            F.coalesce(F.sum("immobilized_value_overstock"), F.lit(0.0)).alias("immob"),
            F.coalesce(F.sum("avg_inventory_value_at_cost"), F.lit(0.0)).alias("val_cost"),
            F.first("currency").alias("currency"),
        )
        .orderBy("period_month")
        .collect()
    )
    items = []
    for r in rows:
        td = int(r.total_days)
        items.append({
            "period_month": r.period_month,
            "total_sku_days": td,
            "observed_sku_days": int(r.observed_days),
            "stockout_days": int(r.stockout_days),
            "overstock_days": int(r.overstock_days),
            "stockout_rate": round(int(r.stockout_days) / td, 6) if td > 0 else None,
            "overstock_rate": round(int(r.overstock_days) / td, 6) if td > 0 else None,
            "availability_rate": round(1.0 - int(r.stockout_days) / td, 6) if td > 0 else None,
            "units_sold_total": int(r.units),
            "total_immobilized_value_overstock": _fmt_dec(r.immob),
            "total_avg_inventory_value_at_cost": _fmt_dec(r.val_cost),
        })
    return {
        **_envelope(manifest, principal),
        "currency": (rows[0].currency if rows else None) or "MAD",
        "items": items,
    }
