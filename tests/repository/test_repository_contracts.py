"""Repository-content contract tests (host validation scope, CDC-D2-01).

These assertions read documentation and offline tooling that the production image excludes on purpose
(.dockerignore keeps the runtime minimal). They moved here unchanged from tests/data so that the in-image runner
(`stokora test` -> unittest discover -s tests/data) only collects runtime tests, while the host regression suite
still enforces every assertion.
"""

from pathlib import Path
import unittest

from tests.data.test_business_contracts import VERBATIM_REQUIREMENTS

ROOT = Path(__file__).resolve().parents[2]


class BusinessDocumentTests(unittest.TestCase):
    def test_verbatim_requirements_in_requirements_and_contracts(self):
        req_text = (ROOT / "docs/requirements/BUSINESS_REQUIREMENTS.md").read_text(encoding="utf-8")
        kpi_text = (ROOT / "contracts/business_kpis.md").read_text(encoding="utf-8")
        for code, sentence in VERBATIM_REQUIREMENTS.items():
            self.assertIn(sentence, req_text, f"{code} missing verbatim from BUSINESS_REQUIREMENTS.md")
            self.assertIn(sentence, kpi_text, f"{code} missing verbatim from contracts/business_kpis.md")


    def test_synthetic_dataset_spec_boundaries(self):
        spec_text = (ROOT / "docs/data/SYNTHETIC_DATASET_SPEC.md").read_text(encoding="utf-8")
        for token in (
            "is_simulated = true",
            "730 days",
            "available_at",
            "sim_sales_daily",
            "sim_calendar_events",
            "sim_product_catalog",
            "sim_inventory_daily",
            "sim_supplier_constraints",
            "sim_budget_scenarios",
            "unit_acquisition_cost < sell_price",
        ):
            self.assertIn(token, spec_text, f"Required synthetic spec element {token!r} missing")


class LockedEvaluationToolingTests(unittest.TestCase):
    """The publisher eval split (70,000 rows) is the locked final test: no modelling code may read it."""

    SCRIPTS = ROOT / "tools" / "real_data" / "scripts"

    def test_model_selection_scripts_never_read_eval(self):
        source = (self.SCRIPTS / "baseline_censoring_frn.py").read_text(encoding="utf-8")
        code = source.split('"""', 2)[-1]  # ignore the module docstring that documents the rule
        self.assertNotIn("eval.parquet", code)
        self.assertNotIn("parquet/eval", code)


    def test_reconciliation_reads_eval_keys_only(self):
        source = (self.SCRIPTS / "reconcile_series_frn.py").read_text(encoding="utf-8")
        eval_reads = [line for line in source.splitlines() if "{EVAL}" in line]
        self.assertEqual(len(eval_reads), 2)
        for line in eval_reads:
            self.assertNotIn("*", line.split("FROM")[0])
            self.assertNotIn("sale_amount", line)
            self.assertNotIn("hours_sale", line)



if __name__ == "__main__":
    unittest.main()
