"""STEP 09C & 09D: Secure FastAPI routes and Pydantic contracts for Forecasts (P01/P02) and Decisions (D01)."""

from __future__ import annotations

import asyncio
from dataclasses import asdict
from decimal import Decimal
import os
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from services.api.auth import (
    PrincipalContext,
    enforce_approver_role,
    enforce_dataset_scope,
    enforce_csrf_for_browser_write,
    enforce_site_scope,
    get_principal,
)
from services.api.decision_store import DecisionStore, DecisionStoreError, require_decision_currency
from services.api.metrics import REGISTRY
from services.api.forecast_serving import (
    ForecastServingEngine,
    query_forecast_metadata,
    query_forecast_models,
    query_forecasts_daily,
    query_forecasts_seasonal,
    query_forecasts_weekly,
)
from services.decision.adapter import build_integrated_scenario, compute_canonical_digest
from services.decision.models import SolverStatus, to_minor_units
from services.decision.solver import solve_replenishment

ID_PAT = r"^[A-Za-z0-9_:-]{1,64}$"
DATE_PAT = r"^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$"
SEASON_PAT = r"^(winter|spring|summer|autumn)$"
STATUS_PAT = r"^(pending_human_approval|approved|modified|rejected|expired|superseded)$"


class OperationalProductRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(pattern=ID_PAT)
    unit_acquisition_cost: str = Field(min_length=1, max_length=32)
    currency: str = Field(default="MAD", min_length=3, max_length=8)
    available_inventory: int = Field(ge=0)
    expected_receipts: int = Field(default=0, ge=0)
    reserved_units: int = Field(default=0, ge=0)
    expected_receipts_by_day: list[int] | None = None
    safety_stock_units: int = Field(default=0, ge=0)
    lead_time_days: int = Field(default=2, ge=0, le=30)
    moq_units: int = Field(default=1, ge=0)
    order_multiple: int = Field(default=1, ge=1)
    product_priority_tier: str = Field(default="B", pattern=r"^[ABC]$")
    is_eligible: bool = True
    mandatory_min_order_qty: int = Field(default=0, ge=0)
    cost_available_at: str | None = None


class CreateScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    site_id: str = Field(pattern=ID_PAT)
    dataset: str | None = Field(default=None, pattern=ID_PAT)
    forecast_origin: str = Field(pattern=DATE_PAT)
    budget_cap: str = Field(min_length=1, max_length=32)
    budget_allocation_key: str = Field(default="default-weekly-budget", pattern=ID_PAT)
    currency: str = Field(default="MAD", min_length=3, max_length=8)
    decision_timestamp: str = Field(min_length=10, max_length=40)
    max_forecast_age_days: int = Field(default=7, ge=0, le=365)
    time_limit_s: float = Field(default=5.0, gt=0.0, le=10.0)
    products: list[OperationalProductRequest] = Field(min_length=1, max_length=250)


class OptimizeDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(pattern=ID_PAT)
    override_forecast_snapshot_id: str | None = Field(default=None, pattern=ID_PAT)


class DecisionTransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    expected_recommendation_digest: str | None = Field(default=None, min_length=16, max_length=128)


class ModifiedLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: str = Field(pattern=ID_PAT)
    quantity: int = Field(ge=0, le=1_000_000, strict=True)


