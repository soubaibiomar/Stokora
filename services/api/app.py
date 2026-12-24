"""STOKORA Analytical Business FastAPI Application (API-01 — A01 & A02)."""

import asyncio
from contextlib import asynccontextmanager
import os
from pathlib import Path
import time

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from services.api.auth import PrincipalContext, enforce_metrics_role, enforce_site_scope, get_principal, load_jwt_secret
from services.api.decision_store import PROBE_TIMEOUT_S, DecisionStore
from services.api.compliance_routes import build_compliance_router
from services.api.forecast_serving import ForecastServingEngine
from services.api.metrics import REGISTRY
from services.api.schemas import (
    DashboardOverviewResponse,
    EventSalesResponse,
    FilterMetadataResponse,
    HealthResponse,
    InventoryMetricsResponse,
    ProductRankingsResponse,
    SeasonalSalesResponse,
    SnapshotMeta,
    StockRiskResponse,
)
from services.api.serving import (
    BusinessServingEngine,
    query_dashboard_overview,
    query_events,
    query_filters,
    query_inventory_metrics,
    query_inventory_trend,
    query_sales_summary,
    query_product_rankings,
    query_seasonality,
    query_stock_risk,
)
from services.api.dataset_routes import build_dataset_router
from services.api.frn_routes import build_frn_router
from services.api.step09_routes import build_step09_router
from services.api.warmup import DEFAULT_TIMEOUT_S, StartupWarmup

ID_PAT = r"^[A-Za-z0-9_:-]{1,64}$"
MONTH_PAT = r"^[0-9]{4}-(0[1-9]|1[0-2])$"
SEASON_PAT = r"^(winter|spring|summer|autumn)$"
INVENTORY_SORT_PAT = r"^(period_month|product_id|site_id|stockout_rate|overstock_rate|availability_rate|inventory_turnover|avg_inventory_value_at_cost|units_sold_total|completeness_rate)$"
SORT_DIR_PAT = r"^(asc|desc)$"
EVENT_TYPE_PAT = r"^(regular|holiday|commercial_event|holiday_and_promo)$"


