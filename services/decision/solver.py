"""Time-aware HiGHS MILP solver for D01 budget-constrained replenishment optimization (STEP 09B)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import math
import threading
import time
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

from services.decision.models import (
    MODEL_VERSION,
    ForecastInputRecord,
    OptimizationResult,
    OptimizationScenario,
    ProductRecommendation,
    ProductReplenishmentInput,
    SolverStatus,
    minor_to_str,
    parse_iso_utc,
    to_minor_units,
)

# Bounded concurrency guard (prevents unbounded concurrent optimization jobs)
_SOLVER_SEMAPHORE = threading.BoundedSemaphore(4)


def _error_result(
    scenario: OptimizationScenario,
    status: SolverStatus,
    message: str,
    elapsed_ms: float,
    *,
    budget_minor: int = 0,
    forecast_source: str = "unknown",
    excluded_products: tuple[dict[str, object], ...] = (),
) -> OptimizationResult:
    return OptimizationResult(
        scenario_id=scenario.scenario_id,
        dataset=scenario.dataset,
        snapshot_id=scenario.snapshot_id,
        tenant_id=scenario.tenant_id,
        site_id=scenario.site_id,
        currency=scenario.currency,
        forecast_source=forecast_source,
        horizon_days=scenario.horizon_days,
        is_simulated=scenario.is_simulated,
        status=status,
        approval_status="pending_human_approval",
        model_version=MODEL_VERSION,
        solver_name="scipy.optimize.milp(HiGHS)",
        total_budget=minor_to_str(budget_minor),
        total_expenditure="0.00",
        remaining_budget=minor_to_str(budget_minor),
        total_net_requirement_units=0,
        total_recommended_units=0,
        total_remaining_uncovered_units=0,
        objective_value=None,
        optimality_gap=None,
        num_products=len(scenario.products),
        num_variables=0,
        num_constraints=0,
        solve_time_ms=round(elapsed_ms, 3),
        recommendations=(),
        assumptions={
            "unsupported_constraints": ["supplier_aggregate_capacity", "warehouse_storage_capacity"],
            "stock_position_rule": "available + expected_receipts - reserved (CDC §4.3)",
            "order_date_rule": "latest day such that order day + lead time + 1 <= first day with projected stock < safety stock",
            "reference_reorder_rule": "DC §5.4: max(0, D(L) + SS - (S_physique - S_reserve) - S_commande)",
            "no_automatic_orders": True,
            "human_approval_required": True,
        },
        error_message=message,
        has_feasible_incumbent=False,
        optimality_gap_unit="relative_fraction",
        excluded_products=excluded_products,
    )


def _ceil_div(a: int, b: int) -> int:
    return (a + b - 1) // b


def _compute_time_phased_balance(
    *,
    daily_demands: tuple[int, ...],
    opening_inventory: int,
    expected_receipts: int,
    expected_receipts_by_day: tuple[int, ...] | None,
    safety_stock: int,
    lead_time_days: int,
    horizon_days: int,
) -> dict:
    """Compute exact day-by-day inventory balance separating unpreventable pre-arrival shortage from actionable post-arrival demand."""
    receipt_notes: list[str] = []
    if expected_receipts_by_day is not None:
        receipts = list(expected_receipts_by_day)
    elif expected_receipts > 0:
        # Conservative documented treatment when receipt dates are missing: do NOT count on day 1 before arrival
        receipts = [0] * horizon_days
        arrival_slot = min(horizon_days - 1, max(0, lead_time_days - 1))
        receipts[arrival_slot] = expected_receipts
        receipt_notes.append("receipt_schedule_missing_conservative_treatment")
    else:
        receipts = [0] * horizon_days

    pre_days = min(lead_time_days, horizon_days)
    inv = opening_inventory
    pre_shortage = 0
    for day_idx in range(pre_days):
        inv += receipts[day_idx]
        d = daily_demands[day_idx]
        if inv >= d:
            inv -= d
        else:
            pre_shortage += d - inv
            inv = 0

    if lead_time_days >= horizon_days:
        return {
            "earliest_arrival_day": None,
            "lead_time_ok": False,
            "pre_arrival_unpreventable_shortage": pre_shortage,
            "inv_at_arrival": inv,
            "post_arrival_demand": 0,
            "post_arrival_receipts": 0,
            "net_req": 0,
            "receipt_notes": receipt_notes,
        }

    earliest_arrival_day = lead_time_days + 1
    post_demand = sum(daily_demands[lead_time_days:])
    post_receipts = sum(receipts[lead_time_days:])
    net_req = max(0, post_demand + safety_stock - inv - post_receipts)
    return {
        "earliest_arrival_day": earliest_arrival_day,
        "lead_time_ok": True,
        "pre_arrival_unpreventable_shortage": pre_shortage,
        "inv_at_arrival": inv,
        "post_arrival_demand": post_demand,
        "post_arrival_receipts": post_receipts,
        "net_req": net_req,
        "receipt_notes": receipt_notes,
    }


def _first_risk_day(
    *,
    opening: int,
    backlog: int,
    daily: tuple[int, ...],
    receipts_by_day: tuple[int, ...] | None,
    expected_receipts: int,
    lead_time_days: int,
    safety_stock: int,
) -> int | None:
    """First horizon day (1-based) whose closing stock, without any new order, falls below the safety stock.

    Receipts follow the same convention as the time-phased balance: explicit schedule if given, otherwise the whole
    expected receipt lands on the lead-time day (conservative). A reservation backlog is a risk from day 1.
    """
    if backlog > 0:
        return 1
    horizon = len(daily)
    if receipts_by_day is not None:
        receipts = list(receipts_by_day)
    else:
        receipts = [0] * horizon
        if expected_receipts > 0 and horizon > 0:
            receipts[min(horizon - 1, max(0, lead_time_days - 1))] = expected_receipts
    inv = opening
    for day_idx in range(horizon):
        inv += receipts[day_idx] - daily[day_idx]
        if inv < safety_stock:
            return day_idx + 1
    return None


def _order_timing(risk_day: int | None, lead_time_days: int, qty: int, decision_date: date) -> tuple[str | None, str]:
    """Latest order date so that the delivery (order day + lead time + 1) arrives no later than the risk day."""
    if qty <= 0:
        return None, "none"
    if risk_day is None:
        return decision_date.isoformat(), "planned"
    offset = risk_day - lead_time_days - 1
    if offset < 0:
        return decision_date.isoformat(), "stockout_before_next_delivery"
    if offset == 0:
        return decision_date.isoformat(), "order_today"
    return (decision_date + timedelta(days=offset)).isoformat(), "planned"


def solve_replenishment(scenario: OptimizationScenario) -> OptimizationResult:
    """Validate and solve a single-tenant, single-site budget-constrained replenishment MILP."""
    t0 = time.perf_counter()

    if not _SOLVER_SEMAPHORE.acquire(timeout=max(0.5, min(5.0, scenario.time_limit_s))):
        return _error_result(
            scenario,
            SolverStatus.UNAVAILABLE,
            "Optimization concurrency limit reached",
            (time.perf_counter() - t0) * 1000.0,
        )

    try:
        return _solve_locked(scenario, t0)
    finally:
        _SOLVER_SEMAPHORE.release()


def _solve_locked(scenario: OptimizationScenario, t0: float) -> OptimizationResult:
    # 1. Scenario-level validation
    if not scenario.tenant_id or not scenario.site_id or not scenario.currency:
        return _error_result(scenario, SolverStatus.INVALID_INPUT, "Missing tenant_id, site_id, or currency", (time.perf_counter() - t0) * 1000.0)
    if scenario.horizon_days < 1:
        return _error_result(scenario, SolverStatus.INVALID_INPUT, "horizon_days must be >= 1", (time.perf_counter() - t0) * 1000.0)
    if scenario.time_limit_s <= 0:
        return _error_result(scenario, SolverStatus.INVALID_INPUT, "time_limit_s must be > 0", (time.perf_counter() - t0) * 1000.0)
    try:
        budget_minor = to_minor_units(scenario.budget_cap, allow_zero=True)
    except ValueError as exc:
        return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid budget_cap: {exc}", (time.perf_counter() - t0) * 1000.0)
    try:
        decision_dt = parse_iso_utc(scenario.decision_timestamp)
    except Exception as exc:
        return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid decision_timestamp: {exc}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor)

    if not scenario.products:
        return _error_result(scenario, SolverStatus.UNAVAILABLE, "No products provided in scenario", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor)

    # 2. Index and validate forecasts (strict tenant/site isolation, horizon, availability, completeness, staleness)
    fc_map: dict[str, ForecastInputRecord] = {}
    fc_sources: set[str] = set()
    for fc in scenario.forecasts:
        if fc.tenant_id != scenario.tenant_id or fc.site_id != scenario.site_id:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Cross-tenant or cross-site forecast rejected for product {fc.product_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
            )
        if fc.horizon_days != scenario.horizon_days:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Forecast horizon mismatch for {fc.product_id}: {fc.horizon_days} != {scenario.horizon_days}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
            )
        if fc.horizon_completeness != "complete_7d":
            return _error_result(
                scenario,
                SolverStatus.UNAVAILABLE,
                f"Incomplete forecast horizon rejected for {fc.product_id}: {fc.horizon_completeness}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
            )
        if fc.product_id in fc_map:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Duplicate forecast record for product {fc.product_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
            )
        try:
            avail_dt = parse_iso_utc(fc.available_at)
        except Exception:
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid forecast available_at for {fc.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor)
        if avail_dt > decision_dt:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Future forecast leakage rejected for {fc.product_id}: available_at > decision_timestamp",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
            )
        if scenario.max_forecast_age_days is not None:
            try:
                orig_d = date.fromisoformat(str(fc.forecast_origin)[:10])
                age_d = (decision_dt.date() - orig_d).days
            except Exception:
                return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid forecast_origin for {fc.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor)
            if age_d > scenario.max_forecast_age_days:
                return _error_result(
                    scenario,
                    SolverStatus.UNAVAILABLE,
                    f"Stale forecast snapshot rejected for {fc.product_id}: age={age_d}d > {scenario.max_forecast_age_days}d",
                    (time.perf_counter() - t0) * 1000.0,
                    budget_minor=budget_minor,
                )
        fc_map[fc.product_id] = fc
        fc_sources.add(fc.forecast_source)

    forecast_source_label = ",".join(sorted(fc_sources)) if fc_sources else "missing"

    # 3. Validate products deterministically sorted by product_id
    seen_pids: set[str] = set()
    prepared = []
    excluded: list[dict[str, object]] = []
    time_phased_used = False

    for prod in sorted(scenario.products, key=lambda p: p.product_id):
        if prod.product_id in seen_pids:
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Duplicate product_id {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)
        seen_pids.add(prod.product_id)

        if prod.tenant_id != scenario.tenant_id or prod.site_id != scenario.site_id:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Cross-tenant or cross-site product rejected: {prod.product_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
            )
        if prod.currency != scenario.currency:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Currency mismatch for {prod.product_id}: {prod.currency} != {scenario.currency}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
            )
        if prod.inventory_snapshot_id is not None and prod.inventory_snapshot_id != scenario.snapshot_id:
            return _error_result(
                scenario,
                SolverStatus.INVALID_INPUT,
                f"Incompatible inventory snapshot for {prod.product_id}: {prod.inventory_snapshot_id} != {scenario.snapshot_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
            )
        if prod.cost_available_at is not None:
            try:
                cost_dt = parse_iso_utc(prod.cost_available_at)
            except Exception:
                return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid cost_available_at for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)
            if cost_dt > decision_dt:
                return _error_result(
                    scenario,
                    SolverStatus.INVALID_INPUT,
                    f"Future acquisition cost rejected for {prod.product_id}: cost_available_at > decision_timestamp",
                    (time.perf_counter() - t0) * 1000.0,
                    budget_minor=budget_minor,
                    forecast_source=forecast_source_label,
                )
        if prod.unit_acquisition_cost is None or prod.available_inventory is None:
            return _error_result(
                scenario,
                SolverStatus.UNAVAILABLE,
                f"Essential operational input missing (acquisition cost or inventory) for {prod.product_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
            )
        try:
            cost_minor = to_minor_units(prod.unit_acquisition_cost, allow_zero=False)
        except ValueError as exc:
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid acquisition cost for {prod.product_id}: {exc}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        if (
            prod.available_inventory < 0
            or prod.expected_receipts < 0
            or prod.safety_stock_units < 0
            or prod.lead_time_days < 0
            or prod.moq_units < 0
            or prod.order_multiple < 1
            or prod.mandatory_min_order_qty < 0
            or prod.reserved_units < 0
        ):
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Negative or invalid operational parameter for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        if prod.expected_receipts_by_day is not None:
            if len(prod.expected_receipts_by_day) != scenario.horizon_days or any(r < 0 for r in prod.expected_receipts_by_day):
                return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid expected_receipts_by_day for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        fc = fc_map.get(prod.product_id)
        if fc is None:
            return _error_result(scenario, SolverStatus.UNAVAILABLE, f"Missing forecast input for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)
        try:
            fc_dec = Decimal(str(fc.forecast_quantity))
            if not fc_dec.is_finite() or fc_dec < 0:
                raise ValueError("negative_or_nonfinite")
            demand_units = int(math.ceil(fc_dec))
        except (InvalidOperation, ValueError):
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid forecast quantity for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        weight = scenario.priority_weights.get(prod.product_priority_tier)
        if weight is None or weight <= 0:
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid priority tier {prod.product_priority_tier} for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        # Stock position (CDC §4.3): reserved units are not sellable. Reservations above on-hand stock are a backlog that
        # the next delivery must also cover, so they are added to the requirement rather than silently clipped.
        sellable = prod.available_inventory - prod.reserved_units
        opening = max(0, sellable)
        reservation_backlog = max(0, -sellable)

        # Time-phased vs legacy aggregate demand/receipt calculation
        risk_basis = "time_phased"
        receipt_notes: list[str] = []
        if fc.daily_quantities is not None:
            if len(fc.daily_quantities) != scenario.horizon_days:
                return _error_result(scenario, SolverStatus.INVALID_INPUT, f"daily_quantities length mismatch for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)
            try:
                daily_ints = tuple(int(math.ceil(Decimal(str(q)))) for q in fc.daily_quantities)
                if any(q < 0 for q in daily_ints):
                    raise ValueError("negative_daily")
            except (InvalidOperation, ValueError):
                return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Invalid daily_quantities for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)
            time_phased_used = True
            bal = _compute_time_phased_balance(
                daily_demands=daily_ints,
                opening_inventory=opening,
                expected_receipts=prod.expected_receipts,
                expected_receipts_by_day=prod.expected_receipts_by_day,
                safety_stock=prod.safety_stock_units,
                lead_time_days=prod.lead_time_days,
                horizon_days=scenario.horizon_days,
            )
            net_req = bal["net_req"] + (reservation_backlog if bal["lead_time_ok"] else 0)
            daily_for_risk = daily_ints
            lead_time_ok = bal["lead_time_ok"]
            earliest_arrival = bal["earliest_arrival_day"]
            pre_shortage = bal["pre_arrival_unpreventable_shortage"]
            inv_at_arrival = bal["inv_at_arrival"]
            post_demand = bal["post_arrival_demand"]
            post_receipts = bal["post_arrival_receipts"]
            receipt_notes = bal["receipt_notes"]
        else:
            net_req = max(0, demand_units + prod.safety_stock_units - sellable - prod.expected_receipts)
            lead_time_ok = prod.lead_time_days <= scenario.horizon_days
            earliest_arrival = prod.lead_time_days + 1 if prod.lead_time_days < scenario.horizon_days else (scenario.horizon_days if lead_time_ok else None)
            pre_shortage = 0
            inv_at_arrival = opening
            post_demand = demand_units
            post_receipts = prod.expected_receipts
            # Aggregate forecast only: spread evenly over the horizon to locate the risk day (documented assumption).
            base, rem = divmod(demand_units, scenario.horizon_days)
            daily_for_risk = tuple(base + (1 if i < rem else 0) for i in range(scenario.horizon_days))
            risk_basis = "uniform_daily_split"

        risk_day = _first_risk_day(
            opening=opening,
            backlog=reservation_backlog,
            daily=daily_for_risk,
            receipts_by_day=prod.expected_receipts_by_day,
            expected_receipts=prod.expected_receipts,
            lead_time_days=prod.lead_time_days,
            safety_stock=prod.safety_stock_units,
        )

        fc_eligible = fc.eligibility_status in ("eligible", "eligible_with_censoring_warning")
        effective_eligible = prod.is_eligible and fc_eligible
        if not effective_eligible:
            excluded.append({
                "product_id": prod.product_id,
                "reason": "product_ineligible" if not prod.is_eligible else f"forecast_{fc.eligibility_status}",
            })
        elif not lead_time_ok:
            excluded.append({
                "product_id": prod.product_id,
                "reason": f"lead_time_exceeds_horizon:{prod.lead_time_days}d",
            })

        can_order = effective_eligible and lead_time_ok and (net_req > 0 or prod.mandatory_min_order_qty > 0)

        z_min = _ceil_div(max(prod.moq_units, prod.mandatory_min_order_qty, 1), prod.order_multiple)
        if can_order:
            target_units = max(net_req, prod.mandatory_min_order_qty)
            z_max = max(z_min, _ceil_div(target_units, prod.order_multiple))
        else:
            z_max = 0
            if prod.mandatory_min_order_qty > 0:
                return _error_result(scenario, SolverStatus.INFEASIBLE, f"Mandatory order on ineligible/lead-time-exceeded product {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label, excluded_products=tuple(excluded))

        prepared.append({
            "prod": prod,
            "fc": fc,
            "cost_minor": cost_minor,
            "demand_units": demand_units,
            "weight": float(weight),
            "net_req": net_req,
            "lead_time_ok": lead_time_ok,
            "earliest_arrival_day": earliest_arrival,
            "pre_arrival_unpreventable_shortage": pre_shortage,
            "inv_at_arrival": inv_at_arrival,
            "post_arrival_demand": post_demand,
            "post_arrival_receipts": post_receipts,
            "receipt_notes": receipt_notes,
            "risk_day": risk_day,
            "risk_basis": risk_basis,
            "reference_qty": max(0, sum(daily_for_risk[: prod.lead_time_days]) + prod.safety_stock_units - sellable - prod.expected_receipts),
            "reservation_backlog": reservation_backlog,
            "stock_position": prod.available_inventory + prod.expected_receipts - prod.reserved_units,
            "effective_eligible": effective_eligible,
            "can_order": can_order,
            "z_min": z_min,
            "z_max": z_max,
        })

    # 4. Build MILP over active (orderable) products
    active_idx = [idx for idx, item in enumerate(prepared) if item["can_order"]]
    m_act = len(active_idx)

    if m_act == 0:
        return _assemble_result(
            scenario=scenario,
            prepared=prepared,
            order_qtys={item["prod"].product_id: 0 for item in prepared},
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
            status=SolverStatus.OPTIMAL,
            objective_value=0.0,
            optimality_gap=0.0,
            num_vars=0,
            num_cons=0,
            t0=t0,
            time_phased_used=time_phased_used,
            excluded_products=tuple(excluded),
        )

    # Objective scaling mathematically guaranteed so primary (priority-weighted uncovered)
    # strictly dominates secondary (expenditure), which strictly dominates tie-breaking.
    max_possible_cost_minor = sum(
        prepared[idx]["cost_minor"] * prepared[idx]["prod"].order_multiple * prepared[idx]["z_max"]
        for idx in active_idx
    )
    min_weight = min(prepared[idx]["weight"] for idx in active_idx)
    w_primary = 1_000_000.0
    eps_cost = 1.0 / max(1.0, float(max_possible_cost_minor) * 100.0)
    eps_tie = eps_cost / max(10.0, float(m_act + 1) * 100.0)
    max_secondary_total = float(max_possible_cost_minor) * eps_cost + sum(
        eps_tie * float(j + 1) * float(prepared[idx]["net_req"]) for j, idx in enumerate(active_idx)
    )
    assert max_secondary_total < w_primary * min_weight * 0.01, "Objective scaling invariant violated"

    n_vars = 3 * m_act
    c = np.zeros(n_vars, dtype=np.float64)
    lb = np.zeros(n_vars, dtype=np.float64)
    ub = np.zeros(n_vars, dtype=np.float64)
    integrality = np.ones(n_vars, dtype=np.int8)

    rows: list[int] = []
    cols: list[int] = []
    vals: list[float] = []
    con_lb: list[float] = []
    con_ub: list[float] = []

    # Row 0: Exact integer budget constraint
    for j, idx in enumerate(active_idx):
        item = prepared[idx]
        prod: ProductReplenishmentInput = item["prod"]
        lot_cost_minor = item["cost_minor"] * prod.order_multiple
        y_col, z_col, u_col = 3 * j, 3 * j + 1, 3 * j + 2

        lb[y_col] = 1.0 if prod.mandatory_min_order_qty > 0 else 0.0
        ub[y_col] = 1.0
        lb[z_col] = 0.0
        ub[z_col] = float(item["z_max"])
        lb[u_col] = 0.0
        ub[u_col] = float(item["net_req"])

        c[y_col] = 0.0
        c[z_col] = eps_cost * float(lot_cost_minor)
        c[u_col] = w_primary * item["weight"] + eps_tie * float(j + 1)

        rows.append(0)
        cols.append(z_col)
        vals.append(float(lot_cost_minor))

    con_lb.append(-np.inf)
    con_ub.append(float(budget_minor))
    row_id = 1

    for j, idx in enumerate(active_idx):
        item = prepared[idx]
        prod = item["prod"]
        y_col, z_col, u_col = 3 * j, 3 * j + 1, 3 * j + 2

        rows.extend([row_id, row_id])
        cols.extend([z_col, y_col])
        vals.extend([1.0, -float(item["z_min"])])
        con_lb.append(0.0)
        con_ub.append(np.inf)
        row_id += 1

        rows.extend([row_id, row_id])
        cols.extend([z_col, y_col])
        vals.extend([1.0, -float(item["z_max"])])
        con_lb.append(-np.inf)
        con_ub.append(0.0)
        row_id += 1

        rows.extend([row_id, row_id])
        cols.extend([u_col, z_col])
        vals.extend([1.0, float(prod.order_multiple)])
        con_lb.append(float(item["net_req"]))
        con_ub.append(np.inf)
        row_id += 1

    A = csc_matrix((vals, (rows, cols)), shape=(row_id, n_vars))
    constraints = LinearConstraint(A, np.array(con_lb, dtype=np.float64), np.array(con_ub, dtype=np.float64))
    bounds = Bounds(lb, ub)

    res = milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"time_limit": float(scenario.time_limit_s), "mip_rel_gap": 0.0, "presolve": True, "disp": False},
    )

    if res.status == 2:
        return _error_result(
            scenario,
            SolverStatus.INFEASIBLE,
            f"Optimization scenario is mathematically infeasible: {res.message}",
            (time.perf_counter() - t0) * 1000.0,
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
            excluded_products=tuple(excluded),
        )
    if res.status == 1:
        if res.x is None:
            return _error_result(
                scenario,
                SolverStatus.TIME_LIMIT,
                "Solver reached time limit before finding a feasible incumbent",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
                excluded_products=tuple(excluded),
            )
        final_status = SolverStatus.TIME_LIMIT
    elif res.status == 0 and res.x is not None:
        gap = getattr(res, "mip_gap", 0.0)
        final_status = SolverStatus.OPTIMAL if (gap is None or gap <= 1e-9) else SolverStatus.FEASIBLE
    else:
        return _error_result(
            scenario,
            SolverStatus.UNAVAILABLE,
            f"Solver terminated unexpectedly (status={res.status}): {res.message}",
            (time.perf_counter() - t0) * 1000.0,
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
            excluded_products=tuple(excluded),
        )

    # 6. Extract integer quantities and verify exact constraints
    order_qtys: dict[str, int] = {item["prod"].product_id: 0 for item in prepared}
    total_exp_minor = 0
    for j, idx in enumerate(active_idx):
        item = prepared[idx]
        prod = item["prod"]
        z_val = int(round(float(res.x[3 * j + 1])))
        if z_val < 0:
            z_val = 0
        q_val = z_val * prod.order_multiple
        if q_val > 0 and q_val < prod.moq_units:
            return _error_result(
                scenario,
                SolverStatus.UNAVAILABLE,
                f"Post-solution MOQ integrity check failed for {prod.product_id}",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
                excluded_products=tuple(excluded),
            )
        order_qtys[prod.product_id] = q_val
        total_exp_minor += q_val * item["cost_minor"]

    if total_exp_minor > budget_minor:
        return _error_result(
            scenario,
            SolverStatus.UNAVAILABLE,
            f"Post-solution integer budget reconciliation failed: {total_exp_minor} > {budget_minor}",
            (time.perf_counter() - t0) * 1000.0,
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
            excluded_products=tuple(excluded),
        )

    raw_gap = getattr(res, "mip_gap", None)
    opt_gap = None if raw_gap is None or not math.isfinite(float(raw_gap)) else round(float(raw_gap), 8)
    raw_obj = getattr(res, "fun", None)
    obj_val = None if raw_obj is None or not math.isfinite(float(raw_obj)) else round(float(raw_obj), 6)

    return _assemble_result(
        scenario=scenario,
        prepared=prepared,
        order_qtys=order_qtys,
        budget_minor=budget_minor,
        forecast_source=forecast_source_label,
        status=final_status,
        objective_value=obj_val,
        optimality_gap=opt_gap,
        num_vars=n_vars,
        num_cons=row_id,
        t0=t0,
        time_phased_used=time_phased_used,
        excluded_products=tuple(excluded),
    )


def _assemble_result(
    *,
    scenario: OptimizationScenario,
    prepared: list[dict],
    order_qtys: dict[str, int],
    budget_minor: int,
    forecast_source: str,
    status: SolverStatus,
    objective_value: float | None,
    optimality_gap: float | None,
    num_vars: int,
    num_cons: int,
    t0: float,
    time_phased_used: bool,
    excluded_products: tuple[dict[str, object], ...],
) -> OptimizationResult:
    try:
        decision_date = parse_iso_utc(scenario.decision_timestamp).date()
    except Exception:  # validated upstream; defensive fallback keeps the result explicit
        decision_date = date.fromisoformat(str(scenario.decision_timestamp)[:10])
    recs_raw = []
    total_exp_minor = 0
    total_net = 0
    total_rec = 0
    total_unc = 0
    censoring_warnings = 0

    for item in prepared:
        prod: ProductReplenishmentInput = item["prod"]
        fc: ForecastInputRecord = item["fc"]
        q = order_qtys[prod.product_id]
        line_cost_minor = q * item["cost_minor"]
        uncovered = max(0, item["net_req"] - q)
        moq_overstock = max(0, q - item["net_req"]) if q > 0 else 0
        proj_end_inv = max(0, item["inv_at_arrival"] + item["post_arrival_receipts"] + q - item["post_arrival_demand"])

        total_exp_minor += line_cost_minor
        total_net += item["net_req"]
        total_rec += q
        total_unc += uncovered
        if fc.censoring_warning:
            censoring_warnings += 1

        explanations: list[str] = list(item["receipt_notes"])
        if not prod.is_eligible:
            explanations.append("product_ineligible")
        if fc.eligibility_status not in ("eligible", "eligible_with_censoring_warning"):
            explanations.append(f"forecast_{fc.eligibility_status}")
        if fc.censoring_warning:
            explanations.append("historical_stockout_censoring_warning")
        if not item["lead_time_ok"]:
            explanations.append(f"lead_time_exceeds_horizon:{prod.lead_time_days}d")
        if item["pre_arrival_unpreventable_shortage"] > 0:
            explanations.append(f"pre_arrival_unpreventable_shortage:{item['pre_arrival_unpreventable_shortage']}u")
        if item["net_req"] == 0:
            explanations.append("sufficient_inventory_and_receipts")
        elif q == 0 and item["can_order"]:
            if prod.moq_units > 0 and (item["z_min"] * prod.order_multiple * item["cost_minor"] > budget_minor):
                explanations.append("moq_cost_exceeds_budget")
            else:
                explanations.append("budget_constrained_unfunded")
        elif q > 0:
            if q == prod.moq_units or q == item["z_min"] * prod.order_multiple:
                explanations.append(f"moq_and_multiple_applied:moq={prod.moq_units},mult={prod.order_multiple}")
            elif prod.order_multiple > 1:
                explanations.append(f"order_multiple_applied:{prod.order_multiple}")
            if moq_overstock > 0:
                explanations.append(f"moq_or_multiple_exceeds_net_req:overstock={moq_overstock}u")
            if uncovered > 0:
                explanations.append("partial_coverage_due_to_budget")
            else:
                explanations.append("full_net_requirement_covered")

        order_date, urgency = _order_timing(item["risk_day"], prod.lead_time_days, q, decision_date)
        warnings: list[str] = []
        if scenario.is_simulated:
            warnings.append("simulated_operational_inputs")
        if fc.censoring_warning:
            warnings.append("forecast_uncertain_historical_stockout_censoring")
        if fc.eligibility_status not in ("eligible", "eligible_with_censoring_warning"):
            warnings.append(f"forecast_not_eligible:{fc.eligibility_status}")
        if "receipt_schedule_missing_conservative_treatment" in item["receipt_notes"]:
            warnings.append("incomplete_data_receipt_schedule_missing")
        if item["risk_basis"] == "uniform_daily_split":
            warnings.append("risk_day_estimated_from_weekly_total")
        if item["reservation_backlog"] > 0:
            warnings.append(f"reservations_exceed_on_hand_stock:{item['reservation_backlog']}u")
        if urgency == "stockout_before_next_delivery" or item["pre_arrival_unpreventable_shortage"] > 0:
            warnings.append("stockout_likely_before_next_delivery")
        if uncovered > 0:
            warnings.append(f"budget_limits_coverage:{uncovered}u_uncovered")
        if moq_overstock > 0:
            warnings.append(f"supplier_constraint_creates_excess:{moq_overstock}u")
        if not item["lead_time_ok"]:
            warnings.append("lead_time_beyond_forecast_horizon")
        timing = (order_date, urgency, tuple(warnings), item["risk_day"], item["stock_position"], item["reservation_backlog"])
        recs_raw.append((item, q, uncovered, line_cost_minor, moq_overstock, proj_end_inv, tuple(explanations), timing))

    recs_raw.sort(
        key=lambda x: (
            0 if x[1] > 0 else 1,
            -x[0]["weight"],
            -x[1],
            x[0]["prod"].product_id,
        )
    )
    recommendations = tuple(
        ProductRecommendation(
            product_id=item["prod"].product_id,
            tenant_id=item["prod"].tenant_id,
            site_id=item["prod"].site_id,
            priority_tier=item["prod"].product_priority_tier,
            priority_weight=item["weight"],
            priority_rank=rank,
            forecast_demand_units=item["demand_units"],
            available_inventory=item["prod"].available_inventory,
            expected_receipts=item["prod"].expected_receipts,
            safety_stock_units=item["prod"].safety_stock_units,
            net_requirement_units=item["net_req"],
            recommended_order_qty=q,
            remaining_uncovered_units=unc,
            unit_acquisition_cost=minor_to_str(item["cost_minor"]),
            estimated_line_cost=minor_to_str(line_cost_minor),
            currency=scenario.currency,
            lead_time_days=item["prod"].lead_time_days,
            moq_units=item["prod"].moq_units,
            order_multiple=item["prod"].order_multiple,
            constraint_explanations=expl,
            approval_status="pending_human_approval",
            earliest_arrival_day=item["earliest_arrival_day"],
            pre_arrival_unpreventable_shortage=item["pre_arrival_unpreventable_shortage"],
            post_arrival_net_requirement=item["net_req"],
            projected_ending_inventory=proj_inv,
            moq_overstock_units=moq_ov,
            forecast_eligibility_status=item["fc"].eligibility_status,
            censoring_warning=item["fc"].censoring_warning,
            reserved_units=item["prod"].reserved_units,
            stock_position_units=tm[4],
            stockout_risk_day=tm[3],
            recommended_order_date=tm[0],
            order_urgency=tm[1],
            warnings=tm[2],
            reference_reorder_qty=item["reference_qty"],
        )
        for rank, (item, q, unc, line_cost_minor, moq_ov, proj_inv, expl, tm) in enumerate(recs_raw, start=1)
    )

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return OptimizationResult(
        scenario_id=scenario.scenario_id,
        dataset=scenario.dataset,
        snapshot_id=scenario.snapshot_id,
        tenant_id=scenario.tenant_id,
        site_id=scenario.site_id,
        currency=scenario.currency,
        forecast_source=forecast_source,
        horizon_days=scenario.horizon_days,
        is_simulated=scenario.is_simulated,
        status=status,
        approval_status="pending_human_approval",
        model_version=MODEL_VERSION,
        solver_name="scipy.optimize.milp(HiGHS)",
        total_budget=minor_to_str(budget_minor),
        total_expenditure=minor_to_str(total_exp_minor),
        remaining_budget=minor_to_str(budget_minor - total_exp_minor),
        total_net_requirement_units=total_net,
        total_recommended_units=total_rec,
        total_remaining_uncovered_units=total_unc,
        objective_value=objective_value,
        optimality_gap=optimality_gap,
        num_products=len(prepared),
        num_variables=num_vars,
        num_constraints=num_cons,
        solve_time_ms=round(elapsed_ms, 3),
        recommendations=recommendations,
        assumptions={
            "priority_weights": dict(scenario.priority_weights),
            "priority_weights_origin": "configurable_synthetic_scenario_defaults",
            "monetary_precision": "exact_integer_minor_units_1e-2",
            "time_phased_balance_enabled": time_phased_used,
            "forecast_target_type": "observed_fulfilled_sales",
            "censoring_warning_products": censoring_warnings,
            "optimization_scope_notice": (
                "Controlled synthetic observed-sales optimization; NOT verified unconstrained-demand optimization."
            ),
            "unsupported_constraints": ["supplier_aggregate_capacity", "warehouse_storage_capacity"],
            "no_automatic_orders": True,
            "human_approval_required": True,
        },
        error_message=None,
        has_feasible_incumbent=True,
        optimality_gap_unit="relative_fraction",
        excluded_products=excluded_products,
    )