class DecisionModifyRequest(BaseModel):
    """CDC F09: accept the recommendation with human-modified quantities (justification mandatory)."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=3, max_length=500)
    expected_recommendation_digest: str = Field(min_length=16, max_length=128)
    expected_row_version: int | None = Field(default=None, ge=1)
    lines: list[ModifiedLine] = Field(min_length=1, max_length=250)


def _require_forecast_engine(request: Request) -> ForecastServingEngine:
    fe = getattr(request.app.state, "forecast_engine", None)
    if fe is None:
        raise HTTPException(status_code=503, detail={"code": "forecast_engine_unavailable", "message": "Forecast serving engine is not configured"})
    return fe


def _require_decision_store(request: Request) -> DecisionStore:
    ds = getattr(request.app.state, "decision_store", None)
    if ds is None:
        raise HTTPException(status_code=503, detail={"code": "decision_store_unavailable", "message": "Decision persistence database is not configured"})
    return ds


def build_step09_router() -> APIRouter:
    router = APIRouter()

    # ------------------------------------------------------------------
    # Forecast Endpoints (P01 & P02)
    # ------------------------------------------------------------------
    @router.get("/api/v1/forecasts/metadata", tags=["P01/P02 Forecasts"])
    async def get_forecast_metadata(
        request: Request,
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        fe = _require_forecast_engine(request)
        return await fe.run_scoped_query(principal, "forecasts_metadata", {"dataset": dataset}, query_forecast_metadata, dataset=dataset)

    @router.get("/api/v1/forecasts/daily", tags=["P01/P02 Forecasts"])
    async def get_forecasts_daily(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        forecast_origin: str | None = Query(default=None, pattern=DATE_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        fe = _require_forecast_engine(request)
        return await fe.run_scoped_query(
            principal, "forecasts_daily",
            {"site_id": site_id, "product_id": product_id, "forecast_origin": forecast_origin, "limit": limit, "offset": offset},
            query_forecasts_daily, dataset=dataset,
        )

    @router.get("/api/v1/forecasts/weekly", tags=["P01/P02 Forecasts"])
    async def get_forecasts_weekly(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        forecast_origin: str | None = Query(default=None, pattern=DATE_PAT),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        fe = _require_forecast_engine(request)
        return await fe.run_scoped_query(
            principal, "forecasts_weekly",
            {"site_id": site_id, "product_id": product_id, "forecast_origin": forecast_origin, "limit": limit, "offset": offset},
            query_forecasts_weekly, dataset=dataset,
        )

    @router.get("/api/v1/forecasts/seasonal", tags=["P01/P02 Forecasts"])
    async def get_forecasts_seasonal(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        product_id: str | None = Query(default=None, pattern=ID_PAT),
        target_season: str | None = Query(default=None, pattern=SEASON_PAT),
        target_year: int | None = Query(default=None, ge=2020, le=2035),
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        fe = _require_forecast_engine(request)
        return await fe.run_scoped_query(
            principal, "forecasts_seasonal",
            {"site_id": site_id, "product_id": product_id, "target_season": target_season, "target_year": target_year, "limit": limit, "offset": offset},
            query_forecasts_seasonal, dataset=dataset,
        )

    @router.get("/api/v1/forecasts/models", tags=["P01/P02 Forecasts"])
    async def get_forecast_models(
        request: Request,
        dataset: str | None = Query(default=None, pattern=ID_PAT),
        principal: PrincipalContext = Depends(get_principal),
    ):
        fe = _require_forecast_engine(request)
        engine = request.app.state.engine
        if dataset:
            enforce_dataset_scope(principal, dataset)
        observations = await asyncio.to_thread(engine._current_manifest_sync, dataset)
        return await fe.run_scoped_query(
            principal, "forecasts_models", {"observations": observations, "gold_root": str(engine.gold_root)},
            query_forecast_models, dataset=observations["dataset"],
        )

    # ------------------------------------------------------------------
    # Decision Optimization & Approval Lifecycle Endpoints (D01)
    # ------------------------------------------------------------------
    @router.post("/api/v1/decisions/scenarios", status_code=201, tags=["D01 Decisions"])
    async def create_decision_scenario(
        request: Request,
        body: CreateScenarioRequest,
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_csrf_for_browser_write(request)
        enforce_site_scope(principal, body.site_id)
        fe = _require_forecast_engine(request)
        store = _require_decision_store(request)
        try:
            budget_minor = to_minor_units(body.budget_cap, allow_zero=True)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_budget", "message": str(exc)})

        manifest = await asyncio.to_thread(fe.current_manifest_sync, body.dataset)
        scenario_id = f"scn-{uuid4().hex[:16]}"
        payload = body.model_dump()
        payload["dataset"] = manifest["dataset"]
        return await asyncio.to_thread(
            store.create_scenario,
            principal=principal,
            scenario_id=scenario_id,
            site_id=body.site_id,
            dataset=manifest["dataset"],
            forecast_snapshot_id=manifest["snapshot_id"],
            budget_allocation_key=body.budget_allocation_key,
            budget_cap_minor=budget_minor,
            currency=body.currency,
            decision_timestamp=body.decision_timestamp,
            max_forecast_age_days=body.max_forecast_age_days,
            is_simulated=manifest["is_simulated"],
            payload=payload,
        )

    @router.post("/api/v1/decisions/optimize", status_code=201, tags=["D01 Decisions"])
    async def optimize_decision(
        request: Request,
        body: OptimizeDecisionRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
        inject_fail: str | None = Header(default=None, alias="X-Test-Inject-Persist-Fail"),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_csrf_for_browser_write(request)
        fe = _require_forecast_engine(request)
        store = _require_decision_store(request)
        corr = correlation_id or f"corr-{uuid4().hex[:12]}"

        sc_rec = await asyncio.to_thread(store.get_scenario, principal, body.scenario_id)
        require_decision_currency(sc_rec["currency"])  # scenarios stored before the MAD guard
        p = sc_rec["payload"]
        pids = [item["product_id"] for item in p["products"]]

        manifest, daily_rows = await asyncio.to_thread(
            fe.load_daily_rows_for_decision_sync,
            principal=principal,
            site_id=sc_rec["site_id"],
            forecast_origin=p["forecast_origin"],
            dataset=sc_rec["dataset"],
            product_ids=pids,
        )

        op_products = []
        for item in p["products"]:
            d = dict(item)
            d["tenant_id"] = principal.tenant_id
            d["site_id"] = sc_rec["site_id"]
            d["unit_acquisition_cost"] = Decimal(str(item["unit_acquisition_cost"]))
            op_products.append(d)

        snap_for_scenario = body.override_forecast_snapshot_id or manifest["snapshot_id"]
        try:
            opt_scenario, elig_reports = build_integrated_scenario(
                scenario_id=sc_rec["scenario_id"],
                dataset=sc_rec["dataset"],
                forecast_snapshot_id=snap_for_scenario,
                tenant_id=principal.tenant_id,
                site_id=sc_rec["site_id"],
                currency=sc_rec["currency"],
                budget_cap=Decimal(str(p["budget_cap"])),
                decision_timestamp=p["decision_timestamp"],
                forecast_rows_daily=daily_rows,
                operational_products=op_products,
                is_simulated=sc_rec["is_simulated"],
                max_forecast_age_days=int(sc_rec["max_forecast_age_days"]),
                time_limit_s=float(p.get("time_limit_s", 5.0)),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": "invalid_scenario_inputs", "message": str(exc)})

        # Bounded thread execution with deadline — never blocks FastAPI event loop!
        timeout_s = float(p.get("time_limit_s", 5.0)) + 5.0
        try:
            opt_result = await asyncio.wait_for(asyncio.to_thread(solve_replenishment, opt_scenario), timeout=timeout_s)
        except asyncio.TimeoutError:
            REGISTRY.observe_solver("TIMEOUT_HTTP", timeout_s)
            raise HTTPException(status_code=504, detail={"code": "solver_timeout", "message": "Optimization exceeded HTTP deadline"})
        REGISTRY.observe_solver(opt_result.status.value, opt_result.solve_time_ms / 1000.0)

        if not opt_result.has_feasible_incumbent:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": f"optimization_{opt_result.status.value.lower()}",
                    "message": opt_result.error_message or "No feasible replenishment recommendation",
                    "solver_status": opt_result.status.value,
                    "has_feasible_incumbent": False,
                    "excluded_products": list(opt_result.excluded_products),
                },
            )

        res_dict = asdict(opt_result)
        res_dict["status"] = opt_result.status.value
        res_dict["eligibility_reports"] = elig_reports
        res_dict["budget_allocation_key"] = sc_rec["budget_allocation_key"]

        in_digest = compute_canonical_digest({
            "scenario_id": sc_rec["scenario_id"],
            "snapshot_id": snap_for_scenario,
            "budget_cap": p["budget_cap"],
            "products": p["products"],
            "forecast_origin": p["forecast_origin"],
        })
        rec_digest = compute_canonical_digest({
            "recommendations": res_dict["recommendations"],
            "total_expenditure": res_dict["total_expenditure"],
            "total_recommended_units": res_dict["total_recommended_units"],
        })

        allow_inject = os.environ.get("STOKORA_ALLOW_TEST_FAULT_INJECTION", "false").lower() == "true"
        fail_flag = bool(allow_inject and inject_fail == "before_commit")
        decision_id = f"dec-{uuid4().hex[:16]}"
        try:
            persisted = await asyncio.to_thread(
                store.persist_decision,
                principal=principal,
                decision_id=decision_id,
                scenario_id=sc_rec["scenario_id"],
                site_id=sc_rec["site_id"],
                dataset=sc_rec["dataset"],
                forecast_snapshot_id=snap_for_scenario,
                forecast_model_identity=opt_result.forecast_source,
                solver_model_version=opt_result.model_version,
                budget_allocation_key=sc_rec["budget_allocation_key"],
                input_digest=in_digest,
                recommendation_digest=rec_digest,
                solver_status=opt_result.status.value,
                total_budget_minor=to_minor_units(opt_result.total_budget),
                total_expenditure_minor=to_minor_units(opt_result.total_expenditure),
                remaining_budget_minor=to_minor_units(opt_result.remaining_budget),
                total_recommended_units=opt_result.total_recommended_units,
                total_uncovered_units=opt_result.total_remaining_uncovered_units,
                optimality_gap=opt_result.optimality_gap,
                solve_time_ms=opt_result.solve_time_ms,
                has_feasible_incumbent=opt_result.has_feasible_incumbent,
                idempotency_key=idempotency_key,
                result_payload=res_dict,
                correlation_id=corr,
                fail_before_commit=fail_flag,
            )
        except DecisionStoreError as exc:
            raise HTTPException(status_code=500, detail={"code": "persistence_rollback", "message": str(exc)})

        return {
            "decision_id": persisted["decision_id"],
            "scenario_id": sc_rec["scenario_id"],
            "approval_status": persisted["status"],
            "idempotent_replay": persisted["idempotent_replay"],
            "input_digest": persisted["input_digest"],
            "recommendation_digest": persisted["recommendation_digest"],
            "created_at": persisted["created_at"],
            "correlation_id": corr,
            "result": persisted["result"],
        }

    @router.get("/api/v1/decisions", tags=["D01 Decisions"])
    async def list_decisions(
        request: Request,
        site_id: str | None = Query(default=None, pattern=ID_PAT),
        status: str | None = Query(default=None, pattern=STATUS_PAT),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0, le=50000),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_site_scope(principal, site_id)
        store = _require_decision_store(request)
        return await asyncio.to_thread(store.list_decisions, principal, site_id=site_id, status=status, limit=limit, offset=offset)

    @router.get("/api/v1/decisions/{decision_id}", tags=["D01 Decisions"])
    async def get_decision(
        request: Request,
        decision_id: str,
        principal: PrincipalContext = Depends(get_principal),
    ):
        store = _require_decision_store(request)
        return await asyncio.to_thread(store.get_decision, principal, decision_id)

    @router.post("/api/v1/decisions/{decision_id}/approve", tags=["D01 Decisions"])
    async def approve_decision(
        request: Request,
        decision_id: str,
        body: DecisionTransitionRequest,
        correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_csrf_for_browser_write(request)
        enforce_approver_role(principal)
        fe = _require_forecast_engine(request)
        store = _require_decision_store(request)
        corr = correlation_id or f"corr-{uuid4().hex[:12]}"
        manifest = await asyncio.to_thread(fe.current_manifest_sync, None)
        return await asyncio.to_thread(
            store.transition_decision,
            principal=principal,
            decision_id=decision_id,
            target_status="approved",
            reason=body.reason,
            current_forecast_snapshot_id=manifest["snapshot_id"],
            expected_recommendation_digest=body.expected_recommendation_digest,
            correlation_id=corr,
        )

    @router.post("/api/v1/decisions/{decision_id}/reject", tags=["D01 Decisions"])
    async def reject_decision(
        request: Request,
        decision_id: str,
        body: DecisionTransitionRequest,
        correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_csrf_for_browser_write(request)
        enforce_approver_role(principal)
        store = _require_decision_store(request)
        corr = correlation_id or f"corr-{uuid4().hex[:12]}"
        return await asyncio.to_thread(
            store.transition_decision,
            principal=principal,
            decision_id=decision_id,
            target_status="rejected",
            reason=body.reason,
            current_forecast_snapshot_id=None,
            expected_recommendation_digest=body.expected_recommendation_digest,
            correlation_id=corr,
        )

    @router.post("/api/v1/decisions/{decision_id}/modify", tags=["D01 Decisions"])
    async def modify_decision(
        request: Request,
        decision_id: str,
        body: DecisionModifyRequest,
        correlation_id: str | None = Header(default=None, alias="X-Correlation-ID"),
        principal: PrincipalContext = Depends(get_principal),
    ):
        enforce_csrf_for_browser_write(request)
        enforce_approver_role(principal)
        fe = _require_forecast_engine(request)
        store = _require_decision_store(request)
        corr = correlation_id or f"corr-{uuid4().hex[:12]}"
        manifest = await asyncio.to_thread(fe.current_manifest_sync, None)
        return await asyncio.to_thread(
            store.modify_decision,
            principal=principal,
            decision_id=decision_id,
            lines=[ln.model_dump() for ln in body.lines],
            reason=body.reason,
            expected_recommendation_digest=body.expected_recommendation_digest,
            expected_row_version=body.expected_row_version,
            current_forecast_snapshot_id=manifest["snapshot_id"],
            correlation_id=corr,
        )

    @router.get("/api/v1/decisions/{decision_id}/modifications", tags=["D01 Decisions"])
    async def get_decision_modifications(
        request: Request,
        decision_id: str,
        principal: PrincipalContext = Depends(get_principal),
    ):
        store = _require_decision_store(request)
        items = await asyncio.to_thread(store.get_modifications, principal, decision_id)
        return {"decision_id": decision_id, "count": len(items), "items": items}

    @router.get("/api/v1/decisions/{decision_id}/audit", tags=["D01 Decisions"])
    async def get_decision_audit(
        request: Request,
        decision_id: str,
        principal: PrincipalContext = Depends(get_principal),
    ):
        store = _require_decision_store(request)
        entries = await asyncio.to_thread(store.get_audit_history, principal, decision_id)
        return {"decision_id": decision_id, "count": len(entries), "items": entries}

    return router
