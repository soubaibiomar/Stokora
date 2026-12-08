"""Distributed Spark DataFrame Silver normalization and reconciliation (SCALE-01A).

Preserves exact provenance, tenant isolation, CDC state-transition validation, calendar/price conflict
quarantine, and overlap-policy semantics of pipelines.silver.reconcile without driver-side full collection.
"""

from collections import defaultdict
import csv
from datetime import date
import hashlib
import json
import re

from pyspark.sql import functions as F
from pyspark.sql.types import (
    BooleanType,
    DateType,
    DecimalType,
    IntegerType,
    LongType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)
from pyspark.sql.window import Window

from pipelines.adapters.m5 import DIMENSIONS
from pipelines.silver.overlap_policy import authorize
from pipelines.silver.reconcile import FIRST_DAY, GRANT, LAST_DAY
from pipelines.streaming.merge_bronze import valid_id

ID_REGEX = r"^[A-Za-z0-9_-]{1,100}$"
CURRENCIES = ("USD", "MAD", "GBP", "EUR")
FIRST_EPOCH_DAY = -25567  # 1900-01-01 relative to 1970-01-01
LAST_EPOCH_DAY = 47846    # 2100-12-31 relative to 1970-01-01

SILVER_SCHEMA = StructType([
    StructField("kind", StringType()),
    StructField("dataset", StringType()),
    StructField("tenant", StringType()),
    StructField("site", StringType()),
    StructField("product", StringType()),
    StructField("day", DateType()),
    StructField("event_id", StringType()),
    StructField("op", StringType()),
    StructField("quantity", LongType()),
    StructField("currency", StringType()),
    StructField("price", DecimalType(22, 6)),
    StructField("source_ref", StringType()),
    StructField("overlap_ref", StringType()),
    StructField("detail", StringType()),
    StructField("source_ms", LongType()),
    StructField("bronze_version", LongType()),
    StructField("refreshed_source", TimestampType()),
    StructField("reason", StringType()),
    StructField("simulated", BooleanType()),
])

SILVER_COLS = [f.name for f in SILVER_SCHEMA.fields]

STATE_JSON_SCHEMA = StructType([
    StructField("tenant_id", StringType()),
    StructField("site_id", StringType()),
    StructField("event_id", StringType()),
    StructField("product_id", StringType()),
    StructField("business_date", LongType()),
    StructField("quantity", LongType()),
    StructField("currency", StringType()),
    StructField("unit_price_minor", LongType()),
    StructField("source", StringType()),
    StructField("is_simulated", BooleanType()),
    StructField("synthetic_scenario_id", StringType()),
])

ENVELOPE_JSON_SCHEMA = StructType([
    StructField("before", STATE_JSON_SCHEMA),
    StructField("after", STATE_JSON_SCHEMA),
    StructField("op", StringType()),
])


def _align(df, kind):
    """Project a DataFrame onto SILVER_SCHEMA with missing columns filled as typed nulls."""
    out = df.withColumn("kind", F.lit(kind).cast(StringType()))
    present = set(out.columns)
    exprs = []
    for field in SILVER_SCHEMA.fields:
        if field.name in present:
            exprs.append(F.col(field.name).cast(field.dataType).alias(field.name))
        else:
            exprs.append(F.lit(None).cast(field.dataType).alias(field.name))
    return out.select(*exprs)


def _valid_state_col(st, tenant_col, site_col, event_col):
    """Spark SQL equivalent of pipelines.streaming.merge_bronze.valid_state."""
    return (
        st.isNotNull()
        & (st.getField("tenant_id") == tenant_col)
        & (st.getField("site_id") == site_col)
        & (st.getField("event_id") == event_col)
        & (st.getField("is_simulated") == F.lit(True))
        & st.getField("synthetic_scenario_id").rlike(ID_REGEX)
        & st.getField("product_id").rlike(ID_REGEX)
        & st.getField("source").rlike(ID_REGEX)
        & st.getField("business_date").between(-719162, 2932896)
        & st.getField("quantity").between(1, 1000000)
        & st.getField("unit_price_minor").between(0, 1000000000)
        & st.getField("currency").isin(*CURRENCIES)
    )


