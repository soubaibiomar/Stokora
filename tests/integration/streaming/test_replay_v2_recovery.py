"""Optimized replay consumer (v2): correctness and crash-recovery regression (qualified Spark image, no Kafka).

SYNTHETIC fixture shaped like the FreshRetailNet-LT replay contract (invented series). The real handler runs through
file streams (one file = one micro-batch) or is called directly (empty batch). Broker interruption is exercised by the
live Kafka harness, not here.
"""

import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import unittest

from pyspark.sql import functions as F, types as T

from pipelines.batch.frn_real import spark_session
from pipelines.realdata import kafka_replay as kr

SOURCE = T.StructType([T.StructField("value", T.StringType()), T.StructField("partition", T.IntegerType()),
                       T.StructField("offset", T.LongType()), T.StructField("timestamp", T.TimestampType())])


class ReplayV2RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session("stokora-test-replay-v2", driver_memory="1g", partitions=2, append_only=False)
        rows = []
        for store, product in ((1, 10), (1, 11), (2, 10), (3, 12)):
            for d in range(6):
                so = 3 if d == 2 else 0
                rows.append(("freshretailnet_lt", "rev-fixture", "train", store, product, dt.date(2024, 3, 1 + d), False,
                             float(d + store) / 2, "normalized_sales_index",
                             "observed_positive_censored" if so else "observed_positive",
                             [1 if h < so else 0 for h in range(24)], so, "partially_censored" if so else "uncensored"))
        schema = ("dataset_identity string, source_revision string, source_split string, store_id long, product_id long, "
                  "business_date date, is_simulated boolean, sales_normalized double, sales_unit string, sales_state string, "
                  "hourly_stockout_flag array<int>, stockout_hours_business int, censoring_class string")
        cls.silver = cls.spark.createDataFrame(rows, schema)
        cls.values = [r["value"] for r in kr.build_events(cls.silver).orderBy("sequence").collect()]  # 48 events

    @classmethod
    def tearDownClass(cls):
        cls.spark.stop()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src, self.out = Path(self.tmp.name) / "src", Path(self.tmp.name) / "out"
        self.src.mkdir()
        self.n = 0
        os.environ.pop(kr.FAULT_ENV, None)

    def tearDown(self):
        os.environ.pop(kr.FAULT_ENV, None)
        self.tmp.cleanup()

    def put(self, values):
        now = dt.datetime(2026, 12, 11).isoformat()
        lines = [json.dumps({"value": v, "partition": 0, "offset": 1000 * self.n + i, "timestamp": now}) for i, v in enumerate(values)]
        f = self.src / f"b{self.n:03d}.json"
        f.write_text("\n".join(lines) + "\n", encoding="utf-8")
        # the file source orders new files by modification time: make the intended batch order explicit
        stamp = 1_700_000_000 + 10 * self.n
        os.utime(f, (stamp, stamp))
        self.n += 1

    def run_stream(self, expect_failure=False):
        stream = self.spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(self.src))
        q = (stream.writeStream.foreachBatch(kr.make_batch_handler(self.spark, self.out, "test-v2", source_revision="rev-fixture"))
             .option("checkpointLocation", str(self.out / "_checkpoint")).trigger(availableNow=True).start())
        try:
            q.awaitTermination()
        except Exception:
            pass
        if expect_failure:
            self.assertIsNotNone(q.exception())
        else:
            self.assertIsNone(q.exception())

    def committed(self):
        return self.spark.read.format("delta").load(str(self.out / kr.EVENTS))

    def batches(self):
        return [r.asDict() for r in self.spark.read.format("delta").load(str(self.out / kr.BATCHES)).orderBy("batch_id").collect()]

    def reasons(self):
        q = self.spark.read.format("delta").load(str(self.out / kr.QUARANTINE))
        return {r["r"]: r["n"] for r in q.select(F.explode("reasons").alias("r")).groupBy("r").agg(F.count(F.lit(1)).alias("n")).collect()}

    def assert_exact(self):
        ev = self.committed()
        self.assertEqual(ev.count(), 48)
        self.assertEqual(ev.select("event_id").distinct().count(), 48)
        got = {r["event_id"]: r["payload_sha256"] for r in ev.select("event_id", "payload_sha256").collect()}
        expect = {r["event_id"]: r["sha"] for r in self.spark.createDataFrame([(v,) for v in self.values], "v string")
                  .select(F.get_json_object("v", "$.event_id").alias("event_id"),
                          F.sha2(F.to_json(F.from_json("v", kr.EVENT)["payload"]), 256).alias("sha")).collect()}
        diff = {k: (got.get(k), expect.get(k)) for k in set(got) | set(expect) if got.get(k) != expect.get(k)}
        self.assertEqual(diff, {}, "committed events lost, extra or modified")  # none lost, duplicated or modified

    def test_partitioning_dedup_collision_late_invalid(self):
        v = self.values
        tampered = json.loads(v[0]); tampered["payload"] = {**tampered["payload"], "sales": 999.0}
        tampered_b = json.loads(v[30]); tampered_b["payload"] = {**tampered_b["payload"], "sales": -1.0}
        missing = json.loads(v[1]); missing.pop("kind")
        self.put(v[0:16] + [v[3], v[3]])                         # in-batch duplicates
        self.put([x for i, x in enumerate(v[16:32]) if i != 2] + [v[5], "{not json", json.dumps(missing)])  # cross-batch dup
        self.put(v[32:48] + [v[18], json.dumps(tampered)])        # late (held back) + collision with batch 0
        self.put([v[1], v[2], v[30], json.dumps(tampered_b)])     # much older duplicates + in-batch collision on v[30]
        self.run_stream()
        self.assert_exact()
        ev = self.committed()
        self.assertEqual(self.spark.sql(f"DESCRIBE DETAIL delta.`{self.out / kr.EVENTS}`").first()["partitionColumns"], ["business_date"])
        orig = json.loads(v[0])
        self.assertEqual(ev.where(F.col("event_id") == orig["event_id"]).select("payload.sales").first()[0], orig["payload"]["sales"])
        b = self.batches()
        self.assertEqual([x["inserted"] for x in b], [16, 15, 17, 0])
        self.assertEqual(sum(x["duplicates_in_batch"] for x in b), 2)
        self.assertEqual(b[1]["already_committed"], 1)
        self.assertEqual(b[3]["already_committed"], 2)           # v[1], v[2] from batch 0; v[30] copies are a collision
        self.assertEqual(sum(x["late_arrivals"] for x in b), 1)
        # a record without "kind" also fails identity recomputation (EVENT_ID_MISMATCH)
        self.assertEqual(self.reasons(), {"MALFORMED_JSON": 1, "MISSING_FIELD": 1, "EVENT_ID_MISMATCH": 1, "EVENT_ID_COLLISION": 3})
        self.assertTrue(all(x["date_partitions_read"] <= 6 for x in b))
        # restart on the same checkpoint with no new input: nothing changes
        self.run_stream()
        self.assertEqual(len(self.batches()), 4)
        self.assert_exact()

    def test_failure_before_commit_then_recovery(self):
        v = self.values
        self.put(v[0:24])
        self.put(v[24:48])
        os.environ[kr.FAULT_ENV] = "before_commit:1"
        self.run_stream(expect_failure=True)
        self.assertEqual(self.committed().count(), 24)           # batch 1 wrote nothing
        os.environ.pop(kr.FAULT_ENV)
        self.run_stream()
        self.assert_exact()
        self.assertEqual([x["inserted"] for x in self.batches()], [24, 24])

    def test_failure_after_commit_before_checkpoint_and_state_repair(self):
        v = self.values
        self.put(v[0:24])
        self.put(v[24:48])
        os.environ[kr.FAULT_ENV] = "after_commit:1"
        self.run_stream(expect_failure=True)
        self.assertEqual(self.committed().count(), 48)           # events of batch 1 committed, checkpoint not advanced
        wm_before = {(r[0], r[1]): r[2] for r in self.spark.read.format("delta").load(str(self.out / kr.WATERMARK)).collect()}
        os.environ.pop(kr.FAULT_ENV)
        self.run_stream()                                        # batch 1 re-executed
        self.assert_exact()                                      # no duplicate after the replayed batch
        b = self.batches()
        self.assertEqual([x["batch_id"] for x in b], [0, 1])
        self.assertEqual(b[1]["already_committed"], 24)           # the re-executed batch found its own events
        wm = {(r[0], r[1]): r[2] for r in self.spark.read.format("delta").load(str(self.out / kr.WATERMARK)).collect()}
        self.assertTrue(all(wm[k] == "2024-03-06" for k in wm) and len(wm) == 4)   # auxiliary state repaired
        self.assertTrue(any(wm_before[k] < "2024-03-06" for k in wm_before))       # it was stale after the crash

    def test_empty_batch(self):
        handler = kr.make_batch_handler(self.spark, self.out, "test-v2", source_revision="rev-fixture")
        handler(self.spark.createDataFrame([], SOURCE), 0)
        b = self.batches()
        self.assertEqual((b[0]["input"], b[0]["inserted"], b[0]["rejected"]), (0, 0, 0))
        self.assertFalse((self.out / kr.EVENTS / "_delta_log").exists())

    def test_concurrent_consumer_rejected(self):
        first = kr.single_writer(self.out)
        try:
            with self.assertRaises(kr.ConcurrentConsumer):
                kr.single_writer(self.out)
        finally:
            first.close()
        kr.single_writer(self.out).close()                       # released lock: recovery is not blocked


if __name__ == "__main__":
    unittest.main()
