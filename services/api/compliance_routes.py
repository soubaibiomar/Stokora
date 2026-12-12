"""CDC F07 alerts, F10 missing KPIs and F13 CSV exports (scoped, bounded, formula-injection safe)."""

from __future__ import annotations

import asyncio
import csv
import io
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from services.api.auth import PrincipalContext, enforce_product_scope, enforce_site_scope, get_principal
from services.api.compliance_kpis import query_alerts, query_stockout_episodes

ID_PAT = r"^[A-Za-z0-9_:-]{1,64}$"
STATUS_PAT = r"^(pending_human_approval|approved|modified|rejected|expired|superseded)$"
ALERT_TYPE_PAT = r"^(rupture|risque_rupture|surstock|rupture_et_risque)$"
MAX_EXPORT_ROWS = 5000
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


def neutralize_cell(value) -> str:
    """OWASP CSV-injection mitigation (DC §7.6, matrix checks 16/21): text starting with a formula trigger is prefixed."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    s = str(value)
    return "'" + s if s.lstrip(" ").startswith(_FORMULA_PREFIXES) else s


def to_csv(rows: list[dict], columns: list[str]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    w.writerow(columns)
    for r in rows:
        w.writerow([neutralize_cell(r.get(c)) for c in columns])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM: opens correctly in spreadsheet tools with accents


def _csv_response(payload: bytes, name: str, rows: int, truncated: bool) -> Response:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="stokora_{name}_{stamp}.csv"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Stokora-Rows": str(rows),
            "X-Stokora-Truncated": "true" if truncated else "false",
        },
    )


ALERT_COLUMNS = [
    "site_id", "product_id", "category_id", "alert_type", "priority", "priority_label", "observed_date",
    "closing_inventory", "safety_stock_units", "coverage_days", "ongoing_stockout_days", "inventory_value_at_cost",
    "currency", "explanation", "data_quality_warnings", "dataset", "snapshot_id", "is_simulated",
]
RECO_COLUMNS = [
    "decision_id", "site_id", "dataset", "decision_status", "product_id", "priority_rank", "recommended_qty", "final_qty",
    "reference_reorder_qty", "recommended_order_date", "order_urgency", "stock_position_units", "reserved_units",
    "safety_stock_units", "lead_time_days", "unit_acquisition_cost", "estimated_line_cost", "currency", "warnings",
    "explanations", "is_simulated", "created_at", "decided_by", "decided_at", "decision_reason",
]


def build_compliance_router() -> APIRouter:
    router = APIRouter()

    def check_dates(start_date, end_date):
        if end_date == date.max or (start_date and end_date and start_date > end_date):
            raise HTTPException(status_code=422, detail={"code": "invalid_date_range", "message": "Invalid date range"})

    def _alert_params(site_id, product_id, category_id, alert_type, threshold, limit, offset):
        return {"site_id": site_id, "product_id": product_id, "category_id": category_id, "alert_type": alert_type,
                "coverage_threshold_days": threshold, "limit": limit, "offset": offset}

    @router.get("/api/v1/alerts", tags=["F07 Alerts"])
    async def get_alerts(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        alert_type: str | None = Query(default=None, pattern=ALERT_TYPE_PAT),
        coverage_threshold_days: float = Query(default=3.0, ge=0.0, le=60.0),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        enforce_product_scope(principal, product_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "alerts", _alert_params(site_id, product_id, category_id, alert_type, coverage_threshold_days, limit, offset),
            query_alerts, dataset=dataset,
        )

    @router.get("/api/v1/kpis/stockout-episodes", tags=["F10 KPIs"])
    async def get_stockout_episodes(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        enforce_product_scope(principal, product_id)
        return await request.app.state.engine.run_scoped_query(
            principal, "stockout_episodes",
            {"site_id": site_id, "product_id": product_id, "category_id": category_id, "limit": limit, "offset": offset},
            query_stockout_episodes, dataset=dataset,
        )

    @router.get("/api/v1/kpis/decisions", tags=["F10 KPIs"])
    async def get_decision_kpis(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        store = getattr(request.app.state, "decision_store", None)
        if store is None:
            raise HTTPException(status_code=503, detail={"code": "decision_store_unavailable", "message": "Decision persistence database is not configured"})
        return await asyncio.to_thread(store.decision_statistics, principal, site_id=site_id)

    @router.get("/api/v1/exports/alerts.csv", tags=["F13 Exports"])
    async def export_alerts(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        alert_type: str | None = Query(default=None, pattern=ALERT_TYPE_PAT),
        coverage_threshold_days: float = Query(default=3.0, ge=0.0, le=60.0),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        category_id: str | None = Query(default=None, pattern=ID_PAT),
        start_date: date | None = None,
        end_date: date | None = None,
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        enforce_product_scope(principal, product_id)
        check_dates(start_date, end_date)
        res = await request.app.state.engine.run_scoped_query(
            principal, "alerts_export",
            {**_alert_params(site_id, product_id, category_id, alert_type, coverage_threshold_days, MAX_EXPORT_ROWS, 0),
             "start_date": start_date.isoformat() if start_date else None, "end_date": end_date.isoformat() if end_date else None},
            query_alerts, dataset=dataset,
        )
        rows = [
            {**it, "data_quality_warnings": "|".join(it["data_quality_warnings"]), "dataset": res["dataset"],
             "snapshot_id": res["snapshot_id"], "is_simulated": res["is_simulated"]}
            for it in res["items"]
        ]
        truncated = res["pagination"]["total_count"] > len(rows)
        return _csv_response(to_csv(rows, ALERT_COLUMNS), "alertes", len(rows), truncated)

    @router.get("/api/v1/exports/recommendations.csv", tags=["F13 Exports"])
    async def export_recommendations(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        status: str | None = Query(default=None, pattern=STATUS_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        start_date: date | None = None,
        end_date: date | None = None,
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        store = getattr(request.app.state, "decision_store", None)
        if store is None:
            raise HTTPException(status_code=503, detail={"code": "decision_store_unavailable", "message": "Decision persistence database is not configured"})
        check_dates(start_date, end_date)
        enforce_product_scope(principal, product_id)
        rows, truncated = await asyncio.to_thread(
            store.export_recommendation_lines, principal, site_id=site_id, status=status, max_rows=MAX_EXPORT_ROWS,
            dataset=dataset, product_id=product_id, start_date=start_date, end_date=end_date
        )
        return _csv_response(to_csv(rows, RECO_COLUMNS), "recommandations", len(rows), truncated)

    return router
