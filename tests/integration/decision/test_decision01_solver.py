"""DECISION-01: Independent exhaustive mathematical oracles, negative controls, DATA-01 scenarios, and benchmarks."""

from __future__ import annotations

from decimal import Decimal
import itertools
import json
import os
from pathlib import Path
import sys

from services.decision import (
    DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS,
    MODEL_VERSION,
    ForecastInputRecord,
    OptimizationScenario,
    ProductReplenishmentInput,
    SolverStatus,
    solve_replenishment,
)
from services.decision.fixtures import (
    CONTROLLED_FIXTURE_SOURCE,
    build_synthetic_scale_scenario,
    load_data01_scenario_with_controlled_forecast,
)
from services.decision.models import to_minor_units


def _exhaustive_oracle(scenario: OptimizationScenario) -> tuple[dict[str, int], int, float]:
    """Independent brute-force enumerator over all feasible integer order combinations (small N <= 4)."""
    budget_minor = to_minor_units(scenario.budget_cap)
    fc_map = {f.product_id: int(Decimal(str(f.forecast_quantity))) for f in scenario.forecasts}
    prods = sorted(scenario.products, key=lambda p: p.product_id)

    domains: list[list[int]] = []
    meta: list[tuple[str, int, int, float]] = []
    for p in prods:
        c_m = to_minor_units(p.unit_acquisition_cost, allow_zero=False)
        net = max(0, fc_map[p.product_id] + p.safety_stock_units - (p.available_inventory or 0) - p.expected_receipts)
        w = float(scenario.priority_weights[p.product_priority_tier])
        meta.append((p.product_id, c_m, net, w))
        if not p.is_eligible or p.lead_time_days > scenario.horizon_days or net == 0:
            domains.append([0])
        else:
            q_min = ((max(p.moq_units, 1) + p.order_multiple - 1) // p.order_multiple) * p.order_multiple
            q_max = max(q_min, ((net + p.order_multiple - 1) // p.order_multiple) * p.order_multiple)
            vals = [0] + list(range(q_min, q_max + 1, p.order_multiple))
            domains.append(vals)

    best_key = None
    best_qtys: dict[str, int] = {}
    best_exp = 0
    best_unc = 0.0

    for combo in itertools.product(*domains):
        exp_minor = sum(q * meta[i][1] for i, q in enumerate(combo))
        if exp_minor > budget_minor:
            continue
        weighted_unc = sum(meta[i][3] * max(0, meta[i][2] - q) for i, q in enumerate(combo))
        # Lexicographical: (1) min weighted uncovered, (2) min expenditure, (3) deterministic tiebreak favoring earlier product_id
        tie_vec = tuple(max(0, meta[i][2] - q) for i, q in enumerate(combo))
        key = (round(weighted_unc, 6), exp_minor, tuple(-v for v in reversed(tie_vec)))
        # Exact match to solver tie-breaker: sum((i+1) * unc_i)
        tie_sum = sum((i + 1) * max(0, meta[i][2] - q) for i, q in enumerate(combo))
        key = (round(weighted_unc, 6), exp_minor, tie_sum)
        if best_key is None or key < best_key:
            best_key = key
            best_qtys = {meta[i][0]: combo[i] for i in range(len(prods))}
            best_exp = exp_minor
            best_unc = weighted_unc

    return best_qtys, best_exp, best_unc


def _mk_small_scenario(
    *,
    budget: str,
    products: list[ProductReplenishmentInput],
    demands: dict[str, int],
    horizon_days: int = 7,
    scenario_id: str = "ORACLE_SMALL",
    currency: str = "MAD",
    time_limit_s: float = 5.0,
) -> OptimizationScenario:
    forecasts = tuple(
        ForecastInputRecord(
            tenant_id="SIM_A",
            site_id="SIM_SITE_1",
            product_id=p.product_id,
            forecast_origin="2025-12-30",
            horizon_days=horizon_days,
            forecast_quantity=Decimal(demands[p.product_id]),
            forecast_source=CONTROLLED_FIXTURE_SOURCE,
            snapshot_id="oracle-snap-1",
            is_simulated=True,
            available_at="2025-12-30T23:00:00+00:00",
        )
        for p in products
    )
    return OptimizationScenario(
        scenario_id=scenario_id,
        dataset="simulator:d01-oracle",
        snapshot_id="oracle-snap-1",
        tenant_id="SIM_A",
        site_id="SIM_SITE_1",
        currency=currency,
        budget_cap=Decimal(budget),
        horizon_days=horizon_days,
        decision_timestamp="2025-12-30T23:59:59+00:00",
        is_simulated=True,
        products=tuple(products),
        forecasts=forecasts,
        priority_weights=dict(DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS),
        time_limit_s=time_limit_s,
    )


def main() -> int:
    out_dir = Path(os.environ.get("DECISION01_OUT_DIR", "/tmp/decision01_out"))
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets_dir = Path(os.environ.get("DECISION01_DATASETS_DIR", "/datasets"))

    report: dict = {
        "python": sys.version.split()[0],
        "model_version": MODEL_VERSION,
        "checks": {},
        "data01_scenarios": {},
        "benchmarks": [],
        "errors": [],
    }

    def record(name: str, passed: bool, detail: str = "") -> None:
        report["checks"][name] = {"status": "PASS" if passed else "FAIL", "detail": detail}
        if not passed:
            report["errors"].append(f"{name}: {detail}")
        print(f"[{'PASS' if passed else 'FAIL'}] {name} — {detail}", flush=True)

    # Base 4-SKU tractable oracle fixture
    base_prods = [
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_A", Decimal("10.00"), "MAD", 2, 0, 3, 2, 4, 2, "A"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_B", Decimal("15.00"), "MAD", 0, 2, 2, 3, 5, 5, "B"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_C", Decimal("5.00"), "MAD", 1, 0, 2, 2, 2, 2, "C"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_D", Decimal("8.00"), "MAD", 0, 0, 2, 10, 2, 2, "A"),  # lead_time 10 > 7!
    ]
    base_demands = {"SKU_A": 10, "SKU_B": 10, "SKU_C": 10, "SKU_D": 10}
    # Net requirements: SKU_A=11 (eligible, mult 2 -> max 12), SKU_B=10 (eligible, mult 5 -> max 10),
    # SKU_C=11 (eligible, mult 2 -> max 12), SKU_D=12 (ineligible: lead_time 10 > 7 -> forced 0!)

    # 1. Limited budget vs exhaustive brute-force oracle
    sc_lim = _mk_small_scenario(budget="195.00", products=base_prods, demands=base_demands)
    res_lim = solve_replenishment(sc_lim)
    o_qtys, o_exp, _ = _exhaustive_oracle(sc_lim)
    got_qtys = {r.product_id: r.recommended_order_qty for r in res_lim.recommendations}
    d_rec = next(r for r in res_lim.recommendations if r.product_id == "SKU_D")
    record(
        "oracle_limited_budget_and_lead_time",
        res_lim.status == SolverStatus.OPTIMAL
        and got_qtys == o_qtys
        and to_minor_units(res_lim.total_expenditure) == o_exp
        and got_qtys["SKU_D"] == 0
        and any("lead_time_exceeds_horizon" in e for e in d_rec.constraint_explanations)
        and res_lim.approval_status == "pending_human_approval",
        f"qtys={got_qtys} exp={res_lim.total_expenditure}/{res_lim.total_budget}",
    )

    # 2. Zero budget -> OPTIMAL with all 0 orders (NOT INFEASIBLE!)
    sc_zero = _mk_small_scenario(budget="0.00", products=base_prods, demands=base_demands)
    res_zero = solve_replenishment(sc_zero)
    record(
        "oracle_zero_budget_optimal_zero_orders",
        res_zero.status == SolverStatus.OPTIMAL
        and res_zero.total_recommended_units == 0
        and res_zero.total_expenditure == "0.00",
        f"status={res_zero.status.value} units={res_zero.total_recommended_units}",
    )

    # 3. Sufficient budget -> 100% eligible coverage, zero wasteful excess beyond minimal lot
    sc_suf = _mk_small_scenario(budget="1000.00", products=base_prods, demands=base_demands)
    res_suf = solve_replenishment(sc_suf)
    o_qtys_s, o_exp_s, _ = _exhaustive_oracle(sc_suf)
    got_s = {r.product_id: r.recommended_order_qty for r in res_suf.recommendations}
    record(
        "oracle_sufficient_budget_no_wasteful_overstock",
        res_suf.status == SolverStatus.OPTIMAL and got_s == o_qtys_s and to_minor_units(res_suf.total_expenditure) == o_exp_s,
        f"qtys={got_s} exp={res_suf.total_expenditure}",
    )

    # 4. Exact centime boundary & binary float precision trap (0.10 + 0.20 = 0.30)
    cent_prods = [
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_P1", Decimal("0.10"), "MAD", 0, 0, 0, 1, 1, 1, "A"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_P2", Decimal("0.20"), "MAD", 0, 0, 0, 1, 1, 1, "A"),
    ]
    sc_exact = _mk_small_scenario(budget="0.30", products=cent_prods, demands={"SKU_P1": 1, "SKU_P2": 1})
    sc_minus1 = _mk_small_scenario(budget="0.29", products=cent_prods, demands={"SKU_P1": 1, "SKU_P2": 1})
    res_exact = solve_replenishment(sc_exact)
    res_minus1 = solve_replenishment(sc_minus1)
    record(
        "exact_centime_boundary_0_30_vs_0_29",
        res_exact.status == SolverStatus.OPTIMAL
        and res_exact.total_expenditure == "0.30"
        and res_exact.total_recommended_units == 2
        and res_minus1.status == SolverStatus.OPTIMAL
        and res_minus1.total_expenditure == "0.10"
        and res_minus1.total_recommended_units == 1,
        f"b0.30->exp={res_exact.total_expenditure},u={res_exact.total_recommended_units}; b0.29->exp={res_minus1.total_expenditure},u={res_minus1.total_recommended_units}",
    )

    # 5. Equal priority & deterministic tie-breaking across repeated runs
    tie_prods = [
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_2", Decimal("10.00"), "MAD", 0, 0, 0, 1, 5, 5, "A"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "MAD", 0, 0, 0, 1, 5, 5, "A"),
    ]
    sc_tie = _mk_small_scenario(budget="50.00", products=tie_prods, demands={"SKU_1": 5, "SKU_2": 5})
    r_t1 = solve_replenishment(sc_tie)
    r_t2 = solve_replenishment(sc_tie)
    q_t1 = {r.product_id: r.recommended_order_qty for r in r_t1.recommendations}
    q_t2 = {r.product_id: r.recommended_order_qty for r in r_t2.recommendations}
    o_tie, _, _ = _exhaustive_oracle(sc_tie)
    record("equal_priority_deterministic_tiebreak", q_t1 == q_t2 == o_tie, f"qtys={q_t1}")

    # 6. Already sufficient inventory & expected incoming stock
    suff_prods = [
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_ENOUGH", Decimal("10.00"), "MAD", 15, 0, 5, 1, 1, 1, "A"),
        ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_RECEIPTS", Decimal("10.00"), "MAD", 2, 10, 2, 1, 1, 1, "A"),
    ]
    sc_inv = _mk_small_scenario(budget="500.00", products=suff_prods, demands={"SKU_ENOUGH": 10, "SKU_RECEIPTS": 10})
    res_inv = solve_replenishment(sc_inv)
    record(
        "sufficient_inventory_and_expected_receipts",
        res_inv.status == SolverStatus.OPTIMAL and res_inv.total_recommended_units == 0 and res_inv.total_net_requirement_units == 0,
        f"net={res_inv.total_net_requirement_units} rec={res_inv.total_recommended_units}",
    )

    # 7. Negative controls: missing cost, missing inventory, binary float cost, negative qty, currency mismatch, cross-tenant, future forecast
    def _neg_check(cname: str, sc: OptimizationScenario, expected: SolverStatus) -> None:
        r = solve_replenishment(sc)
        record(f"neg_{cname}", r.status == expected and r.total_recommended_units == 0, f"status={r.status.value} msg={r.error_message}")

    _neg_check(
        "missing_cost",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", None, "MAD", 0, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),
        SolverStatus.UNAVAILABLE,
    )
    _neg_check(
        "missing_inventory",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "MAD", None, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),
        SolverStatus.UNAVAILABLE,
    )
    _neg_check(
        "binary_float_cost_rejected",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", 10.1, "MAD", 0, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),  # type: ignore[arg-type]
        SolverStatus.INVALID_INPUT,
    )
    _neg_check(
        "negative_inventory_rejected",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "MAD", -5, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),
        SolverStatus.INVALID_INPUT,
    )
    _neg_check(
        "currency_mismatch",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "EUR", 0, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),
        SolverStatus.INVALID_INPUT,
    )
    _neg_check(
        "cross_tenant_product",
        _mk_small_scenario(budget="100.00", products=[ProductReplenishmentInput("SIM_B", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "MAD", 0, 0, 0, 1, 1, 1, "A")], demands={"SKU_1": 5}),
        SolverStatus.INVALID_INPUT,
    )
    sc_fut = OptimizationScenario(
        scenario_id="NEG_FUT",
        dataset="simulator:d01-oracle",
        snapshot_id="s1",
        tenant_id="SIM_A",
        site_id="SIM_SITE_1",
        currency="MAD",
        budget_cap=Decimal("100.00"),
        horizon_days=7,
        decision_timestamp="2025-12-30T12:00:00+00:00",
        is_simulated=True,
        products=(ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_1", Decimal("10.00"), "MAD", 0, 0, 0, 1, 1, 1, "A"),),
        forecasts=(ForecastInputRecord("SIM_A", "SIM_SITE_1", "SKU_1", "2025-12-30", 7, Decimal("5"), CONTROLLED_FIXTURE_SOURCE, "s1", True, "2025-12-31T00:00:00+00:00"),),
    )
    _neg_check("future_forecast_leakage", sc_fut, SolverStatus.INVALID_INPUT)

    # 8. True mathematical infeasibility (mandatory order floor 50 units @ 10.00 = 500.00 > budget 100.00)
    sc_inf = _mk_small_scenario(
        budget="100.00",
        products=[ProductReplenishmentInput("SIM_A", "SIM_SITE_1", "SKU_MAND", Decimal("10.00"), "MAD", 0, 0, 0, 1, 1, 1, "A", mandatory_min_order_qty=50)],
        demands={"SKU_MAND": 50},
    )
    _neg_check("true_mathematical_infeasibility", sc_inf, SolverStatus.INFEASIBLE)

    # 9. Solver timeout honest status (NEVER labeled OPTIMAL!)
    sc_to = build_synthetic_scale_scenario(600, budget_ratio=0.51, seed=777, time_limit_s=1e-6)
    res_to = solve_replenishment(sc_to)
    record(
        "solver_timeout_never_labeled_optimal",
        res_to.status == SolverStatus.TIME_LIMIT,
        f"status={res_to.status.value} solve_ms={res_to.solve_time_ms}",
    )

    # 10. DATA-01 real synthetic datasets (business_demo_s42 & seasonal_ml_s42) with controlled forecast fixtures
    if (datasets_dir / "business_demo_s42").is_dir() and (datasets_dir / "seasonal_ml_s42").is_dir():
        for ds_sub in ("business_demo_s42", "seasonal_ml_s42"):
            for sc_id in ("BUDGET_CONSTRAINED", "BUDGET_FEASIBLE"):
                sc = load_data01_scenario_with_controlled_forecast(
                    datasets_dir / ds_sub,
                    tenant_id="SIM_A",
                    site_id="SIM_SITE_1",
                    scenario_id=sc_id,
                )
                r = solve_replenishment(sc)
                exp_ok = to_minor_units(r.total_expenditure) <= to_minor_units(r.total_budget)
                moq_ok = all(
                    (rec.recommended_order_qty == 0)
                    or (rec.recommended_order_qty >= rec.moq_units and rec.recommended_order_qty % rec.order_multiple == 0)
                    for rec in r.recommendations
                )
                key = f"{ds_sub}:{sc_id}"
                report["data01_scenarios"][key] = {
                    "status": r.status.value,
                    "num_products": r.num_products,
                    "budget": r.total_budget,
                    "expenditure": r.total_expenditure,
                    "remaining_budget": r.remaining_budget,
                    "net_req_units": r.total_net_requirement_units,
                    "recommended_units": r.total_recommended_units,
                    "uncovered_units": r.total_remaining_uncovered_units,
                    "solve_time_ms": r.solve_time_ms,
                    "approval_status": r.approval_status,
                }
                record(
                    f"data01_{ds_sub}_{sc_id.lower()}",
                    r.status == SolverStatus.OPTIMAL and exp_ok and moq_ok and r.approval_status == "pending_human_approval",
                    f"N={r.num_products} exp={r.total_expenditure}/{r.total_budget} rec={r.total_recommended_units}u ms={r.solve_time_ms}",
                )

    # 11. Representative scale benchmarks (N = 30, 80, 200, 500, 1000)
    for n_skus in (30, 80, 200, 500, 1000):
        sc_b = build_synthetic_scale_scenario(n_skus, budget_ratio=0.55, seed=100 + n_skus, time_limit_s=5.0)
        r_b = solve_replenishment(sc_b)
        b_ok = (
            r_b.status in (SolverStatus.OPTIMAL, SolverStatus.FEASIBLE, SolverStatus.TIME_LIMIT)
            and to_minor_units(r_b.total_expenditure) <= to_minor_units(r_b.total_budget)
        )
        report["benchmarks"].append({
            "num_products": r_b.num_products,
            "num_variables": r_b.num_variables,
            "num_constraints": r_b.num_constraints,
            "status": r_b.status.value,
            "solve_time_ms": r_b.solve_time_ms,
            "objective_value": r_b.objective_value,
            "optimality_gap": r_b.optimality_gap,
            "total_budget": r_b.total_budget,
            "total_expenditure": r_b.total_expenditure,
            "recommended_units": r_b.total_recommended_units,
            "uncovered_units": r_b.total_remaining_uncovered_units,
        })
        record(
            f"benchmark_n{n_skus}",
            b_ok,
            f"status={r_b.status.value} vars={r_b.num_variables} cons={r_b.num_constraints} ms={r_b.solve_time_ms} gap={r_b.optimality_gap}",
        )

    (out_dir / "decision01_results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    passed = sum(1 for v in report["checks"].values() if v["status"] == "PASS")
    total = len(report["checks"])
    print(f"DECISION01_SUMMARY: {passed}/{total} PASS, errors={len(report['errors'])}", flush=True)
    return 0 if not report["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
