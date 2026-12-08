"""Pre-STEP 08 verification tests for business KPI contracts (A01-D01) and synthetic dataset spec."""

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
VERBATIM_REQUIREMENTS = {
    "A01": "Quels sont les produits les plus touchés par les ruptures de stock et les surstocks, en fonction des sites et des périodes ?",
    "A02": "Comment évoluent les ventes en fonction des saisons, des jours fériés et des événements commerciaux ?",
    "P01": "Quelle sera la demande de chaque produit au cours des sept prochains jours afin d'anticiper les risques de rupture et de surstock ?",
    "P02": "Quels produits connaîtront une augmentation significative de la demande pendant les périodes saisonnières ?",
    "D01": "Quels produits doivent être réapprovisionnés en priorité avec un budget limité ?",
}


class BusinessContractTests(unittest.TestCase):
    def test_verbatim_requirements_in_requirements_and_contracts(self):
        req_text = (ROOT / "docs/requirements/BUSINESS_REQUIREMENTS.md").read_text(encoding="utf-8")
        kpi_text = (ROOT / "contracts/business_kpis.md").read_text(encoding="utf-8")
        for code, sentence in VERBATIM_REQUIREMENTS.items():
            self.assertIn(sentence, req_text, f"{code} missing verbatim from BUSINESS_REQUIREMENTS.md")
            self.assertIn(sentence, kpi_text, f"{code} missing verbatim from contracts/business_kpis.md")

    def test_kpi_contract_governance_invariants(self):
        kpi_text = (ROOT / "contracts/business_kpis.md").read_text(encoding="utf-8")
        for token in (
            "tenant_id",
            "site_id",
            "is_simulated",
            "snapshot_id",
            "forecast_run_id",
            "unit_acquisition_cost",
            "association observée",
            "pending_human_approval",
            "purchase_order_approved",
            "unavailable",
        ):
            self.assertIn(token, kpi_text, f"Required contract invariant {token!r} missing")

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


if __name__ == "__main__":
    unittest.main()
