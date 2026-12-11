"""Spark/Delta regression of the FreshRetailNet-LT adapter on synthetic fixtures (is_simulated).

Run inside the Spark image with --network none:
  python -m unittest tests.integration.batch.test_freshretailnet_spark_fixture
Compares Spark Silver/quarantine with the pure-Python oracle and proves idempotent Bronze replay.
"""

from collections import Counter
import json
from pathlib import Path
import tempfile
import unittest

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as job


class SparkFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.result = job.run_fixture(cls.out)
        rows = frn.synthetic_fixture_rows()
        cls.all_rows = [dict(r, split=s) for s, data in rows.items() for r in data]
        dupes = frn.duplicate_keys(cls.all_rows)
        cls.expected = []
        for r in cls.all_rows:
            reasons = frn.evaluate_row(r)["reasons"]
            key = (r["split"], r["store_id"], r["product_id"], r["dt"])
            if key in dupes and reasons != ["NULL_REQUIRED"]:
                reasons = reasons + ["DUPLICATE_KEY"]
            cls.expected.append(reasons)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_bronze_idempotent_replay(self):
        totals = [load["bronze_rows_total"] for load in self.result["bronze_loads"]]
        self.assertEqual(totals[-1], len(self.all_rows))  # second pass committed nothing
        self.assertEqual(len(set(totals[1:])), 1)

    def test_silver_and_quarantine_match_oracle(self):
        accepted = sum(1 for r in self.expected if not r)
        self.assertEqual(self.result["silver_rows"], accepted)
        self.assertEqual(self.result["quarantine_rows"], len(self.all_rows) - accepted)
        expected_reasons = Counter(reason for reasons in self.expected for reason in reasons)
        self.assertEqual(self.result["quarantine_reasons"], dict(expected_reasons))
        self.assertEqual(set(expected_reasons), set(frn.REASONS))  # every reason code exercised

    def test_consistency_and_publication(self):
        self.assertEqual(self.result["consistency"],
                         {"stores_multi_city": 0, "products_multi_hierarchy": 0, "train_eval_key_overlap": 0})
        self.assertTrue(self.result["is_simulated"])
        self.assertTrue(all(n > 0 for n in self.result["gold_rows"].values()), self.result["gold_rows"])
        self.assertEqual(self.result["gold_rows"]["hourly_stockout_profile"] % 24, 0)
        publication = json.loads((self.out / "_publication.json").read_text())
        self.assertEqual(publication["sales_unit"], frn.SALES_UNIT)

    def test_gold_semantics_against_oracle(self):
        spark = job.spark_session("stokora-frn-fixture-check")
        try:
            series = spark.read.format("delta").load(str(self.out / job.GOLD / "series_stockout"))
            row = series.where("store_id = 201 AND product_id = 3").collect()[0]  # bounded single-row read
            valid = [r for r in self.all_rows if r["split"] == "train" and (r["store_id"], r["product_id"]) == (201, 3)]
            derived = [frn.evaluate_row(r) for r in valid]
            self.assertEqual(row["observed_days"], len(valid))
            self.assertEqual(row["stockout_hours_business"], sum(d["stockout_hours_business"] for d in derived))
            self.assertEqual(row["days_fully_out_business_window"], 1)
            silver = spark.read.format("delta").load(str(self.out / job.SILVER))
            self.assertEqual(silver.where("source_split = 'eval'").count(), 8)  # eval kept, split-tagged
            daily = spark.read.format("delta").load(str(self.out / job.GOLD / "daily_sales"))
            self.assertEqual(daily.where("business_date >= '2025-03-11'").count(), 0)  # eval excluded from marts
        finally:
            spark.stop()

    def test_real_mode_refused(self):
        from unittest import mock
        from pipelines.security import runtime_clearance as rc
        # outside an approved runtime: the security gate refuses
        unapproved = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": "0" * 64}
        with mock.patch.object(rc, "_measured", return_value=unapproved), self.assertRaises(frn.SourceError) as ctx:
            job.main(["--source", "/nonexistent", "--output", str(self.out / "real")])
        self.assertEqual(ctx.exception.code, "SECURITY_BLOCKED")
        # inside the approved runtime: this entry point still refuses real data and never builds the fixture instead
        spark = next(r for r in rc.load_record()["runtimes"] if r["role"] == "spark")
        approved = {"scheme": rc.FINGERPRINT_SCHEME, "fingerprint": spark["fingerprint"]}
        ok_exec = {k: True for k in rc.load_record()["execution_policy"]}
        with mock.patch.object(rc, "_measured", return_value=approved), \
             mock.patch.object(rc, "measure_execution", return_value=ok_exec), \
             mock.patch.object(rc, "verify_source", return_value={"commit": "test", "manifest_sha256": "0" * 64, "files": 1}), \
             self.assertRaises(frn.SourceError) as ctx:
            job.main(["--source", "/nonexistent", "--output", str(self.out / "real")])
        self.assertEqual(ctx.exception.code, "UNSUPPORTED_ENTRYPOINT")
        self.assertFalse((self.out / "real").exists())


if __name__ == "__main__":
    unittest.main()
