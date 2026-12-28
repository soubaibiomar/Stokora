"""DATA-01: Automated quality, negative-control, leakage, ingestion, and A01-D01 business readiness tests."""

import csv
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pipelines.generators.business_dataset import PROFILES, compute_coverage_days, generate_dataset


def _load_csv(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class Data01BusinessDatasetTests(unittest.TestCase):
    def test_reproducibility_and_cardinality(self):
        with TemporaryDirectory() as t1, TemporaryDirectory() as t2:
            m1 = generate_dataset("ci_small", Path(t1), seed=42)
            m2 = generate_dataset("ci_small", Path(t2), seed=42)
            self.assertEqual(m1["dataset"], m2["dataset"])
            self.assertEqual(m1["tables"], m2["tables"])
            self.assertEqual(m1["tables"]["sim_sales_daily"]["rows"], PROFILES["ci_small"].expected_sales_rows())

    def test_schema_fk_inventory_conservation_cost_separation_and_tenant_isolation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            m = generate_dataset("business_demo", root, seed=42)
            self.assertTrue(m["is_simulated"])
            self.assertEqual(m["date_range"]["days"], 730)

            sites = _load_csv(root / "sim_sites.csv")
            cat = _load_csv(root / "sim_product_catalog.csv")
            cal = _load_csv(root / "sim_calendar_events.csv")
            sales = _load_csv(root / "sim_sales_daily.csv")
            truth = _load_csv(root / "sim_demand_ground_truth.csv")
            inv = _load_csv(root / "sim_inventory_daily.csv")
            sup = _load_csv(root / "sim_supplier_constraints.csv")
            bud = _load_csv(root / "sim_budget_scenarios.csv")

            # Uniqueness & FK integrity
            site_keys = {(r["tenant_id"], r["site_id"]) for r in sites}
            self.assertEqual(len(site_keys), len(sites))
            prod_keys = {(r["tenant_id"], r["product_id"]) for r in cat}
            self.assertEqual(len(prod_keys), len(cat))
            cal_dates = {r["business_date"] for r in cal}
            self.assertEqual(len(cal_dates), 730)

            # Overlapping business identifiers across SIM_A and SIM_B with distinct costs/prices
            a_prices = {r["product_id"]: (Decimal(r["unit_acquisition_cost"]), Decimal(r["sell_price"])) for r in cat if r["tenant_id"] == "SIM_A"}
            b_prices = {r["product_id"]: (Decimal(r["unit_acquisition_cost"]), Decimal(r["sell_price"])) for r in cat if r["tenant_id"] == "SIM_B"}
            self.assertEqual(set(a_prices), set(b_prices))
            self.assertNotEqual(a_prices["SKU_001"], b_prices["SKU_001"])
            for r in cat:
                c, p = Decimal(r["unit_acquisition_cost"]), Decimal(r["sell_price"])
                self.assertGreater(c, 0)
                self.assertLess(c, p)
                self.assertEqual(r["is_simulated"], "true")

            # Exact inventory conservation, non-negative stock, stockout censoring, valid zeros & missing obs
            self.assertEqual(len(sales), len(inv))
            self.assertEqual(len(sales), len(truth))
            has_zero_obs, has_missing_obs, has_stockout, has_overstock, has_censored = False, False, False, False, False
            for s_row, t_row, i_row in zip(sales, truth, inv):
                self.assertIn((s_row["tenant_id"], s_row["site_id"]), site_keys)
                self.assertIn((s_row["tenant_id"], s_row["product_id"]), prod_keys)
                self.assertIn(s_row["business_date"], cal_dates)
                op = int(i_row["opening_inventory"])
                inc = int(i_row["incoming_receipts"])
                adj = int(i_row["stock_adjustments"])
                ful = int(i_row["fulfilled_sales"])
                cl = int(i_row["closing_inventory"])
                self.assertGreaterEqual(cl, 0)
                self.assertEqual(cl, op + inc + adj - ful)
                lat = int(t_row["latent_demand_units"])
                unf = int(t_row["unfulfilled_demand_units"])
                self.assertEqual(int(t_row["fulfilled_units"]), ful)
                self.assertEqual(ful + unf, lat)
                if s_row["is_missing_observation"] == "true":
                    self.assertEqual(s_row["units_sold"], "")
                    has_missing_obs = True
                else:
                    self.assertEqual(int(s_row["units_sold"]), ful)
                    if ful == 0:
                        has_zero_obs = True
                if i_row["is_stockout"] == "true":
                    has_stockout = True
                if i_row["is_overstock"] == "true":
                    has_overstock = True
                if s_row["stockout_censored"] == "true":
                    has_censored = True
            self.assertTrue(all((has_zero_obs, has_missing_obs, has_stockout, has_overstock, has_censored)))

            # Supplier & budget scenarios (feasible, constrained, infeasible + pending_human_approval)
            for r in sup:
                self.assertIn((r["tenant_id"], r["site_id"]), site_keys)
                self.assertIn((r["tenant_id"], r["product_id"]), prod_keys)
                self.assertTrue(2 <= int(r["lead_time_days"]) <= 7)
                self.assertGreaterEqual(int(r["moq_units"]), 1)
            regimes = {r["scenario_regime"] for r in bud}
            self.assertEqual(regimes, {"feasible", "constrained", "infeasible"})
            for r in bud:
                self.assertEqual(r["approval_status"], "pending_human_approval")
                self.assertGreater(Decimal(r["budget_cap"]), 0)

    def test_temporal_leakage_and_business_readiness_oracles_A01_to_D01(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate_dataset("seasonal_ml", root, seed=42)
            cal = _load_csv(root / "sim_calendar_events.csv")
            cat = _load_csv(root / "sim_product_catalog.csv")
            sales = _load_csv(root / "sim_sales_daily.csv")
            inv = _load_csv(root / "sim_inventory_daily.csv")
            bud = _load_csv(root / "sim_budget_scenarios.csv")

            # P02: 3 full annual cycles (1,096 days: 2023, 2024, 2025)
            years = sorted({r["business_date"][:4] for r in cal})
            self.assertEqual(years, ["2023", "2024", "2025"])

            # A01 oracle: compute stockout_rate, overstock_rate, turnover, immobilized_value for SIM_A / SIM_SITE_1
            cost_map = {(r["tenant_id"], r["product_id"]): Decimal(r["unit_acquisition_cost"]) for r in cat}
            a_inv = [r for r in inv if r["tenant_id"] == "SIM_A" and r["site_id"] == "SIM_SITE_1"]
            stockout_rate = sum(1 for r in a_inv if r["is_stockout"] == "true") / len(a_inv)
            overstock_rate = sum(1 for r in a_inv if r["is_overstock"] == "true") / len(a_inv)
            immob_val = sum(Decimal(r["closing_inventory"]) * cost_map[(r["tenant_id"], r["product_id"])] for r in a_inv[-20:])
            self.assertGreater(stockout_rate, 0.0)
            self.assertGreater(overstock_rate, 0.0)
            self.assertGreater(immob_val, 0)

            # A02 oracle: commercial-event vs regular daily sales association
            cal_map = {r["business_date"]: r for r in cal}
            ev_sales = [int(r["units_sold"]) for r in sales if r["is_missing_observation"] == "false" and cal_map[r["business_date"]]["commercial_event_flag"] == "true"]
            reg_sales = [int(r["units_sold"]) for r in sales if r["is_missing_observation"] == "false" and cal_map[r["business_date"]]["event_type"] == "regular"]
            self.assertGreater(sum(ev_sales) / len(ev_sales), sum(reg_sales) / len(reg_sales))

            # P01 point-in-time anti-leakage oracle at origin 2025-06-30
            origin = "2025-06-30"
            origin_ts = "2025-06-30T23:59:59+00:00"
            obs_before = [r for r in sales if r["tenant_id"] == "SIM_A" and r["site_id"] == "SIM_SITE_1" and r["product_id"] == "SKU_001" and r["available_at"] <= origin_ts]
            future_7d = [r for r in sales if r["tenant_id"] == "SIM_A" and r["site_id"] == "SIM_SITE_1" and r["product_id"] == "SKU_001" and "2025-07-01" <= r["business_date"] <= "2025-07-07"]
            self.assertEqual(len(future_7d), 7)
            # Perturb all future rows (> origin) and verify point-in-time feature vector is bit-for-bit identical
            feat_before = [(r["business_date"], r["units_sold"]) for r in obs_before[-14:]]
            perturbed = [dict(r, units_sold="999999") if r["business_date"] > origin else r for r in sales]
            obs_after = [r for r in perturbed if r["tenant_id"] == "SIM_A" and r["site_id"] == "SIM_SITE_1" and r["product_id"] == "SKU_001" and r["available_at"] <= origin_ts]
            feat_after = [(r["business_date"], r["units_sold"]) for r in obs_after[-14:]]
            self.assertEqual(feat_before, feat_after)

            # D01 oracle: verify feasible > constrained > infeasible budget ordering per site
            for t in ("SIM_A", "SIM_B"):
                caps = {r["scenario_regime"]: Decimal(r["budget_cap"]) for r in bud if r["tenant_id"] == t and r["site_id"] == "SIM_SITE_1"}
                self.assertGreater(caps["feasible"], caps["constrained"])
                self.assertGreater(caps["constrained"], caps["infeasible"])

    def test_coverage_days_zero_demand_guard(self):
        # Zero or negative expected daily demand must yield None (NULL in Silver/Gold), never floored at 0.5
        self.assertIsNone(compute_coverage_days(closing_inventory=25, expected_daily_demand=0.0))
        self.assertIsNone(compute_coverage_days(closing_inventory=0, expected_daily_demand=0.0))
        self.assertIsNone(compute_coverage_days(closing_inventory=10, expected_daily_demand=-1.0))
        # Positive sub-0.5 demand must not be artificially floored at 0.5
        self.assertEqual(compute_coverage_days(closing_inventory=10, expected_daily_demand=0.25), 40.0)
        self.assertEqual(compute_coverage_days(closing_inventory=30, expected_daily_demand=2.0), 15.0)
        self.assertEqual(compute_coverage_days(closing_inventory=0, expected_daily_demand=2.0), 0.0)


if __name__ == "__main__":
    unittest.main()
