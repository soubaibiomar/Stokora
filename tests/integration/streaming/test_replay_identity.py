"""Duplicate/collision guarantees of the v2 replay consumer and meaning of the ordering metrics (qualified Spark image).

SYNTHETIC fixture shaped like the FreshRetailNet-LT replay contract (invented series, revision "rev-fixture"). Proves
that an existing event cannot evade duplicate or collision detection by altering an identity/routing field:
- stale id with a modified business_date            -> EVENT_ID_MISMATCH (quarantine)
- recomputed id with a non-canonical date            -> INVALID_BUSINESS_DATE (formerly accepted as a second event)
- recomputed id with an impossible date              -> INVALID_BUSINESS_DATE
- recomputed id with another source revision         -> UNEXPECTED_SOURCE_REVISION (formerly a second event)
- same id, modified payload (old compacted partition and current partition) -> EVENT_ID_COLLISION, original kept
- old and current duplicates after compaction, late arrival, restart on the same checkpoint -> absorbed / flagged
Ordering: cross-series interleaving inside a Kafka partition is informational; a same-series inversion is a violation.
"""

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

from pyspark.sql import functions as F, types as T

from pipelines.batch.frn_real import spark_session
from pipelines.realdata import kafka_replay as kr
from pipelines.realdata import replay_maintenance as rm

SOURCE = T.StructType([T.StructField("value", T.StringType()), T.StructField("partition", T.IntegerType()),
                       T.StructField("offset", T.LongType()), T.StructField("timestamp", T.TimestampType())])
REV = "rev-fixture"


def reid(e: dict) -> dict:
    """Recompute a self-consistent event_id exactly as the consumer does (attacker-controlled identity fields)."""
    e = dict(e)
    e["event_id"] = hashlib.sha256("|".join([e["dataset_identity"], e["source_revision"], e["source_split"], str(e["store_id"]),
                                             str(e["product_id"]), e["business_date"], e["kind"]]).encode()).hexdigest()
    return e


class ReplayIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spark = spark_session("stokora-test-replay-identity", driver_memory="1g", partitions=2, append_only=False)
        rows = []
        for store, product in ((1, 10), (2, 11)):
            for d in range(5):
                rows.append(("freshretailnet_lt", REV, "train", store, product, dt.date(2024, 3, 1 + d), False,
                             float(d + store), "normalized_sales_index", "observed_positive", [0] * 24, 0, "uncensored"))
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
        os.utime(f, (1_700_000_000 + 10 * self.n,) * 2)
        self.n += 1

    def run_stream(self):
        stream = self.spark.readStream.schema(SOURCE).option("maxFilesPerTrigger", 1).json(str(self.src))
        q = (stream.writeStream.foreachBatch(kr.make_batch_handler(self.spark, self.out, "test-id", source_revision=REV))
             .option("checkpointLocation", str(self.out / "_checkpoint")).trigger(availableNow=True).start())
        q.awaitTermination()
        self.assertIsNone(q.exception())

    def committed(self):
        ev = self.spark.read.format("delta").load(str(self.out / kr.EVENTS))
        return {r["event_id"]: r["payload_sha256"] for r in ev.select("event_id", "payload_sha256").collect()}, ev.count()

    def last_batch(self):
        return self.spark.read.format("delta").load(str(self.out / kr.BATCHES)).orderBy(F.desc("batch_id")).first().asDict()

    def reasons(self):
        q = self.spark.read.format("delta").load(str(self.out / kr.QUARANTINE))
        return {r["r"]: r["n"] for r in q.select(F.explode("reasons").alias("r")).groupBy("r").agg(F.count(F.lit(1)).alias("n")).collect()}

    def test_identity_fields_cannot_evade_duplicate_or_collision_detection(self):
        v = self.values
        held = v[1]  # oldest date, delivered after later dates of its series -> late arrival
        self.put([x for x in v[:10] if x != held])
        self.put([x for x in v[10:] if x != held])
        self.run_stream()
        baseline, n0 = self.committed()
        self.assertEqual(n0, len(v) - 1)
        rm.compact(self.spark, self.out / kr.EVENTS, min_files=2, partitions_per_commit=4)  # older partitions compacted

        old = json.loads(v[0])        # oldest date, compacted partition
        cur = json.loads(v[-3])       # a current-date event
        stale_date = dict(old, business_date="2024-03-09")                         # date moved, id not recomputed
        noncanon = reid(dict(old, business_date="2024-3-1"))                       # same day, non-canonical spelling
        impossible = reid(dict(old, business_date="2024-02-30"))
        other_rev = reid(dict(old, source_revision="rev-other"))
        # restart on the same checkpoint: old + current duplicates, late event, identity tampering
        self.put([v[0], v[-3], held] + [json.dumps(x) for x in (stale_date, noncanon, impossible, other_rev)])
        self.run_stream()
        after, n1 = self.committed()
        self.assertEqual(n1, len(v), "only the late held event is new")
        self.assertEqual({k: after[k] for k in baseline}, baseline, "no committed original modified")
        b = self.last_batch()
        self.assertEqual((b["inserted"], b["already_committed"], b["late_arrivals"]), (1, 2, 1))
        self.assertEqual(self.reasons(), {"EVENT_ID_MISMATCH": 1, "INVALID_BUSINESS_DATE": 2, "UNEXPECTED_SOURCE_REVISION": 1})
        # same id, modified payload, against a compacted (old) and a current original
        coll_old = dict(old, payload={**old["payload"], "sales": 999.0})
        coll_cur = dict(cur, payload={**cur["payload"], "sales": 888.0})
        self.put([json.dumps(coll_old), json.dumps(coll_cur)])
        self.run_stream()
        self.assertEqual(self.committed()[0], after, "collisions never overwrite the original")
        self.assertEqual(self.reasons()["EVENT_ID_COLLISION"], 2)
        self.assertEqual(self.last_batch()["inserted"], 0)
        parts = sorted(r[0] for r in self.spark.read.format("delta").load(str(self.out / kr.EVENTS)).select("business_date").distinct().collect())
        self.assertEqual(parts, [f"2024-03-0{d}" for d in range(1, 6)], "no partition created from an invalid date")

        # replaying everything once more after compaction: all absorbed, nothing inserted
        self.put(list(v))
        self.run_stream()
        b = self.last_batch()
        self.assertEqual((b["inserted"], b["already_committed"]), (0, len(v)))
        self.assertEqual(self.committed()[1], len(v))

    def test_ordering_metrics_distinguish_interleaving_from_violation(self):
        cols = "store_id long, product_id long, sequence long, partition int, offset long"
        # partition 0: two series interleaved out of global order, each series in order -> informational only
        ok = self.spark.createDataFrame([(1, 10, 1, 0, 0), (2, 11, 4, 0, 1), (1, 10, 2, 0, 2), (2, 11, 5, 0, 3), (1, 10, 3, 0, 4)], cols)
        m = kr.ordering_metrics(ok)
        self.assertEqual(m["per_series_order_violations"], 0)
        self.assertEqual(m["partition_sequence_inversions_informational"], {"total": 2, "cross_series": 2, "same_series": 0})
        # a same-series inversion is a real violation, counted by both views
        bad = self.spark.createDataFrame([(1, 10, 2, 0, 0), (1, 10, 1, 0, 1), (2, 11, 3, 0, 2)], cols)
        m = kr.ordering_metrics(bad)
        self.assertEqual(m["per_series_order_violations"], 1)
        self.assertEqual(m["partition_sequence_inversions_informational"]["same_series"], 1)


if __name__ == "__main__":
    unittest.main()
