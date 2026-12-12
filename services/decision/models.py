"""Typed input/output contracts and exact minor-unit monetary helpers for D01 optimization."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import Enum
from typing import Mapping

MODEL_VERSION = "d01-milp-v1.1-timephased"
MINOR_SCALE = Decimal("100")
MAX_MINOR_AMOUNT = 10**14  # 1 trillion major units cap to prevent integer/float precision overflow

# Configurable synthetic scenario weights (NOT arbitrary owner-approved business weights).
DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS: dict[str, float] = {
    "A": 3.0,
    "B": 2.0,
    "C": 1.0,
}


class SolverStatus(str, Enum):
    OPTIMAL = "OPTIMAL"
    FEASIBLE = "FEASIBLE"
    INFEASIBLE = "INFEASIBLE"
    TIME_LIMIT = "TIME_LIMIT"
    INVALID_INPUT = "INVALID_INPUT"
    UNAVAILABLE = "UNAVAILABLE"


def to_minor_units(value: Decimal | str | int | None, *, allow_zero: bool = True) -> int:
    """Convert an exact Decimal/string monetary amount to integer minor units (centimes)."""
    if value is None or isinstance(value, bool) or isinstance(value, float):
        raise ValueError("Monetary values must be Decimal, int, or decimal string (never binary float)")
    try:
        dec = Decimal(str(value).strip())
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal monetary value: {value!r}") from exc
    if not dec.is_finite():
        raise ValueError(f"Non-finite monetary value: {value!r}")
    if dec < 0 or (not allow_zero and dec == 0):
        raise ValueError(f"Monetary value out of bounds: {dec}")
    scaled = dec * MINOR_SCALE
    if scaled != scaled.to_integral_value(rounding=ROUND_HALF_UP):
        raise ValueError(f"Monetary value exceeds 2-decimal minor-unit precision: {dec}")
    minor = int(scaled)
    if minor > MAX_MINOR_AMOUNT:
        raise ValueError(f"Monetary value exceeds overflow bound: {dec}")
    return minor


def minor_to_str(minor: int) -> str:
    """Format exact integer minor currency units as a 2-decimal string."""
    dec = (Decimal(minor) / MINOR_SCALE).quantize(Decimal("0.01"))
    return f"{dec:.2f}"


def parse_iso_utc(ts: str) -> datetime:
    cleaned = ts.strip().replace("Z", "+00:00")
    return datetime.fromisoformat(cleaned)


@dataclass(frozen=True)
class ForecastInputRecord:
    """MLlib-independent versioned forecast input contract (STEP 08 integration boundary)."""

    tenant_id: str
    site_id: str
    product_id: str
    forecast_origin: str
    horizon_days: int
    forecast_quantity: Decimal | str | int
    forecast_source: str
    snapshot_id: str
    is_simulated: bool
    available_at: str
    lower_bound: Decimal | str | int | None = None
    upper_bound: Decimal | str | int | None = None
    daily_quantities: tuple[Decimal | str | int, ...] | None = None
    horizon_completeness: str = "complete_7d"
    eligibility_status: str = "eligible"
    censoring_warning: bool = False
    forecast_target_type: str = "observed_fulfilled_sales"
    model_name: str = ""
    mlflow_run_id: str = ""


@dataclass(frozen=True)
class ProductReplenishmentInput:
    """Operational inventory, cost, and supplier constraints for one product-site pair."""

    tenant_id: str
    site_id: str
    product_id: str
    unit_acquisition_cost: Decimal | str | int | None
    currency: str
    available_inventory: int | None
    expected_receipts: int
    safety_stock_units: int
    lead_time_days: int
    moq_units: int
    order_multiple: int
    product_priority_tier: str
    is_eligible: bool = True
    mandatory_min_order_qty: int = 0  # Optional hard floor (e.g. contractual commitment) for feasibility tests
    expected_receipts_by_day: tuple[int, ...] | None = None
    inventory_snapshot_id: str | None = None
    cost_available_at: str | None = None
    reserved_units: int = 0  # CDC §4.3 / DC §5.4: quantities reserved for customers, deducted from the stock position


@dataclass(frozen=True)
class OptimizationScenario:
    """Single-tenant, single-site budget-constrained replenishment scenario."""

    scenario_id: str
    dataset: str
    snapshot_id: str
    tenant_id: str
    site_id: str
    currency: str
    budget_cap: Decimal | str | int
    horizon_days: int
    decision_timestamp: str
    is_simulated: bool
    products: tuple[ProductReplenishmentInput, ...]
    forecasts: tuple[ForecastInputRecord, ...]
    priority_weights: Mapping[str, float] = field(default_factory=lambda: dict(DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS))
    time_limit_s: float = 5.0
    max_forecast_age_days: int | None = None


@dataclass(frozen=True)
class ProductRecommendation:
    """Per-product integer replenishment recommendation with full constraint traceability."""

    product_id: str
    tenant_id: str
    site_id: str
    priority_tier: str
    priority_weight: float
    priority_rank: int
    forecast_demand_units: int
    available_inventory: int
    expected_receipts: int
    safety_stock_units: int
    net_requirement_units: int
    recommended_order_qty: int
    remaining_uncovered_units: int
    unit_acquisition_cost: str
    estimated_line_cost: str
    currency: str
    lead_time_days: int
    moq_units: int
    order_multiple: int
    constraint_explanations: tuple[str, ...]
    approval_status: str = "pending_human_approval"
    earliest_arrival_day: int | None = None
    pre_arrival_unpreventable_shortage: int = 0
    post_arrival_net_requirement: int = 0
    projected_ending_inventory: int = 0
    moq_overstock_units: int = 0
    forecast_eligibility_status: str = "eligible"
    censoring_warning: bool = False
    reserved_units: int = 0
    stock_position_units: int = 0  # available + expected receipts - reserved (CDC §4.3)
    stockout_risk_day: int | None = None  # first horizon day (1-based) where projected stock < safety stock without a new order
    recommended_order_date: str | None = None  # latest order date so that arrival precedes the risk day (ISO date)
    order_urgency: str = "none"  # none | planned | order_today | stockout_before_next_delivery
    warnings: tuple[str, ...] = ()
    reference_reorder_qty: int = 0  # DC §5.4 reorder-point reference: max(0, D(L) + SS - (S_phys - S_res) - S_cmd)
    calculation_formula: str = (
        "Référence DC §5.4 : Q_ref = max(0, D(L) + SS - (S_physique - S_réservé) - S_commandé). "
        "Quantité optimisée : demande prévue après la livraison (jours L+1..H) + SS - stock projeté à l'arrivée "
        "- réceptions postérieures, puis minimum fournisseur, multiple de colisage et budget (MILP HiGHS)."
    )


@dataclass(frozen=True)
class OptimizationResult:
    """Complete auditable D01 optimization output (always pending_human_approval)."""

    scenario_id: str
    dataset: str
    snapshot_id: str
    tenant_id: str
    site_id: str
    currency: str
    forecast_source: str
    horizon_days: int
    is_simulated: bool
    status: SolverStatus
    approval_status: str
    model_version: str
    solver_name: str
    total_budget: str
    total_expenditure: str
    remaining_budget: str
    total_net_requirement_units: int
    total_recommended_units: int
    total_remaining_uncovered_units: int
    objective_value: float | None
    optimality_gap: float | None
    num_products: int
    num_variables: int
    num_constraints: int
    solve_time_ms: float
    recommendations: tuple[ProductRecommendation, ...]
    assumptions: dict[str, object]
    error_message: str | None = None
    has_feasible_incumbent: bool = True
    optimality_gap_unit: str = "relative_fraction"
    excluded_products: tuple[dict[str, object], ...] = ()
