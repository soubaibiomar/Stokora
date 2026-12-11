"""FreshRetailNet-LT historical replay through Kafka (speed layer) on the cleared real-data runtime.

This is a *historical replay*, not change data capture: validated Silver observations of the train split are
re-emitted as `historical_observation` v1 envelopes (pipelines.realdata.replay) with operation "r". No
PostgreSQL/Debezium change event, order, receipt, price, amount or stock level is produced.

Producer : Silver (train) -> 2 events per observation (daily sales, hourly availability), deterministic
           event_id (same formula as replay._event_id) and global sequence (business_date, store, product,
           kind). Keyed by series, written per series in sequence order with an idempotent producer (acks=all).
Consumer : Structured Streaming, earliest offsets, maxOffsetsPerTrigger (backpressure), availableNow trigger,
           durable checkpoint. foreachBatch validates every record, quarantines invalid ones with reason codes,
           drops in-batch duplicates, rejects id collisions (same id, different content), and MERGEs on event_id
           (insert-only), so restarts, re-delivery and re-publication never create a second business record.
           Audit appends use Delta idempotent writes keyed by the batch id.
Semantics: event time = business_date; processing time = commit timestamp; Kafka append time kept.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession, Window, functions as F, types as T

from pipelines.adapters import freshretailnet as frn
from pipelines.batch import import_freshretailnet as imp
from pipelines.realdata import replay as rp

# One topic per qualified workload so reconciliations never mix workloads (default: workload A topic).
TOPIC = os.environ.get("STOKORA_REPLAY_TOPIC", "stokora.frn.historical.replay.v1")
if not TOPIC.startswith("stokora.frn.historical.replay.v1"):
    raise ValueError("replay topic outside the historical replay namespace")
GROUP_PREFIX = "stokora-frn-replay"
EVENTS, QUARANTINE, BATCHES = "replay_events", "replay_quarantine", "replay_batches"
KIND_INDEX = {k: i for i, k in enumerate(rp.KINDS)}

PAYLOAD = T.StructType([
    T.StructField("sales", T.DoubleType()), T.StructField("sales_unit", T.StringType()),
    T.StructField("sales_state", T.StringType()), T.StructField("hours_stock_status", T.ArrayType(T.IntegerType())),
    T.StructField("stockout_hours_business", T.IntegerType()), T.StructField("censoring_class", T.StringType())])
EVENT = T.StructType([
    T.StructField("envelope", T.StringType()), T.StructField("version", T.IntegerType()),
    T.StructField("operation", T.StringType()), T.StructField("dataset_identity", T.StringType()),
    T.StructField("source_revision", T.StringType()), T.StructField("source_split", T.StringType()),
    T.StructField("store_id", T.LongType()), T.StructField("product_id", T.LongType()),
    T.StructField("business_date", T.StringType()), T.StructField("is_simulated", T.BooleanType()),
    T.StructField("kind", T.StringType()), T.StructField("payload", PAYLOAD),
    T.StructField("event_id", T.StringType()), T.StructField("sequence", T.LongType())])
REQUIRED = [f.name for f in EVENT.fields]


def client_options(path: Path) -> dict:
    """Kafka client properties file -> Spark 'kafka.*' options (values never logged)."""
    opts = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            key, value = line.split("=", 1)
            opts["kafka." + key.strip()] = value.strip()
    opts["kafka.bootstrap.servers"] = "kafka:9092"
    return opts


def event_id_expr(kind_col) -> F.Column:
    return F.sha2(F.concat_ws("|", F.col("dataset_identity"), F.col("source_revision"), F.col("source_split"),
                              F.col("store_id").cast("string"), F.col("product_id").cast("string"),
                              F.col("business_date"), kind_col), 256)


def build_events(silver: DataFrame) -> DataFrame:
    base = silver.where(F.col("source_split") == "train").select(
        "dataset_identity", "source_revision", "source_split", F.col("store_id").cast("long"),
        F.col("product_id").cast("long"), F.date_format("business_date", "yyyy-MM-dd").alias("business_date"),
        "is_simulated", "sales_normalized", "sales_unit", "sales_state", "hourly_stockout_flag",
        "stockout_hours_business", "censoring_class")
    null = F.lit(None)
    sales = base.select("*", F.lit(rp.KIND_SALES).alias("kind"), F.struct(
        F.col("sales_normalized").cast("double").alias("sales"), F.col("sales_unit"), F.col("sales_state"),
        null.cast("array<int>").alias("hours_stock_status"), null.cast("int").alias("stockout_hours_business"),
        null.cast("string").alias("censoring_class")).alias("payload"))
    avail = base.select("*", F.lit(rp.KIND_AVAILABILITY).alias("kind"), F.struct(
        null.cast("double").alias("sales"), null.cast("string").alias("sales_unit"), null.cast("string").alias("sales_state"),
        F.col("hourly_stockout_flag").cast("array<int>").alias("hours_stock_status"),
        F.col("stockout_hours_business").cast("int").alias("stockout_hours_business"),
        F.col("censoring_class")).alias("payload"))
    ev = sales.unionByName(avail).withColumn("event_id", event_id_expr(F.col("kind")))
    ev = ev.withColumn("kind_idx", F.when(F.col("kind") == rp.KIND_SALES, 0).otherwise(1))
    # Global sequence over (business_date, store, product, kind) computed distributively: a per-date offset (prefix sum
    # of the per-date counts, at most a few hundred rows) plus the row number within the date. Identical to an
    # unpartitioned row_number, which would sort every event in one task (about 15.7M rows for the full workload).
    counts = ev.groupBy("business_date").agg(F.count(F.lit(1)).alias("n"))
    offsets = counts.withColumn("date_offset", (F.sum("n").over(Window.orderBy("business_date")) - F.col("n"))).drop("n")
    within = Window.partitionBy("business_date").orderBy("store_id", "product_id", "kind_idx")
    ev = (ev.join(F.broadcast(offsets), "business_date")
          .withColumn("sequence", (F.col("date_offset") + F.row_number().over(within)).cast("long"))
          .drop("date_offset", "kind_idx"))
    value = F.to_json(F.struct(F.lit(rp.ENVELOPE).alias("envelope"), F.lit(rp.ENVELOPE_VERSION).alias("version"),
                               F.lit(rp.OPERATION).alias("operation"), "dataset_identity", "source_revision",
                               "source_split", "store_id", "product_id", "business_date", "is_simulated", "kind",
                               "payload", "event_id", "sequence"))
    return ev.select(F.concat_ws("|", F.col("store_id").cast("string"), F.col("product_id").cast("string")).alias("key"),
                     value.alias("value"), "event_id", "sequence", "store_id", "product_id", "business_date", "kind")


def publish(spark: SparkSession, silver_path: Path, opts: dict, *, partitions: int = 4, max_sequence: int | None = None) -> dict:
    """Publish the replay events (optionally only sequence <= max_sequence: a bounded re-publication subset)."""
    t0 = time.perf_counter()
    events = build_events(spark.read.format("delta").load(str(silver_path)))
    if max_sequence is not None:
        events = events.where(F.col("sequence") <= max_sequence)
    events = events.cache()
    n = events.count()
    (events.repartition(partitions, "key").sortWithinPartitions("sequence").select("key", "value")
        .write.format("kafka").options(**opts).option("topic", TOPIC)
        .option("kafka.acks", "all").option("kafka.enable.idempotence", "true")
        .option("kafka.max.in.flight.requests.per.connection", "5").option("kafka.retries", "5")
        .option("kafka.delivery.timeout.ms", "120000").option("kafka.linger.ms", "20").save())
    seconds = time.perf_counter() - t0
    stats = events.agg(F.countDistinct("event_id").alias("ids"), F.max("sequence").alias("max_seq")).first()
    events.unpersist()
    return {"published": n, "distinct_event_ids": int(stats["ids"]), "max_sequence": int(stats["max_seq"]),
            "seconds": round(seconds, 3), "events_per_second": round(n / seconds, 1)}


def _append(df: DataFrame, path: Path, app_id: str, batch_id: int) -> None:
    df.write.format("delta").mode("append").option("txnAppId", app_id).option("txnVersion", batch_id).save(str(path))


WATERMARK = "replay_series_watermark"
FAULT_ENV = "STOKORA_REPLAY_FAULT"  # test-only failure injection: "<stage>:<batch_id>", inert when unset


def _fault(stage: str, batch_id: int) -> None:
    """Deterministic failure injection for recovery tests (never set in production runs)."""
    if os.environ.get(FAULT_ENV) == f"{stage}:{batch_id}":
        raise RuntimeError(f"injected replay fault at {stage} of batch {batch_id}")


def _validated(raw: DataFrame, source_revision: str = frn.PINNED_REVISION) -> DataFrame:
    """Parse and classify every record; `reasons` empty means structurally valid.

    Identity guarantee: the event_id is recomputed from (dataset, revision, split, store, product, business_date, kind)
    and must match. Two identity fields are free-form strings and are pinned so that the same business record can
    never be re-sent under a second, equally self-consistent id (which would evade duplicate and collision detection):
    business_date must be a canonical, real calendar date (yyyy-MM-dd) and source_revision must be the replayed
    dataset revision."""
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
        F.when(e.isNotNull() & e.business_date.isNotNull()
               & (F.coalesce(F.date_format(F.try_to_timestamp(e.business_date, F.lit("yyyy-MM-dd")), "yyyy-MM-dd"),
                             F.lit("")) != e.business_date), F.lit("INVALID_BUSINESS_DATE")),
        F.when(e.isNotNull() & (e.source_revision != F.lit(source_revision)), F.lit("UNEXPECTED_SOURCE_REVISION")),
        # the id hashes business_date: a valid id therefore pins the event to exactly one date partition
        F.when(e.isNotNull() & (recomputed != e.event_id), F.lit("EVENT_ID_MISMATCH"))))
    return j.withColumn("reasons", reasons)


def make_batch_handler(spark: SparkSession, out: Path, query_id: str, *, source_revision: str = frn.PINNED_REVISION):
    """Optimized consumer (v2). Per micro-batch, replay_events is read once, restricted to the batch's business_date
    partitions and to (event_id, payload_sha256): partition- and column-pruned, so the cost follows the dates in the
    batch, not the size of the table. Exactness is kept because a valid event_id hashes its business_date
    (EVENT_ID_MISMATCH otherwise): any duplicate or colliding event lives in the same date partition as its original.

    Writes, in order: fresh events (idempotent append, txnAppId/txnVersion = batch id), quarantine (idempotent append),
    series watermark (monotone max, recomputed from every valid event so a retried batch repairs it), batch metrics
    (idempotent append). A batch re-executed after a crash finds its own committed events in the lookup and inserts
    nothing; Structured Streaming advances the checkpoint only after this function returns.
    """
    events_path, q_path, b_path, w_path = out / EVENTS, out / QUARANTINE, out / BATCHES, out / WATERMARK

    def handle(batch: DataFrame, batch_id: int) -> None:
        t0 = time.perf_counter()
        session = batch.sparkSession
        raw = batch.select(F.col("value").cast("string").alias("raw_value"), "partition", "offset",
                           F.col("timestamp").alias("kafka_timestamp")).cache()
        checked = _validated(raw, source_revision).cache()
        good = (checked.where(F.size("reasons") == 0)
                .select("e.*", "partition", "offset", "kafka_timestamp")
                .withColumn("payload_sha256", F.sha2(F.to_json("payload"), 256)))
        # in-batch: keep the first delivery of an id; one id with several contents is a collision (all copies rejected)
        ranked = (good.withColumn("rk", F.row_number().over(Window.partitionBy("event_id").orderBy("partition", "offset")))
                  .withColumn("digests", F.size(F.collect_set("payload_sha256").over(Window.partitionBy("event_id")))))
        first = ranked.where("digests = 1 AND rk = 1").drop("rk", "digests")
        dates = sorted({r[0] for r in first.select("business_date").distinct().collect()})
        has_table = (events_path / "_delta_log").is_dir()
        if has_table and dates:
            existing = (session.read.format("delta").load(str(events_path))
                        .where(F.col("business_date").isin(dates))
                        .select("event_id", F.col("payload_sha256").alias("t_sha")))
            joined = first.join(existing, "event_id", "left")
        else:
            joined = first.withColumn("t_sha", F.lit(None).cast("string"))
        if (w_path / "_delta_log").is_dir():
            wm = session.read.format("delta").load(str(w_path)).select("store_id", "product_id", "max_business_date")
            joined = joined.join(wm, ["store_id", "product_id"], "left")
        else:
            joined = joined.withColumn("max_business_date", F.lit(None).cast("string"))
        joined = (joined.withColumn("state", F.when(F.col("t_sha").isNull(), "fresh")
                                    .when(F.col("t_sha") == F.col("payload_sha256"), "already").otherwise("collision"))
                  .withColumn("late_arrival", F.coalesce(F.col("business_date") < F.col("max_business_date"), F.lit(False)))
                  .cache())
        # one aggregate action for every counter, computed before any write (writes invalidate cached plans)
        c = joined.groupBy().agg(
            F.sum(F.when(F.col("state") == "fresh", 1).otherwise(0)).alias("fresh"),
            F.sum(F.when(F.col("state") == "already", 1).otherwise(0)).alias("already"),
            F.sum(F.when(F.col("state") == "collision", 1).otherwise(0)).alias("collision"),
            F.sum(F.when((F.col("state") == "fresh") & F.col("late_arrival"), 1).otherwise(0)).alias("late")).first()
        q = checked.groupBy().agg(F.sum(F.when(F.size("reasons") > 0, 1).otherwise(0)).alias("bad"),
                                  F.count(F.lit(1)).alias("n")).first()
        dup = ranked.groupBy().agg(F.sum(F.when((F.col("digests") == 1) & (F.col("rk") > 1), 1).otherwise(0)).alias("d"),
                                   F.sum(F.when(F.col("digests") > 1, 1).otherwise(0)).alias("cb")).first()
        to_insert, already, coll_prev, late = (int(c["fresh"] or 0), int(c["already"] or 0),
                                               int(c["collision"] or 0), int(c["late"] or 0))
        n_in, bad, dup_in_batch, coll_batch = int(q["n"] or 0), int(q["bad"] or 0), int(dup["d"] or 0), int(dup["cb"] or 0)
        _fault("before_commit", batch_id)
        if to_insert:
            fresh = (joined.where(F.col("state") == "fresh")
                     .drop("t_sha", "max_business_date", "state")
                     .withColumn("event_time", F.to_timestamp("business_date"))
                     .withColumn("processing_time", F.current_timestamp())
                     .withColumn("consumer_batch_id", F.lit(batch_id)))
            # one file per touched date partition per batch (bounded small-file growth)
            (fresh.repartition("business_date").write.format("delta").mode("append").partitionBy("business_date")
             .option("txnAppId", f"{query_id}-events").option("txnVersion", batch_id).save(str(events_path)))
        rejected = bad + coll_batch + coll_prev
        if rejected:
            collide = (ranked.where("digests > 1").select("event_id", "payload", "partition", "offset", "kafka_timestamp")
                       .unionByName(joined.where(F.col("state") == "collision")
                                    .select("event_id", "payload", "partition", "offset", "kafka_timestamp")))
            quarantine = (checked.where(F.size("reasons") > 0)
                          .select("raw_value", "partition", "offset", "kafka_timestamp", "reasons")
                          .unionByName(collide.select(F.to_json(F.struct("event_id", "payload")).alias("raw_value"),
                                                      "partition", "offset", "kafka_timestamp",
                                                      F.array(F.lit("EVENT_ID_COLLISION")).alias("reasons")))
                          .withColumn("consumer_batch_id", F.lit(batch_id)).withColumn("quarantined_at", F.current_timestamp()))
            _append(quarantine, q_path, f"{query_id}-quarantine", batch_id)
        _fault("after_commit", batch_id)
        valid = joined.where(F.col("state") != "collision").groupBy("store_id", "product_id").agg(
            F.max("business_date").alias("max_business_date"))
        if (w_path / "_delta_log").is_dir():
            view = f"stokora_replay_wm_{batch_id}"
            valid.createOrReplaceTempView(view)
            try:
                session.sql(f"MERGE INTO delta.`{w_path}` t USING {view} s ON t.store_id = s.store_id AND "
                            "t.product_id = s.product_id WHEN MATCHED AND s.max_business_date > t.max_business_date "
                            "THEN UPDATE SET t.max_business_date = s.max_business_date WHEN NOT MATCHED THEN INSERT *")
            finally:
                session.catalog.dropTempView(view)
        elif to_insert or already:
            valid.write.format("delta").mode("append").save(str(w_path))
        offs = raw.groupBy("partition").agg(F.min("offset").alias("lo"), F.max("offset").alias("hi")).collect()
        row = [(batch_id, n_in, to_insert, rejected, dup_in_batch, already, late,
                json.dumps({int(r["partition"]): [int(r["lo"]), int(r["hi"])] for r in offs}, sort_keys=True),
                round(time.perf_counter() - t0, 3), len(dates))]
        schema = ("batch_id long, input long, inserted long, rejected long, duplicates_in_batch long, "
                  "already_committed long, late_arrivals long, offsets string, seconds double, date_partitions_read long")
        _append(spark.createDataFrame(row, schema).withColumn("processed_at", F.current_timestamp()),
                b_path, f"{query_id}-batches", batch_id)
        for df in (raw, checked, joined):
            df.unpersist()

    return handle


class ConcurrentConsumer(RuntimeError):
    pass


def single_writer(out: Path):
    """Exclusive, crash-safe consumer lock: a kernel flock is released automatically when the process dies, so a
    killed consumer never blocks its own recovery, while a second live consumer on the same output is refused."""
    import fcntl
    out.mkdir(parents=True, exist_ok=True)
    handle = open(out / "_consumer.lock", "a+")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise ConcurrentConsumer(f"another replay consumer holds {out}") from None
    return handle


def consume(spark: SparkSession, opts: dict, out: Path, *, max_offsets: int, query_id: str) -> dict:
    t0 = time.perf_counter()
    lock = single_writer(out)  # held for the whole query; released on exit or process death
    stream = (spark.readStream.format("kafka").options(**opts).option("subscribe", TOPIC)
              .option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", str(max_offsets))
              .option("failOnDataLoss", "true").option("groupIdPrefix", GROUP_PREFIX).load())
    q = (stream.writeStream.foreachBatch(make_batch_handler(spark, out, query_id))
         .option("checkpointLocation", str(out / "_checkpoint")).trigger(availableNow=True).start())
    try:
        q.awaitTermination()
        if q.exception():
            raise RuntimeError("replay consumer failed") from None
    finally:
        lock.close()
    return {"seconds": round(time.perf_counter() - t0, 3), "query_id": query_id}


def end_offsets(spark: SparkSession, opts: dict) -> dict:
    df = (spark.read.format("kafka").options(**opts).option("subscribe", TOPIC)
          .option("startingOffsets", "earliest").option("endingOffsets", "latest").load())
    return {int(r["partition"]): int(r["hi"]) + 1 for r in
            df.groupBy("partition").agg(F.max("offset").alias("hi")).collect()}


def checkpoint_offsets(out: Path) -> dict:
    """End offsets of the last COMMITTED micro-batch (an offsets/N file without commits/N is only planned)."""
    cp = out / "_checkpoint"
    commits = [int(p.name) for p in (cp / "commits").iterdir() if p.name.isdigit()] if (cp / "commits").is_dir() else []
    if not commits:
        return {}
    last = cp / "offsets" / str(max(commits))
    return {int(k): int(v) for k, v in json.loads(last.read_text().splitlines()[-1])[TOPIC].items()}


def ordering_metrics(ev: DataFrame) -> dict:
    """Ordering evidence over committed events (each row keeps the Kafka partition/offset of its first delivery).

    - per_series_order_violations (gated, must be 0): within one series (the Kafka key store|product), events ordered
      by (partition, offset) must have increasing replay sequence. This is the ordering Kafka guarantees (per key)
      and the only ordering the consumer relies on (watermark and late-arrival flags are per series).
    - partition_sequence_inversions_informational (NOT a correctness property): adjacent records of a Kafka partition
      whose global replay sequence decreases. The publisher writes from several Spark tasks into every Kafka
      partition concurrently (Spark task hashing != Kafka key partitioner), so records of different series interleave
      in an order that depends on producer timing. Split into cross_series (expected, informational) and same_series
      (must be 0; a same-series inversion would also appear in per_series_order_violations). Computed from stored
      partition/offset columns only: independent of Parquet file layout, unchanged by compaction.
      Formerly reported as `partition_order_violations` (= total).
    """
    w = Window.partitionBy("partition").orderBy("offset")
    adj = (ev.withColumn("prev_seq", F.lag("sequence").over(w))
           .withColumn("prev_store", F.lag("store_id").over(w)).withColumn("prev_product", F.lag("product_id").over(w))
           .where(F.col("prev_seq") > F.col("sequence")))
    inv = adj.agg(F.count(F.lit(1)).alias("total"),
                  F.sum(F.when((F.col("prev_store") == F.col("store_id")) & (F.col("prev_product") == F.col("product_id")), 1)
                        .otherwise(0)).alias("same")).first()
    series_order = (ev.withColumn("prev", F.lag("sequence").over(Window.partitionBy("store_id", "product_id").orderBy("partition", "offset")))
                    .where(F.col("prev") > F.col("sequence")).count())
    total, same = int(inv["total"] or 0), int(inv["same"] or 0)
    return {"per_series_order_violations": series_order,
            "partition_sequence_inversions_informational": {"total": total, "cross_series": total - same,
                                                            "same_series": same}}


def reconcile(spark: SparkSession, out: Path, silver_path: Path, published: dict, ends: dict) -> dict:
    ev = spark.read.format("delta").load(str(out / EVENTS))
    silver = spark.read.format("delta").load(str(silver_path)).where(F.col("source_split") == "train").select(
        F.col("store_id").cast("long"), F.col("product_id").cast("long"),
        F.date_format("business_date", "yyyy-MM-dd").alias("business_date"),
        F.col("sales_normalized").cast("double").alias("b_sales"), F.col("stockout_hours_business").alias("b_so"),
        F.col("censoring_class").alias("b_cens"), F.col("sales_state").alias("b_state"))
    k = ["store_id", "product_id", "business_date"]
    s = ev.where(F.col("kind") == rp.KIND_SALES).select(*k, F.col("payload.sales").alias("r_sales"),
                                                         F.col("payload.sales_state").alias("r_state"))
    a = ev.where(F.col("kind") == rp.KIND_AVAILABILITY).select(*k, F.col("payload.stockout_hours_business").alias("r_so"),
                                                                F.col("payload.censoring_class").alias("r_cens"))
    joined = silver.join(s, k, "full_outer").join(a, k, "full_outer")
    r = joined.agg(
        F.sum(F.when(F.col("b_sales").isNull(), 1).otherwise(0)).alias("speed_only"),
        F.sum(F.when(F.col("r_sales").isNull() | F.col("r_so").isNull(), 1).otherwise(0)).alias("batch_only"),
        F.sum(F.when(F.abs(F.col("b_sales") - F.col("r_sales")) > 1e-12, 1).otherwise(0)).alias("sales_diff"),
        F.sum(F.when(F.col("b_so") != F.col("r_so"), 1).otherwise(0)).alias("stockout_diff"),
        F.sum(F.when((F.col("b_cens") != F.col("r_cens")) | (F.col("b_state") != F.col("r_state")), 1).otherwise(0)).alias("class_diff"),
        F.sum("b_sales").alias("b_total"), F.sum("r_sales").alias("r_total")).first()
    ids = ev.agg(F.count(F.lit(1)).alias("n"), F.countDistinct("event_id").alias("d")).first()
    ordering = ordering_metrics(ev)
    batches = spark.read.format("delta").load(str(out / BATCHES))
    b = batches.agg(F.count(F.lit(1)).alias("batches"), F.sum("input").alias("consumed"), F.sum("inserted").alias("inserted"),
                    F.sum("rejected").alias("rejected"), F.sum("duplicates_in_batch").alias("dup_batch"),
                    F.sum("already_committed").alias("dup_prev"), F.sum("late_arrivals").alias("late"),
                    F.max("input").alias("max_batch"), F.sum("seconds").alias("busy_s")).first()
    q_rows = spark.read.format("delta").load(str(out / QUARANTINE)) if (out / QUARANTINE / "_delta_log").is_dir() else None
    q_reasons = ({x["r"]: int(x["n"]) for x in q_rows.select(F.explode("reasons").alias("r")).groupBy("r").count()
                  .withColumnRenamed("count", "n").collect()} if q_rows is not None else {})
    committed = checkpoint_offsets(out)
    lag = {p: ends[p] - committed.get(p, 0) for p in ends}
    silver_rows = silver.count()
    return {
        "published_events_total_in_topic": sum(ends.values()), "publications": published,
        "consumed_records": int(b["consumed"] or 0), "consumer_batches": int(b["batches"]),
        "max_records_per_batch": int(b["max_batch"] or 0), "unique_committed_events": int(ids["d"]),
        "committed_rows": int(ids["n"]), "inserted": int(b["inserted"] or 0),
        "duplicates_dropped_in_batch": int(b["dup_batch"] or 0), "duplicates_already_committed": int(b["dup_prev"] or 0),
        "rejected": int(b["rejected"] or 0), "quarantine_reasons": q_reasons, "late_arrivals": int(b["late"] or 0),
        "consumer_busy_seconds": round(float(b["busy_s"] or 0), 3),
        "throughput_events_per_busy_second": round(float(b["consumed"] or 0) / float(b["busy_s"]), 1) if b["busy_s"] else None,
        "end_offsets": ends, "checkpoint_offsets": committed, "consumer_lag": lag,
        "per_series_order_violations": ordering["per_series_order_violations"],
        "partition_sequence_inversions_informational": ordering["partition_sequence_inversions_informational"],
        "batch_vs_speed": {"silver_rows": silver_rows, "expected_events": 2 * silver_rows,
                           "speed_only_keys": int(r["speed_only"] or 0), "batch_only_keys": int(r["batch_only"] or 0),
                           "sales_value_differences": int(r["sales_diff"] or 0),
                           "stockout_hour_differences": int(r["stockout_diff"] or 0),
                           "class_differences": int(r["class_diff"] or 0),
                           "silver_sales_total": float(r["b_total"] or 0), "replay_sales_total": float(r["r_total"] or 0)},
    }


def main(argv=None):
    from pipelines.batch.frn_real import spark_session
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("publish", "consume", "reconcile"))
    parser.add_argument("--workload", type=Path, required=True, help="workload root holding silver_frn")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--client", type=Path, required=True, help="Kafka client properties (role-scoped)")
    parser.add_argument("--max-offsets", type=int, default=50000)
    parser.add_argument("--max-sequence", type=int, default=None, help="publish only events with sequence <= N")
    parser.add_argument("--query-id", default="frn-replay")
    parser.add_argument("--label", required=True)
    args = parser.parse_args(argv)
    clearance = frn.require_real_data_runtime_clearance()
    opts = client_options(args.client)
    spark = spark_session(f"stokora-frn-replay-{args.action}-{args.label}", driver_memory="3g", append_only=False,
                          extra_jars=os.environ.get("STOKORA_KAFKA_JARS", ""),
                          conf={"spark.redaction.regex": "(?i)secret|password|token|jaas|access[.]key"})
    args.out.mkdir(parents=True, exist_ok=True)
    log = args.out / "_publications.json"
    try:
        if args.action == "publish":
            res = publish(spark, args.workload / imp.SILVER, opts, max_sequence=args.max_sequence)
            res["max_sequence"] = args.max_sequence
            history = json.loads(log.read_text()) if log.exists() else []
            history.append(res)
            log.write_text(json.dumps(history, indent=2))
        elif args.action == "consume":
            res = consume(spark, opts, args.out, max_offsets=args.max_offsets, query_id=args.query_id)
        else:
            history = json.loads(log.read_text()) if log.exists() else []
            res = reconcile(spark, args.out, args.workload / imp.SILVER, history, end_offsets(spark, opts))
            bvs = res["batch_vs_speed"]
            res["gate"] = "PASS" if (res["unique_committed_events"] == bvs["expected_events"] == res["committed_rows"]
                                     and bvs["speed_only_keys"] == 0 and bvs["batch_only_keys"] == 0
                                     and bvs["sales_value_differences"] == 0 and bvs["stockout_hour_differences"] == 0
                                     and bvs["class_differences"] == 0 and res["per_series_order_violations"] == 0
                                     and all(v == 0 for v in res["consumer_lag"].values())) else "FAIL"
        res.update(action=args.action, label=args.label, clearance_fingerprint=clearance["fingerprint"])
        (args.out / f"_replay_{args.action}.json").write_text(json.dumps(res, indent=2, default=str))
        print("REPLAY_RESULT " + json.dumps({k: res.get(k) for k in ("action", "label", "gate")}), flush=True)
        print(json.dumps(res, indent=2, default=str))
        return 0 if res.get("gate", "PASS") == "PASS" else 1
    finally:
        spark.stop()


if __name__ == "__main__":
    raise SystemExit(main())
