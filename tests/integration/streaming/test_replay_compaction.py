"""Partition-scoped compaction of replay_events keeps the v2 consumer exact (qualified Spark image, no Kafka).

SYNTHETIC fixture shaped like the FreshRetailNet-LT replay contract (same invented series as the v2 recovery test).
The real handler runs through a file stream (one file = one micro-batch). Covered: exact row preservation, one file per
compacted partition, SetTransaction (idempotent append) state preserved, then — after compaction, on the same checkpoint
(consumer restart) — new events, late events, duplicates of compacted (older) partitions and of current partitions,
an id collision with a compacted original, invalid records, a replayed batch id, and compaction running concurrently
with the consumer. Broker interruption is exercised by the live Kafka harness, not here.
"""

import datetime as dt
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest

from pyspark.sql import functions as F, types as T

from pipelines.batch.frn_real import spark_session
from pipelines.realdata import kafka_replay as kr
from pipelines.realdata import replay_maintenance as rm

SOURCE = T.StructType([T.StructField("value", T.StringType()), T.StructField("partition", T.IntegerType()),
                       T.StructField("offset", T.LongType()), T.StructField("timestamp", T.TimestampType())])


class ReplayCompactionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session("stokora-test-replay-compaction", driver_memory="1g", partitions=2, append_only=False)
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
        cls.values = [r["value"] for r in kr.build_events(cls.spark.createDataFrame(rows, schema)).orderBy("sequence").collect()]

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
        self.tmp.cleanup()

    def put(self, values):
        now = dt.datetime(2026, 12, 11).isoformat()
        f = self.src / f"b{self.n:03d}.json"
        f.write_text("\n".join(json.dumps({"value": v, "partition": 0, "offset": 1000 * self.n + i, "timestamp": now})
                               for i, v in enumerate(values)) + "\n", encoding="utf-8")
        stamp = 1_700_000_000 + 10 * self.n
        os.utime(f, (stamp, stamp))
        self.n += 1

    def run_stream(self):
        stream = self.spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(self.src))
        q = (stream.writeStream.foreachBatch(kr.make_batch_handler(self.spark, self.out, "test-cmp", source_revision="rev-fixture"))
             .option("checkpointLocation", str(self.out / "_checkpoint")).trigger(availableNow=True).start())
        q.awaitTermination()
        self.assertIsNone(q.exception())

    @property
    def events(self):
        return self.out / kr.EVENTS

    def batches(self):
        return [r.asDict() for r in self.spark.read.format("delta").load(str(self.out / kr.BATCHES)).orderBy("batch_id").collect()]

    def reasons(self):
        q = self.spark.read.format("delta").load(str(self.out / kr.QUARANTINE))
        return {r["r"]: r["n"] for r in q.select(F.explode("reasons").alias("r")).groupBy("r").agg(F.count(F.lit(1)).alias("n")).collect()}

    def assert_exact(self, exclude=()):
        expected = [x for x in self.values if x not in exclude]
        expected_ids = len(expected)
        ev = self.spark.read.format("delta").load(str(self.events))
        self.assertEqual(ev.count(), expected_ids)
        self.assertEqual(ev.select("event_id").distinct().count(), expected_ids)
        got = {r["event_id"]: r["payload_sha256"] for r in ev.select("event_id", "payload_sha256").collect()}
        expect = {r["event_id"]: r["sha"] for r in self.spark.createDataFrame([(v,) for v in expected], "v string")
                  .select(F.get_json_object("v", "$.event_id").alias("event_id"),
                          F.sha2(F.to_json(F.from_json("v", kr.EVENT)["payload"]), 256).alias("sha")).collect()}
        self.assertEqual({k for k in set(got) | set(expect) if got.get(k) != expect.get(k)}, set())

    def test_compaction_then_streaming_regression(self):
        v = self.values
        held = v[18]
        # 3 batches that each touch every date partition (events are date-major) -> 3 files per partition
        for i in range(3):
            self.put([x for k, x in enumerate(v) if k % 3 == i and x != held])
        self.run_stream()
        self.assert_exact(exclude=(held,))
        before_v = rm.current_version(self.spark, self.events)
        lay_before = rm.layout(self.spark, self.events)
        txn_before = rm.set_transactions(self.spark, self.events)
        self.assertGreater(lay_before["files_per_partition_percentiles_0_50_90_100"][-1], 1)
        self.assertIn("test-cmp-events", txn_before)

        res = rm.compact(self.spark, self.events, min_files=2, partitions_per_commit=2)
        after_v = rm.current_version(self.spark, self.events)
        self.assertGreater(after_v, before_v)
        self.assertGreater(res["numFilesRemoved"], res["numFilesAdded"])
        lay_after = rm.layout(self.spark, self.events)
        self.assertEqual(lay_after["files_per_partition_percentiles_0_50_90_100"][-1], 1)
        self.assertEqual(lay_after["partitions"], lay_before["partitions"])
        self.assertEqual(lay_after["physical_parquet_files"], lay_before["physical_parquet_files"] + res["numFilesAdded"])  # no vacuum
        check = rm.verify(self.spark, self.events, before_v, after_v)
        self.assertTrue(check["identical"], check)
        self.assertEqual(rm.set_transactions(self.spark, self.events), txn_before)
        ops = [r["operation"] for r in self.spark.sql(f"DESCRIBE HISTORY delta.`{self.events}`").collect()]
        self.assertIn("OPTIMIZE", ops)
        self.assertEqual(self.spark.read.format("delta").option("versionAsOf", before_v).load(str(self.events)).count(), 47)  # time travel intact
        # the batch-date lookup still prunes partitions on the compacted layout
        plan = (self.spark.read.format("delta").load(str(self.events)).where(F.col("business_date").isin(["2024-03-02"]))
                ._jdf.queryExecution().executedPlan().toString())
        self.assertIn("PartitionFilters", plan)

        # after compaction, same checkpoint (consumer restart): late + duplicates (compacted/older partition and current
        # partition) + collision with a compacted original + invalid records
        tampered = json.loads(v[0]); tampered["payload"] = {**tampered["payload"], "sales": 999.0}
        self.put([held, v[3], v[45], json.dumps(tampered), "{not json"])
        self.run_stream()
        self.assert_exact()
        b = self.batches()[-1]
        self.assertEqual((b["inserted"], b["already_committed"], b["late_arrivals"]), (1, 2, 1))
        self.assertEqual(self.reasons(), {"MALFORMED_JSON": 1, "EVENT_ID_COLLISION": 1})
        orig = json.loads(v[0])
        ev = self.spark.read.format("delta").load(str(self.events))
        self.assertEqual(ev.where(F.col("event_id") == orig["event_id"]).select("payload.sales").first()[0], orig["payload"]["sales"])

        # a batch id already committed is skipped by Delta (idempotent append survives compaction)
        last_batch = max(x["batch_id"] for x in self.batches())
        v0 = rm.current_version(self.spark, self.events)
        ev.limit(1).write.format("delta").mode("append").partitionBy("business_date") \
            .option("txnAppId", "test-cmp-events").option("txnVersion", last_batch).save(str(self.events))
        self.assertEqual(rm.current_version(self.spark, self.events), v0)
        self.assert_exact()

        # compaction concurrent with the consumer: a duplicate-only batch while partitions are rewritten
        self.put(v[10:20])
        err = []

        def maintain():
            try:
                rm.compact(self.spark, self.events, min_files=2, partitions_per_commit=1)
            except Exception as exc:  # recorded and asserted below
                err.append(exc)
        t = threading.Thread(target=maintain)
        t.start()
        self.run_stream()
        t.join()
        self.assertEqual(err, [])
        self.assert_exact()
        self.assertEqual(self.batches()[-1]["already_committed"], 10)
        self.assertLessEqual(rm.layout(self.spark, self.events)["files_per_partition_percentiles_0_50_90_100"][-1], 2)

    def test_operational_maintain_lock_report_and_concurrent_consumer(self):
        v = self.values
        for i in range(3):
            self.put([x for k, x in enumerate(v[:36]) if k % 3 == i])
        self.run_stream()
        # a second maintenance run on the same table is refused while the lock is held
        held = rm.maintenance_lock(self.events)
        with self.assertRaises(rm.MaintenanceRunning):
            rm.maintain(self.spark, self.events, report_dir=self.out / "_maintenance")
        held.close()
        # maintenance beside a live consumer appending new events: originals exact, appends accounted for
        self.put(v[36:])
        result, err = {}, []

        def run():
            try:
                result.update(rm.maintain(self.spark, self.events, min_files=2, partitions_per_commit=1,
                                          report_dir=self.out / "_maintenance"))
            except Exception as exc:  # surfaced through err
                err.append(repr(exc))
        t = threading.Thread(target=run)
        t.start()
        self.run_stream()
        t.join()
        self.assertEqual(err, [])
        self.assertEqual(result["status"], "PASS", result.get("verify"))
        self.assertTrue(result["set_transactions_preserved"])
        self.assertGreater(result["commits"], 0)
        self.assertEqual(result["vacuum"], "not executed (replaced files kept for time travel and readers)")
        reports = sorted((self.out / "_maintenance").glob("*.json"))
        self.assertEqual(len(reports), 1)
        self.assertEqual(json.loads(reports[0].read_text())["status"], "PASS")
        self.assert_exact()
        # idempotent: a later run on the compacted table finds little or nothing to do and stays exact
        again = rm.maintain(self.spark, self.events, min_files=2)
        self.assertEqual(again["status"], "PASS")
        self.assert_exact()

    def test_min_files_guard_and_noop(self):
        self.put(self.values[0:24])
        self.run_stream()
        with self.assertRaises(ValueError):
            rm.compact(self.spark, self.events, min_files=1)
        rm.compact(self.spark, self.events, min_files=2)
        v = rm.current_version(self.spark, self.events)
        res = rm.compact(self.spark, self.events, min_files=2)      # nothing left to compact: no new version
        self.assertEqual((res["candidate_partitions"], res["commits"]), (0, 0))
        self.assertEqual(rm.current_version(self.spark, self.events), v)


if __name__ == "__main__":
    unittest.main()
