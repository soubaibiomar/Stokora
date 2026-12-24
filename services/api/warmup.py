"""Startup warmup (D-06): run the first-page queries once, before /health/ready answers 200.

A cold local[2] session pays JVM class loading, Delta log replay and Spark code generation on its first queries, which
pushed the first parallel page loads past the 15 s query deadline. The queries run directly against the marts and their
results are discarded: nothing enters the per-principal response caches, so authorization is unaffected.
"""

from __future__ import annotations

import logging
import threading
import time

from pyspark.sql import functions as F

from services.api.auth import PrincipalContext
from services.api.compliance_kpis import query_alerts, query_stockout_episodes
from services.api.forecast_serving import (
    query_forecast_metadata,
    query_forecast_models,
    query_forecasts_daily,
    query_forecasts_seasonal,
    query_forecasts_weekly,
)
from services.api.serving import (
    query_dashboard_overview,
    query_events,
    query_filters,
    query_inventory_trend,
    query_stock_risk,
)

LOG = logging.getLogger("uvicorn.error")
DEFAULT_TIMEOUT_S = 90.0
PAGE = {"limit": 200, "offset": 0}


def warmup_steps(engine, forecast_engine):
    """Yield (name, callable) for what /, /previsions and /ruptures-surstocks request on their first load."""
    manifest = engine._current_manifest_sync()
    engine._current_manifest_sync(manifest["dataset"])  # the pages name their dataset: separate manifest cache entry
    spark, gold = engine.spark, engine.gold_root
    row = (
        spark.read.format("delta").load(str(gold / "stock_risk_product_site"))
        .where((F.col("snapshot_id") == manifest["snapshot_id"]) & (F.col("dataset") == manifest["dataset"]))
        .select("tenant_id").first()
    )
    if row is None:
        return
    principal = PrincipalContext("startup-warmup", row.tenant_id, ("analyst",), None, None, None)

    for name, fn, params in (
        ("dashboard_overview", query_dashboard_overview, {}),
        ("metadata_filters", query_filters, {}),
        ("inventory_trend", query_inventory_trend, {}),
        ("sales_events", query_events, PAGE),
        ("inventory_stockouts", query_stock_risk, {**PAGE, "ranking_dimension": "stockout"}),
        ("alerts", query_alerts, {"alert_type": "rupture_et_risque", "coverage_threshold_days": 3.0, "limit": 10, "offset": 0}),
        ("stockout_episodes", query_stockout_episodes, {"limit": 1, "offset": 0}),
    ):
        yield name, lambda fn=fn, params=params: fn(spark, gold, manifest, principal, params)

    if forecast_engine is None:
        return
    fc_manifest = forecast_engine.current_manifest_sync()
    forecast_engine.current_manifest_sync(fc_manifest["dataset"])
    origins: list[str] = []

    def run(fn, params):
        return fn(spark, forecast_engine.forecast_root, fc_manifest, principal, params)

    yield "forecasts_metadata", lambda: origins.extend(run(query_forecast_metadata, {})["latest_complete_origins"][:1])
    latest = {**PAGE, "forecast_origin": origins[0] if origins else None}
    yield "forecasts_weekly", lambda: run(query_forecasts_weekly, latest)
    yield "forecasts_daily", lambda: run(query_forecasts_daily, latest)
    yield "forecasts_seasonal", lambda: run(query_forecasts_seasonal, PAGE)
    yield "forecasts_models", lambda: run(query_forecast_models, {"observations": manifest, "gold_root": str(gold)})


class StartupWarmup:
    """One background pass; `in_progress` turns false when it ends, fails, or exceeds its deadline (never blocks forever)."""

    def __init__(self, engine, forecast_engine, *, timeout_s: float = DEFAULT_TIMEOUT_S, steps=warmup_steps):
        self._args = (engine, forecast_engine)
        self._steps = steps
        self._timeout_s = timeout_s
        self._deadline = 0.0
        self._finished = threading.Event()
        self._cancelled = threading.Event()

    def start(self) -> None:
        self._deadline = time.monotonic() + self._timeout_s
        if self._timeout_s <= 0:
            self._finished.set()
            return
        threading.Thread(target=self._run, name="startup-warmup", daemon=True).start()

    @property
    def in_progress(self) -> bool:
        return not self._finished.is_set() and time.monotonic() < self._deadline

    def cancel(self) -> None:
        self._cancelled.set()

    def _run(self) -> None:
        t0, done = time.monotonic(), 0
        try:
            for name, step in self._steps(*self._args):
                if self._cancelled.is_set() or time.monotonic() >= self._deadline:
                    LOG.warning("Startup warmup stopped before %s", name)
                    break
                try:
                    step()
                    done += 1
                except Exception as exc:  # a mart that cannot be read is reported by its own endpoint
                    LOG.warning("Startup warmup step %s failed: %s", name, type(exc).__name__)
        except Exception as exc:  # no committed snapshot: /health/ready already reports it
            LOG.warning("Startup warmup aborted: %s", type(exc).__name__)
        finally:
            self._finished.set()
            LOG.info("Startup warmup: %d queries in %.1f s", done, time.monotonic() - t0)