def cdc_sales_df(spark, cdc_df, version, binding):
    """Distributed Spark DataFrame equivalent of pipelines.silver.reconcile.cdc_sales."""
    if not binding:
        raise ValueError("CDC Bronze requires a verified source binding")
    epoch = hashlib.sha256(json.dumps(binding, separators=(",", ":")).encode()).hexdigest()
    dataset_val = "cdc:" + epoch
    cluster_id, topic_id, topic_name = binding

    receipts_all = cdc_df.where(F.col("record_kind") == "receipt")
    quarantine_receipts = _align(
        receipts_all.where(F.col("disposition") == "quarantine").select(
            F.lit(dataset_val).alias("dataset"),
            F.col("tenant_id").alias("tenant"),
            F.col("site_id").alias("site"),
            F.lit(True).alias("simulated"),
            F.col("business_event_id").alias("event_id"),
            F.col("ledger_id").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.col("reason").alias("reason"),
        ),
        "quarantine",
    )

    receipts = receipts_all.select(
        F.col("receipt_id").alias("r_receipt_id"),
        F.col("disposition").alias("r_disposition"),
        F.col("event_uid").alias("r_event_uid"),
        F.col("raw_value").alias("r_raw_value"),
        F.col("raw_key").alias("r_raw_key"),
    )
    events_raw = cdc_df.where(F.col("record_kind") != "receipt").join(
        receipts, F.col("receipt_id") == F.col("r_receipt_id"), "left"
    )

    grant_cond = F.lit(False)
    for t_key, s_val in GRANT.items():
        grant_cond = grant_cond | ((F.col("tenant_id") == F.lit(t_key)) & (F.col("site_id") == F.lit(s_val)))

    parsed = events_raw.withColumn(
        "env", F.from_json(F.col("raw_value").cast(StringType()), ENVELOPE_JSON_SCHEMA)
    )
    before = F.col("env.before")
    after = F.col("env.after")
    state = F.coalesce(after, before)

    provenance_ok = (
        F.col("r_receipt_id").isNotNull()
        & (F.col("r_disposition") == F.lit("accepted"))
        & (F.col("event_uid") == F.col("r_event_uid"))
        & (F.col("raw_value") == F.col("r_raw_value"))
        & (F.col("raw_key") == F.col("r_raw_key"))
        & (F.col("payload_sha256") == F.sha2(F.col("raw_value"), 256))
        & (F.col("source_epoch") == F.lit(epoch))
        & (F.col("schema_version") == F.lit(1))
        & (F.col("kafka_cluster_id") == F.lit(cluster_id))
        & (F.col("kafka_topic_id") == F.lit(topic_id))
        & (F.col("kafka_topic") == F.lit(topic_name))
        & grant_cond
    )
    op_ok = F.col("operation").isin("c", "r", "u", "d") & (F.col("env.op") == F.col("operation"))
    before_ok = F.when(
        F.col("operation").isin("u", "d"),
        _valid_state_col(before, F.col("tenant_id"), F.col("site_id"), F.col("business_event_id")),
    ).otherwise(before.isNull())
    after_ok = F.when(
        F.col("operation") != F.lit("d"),
        _valid_state_col(after, F.col("tenant_id"), F.col("site_id"), F.col("business_event_id")),
    ).otherwise(after.isNull())
    domain_ok = (
        state.getField("business_date").between(FIRST_EPOCH_DAY, LAST_EPOCH_DAY)
        & (state.getField("product_id") == F.lit("SIM_PRODUCT"))
    )
    row_valid = F.coalesce(provenance_ok & op_ok & before_ok & after_ok & domain_ok, F.lit(False))

    invalid_lineage = _align(
        parsed.where(~row_valid).select(
            F.lit(dataset_val).alias("dataset"),
            F.col("tenant_id").alias("tenant"),
            F.col("site_id").alias("site"),
            F.lit(True).alias("simulated"),
            F.col("business_event_id").alias("event_id"),
            F.col("ledger_id").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.lit("invalid_cdc_lineage_or_state").alias("reason"),
        ),
        "quarantine",
    )

    # Deduplicate by event_uid per (tenant_id, site_id, business_event_id) ordered by (source_lsn, partition, offset).
    w_uid = Window.partitionBy("tenant_id", "site_id", "business_event_id", "event_uid").orderBy(
        "source_lsn", "kafka_partition", "kafka_offset"
    )
    dedup = (
        parsed.where(row_valid)
        .withColumn("_uid_rn", F.row_number().over(w_uid))
        .where(F.col("_uid_rn") == 1)
        .drop("_uid_rn")
    )

    # Validate sequential state transitions per (tenant_id, site_id, business_event_id).
    w_seq = Window.partitionBy("tenant_id", "site_id", "business_event_id").orderBy(
        "source_lsn", "kafka_partition", "kafka_offset"
    )
    # Use canonical JSON comparison of before vs previous after (null-safe).
    seq = dedup.withColumn("_before_str", F.to_json(F.col("env.before"))) \
        .withColumn("_after_str", F.to_json(F.col("env.after"))) \
        .withColumn("_prev_after_str", F.lag("_after_str").over(w_seq))

    transition_ok = F.coalesce(
        F.col("_before_str").eqNullSafe(F.col("_prev_after_str"))
        & ~(F.col("operation").isin("u", "d") & F.col("_prev_after_str").isNull()),
        F.lit(False),
    )

    def _project_event(df, kind, reason_col=None):
        st = F.coalesce(F.col("env.after"), F.col("env.before"))
        base = df.select(
            F.lit(dataset_val).alias("dataset"),
            F.col("tenant_id").alias("tenant"),
            F.col("site_id").alias("site"),
            st.getField("product_id").alias("product"),
            F.date_add(F.lit(date(1970, 1, 1)), st.getField("business_date").cast(IntegerType())).alias("day"),
            F.col("business_event_id").alias("event_id"),
            F.col("operation").alias("op"),
            F.when(F.col("env.after").isNotNull(), F.col("env.after.quantity")).otherwise(F.lit(0)).cast(LongType()).alias("quantity"),
            st.getField("currency").alias("currency"),
            (st.getField("unit_price_minor").cast(DecimalType(22, 6)) / F.lit(100)).cast(DecimalType(22, 6)).alias("price"),
            F.col("ledger_id").alias("source_ref"),
            F.col("receipt_id").alias("detail"),
            F.col("source_time_ms").cast(LongType()).alias("source_ms"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            (reason_col if reason_col is not None else F.lit(None).cast(StringType())).alias("reason"),
            F.lit(True).alias("simulated"),
        )
        return _align(base, kind)

    bad_transitions = _project_event(
        seq.where(~transition_ok), "quarantine", F.lit("conflicting_cdc_transition")
    )
    good_seq = seq.where(transition_ok)
    w_last = Window.partitionBy("tenant_id", "site_id", "business_event_id").orderBy(
        F.desc("source_lsn"), F.desc("kafka_partition"), F.desc("kafka_offset")
    )
    good_marked = good_seq.withColumn("_is_last", F.row_number().over(w_last) == 1)

    silver_cdc = _project_event(good_marked, "silver_cdc")
    latest = _project_event(good_marked.where(F.col("_is_last")), "silver_cdc")
    cdc_rejects = quarantine_receipts.unionByName(invalid_lineage).unionByName(bad_transitions)
    return silver_cdc, latest, cdc_rejects


def batch_sales_df(spark, batch_df, version):
    """Distributed Spark DataFrame equivalent of pipelines.silver.reconcile.batch_sales."""
    # Load manifests are tiny (one committed load row per source_table: sales, calendar, prices).
    loads = (
        batch_df.where(
            (F.col("record_type") == "load")
            & (F.col("stage_status") == "committed")
            & (F.col("dataset") == "m5_fixture")
            & (F.col("is_simulated") == F.lit(True))
            & (F.col("schema_version") == 1)
        )
        .select("source_table", "source_hash", "dataset", "is_simulated", "schema_version",
                "origin", "source_file", "source_columns", "ingested_at", "ingestion_run_id")
        .collect()
    )
    current = {}
    for row in loads:
        old = current.get(row.source_table)
        if old is None or (row.ingested_at, row.ingestion_run_id) > (old.ingested_at, old.ingestion_run_id):
            current[row.source_table] = row
    if set(current) != {"sales", "calendar", "prices"}:
        raise ValueError("incomplete_batch_manifest")
    sales_cols = list(current["sales"].source_columns)
    if sales_cols != DIMENSIONS + ["d_1", "d_2", "d_3"]:
        raise ValueError("unsupported_fixture_sales_schema")

    # Filter to active source_hash per source_table, excluding load rows.
    manifest_rows = [
        (tbl, ld.source_hash, ld.dataset, ld.is_simulated, ld.schema_version, ld.origin, ld.source_file)
        for tbl, ld in current.items()
    ]
    manifest_df = spark.createDataFrame(
        manifest_rows,
        "m_table STRING, m_hash STRING, m_dataset STRING, m_sim BOOLEAN, m_sv INT, m_origin STRING, m_file STRING",
    )
    active = (
        batch_df.where(F.col("record_type") != "load")
        .join(
            F.broadcast(manifest_df),
            (F.col("source_table") == F.col("m_table")) & (F.col("source_hash") == F.col("m_hash")),
            "inner",
        )
        .withColumn("ref", F.concat_ws(":", F.col("source_file"), F.col("source_hash"), F.col("source_line").cast(StringType())))
    )

    scope_ok = F.coalesce(
        (F.col("dataset") == F.col("m_dataset"))
        & (F.col("is_simulated") == F.lit(True))
        & (F.col("schema_version") == F.col("m_sv"))
        & (F.col("origin") == F.col("m_origin"))
        & (F.col("source_file") == F.col("m_file")),
        F.lit(False),
    )
    scope_rejects = _align(
        active.where(~scope_ok).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("ref").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.lit("batch_reference_scope").alias("reason"),
        ),
        "quarantine",
    )

    in_scope = active.where(scope_ok)
    is_rejected = F.coalesce(
        (F.col("record_type") != "raw") | (F.col("stage_status") != "accepted"),
        F.lit(True),
    )

    non_cal_rejects = _align(
        in_scope.where(is_rejected & (F.col("source_table") != "calendar")).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("ref").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.coalesce(F.col("reason"), F.lit("unaccepted_bronze_record")).alias("reason"),
        ),
        "quarantine",
    )

    # Calendar is a small reference table (~1,969 rows max in M5); parse with exact strict CSV rules.
    cal_cols = list(current["calendar"].source_columns)
    cal_rows = (
        in_scope.where(F.col("source_table") == "calendar")
        .select("record_type", "stage_status", "raw", "reason", "ref", "ingested_at")
        .collect()
    )
    calendar = defaultdict(list)
    cal_reject_dicts = []
    for r in cal_rows:
        base = dict(dataset="m5_fixture", tenant="SIM_M5", source_ref=r.ref, bronze_version=version,
                    refreshed_source=r.ingested_at, simulated=True)
        if r.record_type != "raw" or r.stage_status != "accepted":
            try:
                values = next(csv.reader([r.raw], strict=True))
                if len(values) != len(cal_cols):
                    raise ValueError("ambiguous field layout")
                key = values[cal_cols.index("d")]
                if not re.fullmatch(r"d_[1-9][0-9]{0,3}", key):
                    raise ValueError("invalid day key")
            except (csv.Error, IndexError, StopIteration, TypeError, ValueError):
                raise ValueError("calendar_rejected_key_unrecoverable") from None
            text_day = values[cal_cols.index("date")]
            week = values[cal_cols.index("wm_yr_wk")]
            calendar[key].append((None, week, text_day, r.ref))
            cal_reject_dicts.append(dict(base, event_id=key, reason=r.reason or "unaccepted_bronze_record"))
            continue
        try:
            values = next(csv.reader([r.raw], strict=True))
            data = dict(zip(cal_cols, values, strict=True))
            key, text_day, week = data["d"], data["date"], data["wm_yr_wk"]
            try:
                day = date.fromisoformat(text_day)
                if (not FIRST_DAY <= day <= LAST_DAY or day.isoformat() != text_day
                        or not re.fullmatch(r"d_[1-9][0-9]{0,3}", key) or not re.fullmatch(r"[0-9]{1,9}", week)):
                    raise ValueError("invalid calendar attributes")
            except ValueError:
                calendar[key].append((None, week, text_day, r.ref))
                raise
            calendar[key].append((day, week, text_day, r.ref))
        except (ValueError, KeyError, csv.Error):
            cal_reject_dicts.append(dict(base, reason="batch_reference_or_schema"))

    cal_rejects_df = (
        _align(spark.createDataFrame(cal_reject_dicts, SILVER_SCHEMA), "quarantine")
        if cal_reject_dicts
        else spark.createDataFrame([], SILVER_SCHEMA)
    )

    # Build broadcast calendar lookup DataFrame.
    cal_lookup_rows = []
    for key, refs in calendar.items():
        vals = {(d, w) for d, w, _, _ in refs}
        if len(vals) != 1 or any(d is None for d, _ in vals):
            reason = "calendar_reference_conflict" if len(vals) != 1 else "calendar_reference_invalid"
            candidates = sorted({(td, w, rf) for _, w, td, rf in refs})
            cal_lookup_rows.append((key, None, None, reason, json.dumps({"cell": key, "calendar": candidates}), None))
        else:
            day, week = next(iter(vals))
            cal_refs = sorted({rf for _, _, _, rf in refs})
            cal_lookup_rows.append((key, day, week, None, None, json.dumps(cal_refs)))
    cal_schema = StructType([
        StructField("d_key", StringType()),
        StructField("cal_day", DateType()),
        StructField("cal_week", StringType()),
        StructField("cal_err", StringType()),
        StructField("cal_err_detail", StringType()),
        StructField("cal_refs_json", StringType()),
    ])
    cal_df = spark.createDataFrame(cal_lookup_rows, cal_schema)

    # Prices: distributed Spark SQL parsing and conflict detection.
    price_cols = list(current["prices"].source_columns)
    price_csv_schema = ", ".join(f"`{c}` STRING" for c in price_cols)
    prices_raw = in_scope.where(~is_rejected & (F.col("source_table") == "prices")).withColumn(
        "p", F.from_csv(F.col("raw"), price_csv_schema)
    )
    price_num = F.when(
        F.col("p.sell_price").isNull() | (F.col("p.sell_price") == ""),
        F.lit(None).cast(DecimalType(22, 6)),
    ).otherwise(F.col("p.sell_price").cast(DecimalType(22, 6)))
    price_valid = F.coalesce(
        F.col("p").isNotNull()
        & (F.size(F.split(F.col("raw"), ",")) == len(price_cols))
        & (F.col("p.sell_price").isNull() | (F.col("p.sell_price") == "") | (price_num.isNotNull() & (price_num > 0))),
        F.lit(False),
    )
    price_parse_rejects = _align(
        prices_raw.where(~price_valid).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("ref").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.lit("batch_reference_or_schema").alias("reason"),
        ),
        "quarantine",
    )
    prices_agg = (
        prices_raw.where(price_valid)
        .select(
            F.col("p.store_id").alias("p_site"),
            F.col("p.item_id").alias("p_product"),
            F.col("p.wm_yr_wk").alias("p_week"),
            price_num.alias("p_val"),
            F.col("ref").alias("p_ref"),
        )
        .groupBy("p_site", "p_product", "p_week")
        .agg(
            F.countDistinct(F.coalesce(F.col("p_val").cast(StringType()), F.lit("__NULL__"))).alias("p_n_vals"),
            F.first("p_val").alias("p_price"),
            F.to_json(F.array_sort(F.collect_set("p_ref"))).alias("p_refs_json"),
        )
    )

    # Sales: distributed Spark SQL CSV parsing, unpivot d_* columns, join calendar & prices.
    sales_csv_schema = ", ".join(f"`{c}` STRING" for c in sales_cols)
    day_cols = [c for c in sales_cols if c.startswith("d_")]
    sales_raw = in_scope.where(~is_rejected & (F.col("source_table") == "sales")).withColumn(
        "s", F.from_csv(F.col("raw"), sales_csv_schema)
    )
    sales_valid_csv = F.coalesce(
        F.col("s").isNotNull() & (F.size(F.split(F.col("raw"), ",")) == len(sales_cols)),
        F.lit(False),
    )
    sales_parse_rejects = _align(
        sales_raw.where(~sales_valid_csv).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("ref").alias("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("ingested_at").alias("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.lit("batch_reference_or_schema").alias("reason"),
        ),
        "quarantine",
    )

    stack_args = ", ".join(f"'{c}', s.`{c}`" for c in day_cols)
    cells = (
        sales_raw.where(sales_valid_csv)
        .select(
            F.col("ref").alias("source_ref"),
            F.col("ingested_at").alias("refreshed_source"),
            F.col("s.store_id").alias("site"),
            F.col("s.item_id").alias("product"),
            F.expr(f"stack({len(day_cols)}, {stack_args}) as (d_key, qty_str)"),
        )
        .join(F.broadcast(cal_df), "d_key", "left")
    )

    cal_missing = F.col("cal_day").isNull() & F.col("cal_err").isNull()
    cal_failed = cal_missing | F.col("cal_err").isNotNull()
    cal_cell_rejects = _align(
        cells.where(cal_failed).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("site"),
            F.col("product"),
            F.col("d_key").alias("event_id"),
            F.col("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.when(cal_missing, F.lit("calendar_reference_missing")).otherwise(F.col("cal_err")).alias("reason"),
            F.when(
                cal_missing,
                F.concat(F.lit('{"cell": "'), F.col("d_key"), F.lit('", "calendar": []}')),
            ).otherwise(F.col("cal_err_detail")).alias("detail"),
        ),
        "quarantine",
    )

    cell_ok = F.coalesce(
        ~cal_failed
        & F.col("site").rlike(ID_REGEX)
        & F.col("product").rlike(ID_REGEX)
        & F.col("qty_str").rlike(r"^[0-9]{1,9}$"),
        F.lit(False),
    )
    bad_cell_rejects = _align(
        cells.where(~cal_failed & ~cell_ok).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("site"),
            F.col("product"),
            F.col("d_key").alias("event_id"),
            F.col("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.lit("batch_invalid_or_missing_cell").alias("reason"),
        ),
        "quarantine",
    )

    joined = cells.where(cell_ok).join(
        prices_agg,
        (F.col("site") == F.col("p_site"))
        & (F.col("product") == F.col("p_product"))
        & (F.col("cal_week") == F.col("p_week")),
        "left",
    )
    price_conflict = F.coalesce(F.col("p_n_vals") > 1, F.lit(False))
    price_conflict_rejects = _align(
        joined.where(price_conflict).select(
            F.lit("m5_fixture").alias("dataset"),
            F.lit("SIM_M5").alias("tenant"),
            F.col("site"),
            F.col("product"),
            F.col("cal_day").alias("day"),
            F.col("d_key").alias("event_id"),
            F.col("source_ref"),
            F.lit(version).cast(LongType()).alias("bronze_version"),
            F.col("refreshed_source"),
            F.lit(True).alias("simulated"),
            F.lit("price_reference_conflict").alias("reason"),
            F.col("p_refs_json").alias("detail"),
        ),
        "quarantine",
    )

    candidates = joined.where(~price_conflict | F.col("p_n_vals").isNull()).select(
        F.lit("m5_fixture").alias("dataset"),
        F.lit("SIM_M5").alias("tenant"),
        F.col("site"),
        F.col("product"),
        F.col("cal_day").alias("day"),
        F.concat_ws(":", F.col("site"), F.col("product"), F.col("cal_day").cast(StringType())).alias("event_id"),
        F.lit("batch").alias("op"),
        F.col("qty_str").cast(LongType()).alias("quantity"),
        F.lit("USD").alias("currency"),
        F.col("p_price").cast(DecimalType(22, 6)).alias("price"),
        F.col("source_ref"),
        F.concat(
            F.lit('{"calendar": '), F.col("cal_refs_json"),
            F.lit(', "price": '), F.coalesce(F.col("p_refs_json"), F.lit("[]")),
            F.lit(', "cell": "'), F.col("d_key"), F.lit('"}'),
        ).alias("detail"),
        F.lit(version).cast(LongType()).alias("bronze_version"),
        F.col("refreshed_source"),
        F.lit(True).alias("simulated"),
    )

    w_grain = Window.partitionBy("event_id")
    w_first = Window.partitionBy("event_id").orderBy("source_ref", "detail")
    checked = candidates.withColumn("_min_q", F.min("quantity").over(w_grain)) \
        .withColumn("_max_q", F.max("quantity").over(w_grain)) \
        .withColumn("_rn", F.row_number().over(w_first))

    grain_rejects = _align(
        checked.where(F.col("_min_q") != F.col("_max_q"))
        .drop("_min_q", "_max_q", "_rn")
        .withColumn("reason", F.lit("conflicting_batch_grain")),
        "quarantine",
    )
    silver_batch = _align(
        checked.where((F.col("_min_q") == F.col("_max_q")) & (F.col("_rn") == 1))
        .drop("_min_q", "_max_q", "_rn"),
        "silver_batch",
    )
    batch_rejects = (
        scope_rejects
        .unionByName(non_cal_rejects)
        .unionByName(cal_rejects_df)
        .unionByName(price_parse_rejects)
        .unionByName(sales_parse_rejects)
        .unionByName(cal_cell_rejects)
        .unionByName(bad_cell_rejects)
        .unionByName(price_conflict_rejects)
        .unionByName(grain_rejects)
    )
    return silver_batch, batch_rejects


