"""Multi-batch regression for the historical-replay consumer (runs in the qualified Spark image, no Kafka).

Reproduces the 2026-12-10 replay A500 failure: micro-batch 0 creates replay_events by append, and every later
micro-batch MERGEs into it. The handler used the Python `delta` package, which the qualified image does not ship
(ModuleNotFoundError from batch 1 onward). Here the real handler runs on a file stream that emulates the Kafka
source columns (value, partition, offset, timestamp), one file per micro-batch.

The fixture is SYNTHETIC: three invented series shaped like the FreshRetailNet-LT contract. No real row is used.
"""

import datetime as dt
import json
from pathlib import Path
import tempfile
import unittest

from pyspark.sql import functions as F, types as T

from pipelines.batch.frn_real import spark_session
from pipelines.realdata import kafka_replay as kr

SOURCE = T.StructType([T.StructField("value", T.StringType()), T.StructField("partition", T.IntegerType()),
                       T.StructField("offset", T.LongType()), T.StructField("timestamp", T.TimestampType())])


class ReplayMultiBatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session("stokora-test-replay-multibatch", driver_memory="1g", partitions=2, append_only=False)
        rows = []
        for store, product in ((1, 10), (1, 11), (2, 10)):
            for d in range(4):
                so = 4 if d == 2 else 0
                rows.append(("freshretailnet_lt", "rev-fixture", "train", store, product, dt.date(2024, 1, 1 + d),
                             False, float(d + store), "normalized_sales_index",
                             "observed_positive_censored" if so else "observed_positive",
                             [1 if h < so else 0 for h in range(24)], so,
                             "partially_censored" if so else "uncensored"))
        schema = ("dataset_identity string, source_revision string, source_split string, store_id long, product_id long, "
                  "business_date date, is_simulated boolean, sales_normalized double, sales_unit string, "
                  "sales_state string, hourly_stockout_flag array<int>, stockout_hours_business int, "
                  "censoring_class string")
        cls.silver = cls.spark.createDataFrame(rows, schema)
        cls.events = [r.asDict() for r in kr.build_events(cls.silver).orderBy("sequence").collect()]

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def write_batch(self, folder: Path, name: str, values: list[str], start: int):
        now = dt.datetime(2026, 12, 11, 0, 0, 0).isoformat()
        lines = [json.dumps({"value": v, "partition": 0, "offset": start + i, "timestamp": now}) for i, v in enumerate(values)]
        (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")

    def run_stream(self, src: Path, out: Path):
        stream = self.spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(src))
        q = (stream.writeStream.foreachBatch(kr.make_batch_handler(self.spark, out, "test-replay", source_revision="rev-fixture"))
             .option("checkpointLocation", str(out / "_checkpoint")).trigger(availableNow=True).start())
        q.awaitTermination()
        self.assertIsNone(q.exception())

    def test_multi_batch_merge_dedup_collision_late_and_restart(self):
        ev = self.events
        self.assertEqual(len(ev), 24)
        values = [e["value"] for e in ev]
        tampered = json.loads(values[4])  # a sales event
        tampered["payload"] = {**tampered["payload"], "sales": 999.0}  # same event_id, different content
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "src", Path(tmp) / "out"
            src.mkdir()
            held_back = 2  # a series' day-1 event that arrives after its later days: late arrival
            self.write_batch(src, "b0.json", [v for i, v in enumerate(values[:10]) if i != held_back], 0)
            self.run_stream(src, out)
            self.write_batch(src, "b1.json", values[10:18] + [values[3], "{not json"], 100)
            self.run_stream(src, out)
            self.write_batch(src, "b2.json", values[18:] + [values[held_back], json.dumps(tampered)], 200)
            self.run_stream(src, out)
            # full re-delivery of every event: must not add a single business record
            self.write_batch(src, "b3.json", values, 300)
            self.run_stream(src, out)
            # restart on the same checkpoint with no new input: no new batch, no change
            self.run_stream(src, out)

            committed = self.spark.read.format("delta").load(str(out / kr.EVENTS))
            self.assertEqual(committed.count(), 24)
            self.assertEqual(committed.select("event_id").distinct().count(), 24)
            original = json.loads(values[4])
            kept = committed.where(F.col("event_id") == original["event_id"]).select("payload.sales").first()[0]
            self.assertEqual(kept, original["payload"]["sales"])  # collision never overwrote the original
            batches = self.spark.read.format("delta").load(str(out / kr.BATCHES)).orderBy("batch_id").collect()
            self.assertEqual([b["batch_id"] for b in batches], [0, 1, 2, 3])
            self.assertEqual([b["inserted"] for b in batches], [9, 8, 7, 0])
            self.assertEqual(sum(b["already_committed"] + b["duplicates_in_batch"] for b in batches), 1 + 24)
            self.assertEqual(sum(b["late_arrivals"] for b in batches), 1)
            q = self.spark.read.format("delta").load(str(out / kr.QUARANTINE))
            reasons = {r["r"]: r["n"] for r in q.select(F.explode("reasons").alias("r")).groupBy("r")
                       .agg(F.count(F.lit(1)).alias("n")).collect()}
            self.assertEqual(reasons, {"MALFORMED_JSON": 1, "EVENT_ID_COLLISION": 1})
            # batch-vs-speed: replayed sales equal the source rows exactly
            sales = committed.where(F.col("kind") == "historical_sales_observation").agg(F.sum("payload.sales")).first()[0]
            self.assertAlmostEqual(sales, self.silver.agg(F.sum("sales_normalized")).first()[0], places=9)


if __name__ == "__main__":
    unittest.main()
