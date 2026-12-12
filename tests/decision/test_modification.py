"""CDC F09 / R06: unit tests of the pure modification rules (no database).

Fixture values are explicit test data, not dataset observations. P1 mirrors the CDC §2.2 illustration: recommended 35 units.
"""

from __future__ import annotations

import unittest

from services.decision.modification import MAX_LINE_UNITS, ModificationError, compute_modified_plan

RECS = [
    {"product_id": "P1", "recommended_order_qty": 35, "unit_acquisition_cost": "10.00", "moq_units": 5, "order_multiple": 5, "currency": "MAD"},
    {"product_id": "P2", "recommended_order_qty": 12, "unit_acquisition_cost": "2.50", "moq_units": 0, "order_multiple": 1, "currency": "MAD"},
]
CAP = 1_000_00  # 1 000.00 MAD in minor units


class ModificationRulesTest(unittest.TestCase):
    def _err(self, lines, cap=CAP):
        with self.assertRaises(ModificationError) as ctx:
            compute_modified_plan(RECS, lines, cap)
        return ctx.exception.code

    def test_valid_modification_keeps_original_and_costs_final_plan(self):
        plan = compute_modified_plan(RECS, [{"product_id": "P1", "quantity": 40}], CAP)
        self.assertEqual(plan["original_total_units"], 47)
        self.assertEqual(plan["final_total_units"], 52)
        self.assertEqual(plan["original_expenditure_minor"], 35 * 1000 + 12 * 250)
        self.assertEqual(plan["final_expenditure_minor"], 40 * 1000 + 12 * 250)
        self.assertEqual(len(plan["changed_lines"]), 1)
        ln = plan["changed_lines"][0]
        self.assertEqual((ln["product_id"], ln["original_qty"], ln["modified_qty"]), ("P1", 35, 40))
        self.assertEqual(len(plan["modified_digest"]), 64)

    def test_reduce_to_zero_is_allowed(self):
        plan = compute_modified_plan(RECS, [{"product_id": "P2", "quantity": 0}], CAP)
        self.assertEqual(plan["final_total_units"], 35)

    def test_digest_is_deterministic_and_input_order_independent(self):
        a = compute_modified_plan(RECS, [{"product_id": "P1", "quantity": 40}, {"product_id": "P2", "quantity": 3}], CAP)
        b = compute_modified_plan(RECS, [{"product_id": "P2", "quantity": 3}, {"product_id": "P1", "quantity": 40}], CAP)
        self.assertEqual(a["modified_digest"], b["modified_digest"])

    def test_rejections(self):
        self.assertEqual(self._err([]), "empty_modification")
        self.assertEqual(self._err([{"product_id": "PX", "quantity": 5}]), "product_not_in_recommendation")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 40}, {"product_id": "P1", "quantity": 45}]), "duplicate_product")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": -5}]), "quantity_out_of_bounds")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": MAX_LINE_UNITS + 5}]), "quantity_out_of_bounds")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": "40"}]), "invalid_quantity")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": True}]), "invalid_quantity")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 41.0}]), "invalid_quantity")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 3}]), "below_supplier_moq")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 37}]), "not_order_multiple")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 35}]), "no_modification")
        self.assertEqual(self._err([{"product_id": "P1", "quantity": 100}], cap=50_000), "budget_cap_exceeded")


if __name__ == "__main__":
    unittest.main()