def create_app(
    gold_root: Path | None = None,
    forecast_root: Path | None = None,
    *,
    max_concurrent: int = 4,
    query_timeout_s: float = 15.0,
) -> FastAPI:
    g_root = Path(gold_root or os.environ.get("STOKORA_API_GOLD_ROOT", "/gold/business_gold"))
    f_root_raw = forecast_root or os.environ.get("STOKORA_API_FORECAST_ROOT", "")
    f_root = Path(f_root_raw) if f_root_raw else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.jwt_secret = load_jwt_secret()
        engine = BusinessServingEngine(g_root, max_concurrent=max_concurrent, query_timeout_s=query_timeout_s)
        engine.start()
        app.state.engine = engine
        app.state.forecast_engine = (
            ForecastServingEngine(
                f_root,
                spark_provider=lambda: engine.spark,
                max_concurrent=max_concurrent,
                query_timeout_s=query_timeout_s,
            )
            if f_root is not None
            else None
        )
        app.state.decision_store = DecisionStore.from_env()
        app.state.warmup = StartupWarmup(
            engine, app.state.forecast_engine,
            timeout_s=float(os.environ.get("STOKORA_API_WARMUP_TIMEOUT_S", DEFAULT_TIMEOUT_S)),
        )
        app.state.warmup.start()
        try:
            yield
        finally:
            app.state.warmup.cancel()
            if app.state.decision_store is not None:
                app.state.decision_store.close()
            engine.stop()

    app = FastAPI(
        title="STOKORA Integrated Business, Predictive & Decision API",
        version="1.1.0",
        description=(
            "API sécurisée (v1) exposant les marts Gold validés pour A01/A02, les prévisions Spark MLlib "
            "versionnées (P01/P02), et l'optimisation décisionnelle HiGHS avec approbation humaine transactionnelle (D01)."
        ),
        lifespan=lifespan,
    )

    cors_raw = os.environ.get("STOKORA_API_CORS_ORIGINS", "http://localhost:3000")
    origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Accept", "Content-Type", "Idempotency-Key", "X-Requested-With", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        t0 = time.perf_counter()
        REGISTRY.inc_active(1)
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
        finally:
            REGISTRY.inc_active(-1)
            route = getattr(request.scope.get("route"), "path", "__unmatched__")
            if route != "/metrics":
                REGISTRY.observe_http(request.method, route, status, time.perf_counter() - t0)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(HTTPException)
    async def http_error_handler(request: Request, exc: HTTPException):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "http_error", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content={"error": detail})

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception):
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Internal analytical service error"}})

    @app.get("/health/live", response_model=HealthResponse, tags=["Health"])
    async def health_live():
        return HealthResponse(status="ok")

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request, principal: PrincipalContext = Depends(get_principal)):
        enforce_metrics_role(principal)
        payload = REGISTRY.render(
            engine=getattr(request.app.state, "engine", None),
            forecast_engine=getattr(request.app.state, "forecast_engine", None),
            decision_store=getattr(request.app.state, "decision_store", None),
        )
        return PlainTextResponse(content=payload, media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.get("/health/ready", response_model=HealthResponse, tags=["Health"])
    async def health_ready(request: Request):
        """503 while the startup warmup runs, when the snapshot is missing or the configured database is unreachable.

        An API started without a decision database (read-only analytics) stays ready and says `not_configured`.
        """
        async def database_state() -> str:
            store = getattr(request.app.state, "decision_store", None)
            if store is None:
                return "not_configured"
            try:  # the outer deadline also bounds name resolution, which ignores the socket timeout
                reachable = await asyncio.wait_for(asyncio.to_thread(store.probe), timeout=PROBE_TIMEOUT_S + 0.5)
            except asyncio.TimeoutError:
                reachable = False
            return "ready" if reachable else "unreachable"

        warmup = getattr(request.app.state, "warmup", None)
        warming = warmup is not None and warmup.in_progress
        snapshot_ready, database = await asyncio.gather(
            asyncio.to_thread(request.app.state.engine.is_ready_sync), database_state()
        )
        snapshot = "unavailable" if not snapshot_ready else "warming" if warming else "ready"
        components = {"snapshot": snapshot, "database": database}
        problems = []
        if snapshot == "warming":
            problems.append("Startup warmup in progress")
        if not snapshot_ready:
            problems.append("Committed business snapshot unavailable")
        if database == "unreachable":
            problems.append("Decision database unreachable")
        if problems:
            raise HTTPException(status_code=503, detail={"code": "not_ready", "message": "; ".join(problems), "components": components})
        return HealthResponse(status="ready", snapshot_ready=True, components=components)

    @app.get("/api/v1/snapshots/current", response_model=SnapshotMeta, tags=["Metadata"])
    async def get_current_snapshot(
        request: Request,
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        res = await request.app.state.engine.run_scoped_query(
            principal, "snapshots_current", {"dataset": dataset},
            lambda sp, gr, man, pr, pa: dict(man), dataset=dataset,
        )
        return SnapshotMeta(**{k: v for k, v in res.items() if k != "cache_hit"})

    @app.get("/api/v1/metadata/filters", response_model=FilterMetadataResponse, tags=["Metadata"])
    async def get_filters(
        request: Request,
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        return await request.app.state.engine.run_scoped_query(
            principal, "metadata_filters", {"dataset": dataset}, query_filters, dataset=dataset,
        )

    @app.get("/api/v1/dashboard/overview", response_model=DashboardOverviewResponse, tags=["Dashboard"])
    async def get_dashboard_overview(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "dashboard_overview",
            {"site_id": site_id, "category_id": category_id},
            query_dashboard_overview, dataset=dataset,
        )

    @app.get("/api/v1/inventory/metrics", response_model=InventoryMetricsResponse, tags=["A01 Inventory"])
    async def get_inventory_metrics(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        period_month: str | None = Query(default=None, pattern=MONTH_PAT),
        month_from: str | None = Query(default=None, pattern=MONTH_PAT),
        month_to: str | None = Query(default=None, pattern=MONTH_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        sort_by: str | None = Query(default=None, pattern=INVENTORY_SORT_PAT),
        sort_dir: str | None = Query(default=None, pattern=SORT_DIR_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        if month_from and month_to and month_from > month_to:
            raise HTTPException(status_code=422, detail={"code": "invalid_date_range", "message": "month_from must be <= month_to"})
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "inventory_metrics",
            {"site_id": site_id, "product_id": product_id, "category_id": category_id,
             "period_month": period_month, "month_from": month_from, "month_to": month_to,
             "limit": limit, "offset": offset, "sort_by": sort_by, "sort_dir": sort_dir},
            query_inventory_metrics, dataset=dataset,
        )

    @app.get("/api/v1/inventory/stockouts", response_model=StockRiskResponse, tags=["A01 Inventory"])
    async def get_inventory_stockouts(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "inventory_stockouts",
            {"site_id": site_id, "category_id": category_id, "ranking_dimension": "stockout", "limit": limit, "offset": offset},
            query_stock_risk, dataset=dataset,
        )

    @app.get("/api/v1/inventory/overstock", response_model=StockRiskResponse, tags=["A01 Inventory"])
    async def get_inventory_overstock(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "inventory_overstock",
            {"site_id": site_id, "category_id": category_id, "ranking_dimension": "overstock", "limit": limit, "offset": offset},
            query_stock_risk, dataset=dataset,
        )

    @app.get("/api/v1/sales/seasonality", response_model=SeasonalSalesResponse, tags=["A02 Seasonal Sales"])
    async def get_sales_seasonality(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        season_label: str | None = Query(default=None, pattern=SEASON_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "sales_seasonality",
            {"site_id": site_id, "product_id": product_id, "category_id": category_id,
             "season_label": season_label, "limit": limit, "offset": offset},
            query_seasonality, dataset=dataset,
        )

    @app.get("/api/v1/sales/events", response_model=EventSalesResponse, tags=["A02 Seasonal Sales"])
    async def get_sales_events(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        event_type: str | None = Query(default=None, pattern=EVENT_TYPE_PAT),
        event_name: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "sales_events",
            {"site_id": site_id, "category_id": category_id, "event_type": event_type,
             "event_name": event_name, "limit": limit, "offset": offset},
            query_events, dataset=dataset,
        )

    @app.get("/api/v1/products/rankings", response_model=ProductRankingsResponse, tags=["A02 Seasonal Sales"])
    async def get_product_rankings(
        request: Request,
        season_label: str | None = Query(default=None, pattern=SEASON_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        return await request.app.state.engine.run_scoped_query(
            principal, "product_rankings",
            {"season_label": season_label, "category_id": category_id, "limit": limit, "offset": offset},
            query_product_rankings, dataset=dataset,
        )

    # --- UI-REDESIGN: narrow, authorized, snapshot-pinned aggregate endpoints (full filtered population) ---
    @app.get("/api/v1/sales/summary", tags=["A02 Seasonal Sales"])
    async def get_sales_summary(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        season_label: str | None = Query(default=None, pattern=SEASON_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "sales_summary",
            {"site_id": site_id, "category_id": category_id, "season_label": season_label},
            query_sales_summary, dataset=dataset,
        )

    @app.get("/api/v1/inventory/trend", tags=["A01 Inventory"])
    async def get_inventory_trend(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        month_from: str | None = Query(default=None, pattern=MONTH_PAT),
        month_to: str | None = Query(default=None, pattern=MONTH_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        if month_from and month_to and month_from > month_to:
            raise HTTPException(status_code=422, detail={"code": "invalid_date_range", "message": "month_from must be <= month_to"})
        enforce_site_scope(principal, site_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "inventory_trend",
            {"site_id": site_id, "category_id": category_id, "month_from": month_from, "month_to": month_to},
            query_inventory_trend, dataset=dataset,
        )

    app.include_router(build_step09_router())
    app.include_router(build_compliance_router())
    app.include_router(build_dataset_router())
    app.include_router(build_frn_router())
    return app


app = create_app()
