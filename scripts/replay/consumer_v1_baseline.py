"""FROZEN BASELINE — historical-replay consumer handler as committed in 89ddd72 (benchmark reference only).

Kept verbatim so the optimized consumer can be compared on identical inputs. Not used by the pipeline.
Known cost: at least five full reads of replay_events per micro-batch (already/fresh/late/MERGE/collision).
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window, functions as F

from pipelines.adapters import freshretailnet as frn
from pipelines.realdata import replay as rp
from pipelines.realdata.kafka_replay import BATCHES, EVENT, EVENTS, QUARANTINE, REQUIRED, _append


def make_batch_handler_v1(spark: SparkSession, out: Path, query_id: str):
    events_path, q_path, b_path = out / EVENTS, out / QUARANTINE, out / BATCHES

    def handle(batch: DataFrame, batch_id: int) -> None:
        t0 = time.perf_counter()
        raw = batch.select(F.col("value").cast("string").alias("raw_value"), "partition", "offset",
                           F.col("timestamp").alias("kafka_timestamp")).cache()
        # Spark 4 from_json (PERMISSIVE) yields an all-null struct, not null, for invalid JSON: detect it explicitly.
        parsed_ok = F.get_json_object("raw_value", "$").isNotNull()
        j = raw.withColumn("e", F.when(parsed_ok, F.from_json("raw_value", EVENT)))
        forbidden = F.array(*[F.when(F.get_json_object("raw_value", f"$.{f}").isNotNull()
                                     | F.get_json_object("raw_value", f"$.payload.{f}").isNotNull(), F.lit(f))
                              for f in sorted(rp.FORBIDDEN_FIELDS)])
        e = F.col("e")
        recomputed = F.sha2(F.concat_ws("|", e.dataset_identity, e.source_revision, e.source_split,
                                        e.store_id.cast("string"), e.product_id.cast("string"), e.business_date, e.kind), 256)
        reasons = F.array_compact(F.array(
            F.when(e.isNull(), F.lit("MALFORMED_JSON")),
            F.when(F.size(F.array_compact(forbidden)) > 0, F.lit("FABRICATED_TRANSACTIONAL_FIELD")),
            F.when(e.isNotNull() & F.exists(F.array(*[e[c].isNull() for c in REQUIRED]), lambda x: x), F.lit("MISSING_FIELD")),
            F.when(e.isNotNull() & ((e.envelope != rp.ENVELOPE) | (e.version != rp.ENVELOPE_VERSION)), F.lit("WRONG_ENVELOPE")),
            F.when(e.isNotNull() & (e.operation != rp.OPERATION), F.lit("NOT_A_HISTORICAL_READ")),
            F.when(e.isNotNull() & ~e.kind.isin(*rp.KINDS), F.lit("UNKNOWN_KIND")),
            F.when(e.isNotNull() & (e.source_split != "train"), F.lit("LOCKED_OR_UNKNOWN_SPLIT")),
            F.when(e.isNotNull() & (e.dataset_identity != frn.DATASET_IDENTITY), F.lit("FOREIGN_DATASET")),
            F.when(e.isNotNull() & (e.is_simulated != F.lit(False)), F.lit("SIMULATION_FLAG_MISMATCH")),
            F.when(e.isNotNull() & (recomputed != e.event_id), F.lit("EVENT_ID_MISMATCH"))))
        checked = j.withColumn("reasons", reasons).cache()
        bad = checked.where(F.size("reasons") > 0)
        good = (checked.where(F.size("reasons") == 0)
                .select("e.*", "partition", "offset", "kafka_timestamp")
                .withColumn("payload_sha256", F.sha2(F.to_json("payload"), 256)))
        # in-batch duplicates: keep the first delivery; same id with different content is a collision
        w = Window.partitionBy("event_id").orderBy("partition", "offset")
        ranked = good.withColumn("rk", F.row_number().over(w)).withColumn(
            "digests", F.size(F.collect_set("payload_sha256").over(Window.partitionBy("event_id"))))
        collide_batch = ranked.where("digests > 1")
        first = ranked.where("digests = 1 AND rk = 1").drop("rk", "digests")
        dup_in_batch = ranked.where("digests = 1 AND rk > 1").count()
        has_table = (events_path / "_delta_log").is_dir()
        if has_table:
            target = spark.read.format("delta").load(str(events_path)).select(
                "event_id", F.col("payload_sha256").alias("t_sha"))
            joined = first.join(target, "event_id", "left")
            collide_prev = joined.where("t_sha IS NOT NULL AND t_sha <> payload_sha256").drop("t_sha")
            already = joined.where("t_sha IS NOT NULL AND t_sha = payload_sha256").count()
            fresh = joined.where("t_sha IS NULL").drop("t_sha")
            seen = (spark.read.format("delta").load(str(events_path)).groupBy("store_id", "product_id")
                    .agg(F.max("business_date").alias("seen_max")))
            fresh = fresh.join(seen, ["store_id", "product_id"], "left").withColumn(
                "late_arrival", F.coalesce(F.col("business_date") < F.col("seen_max"), F.lit(False))).drop("seen_max")
        else:
            collide_prev = first.limit(0)
            already = 0
            fresh = first.withColumn("late_arrival", F.lit(False))
        fresh = (fresh.withColumn("event_time", F.to_timestamp("business_date"))
                 .withColumn("processing_time", F.current_timestamp()).withColumn("consumer_batch_id", F.lit(batch_id)))
        fresh = fresh.cache()
        # Count everything derived from `fresh` BEFORE writing: the write invalidates cached plans that read
        # replay_events, and a recomputation after the MERGE no longer sees these events as new.
        to_insert = fresh.count()
        late = fresh.where("late_arrival").count()
        if not has_table:
            fresh.write.format("delta").mode("append").option("txnAppId", f"{query_id}-events") \
                .option("txnVersion", batch_id).save(str(events_path))
        elif to_insert:
            # Insert-only MERGE on event_id, run on the micro-batch's own session: foreachBatch DataFrames are bound
            # to a cloned session, so a temp view registered there is invisible to the outer session
            # (UnresolvedRelation). The qualified image has the Delta JVM jars but no `delta` Python package, so the
            # Python DeltaTable API is not used (ModuleNotFoundError from batch 1 onward, replay A500 2026-12-10).
            batch_session = fresh.sparkSession
            view = f"stokora_replay_fresh_{batch_id}"
            fresh.createOrReplaceTempView(view)
            try:
                batch_session.sql(f"MERGE INTO delta.`{events_path}` t USING {view} s "
                                  "ON t.event_id = s.event_id WHEN NOT MATCHED THEN INSERT *")
            finally:
                batch_session.catalog.dropTempView(view)
        quarantine = (bad.select("raw_value", "partition", "offset", "kafka_timestamp", "reasons")
                      .unionByName(collide_batch.select(F.to_json(F.struct("event_id", "payload")).alias("raw_value"),
                                                        "partition", "offset", "kafka_timestamp",
                                                        F.array(F.lit("EVENT_ID_COLLISION")).alias("reasons")))
                      .unionByName(collide_prev.select(F.to_json(F.struct("event_id", "payload")).alias("raw_value"),
                                                       "partition", "offset", "kafka_timestamp",
                                                       F.array(F.lit("EVENT_ID_COLLISION")).alias("reasons")))
                      .withColumn("consumer_batch_id", F.lit(batch_id)).withColumn("quarantined_at", F.current_timestamp()))
        rejected = quarantine.count()
        if rejected:
            _append(quarantine, q_path, f"{query_id}-quarantine", batch_id)
        offs = raw.groupBy("partition").agg(F.min("offset").alias("lo"), F.max("offset").alias("hi")).collect()
        n_in = raw.count()
        row = [(batch_id, n_in, int(to_insert), int(rejected), int(dup_in_batch), int(already), int(late),
                json.dumps({int(r["partition"]): [int(r["lo"]), int(r["hi"])] for r in offs}, sort_keys=True),
                round(time.perf_counter() - t0, 3))]
        schema = "batch_id long, input long, inserted long, rejected long, duplicates_in_batch long, " \
                 "already_committed long, late_arrivals long, offsets string, seconds double"
        _append(spark.createDataFrame(row, schema).withColumn("processed_at", F.current_timestamp()),
                b_path, f"{query_id}-batches", batch_id)
        for df in (raw, checked, fresh):
            df.unpersist()

    return handle
