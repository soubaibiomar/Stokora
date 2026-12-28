"""DATA-01: Deterministic synthetic retail business dataset generator (sim-spec-v1.0).

Generates 8 coherent synthetic CSV tables + SHA-256 manifest supporting A01, A02, P01, P02, and D01
with strict is_simulated=true provenance, point-in-time available_at timestamps, exact inventory
conservation, stockout censoring, and separate simulator ground truth (never a training feature).
"""

import argparse
from dataclasses import asdict, dataclass
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import math
from pathlib import Path
import random

GENERATOR_VERSION = "sim-spec-v1.0"
DEFAULT_SEED = 42


@dataclass(frozen=True)
class ProfileConfig:
    name: str
    tenants: tuple[str, ...]
    sites_per_tenant: int
    products_per_tenant: int
    categories: tuple[str, ...]
    start_date: str
    num_days: int
    currency: str = "MAD"
    missing_obs_rate: float = 0.015
    overstock_days_threshold: int = 20
    description: str = ""

    def expected_sales_rows(self) -> int:
        return len(self.tenants) * self.sites_per_tenant * self.products_per_tenant * self.num_days


PROFILES: dict[str, ProfileConfig] = {
    "ci_small": ProfileConfig(
        name="ci_small",
        tenants=("SIM_A", "SIM_B"),
        sites_per_tenant=2,
        products_per_tenant=6,
        categories=("CAT_BEV", "CAT_DRY", "CAT_FRESH"),
        start_date="2024-01-01",
        num_days=120,
        description="Compact integration & CI profile (120 days, 2,880 daily sales rows).",
    ),
    "business_demo": ProfileConfig(
        name="business_demo",
        tenants=("SIM_A", "SIM_B"),
        sites_per_tenant=2,
        products_per_tenant=20,
        categories=("CAT_BEV", "CAT_DRY", "CAT_FRESH", "CAT_HOME"),
        start_date="2024-01-01",
        num_days=730,
        description="sim-spec-v1 2-cycle (730-day) business demo profile (58,400 daily sales rows).",
    ),
    "seasonal_ml": ProfileConfig(
        name="seasonal_ml",
        tenants=("SIM_A", "SIM_B"),
        sites_per_tenant=2,
        products_per_tenant=20,
        categories=("CAT_BEV", "CAT_DRY", "CAT_FRESH", "CAT_HOME"),
        start_date="2023-01-01",
        num_days=1096,
        description="3-annual-cycle (1,096-day) seasonal forecasting preparation profile (87,680 daily sales rows).",
    ),
    "scale_rep": ProfileConfig(
        name="scale_rep",
        tenants=("SIM_A", "SIM_B"),
        sites_per_tenant=4,
        products_per_tenant=40,
        categories=("CAT_BEV", "CAT_DRY", "CAT_FRESH", "CAT_HOME"),
        start_date="2023-01-01",
        num_days=1096,
        description="Representative scalability profile (1,096 days, 350,720 daily sales rows).",
    ),
}

# Simulated commercial & holiday calendar rules (explicitly labeled calendar_source_type="simulated").
SIM_HOLIDAYS = [
    ((1, 1), (1, 1), "SIM_NEW_YEAR", "holiday"),
    ((5, 1), (5, 1), "SIM_SPRING_DAY", "holiday"),
    ((7, 30), (7, 30), "SIM_SUMMER_FESTIVAL", "holiday"),
    ((11, 18), (11, 18), "SIM_AUTUMN_DAY", "holiday"),
]
SIM_COMMERCIAL_EVENTS = [
    ((3, 15), (3, 24), "PROMO_SPRING", "commercial_event"),
    ((9, 1), (9, 14), "PROMO_BACK_TO_SCHOOL", "commercial_event"),
    ((11, 20), (11, 30), "PROMO_WINTER_DEALS", "commercial_event"),
]


def _season_for(month: int) -> str:
    if month in (12, 1, 2):
        return "winter"
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    return "autumn"


def _in_md_window(d: date, start_md: tuple[int, int], end_md: tuple[int, int]) -> bool:
    s = date(d.year, start_md[0], start_md[1])
    e = date(d.year, end_md[0], end_md[1])
    return s <= d <= e


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0.0:
        return 0
    if lam < 30.0:
        limit = math.exp(-lam)
        k = 0
        p = 1.0
        while p > limit:
            k += 1
            p *= rng.random()
        return k - 1
    # Normal approximation for large lambda (deterministic via rng.gauss)
    return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))


