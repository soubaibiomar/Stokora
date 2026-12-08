"""SCALE-01A/B equivalence, negative-control, and above-10k-row distributed Gold tests."""

from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from pyspark.sql import functions as F

from pipelines.batch.import_m5 import ingest
from pipelines.gold.publish import gold_view, open_source, rebuild
from pipelines.quality.silver import validate_pandas, validate_spark
from pipelines.silver.distributed import SILVER_SCHEMA, batch_sales_df, cdc_sales_df, reconcile_df
from pipelines.silver.reconcile import batch_sales, cdc_sales, reconcile
from pipelines.storage.bronze import spark_session
from pipelines.streaming.merge_bronze import SCHEMA as CDC_SCHEMA
from pipelines.streaming.source import PROPERTY

BINDING = ["scale01-test-cluster", "scale01-test-topic-id", "stokora.operational.sales_events"]
EPOCH = hashlib.sha256(json.dumps(BINDING, separators=(",", ":")).encode()).hexdigest()


def _make_cdc(spark, path, n_events, include_bad=True):
    schema = spark.createDataFrame([], CDC_SCHEMA).schema
    base_df = spark.range(0, n_events).select(
        F.col("id"),
        F.when((F.col("id") % 5) == 0, F.lit("SIM_B")).otherwise(F.lit("SIM_A")).alias("tenant_id"),
        F.lit("SIM_SITE").alias("site_id"),
        F.concat(F.lit("sc-"), F.col("id")).alias("business_event_id"),
        (F.lit(19723) + (F.col("id") % 30).cast("int")).alias("bday"),
        F.when(F.lit(include_bad) & ((F.col("id") % 20) == 0), F.lit(0))
        .otherwise(((F.col("id") % 15) + 1)).cast("long").alias("qty"),
    )
    raw_json = F.concat(
        F.lit('{"before":null,"after":{"tenant_id":"'), F.col("tenant_id"),
        F.lit('","site_id":"SIM_SITE","event_id":"'), F.col("business_event_id"),
        F.lit('","product_id":"SIM_PRODUCT","business_date":'), F.col("bday").cast("string"),
        F.lit(',"quantity":'), F.col("qty").cast("string"),
        F.lit(',"currency":"MAD","unit_price_minor":250,"source":"stokora_simulator","is_simulated":true,"synthetic_scenario_id":"scale01"},"op":"c","ts_ms":1704067200000}'),
    )
    raw_key = F.concat(
        F.lit('{"tenant_id":"'), F.col("tenant_id"),
        F.lit('","site_id":"SIM_SITE","event_id":"'), F.col("business_event_id"), F.lit('"}'),
    )
    now_ts = F.lit(datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc))
    common = base_df.select(
        F.lit(EPOCH).alias("source_epoch"),
        F.lit(BINDING[0]).alias("kafka_cluster_id"),
        F.lit(BINDING[1]).alias("kafka_topic_id"),
        F.lit(BINDING[2]).alias("kafka_topic"),
        F.lit(0).cast("int").alias("kafka_partition"),
        F.col("id").alias("kafka_offset"),
        now_ts.alias("kafka_timestamp"),
        F.concat(F.lit("rcpt-"), F.col("id")).alias("receipt_id"),
        F.concat(F.lit("ev-"), F.col("id")).alias("event_uid"),
        F.lit("c").alias("operation"),
        F.col("tenant_id"),
        F.col("site_id"),
        F.col("business_event_id"),
        F.lit("SIM_PRODUCT").alias("product_id"),
        F.lit(None).cast("long").alias("quantity_before"),
        F.col("qty").alias("quantity_after"),
        F.lit("MAD").alias("currency"),
        F.lit(250).cast("long").alias("unit_price_minor"),
        (F.lit(1000) + F.col("id")).alias("source_lsn"),
        F.lit(1704067200000).cast("long").alias("source_time_ms"),
        F.lit(None).cast("string").alias("reason"),
        raw_key.cast("binary").alias("raw_key"),
        raw_json.cast("binary").alias("raw_value"),
        F.sha2(raw_json.cast("binary"), 256).alias("payload_sha256"),
        F.lit(True).alias("is_simulated"),
        F.lit(1).cast("int").alias("schema_version"),
        now_ts.alias("ingested_at"),
        F.lit("scale01-test").alias("attempt_id"),
        F.lit(0).cast("long").alias("batch_id"),
    )
    existing = set(common.columns)
    for field in schema.fields:
        if field.name not in existing and field.name not in ("ledger_id", "record_kind", "disposition"):
            common = common.withColumn(field.name, F.lit(None).cast(field.dataType))
    cols = [f.name for f in schema.fields]
    receipts = common.withColumn("ledger_id", F.concat(F.lit("r:"), F.col("receipt_id"))) \
        .withColumn("record_kind", F.lit("receipt")).withColumn("disposition", F.lit("accepted")).select(*cols)
    events = common.withColumn("ledger_id", F.concat(F.lit("e:"), F.col("event_uid"))) \
        .withColumn("record_kind", F.lit("event")).withColumn("disposition", F.lit("accepted")).select(*cols)
    receipts.unionByName(events).write.format("delta").mode("overwrite").save(str(path))
    spark.sql(f"ALTER TABLE delta.`{path}` SET TBLPROPERTIES ('{PROPERTY}' = '{json.dumps(BINDING)}')")


