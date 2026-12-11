"""FreshRetailNet-LT Bronze -> Silver -> Gold on Spark + Delta (distributed, no driver collection).

Real-data mode is refused by `require_real_data_runtime_clearance()` (security gate). Only the
synthetic fixture mode runs, inside the existing Spark image, for adapter regression.

Bronze: original source values + provenance; one idempotent Delta commit per (split, source SHA-256)
        using Delta transaction identifiers (txnAppId/txnVersion), so a replay is a no-op.
Silver: typed rows with derived availability fields; rejects go to quarantine with reason codes.
Gold:   aggregated marts only (no full hourly expansion is materialized).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import uuid

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F
from pyspark.sql import types as T

from pipelines.adapters import freshretailnet as frn

BRONZE, SILVER, QUARANTINE, GOLD = "bronze_frn", "silver_frn", "quarantine_frn", "gold_frn"
LO, HI = frn.BUSINESS_WINDOW

SOURCE_SCHEMA = T.StructType([
    T.StructField("city_id", T.LongType()), T.StructField("store_id", T.LongType()),
    T.StructField("management_group_id", T.LongType()), T.StructField("first_category_id", T.LongType()),
    T.StructField("second_category_id", T.LongType()), T.StructField("third_category_id", T.LongType()),
    T.StructField("product_id", T.LongType()), T.StructField("dt", T.StringType()),
    T.StructField("sale_amount", T.DoubleType()), T.StructField("hours_sale", T.ArrayType(T.DoubleType())),
    T.StructField("stock_hour6_22_cnt", T.IntegerType()), T.StructField("hours_stock_status", T.ArrayType(T.IntegerType())),
    T.StructField("activity_flag", T.IntegerType()), T.StructField("discount", T.DoubleType()),
    T.StructField("holiday_flag", T.IntegerType()), T.StructField("precpt", T.DoubleType()),
    T.StructField("avg_temperature", T.DoubleType()), T.StructField("avg_humidity", T.DoubleType()),
    T.StructField("avg_wind_level", T.DoubleType()),
])
SPARK_TYPES = {"bigint": "int64", "int": "int32", "string": "string", "double": "double",
               "array<double>": "list<double>", "array<int>": "list<int32>"}


def spark_session(app="stokora-frn") -> SparkSession:
    from pipelines.storage.bronze import JARS
    spark = (SparkSession.builder.master("local[2]").appName(app)
             .config("spark.driver.memory", "1g")
             .config("spark.driver.host", "127.0.0.1").config("spark.driver.bindAddress", "127.0.0.1")
             .config("spark.ui.enabled", "false").config("spark.ui.showConsoleProgress", "false")
             .config("spark.sql.session.timeZone", "UTC").config("spark.sql.shuffle.partitions", "4")
             .config("spark.sql.broadcastExchange.maxThreadThreshold", "16")
             .config("spark.sql.shuffleExchange.maxThreadThreshold", "16")
             .config("spark.sql.resultQueryStage.maxThreadThreshold", "16")
             .config("spark.jars", JARS)
             .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
             .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
             .getOrCreate())
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def check_source_schema(df: DataFrame) -> None:
    frn.check_schema((f.name, SPARK_TYPES.get(f.dataType.simpleString(), f.dataType.simpleString())) for f in df.schema.fields)


def bronze_frame(df: DataFrame, *, split: str, source_file: str, source_sha256: str, revision: str,
                 run_id: str, ingested_at: dt.datetime, is_simulated: bool, identity: str,
                 sample_buckets: int | None = None, keep_buckets: int | None = None) -> DataFrame:
    """Original columns unchanged + provenance. Optional deterministic series sampling (bounded runs)."""
    check_source_schema(df)
    if sample_buckets:
        df = df.where(F.pmod(F.xxhash64("store_id", "product_id"), F.lit(sample_buckets)) < F.lit(keep_buckets))
    return df.select(
        *[F.col(c) for c in frn.SOURCE_COLUMNS],
        F.lit(identity).alias("dataset_identity"), F.lit(revision).alias("source_revision"),
        F.lit(split).alias("source_split"), F.lit(source_file).alias("source_file"),
        F.lit(source_sha256).alias("source_sha256"), F.lit(frn.SCHEMA_VERSION).alias("schema_version"),
        F.lit(run_id).alias("ingestion_run_id"), F.lit(ingested_at).cast("timestamp").alias("ingested_at"),
        F.lit(is_simulated).alias("is_simulated"), F.lit(frn.SALES_UNIT).alias("sales_unit"),
        F.sha2(F.concat_ws("|", F.lit(identity), F.lit(split), F.col("store_id").cast("string"),
                           F.col("product_id").cast("string"), F.col("dt")), 256).alias("observation_key"),
    )


def ingest_bronze(spark: SparkSession, bronze_df: DataFrame, root: Path, *, split: str, source_sha256: str) -> dict:
    """Idempotent committed append: Delta skips a second commit with the same txnAppId/txnVersion."""
    path = str(root / BRONZE)
    app_id = f"stokora-frn-bronze-{split}-{source_sha256[:32]}"
    (bronze_df.write.format("delta").mode("append")
        .option("txnAppId", app_id).option("txnVersion", 1)
        .partitionBy("source_split").save(path))
    return {"split": split, "txn_app_id": app_id, "bronze_rows_total": spark.read.format("delta").load(path).count()}


def _reasons(df: DataFrame) -> DataFrame:
    st, hs = F.col("hours_stock_status"), F.col("hours_sale")
    any_null = F.lit(False)
    for name in frn.SOURCE_COLUMNS:
        any_null = any_null | F.col(name).isNull()
    parsed = F.try_to_timestamp(F.col("dt"), F.lit("yyyy-MM-dd"))
    bus_out = F.size(F.filter(F.slice(st, LO + 1, HI - LO), lambda x: x == frn.STOCKOUT_VALUE))
    checks = [
        ("INVALID_DATE", ~F.col("dt").rlike(r"^\d{4}-\d{2}-\d{2}$") | parsed.isNull()),
        ("HOURLY_LENGTH", (F.size(hs) != frn.HOURS) | (F.size(st) != frn.HOURS)),
        ("NEGATIVE_SALES", (F.col("sale_amount") < 0) | F.exists(hs, lambda x: x < 0)),
        ("STATUS_DOMAIN", F.exists(st, lambda x: ~x.isin(0, 1))),
        ("DAILY_HOURLY_MISMATCH", F.abs(F.col("sale_amount") - F.aggregate(hs, F.lit(0.0), lambda a, x: a + x))
         > F.lit(frn.DAILY_HOURLY_TOLERANCE)),
        ("STOCKOUT_COUNT_MISMATCH", (F.size(st) == frn.HOURS) & (F.col("stock_hour6_22_cnt") != bus_out)),
        ("DISCOUNT_RANGE", ~((F.col("discount") > 0) & (F.col("discount") <= 1))),
        ("FLAG_DOMAIN", ~F.col("activity_flag").isin(0, 1) | ~F.col("holiday_flag").isin(0, 1)),
        ("WEATHER_RANGE", (F.col("precpt") < 0) | (F.col("avg_wind_level") < 0)
         | (F.col("avg_humidity") < 0) | (F.col("avg_humidity") > 100)),
    ]
    row_reasons = F.array_compact(F.array(*[F.when(cond, F.lit(code)) for code, cond in checks]))
    dup = F.count(F.lit(1)).over(Window.partitionBy("source_split", "store_id", "product_id", "dt")) > 1
    reasons = F.when(any_null, F.array(F.lit("NULL_REQUIRED"))).otherwise(
        F.when(dup, F.array_union(row_reasons, F.array(F.lit("DUPLICATE_KEY")))).otherwise(row_reasons))
    return df.withColumn("quality_reasons", reasons).withColumn("_bus_out", bus_out).withColumn("_parsed", parsed)


def silver_frames(bronze: DataFrame) -> tuple[DataFrame, DataFrame]:
    checked = _reasons(bronze)
    accepted = checked.where(F.size("quality_reasons") == 0)
    out_h = F.col("_bus_out")
    silver = accepted.select(
        "dataset_identity", "source_revision", "source_split", "observation_key", "is_simulated",
        "city_id", "store_id", "management_group_id", "first_category_id", "second_category_id",
        "third_category_id", "product_id",
        F.col("_parsed").cast("date").alias("business_date"),
        F.col("sale_amount").alias("sales_normalized"), F.col("sales_unit"),
        F.col("hours_sale").alias("hourly_sales_normalized"), F.col("hours_stock_status").alias("hourly_stockout_flag"),
        out_h.alias("stockout_hours_business"),
        F.size(F.filter("hours_stock_status", lambda x: x == frn.STOCKOUT_VALUE)).alias("stockout_hours_24h"),
        ((F.lit(frn.BUSINESS_HOURS) - out_h) / F.lit(frn.BUSINESS_HOURS)).alias("availability_rate_business"),
        F.when(out_h == 0, "uncensored").when(out_h >= frn.BUSINESS_HOURS, "fully_censored_business_window")
         .otherwise("partially_censored").alias("censoring_class"),
        F.when(F.col("sale_amount") > 0, F.when(out_h == 0, "observed_positive").otherwise("observed_positive_censored"))
         .otherwise(F.when(out_h == 0, "observed_zero_available").otherwise("observed_zero_censored")).alias("sales_state"),
        "activity_flag", F.col("discount").alias("discount_ratio"),
        F.round(F.lit(1.0) - F.col("discount"), 10).alias("discount_rate_off"),
        (F.col("discount") < 1).alias("is_discounted"),
        F.col("holiday_flag").alias("non_working_day_flag"),
        "precpt", "avg_temperature", "avg_humidity", "avg_wind_level",
    ).withColumn("year_month", F.date_format("business_date", "yyyy-MM"))
    quarantine = checked.where(F.size("quality_reasons") > 0).select(
        "dataset_identity", "source_revision", "source_split", "observation_key", "is_simulated",
        "store_id", "product_id", "dt", "quality_reasons", "ingestion_run_id")
    return silver, quarantine


def consistency_checks(silver: DataFrame) -> dict:
    """Set-level checks reported (not row rejects): store-city, product hierarchy, split overlap."""
    store_city = silver.groupBy("store_id").agg(F.countDistinct("city_id").alias("n")).where("n > 1").count()
    hierarchy = (silver.groupBy("product_id")
                 .agg(F.countDistinct("management_group_id", "first_category_id", "second_category_id", "third_category_id").alias("n"))
                 .where("n > 1").count())
    keys = silver.select("source_split", "store_id", "product_id", "business_date")
    overlap = (keys.where("source_split = 'train'").drop("source_split")
               .join(keys.where("source_split = 'eval'").drop("source_split"), ["store_id", "product_id", "business_date"])
               .count())
    return {"stores_multi_city": store_city, "products_multi_hierarchy": hierarchy, "train_eval_key_overlap": overlap}


def gold_frames(silver: DataFrame) -> dict[str, DataFrame]:
    """Aggregated marts; the eval split is excluded from analytical marts (locked evaluation set)."""
    s = silver.where(F.col("source_split") == "train")
    stock = [
        F.count(F.lit(1)).alias("observed_days"),
        F.sum(F.when(F.col("stockout_hours_business") > 0, 1).otherwise(0)).alias("days_with_stockout"),
        F.sum(F.when(F.col("censoring_class") == "fully_censored_business_window", 1).otherwise(0)).alias("days_fully_out_business_window"),
        F.sum("stockout_hours_business").alias("stockout_hours_business"),
        (F.lit(frn.BUSINESS_HOURS) * F.count(F.lit(1))).alias("business_hours_observed"),
        F.sum("sales_normalized").alias("sales_normalized"),
    ]
    def finish(df):
        return (df.withColumn("stockout_frequency", F.col("days_with_stockout") / F.col("observed_days"))
                  .withColumn("availability_rate_business", F.lit(1.0) - F.col("stockout_hours_business") / F.col("business_hours_observed"))
                  .withColumn("sales_unit", F.lit(frn.SALES_UNIT)))
    series = finish(s.groupBy("store_id", "product_id", "city_id", "first_category_id").agg(
        *stock, F.min("business_date").alias("first_date"), F.max("business_date").alias("last_date")))
    series = series.withColumn("missing_days_in_span", F.datediff("last_date", "first_date") + 1 - F.col("observed_days"))
    hourly = (s.select("city_id", "first_category_id", F.posexplode("hourly_stockout_flag").alias("hour", "flag"))
               .groupBy("city_id", "first_category_id", "hour")
               .agg(F.count(F.lit(1)).alias("observations"), F.avg("flag").alias("stockout_share")))
    commercial = (s.withColumn("discount_band", F.when(~F.col("is_discounted"), "none")
                               .when(F.col("discount_rate_off") <= 0.10, "0-10%").when(F.col("discount_rate_off") <= 0.20, "10-20%")
                               .otherwise(">20%"))
                   .groupBy("activity_flag", "discount_band", "non_working_day_flag")
                   .agg(F.count(F.lit(1)).alias("observations"), F.avg("sales_normalized").alias("mean_sales_normalized"),
                        F.avg("stockout_hours_business").alias("mean_stockout_hours_business"),
                        F.avg(F.when(F.col("censoring_class") == "uncensored", F.col("sales_normalized"))).alias("mean_sales_normalized_uncensored"))
                   .withColumn("interpretation", F.lit("association observee, non causale")))
    daily = (s.groupBy("business_date", "city_id", "first_category_id")
              .agg(F.sum("sales_normalized").alias("sales_normalized"), F.count(F.lit(1)).alias("observations"),
                   F.avg(F.when(F.col("censoring_class") != "uncensored", 1.0).otherwise(0.0)).alias("censored_share"))
              .withColumn("sales_unit", F.lit(frn.SALES_UNIT)))
    product_rank = (finish(s.groupBy("product_id", "first_category_id").agg(*stock))
                    .withColumn("stockout_rank", F.dense_rank().over(Window.orderBy(F.desc("stockout_frequency"), "product_id"))))
    return {"series_stockout": series, "city_stockout": finish(s.groupBy("city_id").agg(*stock)),
            "category_stockout": finish(s.groupBy("first_category_id").agg(*stock)),
            "monthly_stockout": finish(s.groupBy("year_month").agg(*stock)),
            "hourly_stockout_profile": hourly, "commercial_events": commercial,
            "daily_sales": daily, "product_stockout_rank": product_rank}


LIFECYCLES = ("complete", "incomplete_full_span_with_gaps", "newly_introduced",
              "discontinued_or_suspended", "introduced_then_discontinued_or_suspended")
HIERARCHY_KEY = ("management_group_id", "first_category_id", "second_category_id", "third_category_id")


def train_window(silver: DataFrame) -> tuple[dt.date, dt.date]:
    """Dataset window of the train split (one bounded aggregate row)."""
    row = silver.where(F.col("source_split") == "train").agg(F.min("business_date").alias("lo"),
                                                             F.max("business_date").alias("hi")).first()
    return row["lo"], row["hi"]


def series_lifecycle_frame(silver: DataFrame, window_start: dt.date, window_end: dt.date) -> DataFrame:
    """One row per (store, product) of the train split: observation span, gaps and lifecycle class.

    Distributed equivalent of pipelines.realdata.history.SeriesHistory (the pure-Python oracle). Missing days are
    counted, never filled: a day without a row is unknown, not a zero sale. "discontinued_or_suspended" only means
    "no observation after the last one inside the window"; a permanent delisting cannot be identified.
    """
    s = silver.where(F.col("source_split") == "train").select("store_id", "product_id", "business_date")
    w = Window.partitionBy("store_id", "product_id").orderBy("business_date")
    gaps = (s.withColumn("gap_days", F.datediff("business_date", F.lag("business_date").over(w)) - 1)
              .where(F.col("gap_days") > 0))
    gap_stats = gaps.groupBy("store_id", "product_id").agg(
        F.count(F.lit(1)).alias("internal_gap_runs"), F.max("gap_days").alias("longest_internal_gap_days"))
    ws, we = F.lit(window_start).cast("date"), F.lit(window_end).cast("date")
    base = s.groupBy("store_id", "product_id").agg(
        F.min("business_date").alias("first_observed"), F.max("business_date").alias("last_observed"),
        F.countDistinct("business_date").alias("observed_days"))
    starts, ends = F.col("first_observed") == ws, F.col("last_observed") == we
    internal = F.datediff("last_observed", "first_observed") + 1 - F.col("observed_days")
    return (base.join(gap_stats, ["store_id", "product_id"], "left")
            .withColumn("internal_missing_days", internal)
            .withColumn("before_first_days", F.datediff("first_observed", ws))
            .withColumn("after_last_days", F.datediff(we, "last_observed"))
            .withColumn("internal_gap_runs", F.coalesce("internal_gap_runs", F.lit(0)))
            .withColumn("longest_internal_gap_days", F.coalesce("longest_internal_gap_days", F.lit(0)))
            .withColumn("lifecycle", F.when(starts & ends, F.when(internal == 0, "complete")
                                            .otherwise("incomplete_full_span_with_gaps"))
                        .when(ends, "newly_introduced").when(starts, "discontinued_or_suspended")
                        .otherwise("introduced_then_discontinued_or_suspended"))
            .withColumn("window_start", ws).withColumn("window_end", we))


def grid_decomposition_frame(lifecycle: DataFrame, window_start: dt.date, window_end: dt.date) -> dict:
    """Exact closure of the series x day grid: missing = internal + before first + after last (one bounded row)."""
    agg = lifecycle.agg(F.count(F.lit(1)).alias("series"), F.sum("observed_days").alias("observed"),
                        F.sum("internal_missing_days").alias("internal_missing"),
                        F.sum("internal_gap_runs").alias("internal_gap_runs"),
                        F.sum("before_first_days").alias("before_first"), F.sum("after_last_days").alias("after_last"),
                        *[F.sum(F.when(F.col("lifecycle") == c, 1).otherwise(0)).alias(c) for c in LIFECYCLES]).first()
    out = {k: int(agg[k] or 0) for k in ("series", "observed", "internal_missing", "internal_gap_runs",
                                         "before_first", "after_last")}
    out["window"] = [window_start.isoformat(), window_end.isoformat()]
    out["days_in_window"] = (window_end - window_start).days + 1
    out["grid_cells"] = out["series"] * out["days_in_window"]
    out["missing"] = out["grid_cells"] - out["observed"]
    out["lifecycle_counts"] = {c: int(agg[c] or 0) for c in LIFECYCLES}
    if out["missing"] != out["internal_missing"] + out["before_first"] + out["after_last"]:
        raise AssertionError("grid decomposition does not close")
    if sum(out["lifecycle_counts"].values()) != out["series"]:
        raise AssertionError("lifecycle classes do not partition the series")
    return out


def hierarchy_dimension(silver: DataFrame) -> DataFrame:
    """Product hierarchy keyed by the full path, never by a single level.

    A level-3 category id can sit under several parent paths (FreshRetailNet-LT: N3 161 under N2 37 / N1 13 and
    under N2 59 / N1 23). The composite `category_path_key` keeps those paths apart; `shared_level3_id` flags the id
    without choosing a parent. Each product must map to exactly one path (see consistency_checks).
    """
    paths = silver.select(*HIERARCHY_KEY, "product_id").distinct()
    per_path = paths.groupBy(*HIERARCHY_KEY).agg(F.countDistinct("product_id").alias("products"))
    parents = (per_path.groupBy("third_category_id")
               .agg(F.countDistinct("management_group_id", "first_category_id", "second_category_id").alias("parent_paths")))
    return (per_path.join(parents, "third_category_id")
            .withColumn("category_path_key", F.concat_ws("/", *[F.col(c).cast("string") for c in HIERARCHY_KEY]))
            .withColumn("shared_level3_id", F.col("parent_paths") > 1)
            .select("category_path_key", *HIERARCHY_KEY, "products", "parent_paths", "shared_level3_id"))


def category_path_stockout(silver: DataFrame) -> DataFrame:
    """Gold by full category path: a shared level-3 id is never merged across parents (no double counting)."""
    s = silver.where(F.col("source_split") == "train")
    return (s.groupBy(*HIERARCHY_KEY)
            .agg(F.countDistinct("product_id").alias("products"), F.count(F.lit(1)).alias("observed_days"),
                 F.sum("sales_normalized").alias("sales_normalized"),
                 F.sum(F.when(F.col("stockout_hours_business") > 0, 1).otherwise(0)).alias("days_with_stockout"))
            .withColumn("category_path_key", F.concat_ws("/", *[F.col(c).cast("string") for c in HIERARCHY_KEY]))
            .withColumn("stockout_frequency", F.col("days_with_stockout") / F.col("observed_days"))
            .withColumn("sales_unit", F.lit(frn.SALES_UNIT)))


def publish_lifecycle(spark: SparkSession, root: Path, silver_t: DataFrame,
                      window: tuple[dt.date, dt.date] | None = None) -> dict:
    """Silver lifecycle / hierarchy tables and their reconciliation (train split only, eval stays locked).

    `window` must be the dataset window when silver_t is a series sample: a sample's own min/max dates would
    misclassify series (e.g. a "complete" series looks "discontinued" if no sampled series reaches the last day).
    """
    lo, hi = window or train_window(silver_t)
    tables = {"series_lifecycle": series_lifecycle_frame(silver_t, lo, hi),
              "hierarchy_paths": hierarchy_dimension(silver_t.where(F.col("source_split") == "train")),
              "category_path_stockout": category_path_stockout(silver_t)}
    counts = {}
    for name, frame in tables.items():
        frame.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(root / GOLD / name))
        counts[name] = spark.read.format("delta").load(str(root / GOLD / name)).count()
    lifecycle = spark.read.format("delta").load(str(root / GOLD / "series_lifecycle"))
    paths = spark.read.format("delta").load(str(root / GOLD / "hierarchy_paths"))
    shared = [r.asDict() for r in paths.where("shared_level3_id").orderBy("category_path_key").limit(50).collect()]
    by_path = spark.read.format("delta").load(str(root / GOLD / "category_path_stockout"))
    totals = silver_t.where(F.col("source_split") == "train").agg(
        F.countDistinct("product_id").alias("p"), F.count(F.lit(1)).alias("d"), F.sum("sales_normalized").alias("s")).first()
    path_totals = by_path.agg(F.sum("products").alias("p"), F.sum("observed_days").alias("d"),
                              F.sum("sales_normalized").alias("s")).first()
    return {"rows": counts, "grid_decomposition": grid_decomposition_frame(lifecycle, lo, hi),
            "shared_level3_paths": shared,
            "category_path_reconciliation": {
                "silver_products": int(totals["p"]), "path_products": int(path_totals["p"] or 0),
                "silver_observed_days": int(totals["d"]), "path_observed_days": int(path_totals["d"] or 0),
                "sales_abs_diff": abs(float(totals["s"] or 0) - float(path_totals["s"] or 0))}}


def publish(spark: SparkSession, root: Path, silver: DataFrame, quarantine: DataFrame, *, run_id: str,
            identity: str, revision: str, is_simulated: bool, window: tuple[dt.date, dt.date] | None = None) -> dict:
    (silver.write.format("delta").mode("overwrite").option("overwriteSchema", "true")
        .partitionBy("source_split").save(str(root / SILVER)))
    quarantine.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(root / QUARANTINE))
    silver_t = spark.read.format("delta").load(str(root / SILVER))
    counts = {}
    for name, frame in gold_frames(silver_t).items():
        frame.write.format("delta").mode("overwrite").option("overwriteSchema", "true").save(str(root / GOLD / name))
        counts[name] = spark.read.format("delta").load(str(root / GOLD / name)).count()
    q = spark.read.format("delta").load(str(root / QUARANTINE))
    reasons = {r["reason"]: r["n"] for r in q.select(F.explode("quality_reasons").alias("reason")).groupBy("reason")
               .agg(F.count(F.lit(1)).alias("n")).collect()}  # bounded: at most len(REASONS) rows
    publication = {
        "run_id": run_id, "dataset_identity": identity, "source_revision": revision, "is_simulated": is_simulated,
        "published_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "silver_rows": silver_t.count(), "quarantine_rows": q.count(), "quarantine_reasons": reasons,
        "gold_rows": counts, "consistency": consistency_checks(silver_t),
        "lifecycle": publish_lifecycle(spark, root, silver_t, window),
        "sales_unit": frn.SALES_UNIT, "attribution": frn.ATTRIBUTION,
    }
    (root / "_publication.json").write_text(json.dumps(publication, indent=2, default=str), encoding="utf-8")
    return publication


def write_fixture_source(spark: SparkSession, out: Path) -> dict:
    rows = frn.synthetic_fixture_rows()
    paths = {}
    for split, data in rows.items():
        target = out / "fixture_source" / split
        spark.createDataFrame(data, SOURCE_SCHEMA).coalesce(1).write.mode("overwrite").parquet(str(target))
        paths[split] = target
    return paths


def _dir_digest(path: Path) -> str:
    digest = hashlib.sha256()
    for part in sorted(p for p in path.rglob("*.parquet")):
        digest.update(part.read_bytes())
    return digest.hexdigest()


def run_fixture(out: Path) -> dict:
    spark = spark_session("stokora-frn-fixture")
    try:
        paths = write_fixture_source(spark, out)
        run_id = f"frn-fixture-{uuid.uuid4().hex[:12]}"
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        loads = []
        for _attempt in (1, 2):  # second pass proves idempotent replay
            for split, path in paths.items():
                sha = _dir_digest(path)
                frame = bronze_frame(spark.read.parquet(str(path)), split=split, source_file=f"fixture/{split}",
                                     source_sha256=sha, revision="synthetic-fixture-v1", run_id=run_id,
                                     ingested_at=now, is_simulated=True, identity=frn.FIXTURE_IDENTITY)
                loads.append(ingest_bronze(spark, frame, out, split=split, source_sha256=sha))
        bronze = spark.read.format("delta").load(str(out / BRONZE))
        silver, quarantine = silver_frames(bronze)
        result = publish(spark, out, silver, quarantine, run_id=run_id, identity=frn.FIXTURE_IDENTITY,
                         revision="synthetic-fixture-v1", is_simulated=True)
        result["bronze_loads"] = loads
        return result
    finally:
        spark.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fixture", action="store_true", help="synthetic fixture (is_simulated)")
    mode.add_argument("--source", type=Path, help="real dataset root (security-gated)")
    args = parser.parse_args(argv)
    if args.source:
        frn.require_real_data_runtime_clearance()
        # Real data is processed only by the workload runner (selection manifest, idempotent Bronze, reconciliation).
        # Never fall back to the synthetic fixture for a real-source request.
        raise frn.SourceError("real-source ingestion runs through `python -m pipelines.batch.frn_real`; "
                              "this entry point only builds the synthetic fixture", code="UNSUPPORTED_ENTRYPOINT")
    print(json.dumps(run_fixture(args.output), indent=2, default=str))


if __name__ == "__main__":
    main()