def reconcile_df(spark, silver_batch, silver_cdc, latest, mapping, *, source_table_id, as_of):
    """Distributed reconciliation preserving exact overlap-policy authorization semantics."""
    if not isinstance(mapping, (list, tuple)):
        raise ValueError("unverified_synthetic_overlap")
    if not mapping:
        return _align(
            silver_batch.unionByName(latest.where(F.col("op") != "d")),
            "silver_sales",
        )

    # Validate mapping structure and pull ONLY the small subset of rows named by the explicit approvals.
    batch_ids, cdc_keys = [], []
    used_batch, used_cdc = set(), set()
    for link in mapping:
        if (not isinstance(link, dict) or link.keys() != {"batch_event_id", "cdc_key", "approval_id"}
                or not isinstance(link["batch_event_id"], str) or not isinstance(link["approval_id"], str)
                or not isinstance(link["cdc_key"], list) or len(link["cdc_key"]) != 3
                or not all(valid_id(field) for field in link["cdc_key"])):
            raise ValueError("unverified_synthetic_overlap")
        bid, ckey = link["batch_event_id"], tuple(link["cdc_key"])
        if bid in used_batch or ckey in used_cdc:
            raise ValueError("unverified_synthetic_overlap")
        used_batch.add(bid)
        used_cdc.add(ckey)
        batch_ids.append(bid)
        cdc_keys.append(ckey)

    batch_sub = {
        r["event_id"]: r.asDict()
        for r in silver_batch.where(F.col("event_id").isin(batch_ids)).collect()
    }
    cdc_cond = F.lit(False)
    for t, s, e in cdc_keys:
        cdc_cond = cdc_cond | ((F.col("tenant") == t) & (F.col("site") == s) & (F.col("event_id") == e))
    latest_sub = {
        (r["tenant"], r["site"], r["event_id"]): r.asDict()
        for r in latest.where(cdc_cond).collect()
    }
    starts_sub = defaultdict(list)
    for r in silver_cdc.where(cdc_cond & F.col("op").isin("c", "r")).collect():
        starts_sub[(r["tenant"], r["site"], r["event_id"])].append(r.asDict())

    replacements = []
    for link in mapping:
        bid, ckey = link["batch_event_id"], tuple(link["cdc_key"])
        historical, starts, last = batch_sub.get(bid), starts_sub[ckey], latest_sub.get(ckey)
        if not (historical and last) or len(starts) != 1:
            raise ValueError("unverified_synthetic_overlap")
        if any(last[field] != starts[0][field] for field in ("dataset", "product", "day")):
            raise ValueError("overlap_approval_denied")
        authorize(link["approval_id"], source_table_id, historical, starts[0], as_of)
        if last["op"] != "d":
            replacements.append(dict(last, overlap_ref=historical["source_ref"], kind="silver_sales"))

    rem_batch = silver_batch.where(~F.col("event_id").isin(batch_ids))
    rem_cdc = latest.where(~cdc_cond & (F.col("op") != "d"))
    result = _align(rem_batch.unionByName(rem_cdc), "silver_sales")
    if replacements:
        rep_df = _align(spark.createDataFrame(replacements, SILVER_SCHEMA), "silver_sales")
        result = result.unionByName(rep_df)
    return result