def test_quality_negative_controls(spark):
    good = [dict(kind="silver_sales", dataset="d", tenant="SIM_A", site="S", product="P",
                 day=date(2024, 1, 1), event_id="e1", quantity=5, currency="MAD", simulated=True)]
    assert validate_spark(spark.createDataFrame(good, SILVER_SCHEMA)) == 11
    assert validate_pandas(good) == 11

    cases = [
        ("ExpectColumnValuesToNotBeNull", [dict(good[0], tenant=None)]),
        ("ExpectColumnValuesToBeBetween", [dict(good[0], quantity=-1)]),
        ("ExpectColumnValuesToBeBetween", [dict(good[0], quantity=10**9)]),
        ("ExpectColumnValuesToBeInSet", [dict(good[0], currency="JPY")]),
        ("ExpectCompoundColumnsToBeUnique", [good[0], good[0]]),
    ]
    for expected_err, rows in cases:
        df = spark.createDataFrame(rows, SILVER_SCHEMA)
        for fn in (lambda: validate_spark(df), lambda: validate_pandas(rows)):
            try:
                fn()
            except ValueError as err:
                assert expected_err in str(err), (expected_err, str(err))
            else:
                raise AssertionError(f"Expected {expected_err} to fail")
    print("PASS quality negative controls: Spark SQL and pandas GX match on all 11 expectations")


def test_equivalence_and_above_10k(spark):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        batch_dir = root / "batch"
        assert ingest(spark, Path("/fixtures"), batch_dir, synthetic=True, days=3)["status"] == "committed"
        batch_path = str(batch_dir / "m5_bronze")

        # 1. Exact equivalence on 200 CDC events (400 Bronze rows) including 5% invalid qty=0 quarantine.
        cdc_small = root / "cdc_small"
        _make_cdc(spark, cdc_small, 200, include_bad=True)
        b_df, b_id, _ = open_source(spark, batch_path, 0)
        c_df, _, props = open_source(spark, str(cdc_small), 0)
        binding = json.loads(props["stokora.kafkaBinding"])

        leg_b, leg_br = batch_sales(b_df.collect(), 0)
        leg_e, leg_l, leg_cr = cdc_sales(c_df.collect(), 0, binding)
        leg_s = reconcile(leg_b, leg_e, leg_l, (), source_table_id=b_id, as_of=date(2026, 12, 8))

        dist_b, dist_br = batch_sales_df(spark, b_df, 0)
        dist_e, dist_l, dist_cr = cdc_sales_df(spark, c_df, 0, binding)
        dist_s = reconcile_df(spark, dist_b, dist_e, dist_l, (), source_table_id=b_id, as_of=date(2026, 12, 8))

        key = lambda r: (r["dataset"], r["tenant"], r["site"], r["product"], str(r["day"]), r["event_id"], r["quantity"], r["currency"])
        assert sorted(key(r) for r in leg_s) == sorted(key(r.asDict()) for r in dist_s.collect())
        assert len(leg_br) == dist_br.count()
        assert len(leg_cr) == dist_cr.count()
        assert validate_spark(dist_s) == validate_pandas(leg_s) == 11
        print(f"PASS exact equivalence vs legacy driver oracle: accepted={len(leg_s)} cdc_rejects={len(leg_cr)} batch_rejects={len(leg_br)}")

        # 2. Explicit workload guardrail test (must fail closed when max_rows exceeded).
        try:
            open_source(spark, str(cdc_small), 0, max_rows=50)
        except ValueError as err:
            assert str(err) == "gold_source_row_limit_exceeded"
        else:
            raise AssertionError("workload bound did not fail closed")
        print("PASS explicit distributed workload bound fails closed with gold_source_row_limit_exceeded")

        # 3. Above former 10,000-row limit: 6,000 CDC events = 12,000 CDC Bronze rows.
        cdc_big = root / "cdc_12k"
        _make_cdc(spark, cdc_big, 6000, include_bad=False)
        gold_big = root / "gold_12k"
        gold_big.mkdir()
        snap, written = rebuild(spark, gold_big, batch_path, str(cdc_big), 0, 0)
        assert written
        assert rebuild(spark, gold_big, batch_path, str(cdc_big), 0, 0) == (snap, False)
        out = gold_big / "lambda_snapshot"
        sim_a = gold_view(spark, out, "sales_daily", snap, principal="A", grants={"A": ("SIM_A",)}, tenant="SIM_A")
        sim_b = gold_view(spark, out, "sales_daily", snap, principal="B", grants={"B": ("SIM_B",)}, tenant="SIM_B")
        a_sum = sim_a.groupBy().sum("quantity").first()[0]
        b_sum = sim_b.groupBy().sum("quantity").first()[0]
        expected_a = sum((i % 15) + 1 for i in range(6000) if i % 5 != 0)
        expected_b = sum((i % 15) + 1 for i in range(6000) if i % 5 == 0)
        assert a_sum == expected_a and b_sum == expected_b, (a_sum, expected_a, b_sum, expected_b)
        print(f"PASS above-10k distributed Gold (12,000 Bronze rows): SIM_A={a_sum}, SIM_B={b_sum}, idempotent=True")


def main():
    spark = spark_session()
    try:
        test_quality_negative_controls(spark)
        test_equivalence_and_above_10k(spark)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
