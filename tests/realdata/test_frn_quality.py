"""Exercise the production Silver transformation and quality gate with generated rows."""

from datetime import date, datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as importer
from pipelines.quality.freshretailnet import validate_train_silver


class FreshRetailNetQualityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = importer.spark_session("freshretailnet-quality-test")

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def test_quarantine_gate_failure_and_recovery(self):
        valid = (1, 1, 1, 1, 1, 1, 1, "2025-01-01", 0.0, [0.0] * 24, 0, [0] * 24,
                 0, 1.0, 0, 0.0, 20.0, 50.0, 0.0)
        invalid_date = (*valid[:7], "2025-02-30", *valid[8:])
        bronze = importer.bronze_frame(
            self.spark.createDataFrame([valid, invalid_date], importer.SOURCE_SCHEMA),
            split="train", source_file="generated-test", source_sha256="a" * 64,
            revision=frn.PINNED_REVISION, run_id="generated",
            ingested_at=datetime(2025, 1, 2, tzinfo=timezone.utc), is_simulated=False,
            identity=frn.DATASET_IDENTITY,
        )
        silver, quarantine = importer.silver_frames(bronze)
        self.assertEqual(quarantine.select("quality_reasons").first()[0], ["INVALID_DATE"])
        self.assertEqual(silver.select("sales_state").first()[0], "observed_zero_available")
        conflicting = (silver.withColumn("first_category_id", F.lit(2).cast("long"))
                       .withColumn("source_split", F.lit("outside_train"))
                       .withColumn("business_date", F.lit(date(2027, 1, 1))))
        broken = silver.unionByName(silver).unionByName(conflicting)
        window = (date(2025, 1, 1), date(2025, 1, 10))
        with TemporaryDirectory() as directory:
            report = Path(directory) / "failure.json"
            with self.assertRaisesRegex(ValueError, "publication blocked"):
                validate_train_silver(broken, window, report)
            failure = json.loads(report.read_text())
            for name in ("duplicate_observations", "duplicate_business_keys", "product_hierarchy_conflicts",
                         "provenance", "dates"):
                self.assertFalse(failure["checks"][name]["success"], name)
            recovered = validate_train_silver(silver, window, Path(directory) / "recovery.json")
            self.assertEqual(recovered["gate"], "PASS")
            self.assertEqual(recovered["checks"]["rows"]["observed"], 1)
