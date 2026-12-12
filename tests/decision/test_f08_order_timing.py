"""CDC F08 / R06: order date, reservations, reference reorder quantity and warnings (pure solver, explicit test data)."""

from __future__ import annotations

from decimal import Decimal
import unittest

from services.decision import ForecastInputRecord, OptimizationScenario, ProductReplenishmentInput, solve_replenishment

DECISION_TS = "2025-12-20T06:00:00+00:00"


def _scenario(prod: ProductReplenishmentInput, daily: tuple[int, ...] | None, weekly: int, *, budget="100000.00", simulated=True, censored=False):
    fc = ForecastInputRecord(
        tenant_id="T1", site_id="S1", product_id=prod.product_id, forecast_origin="2025-12-20", horizon_days=7,
        forecast_quantity=Decimal(weekly), forecast_source="unit_test", snapshot_id="snap-test", is_simulated=simulated,
        available_at="2025-12-20T00:00:00+00:00", daily_quantities=daily, censoring_warning=censored,
        eligibility_status="eligible_with_censoring_warning" if censored else "eligible",
    )
    return OptimizationScenario(
        scenario_id="scn-test", dataset="unit", snapshot_id="snap-test", tenant_id="T1", site_id="S1", currency="MAD",
        budget_cap=budget, horizon_days=7, decision_timestamp=DECISION_TS, is_simulated=simulated, products=(prod,), forecasts=(fc,),
    )


def _prod(available, reserved=0, receipts=0, ss=15, lead=5, moq=1, mult=1, pid="P1"):
    return ProductReplenishmentInput(
        tenant_id="T1", site_id="S1", product_id=pid, unit_acquisition_cost=Decimal("10.00"), currency="MAD",
        available_inventory=available, expected_receipts=receipts, safety_stock_units=ss, lead_time_days=lead,
        moq_units=moq, order_multiple=mult, product_priority_tier="A", reserved_units=reserved,
    )


class OrderTimingTest(unittest.TestCase):
    def test_cdc_worked_example(self):
        """CDC §2.2: lead time 5 d, stock 40, 12 units/day, SS 15, no order/reservation -> reference need 35 units,
        and 'risque de rupture avant la prochaine livraison'."""
        res = solve_replenishment(_scenario(_prod(40), (12,) * 7, 84))
        rec = res.recommendations[0]
        self.assertEqual(rec.reference_reorder_qty, 35)
        self.assertEqual(rec.stock_position_units, 40)
        self.assertEqual(rec.stockout_risk_day, 3)  # closing stock: 28, 16, 4 (<15) on day 3
        self.assertEqual(rec.order_urgency, "stockout_before_next_delivery")
        self.assertEqual(rec.recommended_order_date, "2025-12-20")
        self.assertIn("stockout_likely_before_next_delivery", rec.warnings)
        self.assertIn("simulated_operational_inputs", rec.warnings)
        self.assertGreater(rec.recommended_order_qty, 0)
        self.assertIn("D(L)", rec.calculation_formula)

    def test_reservations_reduce_stock_position(self):
        free = solve_replenishment(_scenario(_prod(60, lead=1, ss=5), (5,) * 7, 35)).recommendations[0]
        held = solve_replenishment(_scenario(_prod(60, reserved=30, lead=1, ss=5), (5,) * 7, 35)).recommendations[0]
        self.assertEqual(free.stock_position_units, 60)
        self.assertEqual(held.stock_position_units, 30)
        self.assertEqual(free.recommended_order_qty, 0)  # 60 covers 35 + 5
        self.assertEqual(held.recommended_order_qty, 10)  # 30 sellable: 30 demand after arrival + 5 SS - 25 left at arrival
        self.assertEqual(held.reserved_units, 30)

    def test_reservation_backlog_is_added_not_clipped(self):
        rec = solve_replenishment(_scenario(_prod(10, reserved=25, lead=1, ss=0), (2,) * 7, 14)).recommendations[0]
        self.assertEqual(rec.stockout_risk_day, 1)
        self.assertTrue(any(w.startswith("reservations_exceed_on_hand_stock:15u") for w in rec.warnings))
        self.assertEqual(rec.recommended_order_qty, 12 + 15)  # days 2..7 demand (12) + backlog (15)

    def test_planned_order_date_in_future(self):
        # 100 on hand, 10/day, SS 50, lead 1 -> closing 90,80,70,60,50,40 -> risk day 6 -> order by day offset 4
        rec = solve_replenishment(_scenario(_prod(100, ss=50, lead=1), (10,) * 7, 70)).recommendations[0]
        self.assertEqual(rec.stockout_risk_day, 6)
        self.assertEqual(rec.order_urgency, "planned")
        self.assertEqual(rec.recommended_order_date, "2025-12-24")

    def test_no_order_no_date(self):
        rec = solve_replenishment(_scenario(_prod(500, ss=10, lead=1), (10,) * 7, 70)).recommendations[0]
        self.assertEqual(rec.recommended_order_qty, 0)
        self.assertIsNone(rec.recommended_order_date)
        self.assertEqual(rec.order_urgency, "none")

    def test_uncertainty_and_incomplete_data_warnings(self):
        rec = solve_replenishment(_scenario(_prod(0, receipts=20, ss=5, lead=2), None, 70, censored=True)).recommendations[0]
        self.assertIn("forecast_uncertain_historical_stockout_censoring", rec.warnings)
        self.assertIn("risk_day_estimated_from_weekly_total", rec.warnings)

    def test_budget_and_supplier_constraint_warnings(self):
        rec = solve_replenishment(_scenario(_prod(0, ss=0, lead=1, moq=50, mult=50), (1,) * 7, 7)).recommendations[0]
        self.assertTrue(any(w.startswith("supplier_constraint_creates_excess") for w in rec.warnings))
        short = solve_replenishment(_scenario(_prod(0, ss=0, lead=1, pid="P2"), (20,) * 7, 140, budget="500.00")).recommendations[0]
        self.assertTrue(any(w.startswith("budget_limits_coverage") for w in short.warnings))

    def test_negative_reservation_rejected(self):
        res = solve_replenishment(_scenario(_prod(10, reserved=-1), (1,) * 7, 7))
        self.assertEqual(res.status.value, "INVALID_INPUT")


if __name__ == "__main__":
    unittest.main()
