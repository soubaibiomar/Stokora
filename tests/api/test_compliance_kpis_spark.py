"""Verify risk explanations, gap handling, and stockout episodes on generated Spark rows."""

import os
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(os.environ.get("STOKORA_COMPLIANCE_SPARK_TEST") == "1", "requires the Spark runtime")
class ComplianceKpisSparkTests(unittest.TestCase):
    def test_changed_product_grant_cannot_reuse_cached_delta_rows(self):
        import asyncio

        from fastapi import HTTPException
        from services.api.auth import PrincipalContext
        from services.api.serving import BusinessServingEngine, _authorized_mart

        async def verify(engine):
            def scoped_total(spark, root, manifest, principal, params):
                rows = _authorized_mart(spark, root, manifest, principal, "inventory_daily_metrics")
                return {"total": sum(r.quantity for r in rows.select("quantity").collect())}

            all_products = PrincipalContext("tester", "T1", ("analyst",), ("S1", "S2"), ("sim-fixture",), None)
            restricted = PrincipalContext("tester", "T1", ("analyst",), ("S1",), ("sim-fixture",), ("P1",))
            empty = PrincipalContext("tester", "T1", ("analyst",), (), ("sim-fixture",), ())
            empty_sites = PrincipalContext("tester", "T1", ("analyst",), (), ("sim-fixture",), None)
            for principal, total, hit in ((all_products, 104, False), (all_products, 104, True),
                                           (restricted, 1, False), (restricted, 1, True),
                                           (empty, 0, False), (empty_sites, 0, False)):
                actual = await engine.run_scoped_query(principal, "scope-test", {}, scoped_total, dataset="sim-fixture")
                self.assertEqual(actual, {"total": total, "cache_hit": hit})
            with self.assertRaises(HTTPException) as denied:
                await engine.run_scoped_query(restricted, "scope-test", {"product_id": "P2"}, scoped_total)
            self.assertEqual(denied.exception.status_code, 403)

        with TemporaryDirectory() as directory:
            root = Path(directory)
            engine = BusinessServingEngine(root, query_timeout_s=30)
            engine.start()
            self.addCleanup(engine.stop)
            spark = engine.spark
            published = datetime(2025, 1, 1)
            spark.createDataFrame([("snap", "sim-fixture", "attempt", "committed", published, "v1", True, "fixture", "test")],
                "snapshot_id string, dataset string, publish_attempt_id string, status string, published_at timestamp, "
                "kpi_version string, is_simulated boolean, processing_mode string, mode_reason string"
            ).write.format("delta").save(str(root / "business_snapshot_manifest"))
            rows = [("T1", "S1", "P1", 1), ("T1", "S1", "P2", 2), ("T1", "S2", "P1", 101),
                    ("T1", "S3", "P1", 400), ("T2", "S1", "P1", 800)]
            spark.createDataFrame([(*row, "snap", "sim-fixture", "attempt") for row in rows],
                "tenant_id string, site_id string, product_id string, quantity long, snapshot_id string, "
                "dataset string, publish_attempt_id string"
            ).write.format("delta").save(str(root / "inventory_daily_metrics"))
            asyncio.run(verify(engine))

    def test_missing_days_break_episodes_and_are_explained(self):
        from pipelines.batch.import_freshretailnet import spark_session
        from services.api.compliance_kpis import alerts_df, stockout_episodes_df

        spark = spark_session("compliance-kpis-synthetic")
        try:
            dates = ["2025-01-01", "2025-01-02", "2025-01-04", "2025-01-05"]
            data = [
                ("T", "S", "P", "C", day, missing, True, False, 0, 5, 0.0, 0.0, "MAD")
                for day, missing in zip(dates, [False, False, True, False], strict=True)
            ]
            data.append(("T", "S", "Q", "C", dates[-1], False, False, True, 50, 5, None, 200.0, "MAD"))
            daily = spark.createDataFrame(data, """
                tenant_id string, site_id string, product_id string, category_id string, raw_date string,
                is_missing_observation boolean, is_stockout boolean, is_overstock boolean,
                closing_inventory long, safety_stock_units long, coverage_days double,
                inventory_value_at_cost double, currency string
            """).selectExpr("*", "cast(raw_date as date) as business_date")
            episodes = stockout_episodes_df(daily).orderBy("start_date").collect()
            self.assertEqual([ep.duration_days for ep in episodes], [2, 1])
            alerts = {row.product_id: row for row in alerts_df(daily, 3).collect()}
            self.assertEqual(alerts["P"].priority, 1)
            self.assertEqual(alerts["P"].missing_days_28d, 2)
            self.assertEqual(alerts["P"].ongoing_stockout_days, 1)
            self.assertIn("couverture indisponible", alerts["Q"].explanation)
        finally:
            spark.stop()
