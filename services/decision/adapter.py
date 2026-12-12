"""STEP 09B: Typed adapter connecting committed STEP 08/09A P01 forecasts to the time-aware D01 MILP solver."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from typing import Any

from pipelines.ml.step09.forecast_serving import assess_forecast_eligibility
from services.decision.models import (
    ForecastInputRecord,
    OptimizationScenario,
    ProductReplenishmentInput,
)


def compute_canonical_digest(payload: dict[str, Any]) -> str:
    """Deterministic SHA-256 digest of inputs or recommendations for approval provenance & tamper checks."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def build_integrated_scenario(
    *,
    scenario_id: str,
    dataset: str,
    forecast_snapshot_id: str,
    tenant_id: str,
    site_id: str,
    currency: str,
    budget_cap: Decimal | str | int,
    decision_timestamp: str,
    forecast_rows_daily: list[dict[str, Any]],
    operational_products: list[dict[str, Any]],
    is_simulated: bool = True,
    max_forecast_age_days: int = 7,
    time_limit_s: float = 5.0,
) -> tuple[OptimizationScenario, list[dict[str, Any]]]:
    """Build a strictly joined, eligibility-checked, time-aware OptimizationScenario from published P01 forecasts."""
    # Group daily forecasts by product_id and validate tenant/site/dataset/snapshot consistency
    by_prod: dict[str, list[dict[str, Any]]] = {}
    for row in forecast_rows_daily:
        if (
            row.get("tenant_id") != tenant_id
            or row.get("site_id") != site_id
            or row.get("dataset") != dataset
        ):
            raise ValueError(f"Cross-tenant/site/dataset forecast row rejected: {row.get('product_id')}")
        by_prod.setdefault(str(row["product_id"]), []).append(row)

    forecasts: list[ForecastInputRecord] = []
    products: list[ProductReplenishmentInput] = []
    eligibility_reports: list[dict[str, Any]] = []

    for op in sorted(operational_products, key=lambda x: str(x["product_id"])):
        pid = str(op["product_id"])
        if op.get("tenant_id") != tenant_id or op.get("site_id") != site_id:
            raise ValueError(f"Cross-tenant/site operational product rejected: {pid}")
        if "unit_acquisition_cost" not in op:
            raise ValueError(f"Missing unit_acquisition_cost for {pid} (never substitute sell_price)")

        rows = sorted(by_prod.get(pid, []), key=lambda r: int(r["horizon_day"]))
        horizons = [int(r["horizon_day"]) for r in rows]
        distinct_h = len(set(horizons))
        date_span = None
        if len(rows) >= 2:
            d0 = str(rows[0]["target_date"])[:10]
            d1 = str(rows[-1]["target_date"])[:10]
            date_span = (
                datetime.fromisoformat(d1).date() - datetime.fromisoformat(d0).date()
            ).days

        first_row = rows[0] if rows else {}
        origin_str = str(first_row.get("forecast_origin", ""))[:10]
        avail_raw = first_row.get("available_at", decision_timestamp)
        if hasattr(avail_raw, "isoformat"):
            if avail_raw.tzinfo is None:
                avail_raw = avail_raw.replace(tzinfo=timezone.utc)
            avail_str = avail_raw.isoformat()
        else:
            avail_str = str(avail_raw)

        snap_match = bool(rows) and all(str(r.get("snapshot_id", forecast_snapshot_id)) == forecast_snapshot_id for r in rows)
        assess = assess_forecast_eligibility(
            horizon_days_present=len(rows),
            distinct_horizons=distinct_h,
            date_span_days=date_span,
            forecast_origin=origin_str or "1970-01-01",
            available_at=avail_str,
            decision_timestamp=decision_timestamp,
            snapshot_consistent=snap_match,
            model_compatible=bool(first_row.get("model_name")),
            hist_missing_rate_28=float(first_row.get("hist_missing_rate_28", 0.0) or 0.0),
            hist_stockout_rate_28=float(first_row.get("hist_stockout_rate_28", 0.0) or 0.0),
            last_stockout_censored=int(first_row.get("last_stockout_censored", 0) or 0),
            max_forecast_age_days=max_forecast_age_days,
        )
        eligibility_reports.append({
            "product_id": pid,
            "eligibility_status": assess.eligibility_status,
            "horizon_completeness": assess.horizon_completeness,
            "censoring_warning": assess.censoring_warning,
            "reasons": list(assess.eligibility_reasons),
        })

        daily_decs = tuple(Decimal(str(r["predicted_quantity"])) for r in rows) if len(rows) == 7 else None
        total_7d = sum(daily_decs, Decimal("0")) if daily_decs is not None else Decimal("0")

        model_name = str(first_row.get("model_name", "unknown"))
        mlflow_run_id = str(first_row.get("mlflow_run_id", "unknown"))
        forecasts.append(
            ForecastInputRecord(
                tenant_id=tenant_id,
                site_id=site_id,
                product_id=pid,
                forecast_origin=origin_str,
                horizon_days=7,
                forecast_quantity=total_7d,
                forecast_source=f"step08:{model_name}:{mlflow_run_id}",
                snapshot_id=forecast_snapshot_id,
                is_simulated=is_simulated,
                available_at=avail_str,
                daily_quantities=daily_decs,
                horizon_completeness=assess.horizon_completeness,
                eligibility_status=assess.eligibility_status,
                censoring_warning=assess.censoring_warning,
                forecast_target_type="observed_fulfilled_sales",
                model_name=model_name,
                mlflow_run_id=mlflow_run_id,
            )
        )
        raw_rec_by_day = op.get("expected_receipts_by_day")
        rec_tuple = tuple(int(x) for x in raw_rec_by_day) if raw_rec_by_day is not None else None
        products.append(
            ProductReplenishmentInput(
                tenant_id=tenant_id,
                site_id=site_id,
                product_id=pid,
                unit_acquisition_cost=op["unit_acquisition_cost"],
                currency=str(op.get("currency", currency)),
                available_inventory=op["available_inventory"],
                expected_receipts=int(op.get("expected_receipts", 0)),
                safety_stock_units=int(op.get("safety_stock_units", 0)),
                lead_time_days=int(op.get("lead_time_days", 2)),
                moq_units=int(op.get("moq_units", 1)),
                order_multiple=int(op.get("order_multiple", 1)),
                product_priority_tier=str(op.get("product_priority_tier", "B")),
                is_eligible=bool(op.get("is_eligible", True)),
                mandatory_min_order_qty=int(op.get("mandatory_min_order_qty", 0)),
                expected_receipts_by_day=rec_tuple,
                inventory_snapshot_id=op.get("inventory_snapshot_id"),
                cost_available_at=op.get("cost_available_at"),
                reserved_units=int(op.get("reserved_units", 0)),
            )
        )

    scenario = OptimizationScenario(
        scenario_id=scenario_id,
        dataset=dataset,
        snapshot_id=forecast_snapshot_id,
        tenant_id=tenant_id,
        site_id=site_id,
        currency=currency,
        budget_cap=budget_cap,
        horizon_days=7,
        decision_timestamp=decision_timestamp,
        is_simulated=is_simulated,
        products=tuple(products),
        forecasts=tuple(forecasts),
        time_limit_s=time_limit_s,
        max_forecast_age_days=max_forecast_age_days,
    )
    return scenario, eligibility_reports