def compute_coverage_days(closing_inventory: int, expected_daily_demand: float) -> float | None:
    """Compute stock coverage in days, returning None when expected daily demand <= 0 (zero-demand guard)."""
    if expected_daily_demand <= 0.0:
        return None
    return round(closing_inventory / expected_daily_demand, 2)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> dict:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)
    data = path.read_bytes()
    return {
        "file": path.name,
        "rows": len(rows),
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "columns": fieldnames,
    }


def generate_dataset(profile_name: str, out_dir: Path, *, seed: int = DEFAULT_SEED) -> dict:
    """Generate all 8 synthetic CSV tables and manifest.json deterministically."""
    if profile_name not in PROFILES:
        raise ValueError(f"unknown_profile:{profile_name}")
    cfg = PROFILES[profile_name]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    dataset_id = f"simulator:sim-spec-v1-{cfg.name}-{seed}"
    start = date.fromisoformat(cfg.start_date)
    dates = [start + timedelta(days=i) for i in range(cfg.num_days)]
    init_avail = datetime(start.year - 1, 12, 1, 0, 0, tzinfo=timezone.utc).isoformat()

    # 1. sim_sites
    sites_rows = []
    site_factors = {}
    for t_idx, tenant in enumerate(cfg.tenants):
        for s_idx in range(1, cfg.sites_per_tenant + 1):
            site_id = f"SIM_SITE_{s_idx}"
            region = "REG_NORTH" if s_idx % 2 == 1 else "REG_SOUTH"
            sites_rows.append({
                "dataset": dataset_id,
                "tenant_id": tenant,
                "site_id": site_id,
                "region_code": region,
                "calendar_region": "SIM_MA_ALL",
                "timezone": "UTC",
                "is_simulated": "true",
                "available_at": init_avail,
            })
            site_factors[(tenant, site_id)] = 0.85 + 0.30 * ((t_idx + s_idx) % 3) / 2.0

    # 2. sim_calendar_events (explicitly simulated)
    cal_rows = []
    cal_lookup = {}
    for d in dates:
        h_flag, h_name, h_start, h_end = False, "", "", ""
        for smd, emd, nm, _ in SIM_HOLIDAYS:
            if _in_md_window(d, smd, emd):
                h_flag, h_name = True, nm
                h_start = date(d.year, smd[0], smd[1]).isoformat()
                h_end = date(d.year, emd[0], emd[1]).isoformat()
                break
        c_flag, c_name, c_start, c_end = False, "", "", ""
        for smd, emd, nm, _ in SIM_COMMERCIAL_EVENTS:
            if _in_md_window(d, smd, emd):
                c_flag, c_name = True, nm
                c_start = date(d.year, smd[0], smd[1]).isoformat()
                c_end = date(d.year, emd[0], emd[1]).isoformat()
                break
        ev_type = "holiday_and_promo" if (h_flag and c_flag) else ("holiday" if h_flag else ("commercial_event" if c_flag else "regular"))
        ev_start = c_start or h_start
        ev_end = c_end or h_end
        # Point-in-time availability: calendar announced 30 days before start of year
        avail_ts = datetime(d.year - 1, 12, 1, 0, 0, tzinfo=timezone.utc).isoformat()
        row = {
            "dataset": dataset_id,
            "business_date": d.isoformat(),
            "day_of_week": d.isoweekday(),
            "month": d.month,
            "quarter": (d.month - 1) // 3 + 1,
            "season_label": _season_for(d.month),
            "holiday_flag": "true" if h_flag else "false",
            "holiday_name": h_name,
            "commercial_event_flag": "true" if c_flag else "false",
            "commercial_event_name": c_name,
            "event_type": ev_type,
            "region_code": "SIM_MA_ALL",
            "event_start_date": ev_start,
            "event_end_date": ev_end,
            "calendar_source_type": "simulated",
            "is_simulated": "true",
            "available_at": avail_ts,
        }
        cal_rows.append(row)
        cal_lookup[d] = (h_flag, c_flag, c_name, _season_for(d.month))

    # 3. sim_product_catalog & 4. sim_supplier_constraints
    # Identical SKU IDs ("SKU_001"..) across SIM_A & SIM_B with distinct costs/prices/demand to prove tenant isolation.
    catalog_rows = []
    supplier_rows = []
    sku_meta = {}
    regimes = ("steady", "seasonal_summer", "seasonal_winter", "intermittent", "trending_up", "declining")
    for t_idx, tenant in enumerate(cfg.tenants):
        for p_idx in range(1, cfg.products_per_tenant + 1):
            pid = f"SKU_{p_idx:03d}"
            cat = cfg.categories[(p_idx - 1) % len(cfg.categories)]
            supplier_id = f"SUP_{(p_idx % 4) + 1:02d}"
            # Distinct tenant pricing & acquisition cost strictly < sell_price
            base_cost = Decimal("12.00") + Decimal(p_idx * 3 + t_idx * 5) + Decimal(rng.randint(0, 99)) / Decimal(100)
            margin_mult = Decimal("1.35") + Decimal((p_idx + t_idx) % 4) * Decimal("0.10")
            sell_price = (base_cost * margin_mult).quantize(Decimal("0.01"))
            acq_cost = base_cost.quantize(Decimal("0.01"))
            assert acq_cost > 0 and acq_cost < sell_price
            tier = "A" if p_idx <= max(2, cfg.products_per_tenant // 4) else ("B" if p_idx <= cfg.products_per_tenant // 2 else "C")
            regime = regimes[(p_idx - 1) % len(regimes)]
            base_lam = (1.2 if regime == "intermittent" else (5.0 + (p_idx % 7) * 2.2)) * (1.0 + 0.25 * t_idx)
            catalog_rows.append({
                "dataset": dataset_id,
                "tenant_id": tenant,
                "product_id": pid,
                "category_id": cat,
                "unit": "each",
                "unit_acquisition_cost": f"{acq_cost:.2f}",
                "sell_price": f"{sell_price:.2f}",
                "currency": cfg.currency,
                "product_priority_tier": tier,
                "launch_date": start.isoformat(),
                "supplier_id": supplier_id,
                "is_simulated": "true",
                "available_at": init_avail,
            })
            lead_time = 2 + (p_idx + t_idx) % 6  # 2..7 days
            moq = 10 * (1 + (p_idx % 3))
            order_mult = 5 if moq % 5 == 0 else 1
            safety_days = 4 if tier == "A" else (3 if tier == "B" else 2)
            sku_meta[(tenant, pid)] = {
                "cat": cat, "regime": regime, "base_lam": base_lam,
                "acq_cost": acq_cost, "sell_price": sell_price, "tier": tier,
                "lead_time": lead_time, "moq": moq, "order_mult": order_mult, "safety_days": safety_days,
                "supplier_id": supplier_id,
            }
            for s_idx in range(1, cfg.sites_per_tenant + 1):
                site_id = f"SIM_SITE_{s_idx}"
                supplier_rows.append({
                    "dataset": dataset_id,
                    "tenant_id": tenant,
                    "site_id": site_id,
                    "product_id": pid,
                    "supplier_id": supplier_id,
                    "unit_acquisition_cost": f"{acq_cost:.2f}",
                    "lead_time_days": lead_time,
                    "moq_units": moq,
                    "order_multiple": order_mult,
                    "safety_stock_days": safety_days,
                    "product_priority_tier": tier,
                    "currency": cfg.currency,
                    "is_simulated": "true",
                    "available_at": init_avail,
                })

    # 5. Coherent daily demand + inventory simulation (exact conservation & stockout censoring)
    sales_rows = []
    truth_rows = []
    inv_rows = []
    budget_rows = []

    for tenant in cfg.tenants:
        for s_idx in range(1, cfg.sites_per_tenant + 1):
            site_id = f"SIM_SITE_{s_idx}"
            site_mult = site_factors[(tenant, site_id)]
            site_unconstrained_replenishment_cost = Decimal("0.00")

            for p_idx in range(1, cfg.products_per_tenant + 1):
                pid = f"SKU_{p_idx:03d}"
                meta = sku_meta[(tenant, pid)]
                regime = meta["regime"]
                base_lam = meta["base_lam"] * site_mult
                safety_stock = max(5, int(round(base_lam * meta["safety_days"])))
                # Induce controlled overstock on one SKU and tighter stock on another for A01 coverage
                if p_idx % 5 == 0:
                    opening = int(round(base_lam * 28))  # overstock regime
                elif p_idx % 4 == 0:
                    opening = max(2, int(round(base_lam * 2)))  # tight stockout-prone regime
                else:
                    opening = int(round(base_lam * 10))

                pending_receipts: dict[date, int] = {}
                for day_idx, d in enumerate(dates):
                    h_flag, c_flag, c_name, season = cal_lookup[d]
                    # Weekly pattern (higher Fri-Sun)
                    dow_mult = 1.25 if d.isoweekday() in (5, 6, 7) else 0.92
                    # Annual seasonal wave
                    angle = 2.0 * math.pi * (d.timetuple().tm_yday / 365.25)
                    if regime == "seasonal_summer":
                        season_mult = 1.0 + 0.55 * math.sin(angle - math.pi / 2.0)  # peaks in July
                    elif regime == "seasonal_winter":
                        season_mult = 1.0 + 0.55 * math.cos(angle)  # peaks in Dec/Jan
                    else:
                        season_mult = 1.0 + 0.15 * math.sin(angle)
                    # Trend
                    frac = day_idx / max(1, cfg.num_days - 1)
                    if regime == "trending_up":
                        trend_mult = 0.75 + 0.65 * frac
                    elif regime == "declining":
                        trend_mult = 1.30 - 0.55 * frac
                    else:
                        trend_mult = 1.0
                    # Holiday & commercial event multipliers
                    ev_mult = 1.0
                    if h_flag:
                        ev_mult *= 1.30 if meta["cat"] in ("CAT_BEV", "CAT_FRESH") else 1.10
                    if c_flag:
                        ev_mult *= 1.45 if (c_name == "PROMO_WINTER_DEALS" or meta["cat"] == "CAT_HOME") else 1.25

                    # Intermittent SKU has 45% zero-demand days
                    if regime == "intermittent" and rng.random() < 0.45:
                        latent = 0
                    else:
                        latent = _poisson(rng, base_lam * dow_mult * season_mult * trend_mult * ev_mult)

                    incoming = pending_receipts.pop(d, 0)
                    # Occasional small positive/negative cycle-count adjustment, clamped so available >= 0
                    adj = 0
                    if day_idx > 0 and day_idx % 45 == 0 and (opening + incoming) >= 3:
                        adj = -1 if (p_idx % 2 == 0) else 1
                    available = opening + incoming + adj
                    assert available >= 0
                    fulfilled = min(latent, available)
                    unfulfilled = latent - fulfilled
                    closing = available - fulfilled
                    assert closing == opening + incoming + adj - fulfilled
                    assert closing >= 0

                    # Reorder trigger (strictly physical simulation; NOT an approved PO)
                    in_transit = sum(pending_receipts.values())
                    reorder_point = int(round(base_lam * (meta["lead_time"] + meta["safety_days"])))
                    if (closing + in_transit) < reorder_point and (p_idx % 4 != 0 or day_idx % 3 == 0):
                        target_qty = max(meta["moq"], int(round(base_lam * (meta["lead_time"] + 10))) - (closing + in_transit))
                        mult = meta["order_mult"]
                        order_qty = ((target_qty + mult - 1) // mult) * mult
                        arrival_day = d + timedelta(days=meta["lead_time"])
                        pending_receipts[arrival_day] = pending_receipts.get(arrival_day, 0) + order_qty

                    is_missing = rng.random() < cfg.missing_obs_rate
                    obs_units = "" if is_missing else str(fulfilled)
                    cov_days = compute_coverage_days(closing, base_lam)
                    is_stockout = closing == 0 or unfulfilled > 0
                    is_overstock = (cov_days is not None) and (cov_days > cfg.overstock_days_threshold)
                    # Point-in-time availability: end of business day UTC + 1 hour
                    avail_ts = datetime(d.year, d.month, d.day, 23, 59, tzinfo=timezone.utc).isoformat()

                    sales_rows.append({
                        "dataset": dataset_id,
                        "tenant_id": tenant,
                        "site_id": site_id,
                        "product_id": pid,
                        "business_date": d.isoformat(),
                        "units_sold": obs_units,
                        "unit": "each",
                        "is_missing_observation": "true" if is_missing else "false",
                        "stockout_censored": "true" if unfulfilled > 0 else "false",
                        "is_simulated": "true",
                        "available_at": avail_ts,
                    })
                    truth_rows.append({
                        "dataset": dataset_id,
                        "tenant_id": tenant,
                        "site_id": site_id,
                        "product_id": pid,
                        "business_date": d.isoformat(),
                        "latent_demand_units": latent,
                        "fulfilled_units": fulfilled,
                        "unfulfilled_demand_units": unfulfilled,
                        "is_simulated": "true",
                    })
                    inv_rows.append({
                        "dataset": dataset_id,
                        "tenant_id": tenant,
                        "site_id": site_id,
                        "product_id": pid,
                        "business_date": d.isoformat(),
                        "opening_inventory": opening,
                        "incoming_receipts": incoming,
                        "stock_adjustments": adj,
                        "fulfilled_sales": fulfilled,
                        "closing_inventory": closing,
                        "expected_receipts": sum(pending_receipts.values()),
                        "safety_stock_units": safety_stock,
                        "coverage_days": "" if cov_days is None else f"{cov_days:.2f}",
                        "is_stockout": "true" if is_stockout else "false",
                        "is_overstock": "true" if is_overstock else "false",
                        "is_simulated": "true",
                        "available_at": avail_ts,
                    })
                    opening = closing

                # Accumulate unconstrained replenishment need at horizon end for D01 budget scenarios
                need_units = max(meta["moq"], int(round(base_lam * 14)))
                site_unconstrained_replenishment_cost += meta["acq_cost"] * Decimal(need_units)

            # 6. sim_budget_scenarios: feasible (150%), constrained (60%), infeasible (5% < min MOQ cost)
            min_moq_cost = min(
                sku_meta[(tenant, f"SKU_{i:03d}")]["acq_cost"] * Decimal(sku_meta[(tenant, f"SKU_{i:03d}")]["moq"])
                for i in range(1, cfg.products_per_tenant + 1)
            )
            scenarios = [
                ("BUDGET_FEASIBLE", "feasible", (site_unconstrained_replenishment_cost * Decimal("1.50")).quantize(Decimal("0.01"))),
                ("BUDGET_CONSTRAINED", "constrained", (site_unconstrained_replenishment_cost * Decimal("0.60")).quantize(Decimal("0.01"))),
                ("BUDGET_INFEASIBLE", "infeasible", max(Decimal("1.00"), (min_moq_cost * Decimal("0.25")).quantize(Decimal("0.01")))),
            ]
            end_avail = datetime(dates[-1].year, dates[-1].month, dates[-1].day, 23, 59, tzinfo=timezone.utc).isoformat()
            for sc_id, regime_lbl, cap in scenarios:
                budget_rows.append({
                    "dataset": dataset_id,
                    "tenant_id": tenant,
                    "site_id": site_id,
                    "scenario_id": sc_id,
                    "scenario_regime": regime_lbl,
                    "budget_cap": f"{cap:.2f}",
                    "currency": cfg.currency,
                    "approval_status": "pending_human_approval",
                    "is_simulated": "true",
                    "available_at": end_avail,
                })

    files_meta = {
        "sim_sites": _write_csv(out / "sim_sites.csv", list(sites_rows[0].keys()), sites_rows),
        "sim_product_catalog": _write_csv(out / "sim_product_catalog.csv", list(catalog_rows[0].keys()), catalog_rows),
        "sim_calendar_events": _write_csv(out / "sim_calendar_events.csv", list(cal_rows[0].keys()), cal_rows),
        "sim_sales_daily": _write_csv(out / "sim_sales_daily.csv", list(sales_rows[0].keys()), sales_rows),
        "sim_demand_ground_truth": _write_csv(out / "sim_demand_ground_truth.csv", list(truth_rows[0].keys()), truth_rows),
        "sim_inventory_daily": _write_csv(out / "sim_inventory_daily.csv", list(inv_rows[0].keys()), inv_rows),
        "sim_supplier_constraints": _write_csv(out / "sim_supplier_constraints.csv", list(supplier_rows[0].keys()), supplier_rows),
        "sim_budget_scenarios": _write_csv(out / "sim_budget_scenarios.csv", list(budget_rows[0].keys()), budget_rows),
    }

    manifest = {
        "dataset": dataset_id,
        "generator_version": GENERATOR_VERSION,
        "profile": asdict(cfg),
        "seed": seed,
        "is_simulated": True,
        "date_range": {"start": dates[0].isoformat(), "end": dates[-1].isoformat(), "days": len(dates)},
        "total_bytes": sum(m["bytes"] for m in files_meta.values()),
        "tables": files_meta,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="business_demo")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    m = generate_dataset(args.profile, args.out, seed=args.seed)
    print(json.dumps({"dataset": m["dataset"], "days": m["date_range"]["days"],
                      "total_bytes": m["total_bytes"],
                      "rows": {k: v["rows"] for k, v in m["tables"].items()}}, sort_keys=True))


if __name__ == "__main__":
    main()
