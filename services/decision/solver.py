"""Standalone HiGHS MILP solver for D01 budget-constrained replenishment optimization."""

from __future__ import annotations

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
            "no_automatic_orders": True,
        },
        error_message=message,
    )


def _ceil_div(a: int, b: int) -> int:
    return (a + b - 1) // b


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

    # 2. Index and validate forecasts (strict tenant/site isolation, horizon, availability timestamp)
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
        fc_map[fc.product_id] = fc
        fc_sources.add(fc.forecast_source)

    forecast_source_label = ",".join(sorted(fc_sources)) if fc_sources else "missing"

    # 3. Validate products deterministically sorted by product_id
    seen_pids: set[str] = set()
    prepared = []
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
        ):
            return _error_result(scenario, SolverStatus.INVALID_INPUT, f"Negative or invalid operational parameter for {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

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

        net_req = max(0, demand_units + prod.safety_stock_units - prod.available_inventory - prod.expected_receipts)
        lead_time_ok = prod.lead_time_days <= scenario.horizon_days
        can_order = prod.is_eligible and lead_time_ok and (net_req > 0 or prod.mandatory_min_order_qty > 0)

        z_min = _ceil_div(max(prod.moq_units, prod.mandatory_min_order_qty, 1), prod.order_multiple)
        if can_order:
            target_units = max(net_req, prod.mandatory_min_order_qty)
            z_max = max(z_min, _ceil_div(target_units, prod.order_multiple))
        else:
            z_max = 0
            if prod.mandatory_min_order_qty > 0:
                # Mandatory order required on ineligible or lead-time-blocked item -> mathematically infeasible
                return _error_result(scenario, SolverStatus.INFEASIBLE, f"Mandatory order on ineligible/lead-time-exceeded product {prod.product_id}", (time.perf_counter() - t0) * 1000.0, budget_minor=budget_minor, forecast_source=forecast_source_label)

        prepared.append({
            "prod": prod,
            "cost_minor": cost_minor,
            "demand_units": demand_units,
            "weight": float(weight),
            "net_req": net_req,
            "lead_time_ok": lead_time_ok,
            "can_order": can_order,
            "z_min": z_min,
            "z_max": z_max,
        })

    # 4. Build MILP over active (orderable) products:
    # For each active product j: variables [y_j (binary), z_j (integer lots), u_j (integer uncovered)]
    active_idx = [idx for idx, item in enumerate(prepared) if item["can_order"]]
    m_act = len(active_idx)

    if m_act == 0:
        # No orderable demand: trivial optimal 0-order solution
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
        )

    # Objective scaling so primary (priority-weighted uncovered) strictly dominates cost,
    # and cost strictly dominates deterministic lexicographical tie-breaking.
    max_possible_cost_minor = sum(
        prepared[idx]["cost_minor"] * prepared[idx]["prod"].order_multiple * prepared[idx]["z_max"]
        for idx in active_idx
    )
    w_primary = 1_000_000.0
    eps_cost = 1.0 / max(1.0, float(max_possible_cost_minor) * 100.0)
    eps_tie = eps_cost / max(10.0, float(m_act + 1) * 100.0)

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

    # Row 0: Exact integer budget constraint: sum(c_i * k_i * z_i) <= budget_minor
    row_id = 0
    for j, idx in enumerate(active_idx):
        item = prepared[idx]
        prod: ProductReplenishmentInput = item["prod"]
        lot_cost_minor = item["cost_minor"] * prod.order_multiple
        y_col, z_col, u_col = 3 * j, 3 * j + 1, 3 * j + 2

        # Bounds
        lb[y_col] = 1.0 if prod.mandatory_min_order_qty > 0 else 0.0
        ub[y_col] = 1.0
        lb[z_col] = 0.0
        ub[z_col] = float(item["z_max"])
        lb[u_col] = 0.0
        ub[u_col] = float(item["net_req"])

        # Objective coefficients
        c[y_col] = 0.0
        c[z_col] = eps_cost * float(lot_cost_minor)
        c[u_col] = w_primary * item["weight"] + eps_tie * float(j + 1)

        # Budget row 0
        rows.append(0)
        cols.append(z_col)
        vals.append(float(lot_cost_minor))

    con_lb.append(-np.inf)
    con_ub.append(float(budget_minor))
    row_id = 1

    # Per-product constraints:
    #   (a) z_j - z_min * y_j >= 0
    #   (b) z_j - z_max * y_j <= 0
    #   (c) u_j + k_j * z_j >= N_j
    for j, idx in enumerate(active_idx):
        item = prepared[idx]
        prod = item["prod"]
        y_col, z_col, u_col = 3 * j, 3 * j + 1, 3 * j + 2

        # (a) z_j - z_min * y_j >= 0
        rows.extend([row_id, row_id])
        cols.extend([z_col, y_col])
        vals.extend([1.0, -float(item["z_min"])])
        con_lb.append(0.0)
        con_ub.append(np.inf)
        row_id += 1

        # (b) z_j - z_max * y_j <= 0
        rows.extend([row_id, row_id])
        cols.extend([z_col, y_col])
        vals.extend([1.0, -float(item["z_max"])])
        con_lb.append(-np.inf)
        con_ub.append(0.0)
        row_id += 1

        # (c) u_j + k_j * z_j >= N_j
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

    # 5. Honest status mapping (NEVER label TIME_LIMIT as OPTIMAL!)
    if res.status == 2:
        return _error_result(
            scenario,
            SolverStatus.INFEASIBLE,
            f"Optimization scenario is mathematically infeasible: {res.message}",
            (time.perf_counter() - t0) * 1000.0,
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
        )
    if res.status == 1:
        # Time limit reached
        if res.x is None:
            return _error_result(
                scenario,
                SolverStatus.TIME_LIMIT,
                "Solver reached time limit before finding a feasible incumbent",
                (time.perf_counter() - t0) * 1000.0,
                budget_minor=budget_minor,
                forecast_source=forecast_source_label,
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
        )

    # 6. Extract integer quantities and perform exact integer minor-unit budget reconciliation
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
            )
        order_qtys[prod.product_id] = q_val
        total_exp_minor += q_val * item["cost_minor"]

    # Hard post-solve monetary reconciliation: NEVER exceed authorized budget due to float rounding!
    if total_exp_minor > budget_minor:
        return _error_result(
            scenario,
            SolverStatus.UNAVAILABLE,
            f"Post-solution integer budget reconciliation failed: {total_exp_minor} > {budget_minor}",
            (time.perf_counter() - t0) * 1000.0,
            budget_minor=budget_minor,
            forecast_source=forecast_source_label,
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
) -> OptimizationResult:
    recs_raw = []
    total_exp_minor = 0
    total_net = 0
    total_rec = 0
    total_unc = 0

    for item in prepared:
        prod: ProductReplenishmentInput = item["prod"]
        q = order_qtys[prod.product_id]
        line_cost_minor = q * item["cost_minor"]
        uncovered = max(0, item["net_req"] - q)
        total_exp_minor += line_cost_minor
        total_net += item["net_req"]
        total_rec += q
        total_unc += uncovered

        explanations: list[str] = []
        if not prod.is_eligible:
            explanations.append("product_ineligible")
        if not item["lead_time_ok"]:
            explanations.append(f"lead_time_exceeds_horizon:{prod.lead_time_days}d>{scenario.horizon_days}d")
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
            if uncovered > 0:
                explanations.append("partial_coverage_due_to_budget")
            else:
                explanations.append("full_net_requirement_covered")

        recs_raw.append((item, q, uncovered, line_cost_minor, tuple(explanations)))

    # Deterministic priority ranking: ordered items first (by weight desc, line cost desc, product_id asc), then unfunded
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
        )
        for rank, (item, q, unc, line_cost_minor, expl) in enumerate(recs_raw, start=1)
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
            "unsupported_constraints": ["supplier_aggregate_capacity", "warehouse_storage_capacity"],
            "no_automatic_orders": True,
            "human_approval_required": True,
        },
        error_message=None,
    )
