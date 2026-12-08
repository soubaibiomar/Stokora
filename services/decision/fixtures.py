"""Controlled deterministic synthetic forecast fixtures & DATA-01 scenario loader for DECISION-01.

Strictly prohibits reading sim_demand_ground_truth.csv or future observed sales as forecast inputs.
Uses only historical/current inventory snapshots, supplier constraints, budget scenarios, and
explicitly labeled controlled forecast fixtures (forecast_source='controlled_fixture:d01-sim-v1').
"""

from __future__ import annotations

import csv
from decimal import Decimal
import json
from pathlib import Path
import random

from services.decision.models import (
    DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS,
    ForecastInputRecord,
    OptimizationScenario,
    ProductReplenishmentInput,
)

CONTROLLED_FIXTURE_SOURCE = "controlled_fixture:d01-sim-v1"


def load_data01_scenario_with_controlled_forecast(
    dataset_dir: Path,
    *,
    tenant_id: str = "SIM_A",
    site_id: str = "SIM_SITE_1",
    scenario_id: str = "BUDGET_CONSTRAINED",
    horizon_days: int = 7,
    seed: int = 42,
    time_limit_s: float = 5.0,
) -> OptimizationScenario:
    """Build a controlled D01 scenario from DATA-01 CSVs without touching latent ground truth."""
    manifest = json.loads((dataset_dir / "manifest.json").read_text(encoding="utf-8"))
    dataset_id = str(manifest["dataset"])
    snapshot_id = f"fixture-snap:{dataset_id}:{site_id}"

    # 1. Load budget scenario
    budget_row = None
    with (dataset_dir / "sim_budget_scenarios.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["tenant_id"] == tenant_id and r["site_id"] == site_id and r["scenario_id"] == scenario_id:
                budget_row = r
                break
    if budget_row is None:
        raise ValueError(f"Budget scenario {scenario_id} not found for ({tenant_id}, {site_id})")

    # 2. Load supplier constraints (acquisition cost, lead time, MOQ, order multiple, priority tier)
    sup_by_sku: dict[str, dict] = {}
    with (dataset_dir / "sim_supplier_constraints.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["tenant_id"] == tenant_id and r["site_id"] == site_id:
                sup_by_sku[r["product_id"]] = r

    # 3. Load latest observed inventory row per SKU (current stock, expected receipts, safety stock)
    latest_inv: dict[str, dict] = {}
    with (dataset_dir / "sim_inventory_daily.csv").open("r", encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["tenant_id"] == tenant_id and r["site_id"] == site_id:
                pid = r["product_id"]
                if pid not in latest_inv or r["business_date"] > latest_inv[pid]["business_date"]:
                    latest_inv[pid] = r

    decision_date = max(r["business_date"] for r in latest_inv.values())
    decision_ts = f"{decision_date}T23:59:59+00:00"
    forecast_avail_ts = f"{decision_date}T23:00:00+00:00"

    rng = random.Random(seed)
    products: list[ProductReplenishmentInput] = []
    forecasts: list[ForecastInputRecord] = []

    for pid in sorted(sup_by_sku.keys()):
        sup = sup_by_sku[pid]
        inv = latest_inv.get(pid)
        if inv is None:
            continue
        products.append(
            ProductReplenishmentInput(
                tenant_id=tenant_id,
                site_id=site_id,
                product_id=pid,
                unit_acquisition_cost=Decimal(sup["unit_acquisition_cost"]),
                currency=sup["currency"],
                available_inventory=int(inv["closing_inventory"]),
                expected_receipts=int(inv["expected_receipts"]),
                safety_stock_units=int(inv["safety_stock_units"]),
                lead_time_days=int(sup["lead_time_days"]),
                moq_units=int(sup["moq_units"]),
                order_multiple=int(sup["order_multiple"]),
                product_priority_tier=sup["product_priority_tier"],
                is_eligible=True,
            )
        )
        # Controlled deterministic synthetic forecast fixture (explicitly independent of ground truth)
        base_daily = {"A": 18, "B": 11, "C": 6}.get(sup["product_priority_tier"], 8)
        fc_qty = Decimal(base_daily * horizon_days + rng.randint(0, 25))
        forecasts.append(
            ForecastInputRecord(
                tenant_id=tenant_id,
                site_id=site_id,
                product_id=pid,
                forecast_origin=decision_date,
                horizon_days=horizon_days,
                forecast_quantity=fc_qty,
                forecast_source=CONTROLLED_FIXTURE_SOURCE,
                snapshot_id=snapshot_id,
                is_simulated=True,
                available_at=forecast_avail_ts,
                lower_bound=max(Decimal("0"), fc_qty - Decimal("10")),
                upper_bound=fc_qty + Decimal("15"),
            )
        )

    return OptimizationScenario(
        scenario_id=scenario_id,
        dataset=dataset_id,
        snapshot_id=snapshot_id,
        tenant_id=tenant_id,
        site_id=site_id,
        currency=budget_row["currency"],
        budget_cap=Decimal(budget_row["budget_cap"]),
        horizon_days=horizon_days,
        decision_timestamp=decision_ts,
        is_simulated=True,
        products=tuple(products),
        forecasts=tuple(forecasts),
        priority_weights=dict(DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS),
        time_limit_s=time_limit_s,
    )


def build_synthetic_scale_scenario(
    num_products: int,
    *,
    budget_ratio: float = 0.55,
    horizon_days: int = 7,
    seed: int = 101,
    time_limit_s: float = 5.0,
) -> OptimizationScenario:
    """Generate a deterministic synthetic replenishment scenario of arbitrary size N for benchmarking."""
    rng = random.Random(seed)
    products: list[ProductReplenishmentInput] = []
    forecasts: list[ForecastInputRecord] = []
    total_full_cost_minor = 0

    tiers = ("A", "B", "C")
    for i in range(1, num_products + 1):
        pid = f"SKU_{i:04d}"
        tier = tiers[(i - 1) % 3]
        cost_minor = rng.randint(500, 12000)  # 5.00 .. 120.00 MAD
        cost_dec = Decimal(cost_minor) / Decimal("100")
        mult = rng.choice((1, 5, 10))
        moq = mult * rng.choice((1, 2, 3))
        lead_time = rng.choice((2, 3, 4, 5, 6, 9))  # 9 > 7 tests lead-time ineligibility
        avail = rng.randint(0, 40)
        receipts = rng.randint(0, 15)
        safety = rng.randint(10, 30)
        demand = rng.randint(30, 140)
        net_req = max(0, demand + safety - avail - receipts)
        if lead_time <= horizon_days and net_req > 0:
            lots = max((max(moq, 1) + mult - 1) // mult, (net_req + mult - 1) // mult)
            total_full_cost_minor += lots * mult * cost_minor

        products.append(
            ProductReplenishmentInput(
                tenant_id="SIM_A",
                site_id="SIM_SITE_1",
                product_id=pid,
                unit_acquisition_cost=cost_dec,
                currency="MAD",
                available_inventory=avail,
                expected_receipts=receipts,
                safety_stock_units=safety,
                lead_time_days=lead_time,
                moq_units=moq,
                order_multiple=mult,
                product_priority_tier=tier,
                is_eligible=True,
            )
        )
        forecasts.append(
            ForecastInputRecord(
                tenant_id="SIM_A",
                site_id="SIM_SITE_1",
                product_id=pid,
                forecast_origin="2025-12-30",
                horizon_days=horizon_days,
                forecast_quantity=Decimal(demand),
                forecast_source=f"{CONTROLLED_FIXTURE_SOURCE}:bench-{num_products}",
                snapshot_id=f"bench-snap-{num_products}",
                is_simulated=True,
                available_at="2025-12-30T23:00:00+00:00",
            )
        )

    budget_minor = int(total_full_cost_minor * budget_ratio)
    budget_dec = Decimal(budget_minor) / Decimal("100")
    return OptimizationScenario(
        scenario_id=f"BENCH_N{num_products}",
        dataset=f"simulator:d01-bench-n{num_products}",
        snapshot_id=f"bench-snap-{num_products}",
        tenant_id="SIM_A",
        site_id="SIM_SITE_1",
        currency="MAD",
        budget_cap=budget_dec,
        horizon_days=horizon_days,
        decision_timestamp="2025-12-30T23:59:59+00:00",
        is_simulated=True,
        products=tuple(products),
        forecasts=tuple(forecasts),
        priority_weights=dict(DEFAULT_SYNTHETIC_PRIORITY_WEIGHTS),
        time_limit_s=time_limit_s,
    )
