"""Containerized Spark + Delta + Great Expectations tests for the 3 compliance gap closures:
1. Spark SQL multidimensional CUBE(site_id, category_id, period_month) in pipelines/gold/business_marts.py.
2. Great Expectations Silver business gate & structured JSON report (positive + negative controls).
3. End-to-end coverage_days NULL propagation when expected daily demand is zero.
"""

from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.gold.business_marts import (
    BUSINESS_MARTS,
    build_analytical_cube,
    publish_business_marts,
    query_analytical_cube,
)
from pipelines.quality.silver import validate_business_silver_gx
from pipelines.silver.business import build_silver_business, unpersist_silver
from pipelines.storage.bronze import spark_session
from services.api.auth import PrincipalContext
from services.api.compliance_kpis import query_alerts


def _write_csv(path: Path, rows: list[dict]) -> dict:
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    b = path.read_bytes()
    return {
        "file": path.name,
        "rows": len(rows),
        "bytes": len(b),
        "sha256": hashlib.sha256(b).hexdigest(),
        "columns": fields,
    }


def _build_multidim_fixture(
    src: Path,
    *,
    inject_bad_sales_fk: bool = False,
    inject_bad_inventory: bool = False,
    zero_demand_sku: bool = False,
) -> str:
    """Create a multi-site, multi-category, multi-month deterministic fixture for CUBE, GX, and NULL coverage tests."""
    src.mkdir(parents=True, exist_ok=True)
    ds = "simulator:sim-spec-v1-gapclosure-1"
    av = "2024-01-01T00:00:00+00:00"
    days = ["2024-01-15", "2024-02-15"]

    sites = [
        dict(dataset=ds, tenant_id="SIM_A", site_id="S1", region_code="R1", calendar_region="SIM", timezone="UTC", is_simulated="true", available_at=av),
        dict(dataset=ds, tenant_id="SIM_A", site_id="S2", region_code="R1", calendar_region="SIM", timezone="UTC", is_simulated="true", available_at=av),
        dict(dataset=ds, tenant_id="SIM_B", site_id="S1", region_code="R1", calendar_region="SIM", timezone="UTC", is_simulated="true", available_at=av),
    ]
    cal = [
        dict(dataset=ds, business_date="2024-01-15", day_of_week=1, month=1, quarter=1, season_label="winter", holiday_flag="false", holiday_name="", commercial_event_flag="false", commercial_event_name="", event_type="regular", region_code="SIM", event_start_date="", event_end_date="", calendar_source_type="simulated", is_simulated="true", available_at=av),
        dict(dataset=ds, business_date="2024-02-15", day_of_week=4, month=2, quarter=1, season_label="winter", holiday_flag="false", holiday_name="", commercial_event_flag="false", commercial_event_name="", event_type="regular", region_code="SIM", event_start_date="", event_end_date="", calendar_source_type="simulated", is_simulated="true", available_at=av),
    ]
    cat_specs = [
        ("SIM_A", "SKU_A1", "CAT_A", "10.00", "20.00"),
        ("SIM_A", "SKU_B1", "CAT_B", "15.00", "30.00"),
        ("SIM_B", "SKU_A1", "CAT_A", "25.00", "50.00"),
    ]
    catalog = [
        dict(dataset=ds, tenant_id=t, product_id=p, category_id=c, unit="each", unit_acquisition_cost=ac, sell_price=sp, currency="MAD", product_priority_tier="A", launch_date="2024-01-01", supplier_id="SUP_1", is_simulated="true", available_at=av)
        for t, p, c, ac, sp in cat_specs
    ]
    suppliers = [
        dict(dataset=ds, tenant_id=t, site_id=s, product_id=p, supplier_id="SUP_1", unit_acquisition_cost=ac, lead_time_days=3, moq_units=5, order_multiple=5, safety_stock_days=2, product_priority_tier="A", currency="MAD", is_simulated="true", available_at=av)
        for t, p, _, ac, _ in cat_specs
        for s in (("S1", "S2") if t == "SIM_A" else ("S1",))
    ]
    budgets = [
        dict(dataset=ds, tenant_id="SIM_A", site_id="S1", scenario_id="BUD_1", scenario_regime="constrained", budget_cap="5000.00", currency="MAD", approval_status="pending_human_approval", is_simulated="true", available_at=av),
        dict(dataset=ds, tenant_id="SIM_B", site_id="S1", scenario_id="BUD_1", scenario_regime="constrained", budget_cap="5000.00", currency="MAD", approval_status="pending_human_approval", is_simulated="true", available_at=av),
    ]

    # Exact deterministic rows for SIM_A (2 sites x 2 categories x 2 months = 8 rows) + SIM_B (2 rows):
    # (tenant, site, product, day, opening, fulfilled, is_stockout, is_overstock, cov_days)
    specs = [
        ("SIM_A", "S1", "SKU_A1", "2024-01-15", 20, 4, False, False, "4.00"),
        ("SIM_A", "S1", "SKU_A1", "2024-02-15", 16, 6, False, False, "2.50"),
        ("SIM_A", "S1", "SKU_B1", "2024-01-15", 5, 5, True, False, "0.00"),
        ("SIM_A", "S1", "SKU_B1", "2024-02-15", 10, 3, False, False, "3.00"),
        ("SIM_A", "S2", "SKU_A1", "2024-01-15", 50, 2, False, True, "24.00"),
        ("SIM_A", "S2", "SKU_A1", "2024-02-15", 48, 8, False, True, "20.00"),
        ("SIM_A", "S2", "SKU_B1", "2024-01-15", 12, 1, False, False, "11.00"),
        ("SIM_A", "S2", "SKU_B1", "2024-02-15", 3, 1, False, False, "" if zero_demand_sku else "2.00"),
        ("SIM_B", "S1", "SKU_A1", "2024-01-15", 100, 20, False, False, "4.00"),
        ("SIM_B", "S1", "SKU_A1", "2024-02-15", 80, 25, False, False, "2.20"),
    ]
    sales, inv = [], []
    for t, s, p, d, op, ful, so, ov, cov in specs:
        cl = op - ful
        sales.append(dict(
            dataset=ds, tenant_id=t, site_id=s, product_id=p, business_date=d,
            units_sold=str(ful), unit="each", is_missing_observation="false",
            stockout_censored="false", is_simulated="true", available_at=f"{d}T23:59:00+00:00",
        ))
        inv.append(dict(
            dataset=ds, tenant_id=t, site_id=s, product_id=p, business_date=d,
            opening_inventory=op, incoming_receipts=0, stock_adjustments=0,
            fulfilled_sales=ful, closing_inventory=cl, expected_receipts=0,
            safety_stock_units=5, coverage_days=cov,
            is_stockout="true" if so else "false", is_overstock="true" if ov else "false",
            is_simulated="true", available_at=f"{d}T23:59:00+00:00",
        ))

    if inject_bad_sales_fk:
        # Passes Bronze syntax check, fails Silver FK check (unknown SKU_GHOST) -> quarantined in Silver!
        sales.append(dict(
            dataset=ds, tenant_id="SIM_A", site_id="S1", product_id="SKU_GHOST", business_date="2024-01-15",
            units_sold="3", unit="each", is_missing_observation="false",
            stockout_censored="false", is_simulated="true", available_at="2024-01-15T23:59:00+00:00",
        ))
    if inject_bad_inventory:
        # Passes Bronze check on a bad FK product, fails Silver FK check -> quarantined in Silver!
        inv.append(dict(
            dataset=ds, tenant_id="SIM_A", site_id="S1", product_id="SKU_GHOST", business_date="2024-01-15",
            opening_inventory=10, incoming_receipts=0, stock_adjustments=0,
            fulfilled_sales=2, closing_inventory=8, expected_receipts=0,
            safety_stock_units=5, coverage_days="4.00",
            is_stockout="false", is_overstock="false", is_simulated="true",
            available_at="2024-01-15T23:59:00+00:00",
        ))

    tables = {
        "sim_sites": _write_csv(src / "sim_sites.csv", sites),
        "sim_product_catalog": _write_csv(src / "sim_product_catalog.csv", catalog),
        "sim_calendar_events": _write_csv(src / "sim_calendar_events.csv", cal),
        "sim_sales_daily": _write_csv(src / "sim_sales_daily.csv", sales),
        "sim_inventory_daily": _write_csv(src / "sim_inventory_daily.csv", inv),
        "sim_supplier_constraints": _write_csv(src / "sim_supplier_constraints.csv", suppliers),
        "sim_budget_scenarios": _write_csv(src / "sim_budget_scenarios.csv", budgets),
    }
    (src / "manifest.json").write_text(
        json.dumps({
            "dataset": ds, "generator_version": "gapclosure-v1", "seed": 1, "is_simulated": True,
            "date_range": {"start": days[0], "end": days[-1], "days": len(days)},
            "total_bytes": sum(v["bytes"] for v in tables.values()), "tables": tables,
        }),
        encoding="utf-8",
    )
    return ds


class ComplianceGapClosureSparkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session()

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_01_spark_sql_analytical_cube_grouping_levels_and_exact_totals(self):
        # Existing BUSINESS_MARTS contract must remain untouched
        self.assertEqual(
            BUSINESS_MARTS,
            {
                "inventory_daily_metrics",
                "inventory_period_metrics",
                "stock_risk_product_site",
                "sales_seasonal_metrics",
                "sales_event_metrics",
                "product_seasonal_rankings",
                "silver_business_quarantine",
            },
        )
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = _build_multidim_fixture(root / "src")
            ingest_business_sim(self.spark, root / "src", root / "bronze")
            pub = publish_business_marts(self.spark, root / "bronze", root / "gold", ds)

            grants = {"analyst_a": ("SIM_A",), "analyst_b": ("SIM_B",)}
            cube_rows = query_analytical_cube(
                self.spark,
                root / "gold",
                pub["snapshot_id"],
                principal="analyst_a",
                grants=grants,
                tenant="SIM_A",
            ).collect()

            # All 2^3 = 8 CUBE grouping levels must be present for SIM_A (2 sites x 2 categories x 2 months)
            levels = {r.grouping_id: r.grouping_level for r in cube_rows}
            self.assertEqual(
                levels,
                {
                    0: "site_category_month",
                    1: "site_category_all_months",
                    2: "site_all_categories_month",
                    3: "site_total",
                    4: "all_sites_category_month",
                    5: "category_total",
                    6: "month_total",
                    7: "tenant_grand_total",
                },
            )
            # Row count for 2x2x2 cube = (2+1)*(2+1)*(2+1) = 27 combinations
            self.assertEqual(len(cube_rows), 27)
            # Every row must belong strictly to SIM_A
            self.assertTrue(all(r.tenant_id == "SIM_A" for r in cube_rows))

            # Grand total (grouping_id == 7): exact reconciliation against SIM_A leaf facts
            # SIM_A units_sold = 4 + 6 + 5 + 3 + 2 + 8 + 1 + 1 = 30; stockout_days = 1; overstock_days = 2; total_days = 8
            grand = [r for r in cube_rows if r.grouping_id == 7]
            self.assertEqual(len(grand), 1)
            g = grand[0]
            self.assertIsNone(g.site_id)
            self.assertIsNone(g.category_id)
            self.assertIsNone(g.period_month)
            self.assertEqual(g.total_days, 8)
            self.assertEqual(g.observed_days, 8)
            self.assertEqual(g.units_sold_total, 30)
            self.assertEqual(g.stockout_days, 1)
            self.assertEqual(g.overstock_days, 2)
            self.assertAlmostEqual(g.availability_rate, 7.0 / 8.0, places=6)

            # Site totals (grouping_id == 3): S1 = 4+6+5+3 = 18, S2 = 2+8+1+1 = 12 -> sum == 30
            by_site = {r.site_id: r for r in cube_rows if r.grouping_id == 3}
            self.assertEqual(by_site["S1"].units_sold_total, 18)
            self.assertEqual(by_site["S1"].stockout_days, 1)
            self.assertEqual(by_site["S2"].units_sold_total, 12)
            self.assertEqual(by_site["S2"].overstock_days, 2)
            self.assertEqual(sum(r.units_sold_total for r in by_site.values()), g.units_sold_total)

            # Category totals (grouping_id == 5): CAT_A = 4+6+2+8 = 20, CAT_B = 5+3+1+1 = 10 -> sum == 30
            by_cat = {r.category_id: r for r in cube_rows if r.grouping_id == 5}
            self.assertEqual(by_cat["CAT_A"].units_sold_total, 20)
            self.assertEqual(by_cat["CAT_B"].units_sold_total, 10)
            self.assertEqual(sum(r.units_sold_total for r in by_cat.values()), g.units_sold_total)

            # Month totals (grouping_id == 6): 2024-01 = 4+5+2+1 = 12, 2024-02 = 6+3+8+1 = 18 -> sum == 30
            by_month = {r.period_month: r for r in cube_rows if r.grouping_id == 6}
            self.assertEqual(by_month["2024-01"].units_sold_total, 12)
            self.assertEqual(by_month["2024-02"].units_sold_total, 18)
            self.assertEqual(sum(r.units_sold_total for r in by_month.values()), g.units_sold_total)

            # Unauthorized tenant access must be denied
            with self.assertRaises(PermissionError):
                query_analytical_cube(
                    self.spark, root / "gold", pub["snapshot_id"],
                    principal="analyst_a", grants=grants, tenant="SIM_B",
                )

    def test_02_great_expectations_silver_business_gate_positive_and_negative_controls(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Positive control: clean fixture passes all 14 GX expectations & writes structured JSON report
            clean_ds = _build_multidim_fixture(root / "clean_src")
            ingest_business_sim(self.spark, root / "clean_src", root / "clean_bronze")
            ok_report_path = root / "reports" / "silver_gx_pass.json"
            silver_ok = build_silver_business(
                self.spark,
                root / "clean_bronze",
                clean_ds,
                quality_report_path=ok_report_path,
                enforce_gx_gate=True,
            )
            try:
                self.assertTrue(ok_report_path.is_file())
                rep = json.loads(ok_report_path.read_text(encoding="utf-8"))
                self.assertEqual(rep["gate"], "PASS")
                self.assertEqual(rep["great_expectations_version"], "1.19.0")
                self.assertEqual(rep["failed_checks"], [])
                self.assertEqual(rep["checks"]["quarantine_rows"]["observed"], 0)
                self.assertEqual(rep["quarantine_breakdown"], [])
                self.assertEqual(len(rep["checks"]), 14)

                # Direct Silver invariant tampering negative control: negative closing inventory fails GX gate
                tampered = dict(silver_ok)
                tampered["sim_inventory_daily"] = silver_ok["sim_inventory_daily"].withColumn(
                    "closing_inventory", F.lit(-5).cast("long")
                )
                tamper_report = root / "reports" / "silver_gx_tamper.json"
                with self.assertRaises(ValueError) as ctx:
                    validate_business_silver_gx(tampered, report_path=tamper_report, strict=True)
                self.assertIn("negative_closing_inventory", str(ctx.exception))
                t_rep = json.loads(tamper_report.read_text(encoding="utf-8"))
                self.assertEqual(t_rep["gate"], "FAIL")
                self.assertGreater(t_rep["checks"]["negative_closing_inventory"]["observed"], 0)
            finally:
                unpersist_silver(silver_ok)

            # Negative control via Bronze -> Silver: deliberate bad FK rows trigger quarantine + GX gate FAIL
            bad_ds = _build_multidim_fixture(
                root / "bad_src", inject_bad_sales_fk=True, inject_bad_inventory=True
            )
            ingest_business_sim(self.spark, root / "bad_src", root / "bad_bronze")
            fail_report_path = root / "reports" / "silver_gx_fail.json"
            with self.assertRaises(ValueError) as ctx:
                build_silver_business(
                    self.spark,
                    root / "bad_bronze",
                    bad_ds,
                    quality_report_path=fail_report_path,
                    enforce_gx_gate=True,
                )
            self.assertIn("quarantine_rows", str(ctx.exception))
            self.assertTrue(fail_report_path.is_file())
            f_rep = json.loads(fail_report_path.read_text(encoding="utf-8"))
            self.assertEqual(f_rep["gate"], "FAIL")
            self.assertEqual(f_rep["checks"]["quarantine_rows"]["observed"], 2)
            self.assertEqual(f_rep["failed_checks"], ["quarantine_rows"])
            self.assertEqual(len(f_rep["quarantine_breakdown"]), 2)

    def test_03_zero_demand_null_coverage_days_propagates_to_compliance_alerts(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            ds = _build_multidim_fixture(root / "src", zero_demand_sku=True)
            ingest_business_sim(self.spark, root / "src", root / "bronze")
            pub = publish_business_marts(self.spark, root / "bronze", root / "gold", ds)

            manifest = {
                "dataset": ds,
                "snapshot_id": pub["snapshot_id"],
                "publish_attempt_id": pub["publish_attempt_id"],
                "published_at": "2024-02-15T23:59:00+00:00",
                "kpi_version": "business-kpi-v1.0",
                "is_simulated": True,
            }
            principal = PrincipalContext(
                sub="analyst_a",
                tenant_id="SIM_A",
                roles=("analyst",),
                allowed_sites=("S2",),
                allowed_datasets=(ds,),
                allowed_products=("SKU_B1",),
            )
            res = query_alerts(
                self.spark,
                root / "gold",
                manifest,
                principal,
                {"site_id": "S2", "product_id": "SKU_B1", "coverage_threshold_days": 3.0, "limit": 10, "offset": 0},
            )
            self.assertEqual(len(res["items"]), 1)
            item = res["items"][0]
            self.assertIsNone(item["coverage_days"])
            self.assertIn("couverture_indisponible_demande_nulle", item["data_quality_warnings"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
