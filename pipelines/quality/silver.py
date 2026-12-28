"""Validate Silver sales facts via distributed Spark SQL (SCALE-01B), pandas GX, or Silver business GX gate."""

import json
from pathlib import Path

from pyspark.sql import functions as F

REQUIRED_COLUMNS = ["tenant", "site", "dataset", "event_id", "product", "day", "quantity", "currency"]
ALLOWED_CURRENCIES = ("USD", "MAD", "GBP", "EUR")
MIN_QUANTITY = 0
MAX_QUANTITY = 999999999
EXPECTATION_COUNT = 11


def validate_spark(df):
    """Evaluate all 11 Silver quality expectations natively in Spark without driver collection."""
    missing_cols = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing_cols:
        raise ValueError(f"silver_quality_gate:MissingColumns:{','.join(missing_cols)}")

    agg_exprs = [
        F.sum(F.when(F.col(name).isNull(), 1).otherwise(0)).alias(f"null_{name}")
        for name in REQUIRED_COLUMNS
    ]
    agg_exprs.append(
        F.sum(
            F.when(
                F.col("quantity").isNotNull()
                & ((F.col("quantity") < F.lit(MIN_QUANTITY)) | (F.col("quantity") > F.lit(MAX_QUANTITY))),
                1,
            ).otherwise(0)
        ).alias("bad_quantity")
    )
    agg_exprs.append(
        F.sum(
            F.when(
                F.col("currency").isNotNull() & ~F.col("currency").isin(*ALLOWED_CURRENCIES),
                1,
            ).otherwise(0)
        ).alias("bad_currency")
    )
    summary = df.agg(*agg_exprs).first()
    if summary is not None:
        for name in REQUIRED_COLUMNS:
            if (summary[f"null_{name}"] or 0) > 0:
                raise ValueError("silver_quality_gate:ExpectColumnValuesToNotBeNull")
        if (summary["bad_quantity"] or 0) > 0:
            raise ValueError("silver_quality_gate:ExpectColumnValuesToBeBetween")
        if (summary["bad_currency"] or 0) > 0:
            raise ValueError("silver_quality_gate:ExpectColumnValuesToBeInSet")

    dup = (
        df.groupBy("dataset", "tenant", "site", "event_id")
        .count()
        .where(F.col("count") > 1)
        .limit(1)
        .count()
    )
    if dup > 0:
        raise ValueError("silver_quality_gate:ExpectCompoundColumnsToBeUnique")
    return EXPECTATION_COUNT


def validate_pandas(facts):
    """Legacy driver-side pandas Great Expectations path (retained for equivalence tests and list callers)."""
    import great_expectations as gx
    import pandas as pd

    data = pd.DataFrame(facts, columns=REQUIRED_COLUMNS)
    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas("silver")
    batch = source.add_dataframe_asset("sales").add_batch_definition_whole_dataframe("current").get_batch(
        batch_parameters={"dataframe": data},
    )
    exp = gx.expectations
    expectations = [
        *(exp.ExpectColumnValuesToNotBeNull(column=name) for name in REQUIRED_COLUMNS),
        exp.ExpectCompoundColumnsToBeUnique(column_list=["dataset", "tenant", "site", "event_id"]),
        exp.ExpectColumnValuesToBeBetween(column="quantity", min_value=MIN_QUANTITY, max_value=MAX_QUANTITY),
        exp.ExpectColumnValuesToBeInSet(column="currency", value_set=list(ALLOWED_CURRENCIES)),
    ]
    for expectation in expectations:
        if not batch.validate(expectation, result_format="BOOLEAN_ONLY").success:
            raise ValueError(f"silver_quality_gate:{type(expectation).__name__}")
    return len(expectations)


def validate(facts):
    """Dispatch to Spark-native distributed validation for DataFrames, pandas GX for Python lists."""
    if hasattr(facts, "agg") and hasattr(facts, "groupBy"):
        return validate_spark(facts)
    return validate_pandas(facts)


def validate_business_silver_gx(
    silver_bundle: dict,
    report_path: Path | None = None,
    *,
    strict: bool = True,
    allow_quarantine: bool = False,
) -> dict:
    """Evaluate Spark-aggregated Silver business invariants through Great Expectations without driver OOM.

    Follows the exact repo pattern in pipelines/quality/freshretailnet.py: raw Silver DataFrames stay
    distributed on Spark, only a 1-row scalar summary DataFrame is validated through pinned
    great_expectations==1.19.0, and a structured JSON quality report is written atomically when requested.
    """
    import great_expectations as gx
    import pandas as pd

    sites_df = silver_bundle["sim_sites"]
    cal_df = silver_bundle["sim_calendar_events"]
    cat_df = silver_bundle["sim_product_catalog"]
    sales_df = silver_bundle["sim_sales_daily"]
    inv_df = silver_bundle["sim_inventory_daily"]
    quar_df = silver_bundle["quarantine"]

    cat_agg = cat_df.agg(
        F.count("*").alias("catalog_rows"),
        F.sum(
            F.when(
                F.col("unit_acquisition_cost").isNull()
                | F.col("sell_price").isNull()
                | (F.col("unit_acquisition_cost") <= 0)
                | (F.col("unit_acquisition_cost") >= F.col("sell_price")),
                1,
            ).otherwise(0)
        ).alias("cost_ge_sell_price_violations"),
        F.sum(F.when(~F.coalesce(F.col("is_simulated"), F.lit(False)), 1).otherwise(0)).alias("cat_non_sim"),
    ).first()

    sales_agg = sales_df.agg(
        F.count("*").alias("sales_rows"),
        F.sum(
            F.when(
                ~F.coalesce(F.col("is_missing_observation"), F.lit(False))
                & (F.col("units_sold").isNull() | (F.col("units_sold") < 0)),
                1,
            ).otherwise(0)
        ).alias("negative_or_null_sales_violations"),
        F.sum(
            F.when(
                F.coalesce(F.col("is_missing_observation"), F.lit(False)) & F.col("units_sold").isNotNull(),
                1,
            ).otherwise(0)
        ).alias("missing_obs_nonnull_sales"),
        F.sum(F.when(~F.coalesce(F.col("is_simulated"), F.lit(False)), 1).otherwise(0)).alias("sales_non_sim"),
    ).first()

    inv_agg = inv_df.agg(
        F.count("*").alias("inventory_rows"),
        F.sum(F.when(F.col("closing_inventory") < 0, 1).otherwise(0)).alias("negative_closing_inventory"),
        F.sum(
            F.when(
                F.col("closing_inventory")
                != (
                    F.col("opening_inventory")
                    + F.col("incoming_receipts")
                    + F.col("stock_adjustments")
                    - F.col("fulfilled_sales")
                ),
                1,
            ).otherwise(0)
        ).alias("inventory_conservation_violations"),
        F.sum(F.when(~F.coalesce(F.col("is_simulated"), F.lit(False)), 1).otherwise(0)).alias("inv_non_sim"),
    ).first()

    dup_sales = (
        sales_df.groupBy("dataset", "tenant_id", "site_id", "product_id", "business_date")
        .count()
        .where(F.col("count") > 1)
        .count()
    )
    dup_inv = (
        inv_df.groupBy("dataset", "tenant_id", "site_id", "product_id", "business_date")
        .count()
        .where(F.col("count") > 1)
        .count()
    )

    quar_rows = quar_df.count()
    quar_breakdown = [
        {"source_table": r.source_table, "reason": r.reason, "count": int(r["count"])}
        for r in quar_df.groupBy("source_table", "reason").count().orderBy("source_table", "reason").limit(50).collect()
    ]

    summary = {
        "sites_rows": int(sites_df.count()),
        "calendar_rows": int(cal_df.count()),
        "catalog_rows": int(cat_agg["catalog_rows"] or 0),
        "sales_rows": int(sales_agg["sales_rows"] or 0),
        "inventory_rows": int(inv_agg["inventory_rows"] or 0),
        "quarantine_rows": int(quar_rows),
        "cost_ge_sell_price_violations": int(cat_agg["cost_ge_sell_price_violations"] or 0),
        "negative_or_null_sales_violations": int(sales_agg["negative_or_null_sales_violations"] or 0),
        "missing_obs_nonnull_sales": int(sales_agg["missing_obs_nonnull_sales"] or 0),
        "negative_closing_inventory": int(inv_agg["negative_closing_inventory"] or 0),
        "inventory_conservation_violations": int(inv_agg["inventory_conservation_violations"] or 0),
        "duplicate_sales_keys": int(dup_sales),
        "duplicate_inventory_keys": int(dup_inv),
        "non_simulated_rows": int((cat_agg["cat_non_sim"] or 0) + (sales_agg["sales_non_sim"] or 0) + (inv_agg["inv_non_sim"] or 0)),
    }

    bounds = {
        "sites_rows": (1, None),
        "calendar_rows": (1, None),
        "catalog_rows": (1, None),
        "sales_rows": (1, None),
        "inventory_rows": (1, None),
        "quarantine_rows": (0, None) if allow_quarantine else (0, 0),
        "cost_ge_sell_price_violations": (0, 0),
        "negative_or_null_sales_violations": (0, 0),
        "missing_obs_nonnull_sales": (0, 0),
        "negative_closing_inventory": (0, 0),
        "inventory_conservation_violations": (0, 0),
        "duplicate_sales_keys": (0, 0),
        "duplicate_inventory_keys": (0, 0),
        "non_simulated_rows": (0, 0),
    }

    context = gx.get_context(mode="ephemeral")
    source = context.data_sources.add_pandas("silver_business_gate")
    batch = (
        source.add_dataframe_asset("silver_summary")
        .add_batch_definition_whole_dataframe("current")
        .get_batch(batch_parameters={"dataframe": pd.DataFrame([summary])})
    )
    checks = {}
    failed = []
    for name, (min_v, max_v) in bounds.items():
        expectation = gx.expectations.ExpectColumnValuesToBeBetween(
            column=name,
            min_value=min_v,
            max_value=max_v,
        )
        ok = bool(batch.validate(expectation, result_format="BOOLEAN_ONLY").success)
        checks[name] = {"observed": summary[name], "min_value": min_v, "max_value": max_v, "success": ok}
        if not ok:
            failed.append(name)

    accepted = len(failed) == 0
    report = {
        "gate": "PASS" if accepted else "FAIL",
        "great_expectations_version": gx.__version__,
        "engine": "spark_aggregated_gx_ephemeral",
        "strict": strict,
        "allow_quarantine": allow_quarantine,
        "checks": checks,
        "failed_checks": failed,
        "quarantine_breakdown": quar_breakdown,
    }

    if report_path is not None:
        out = Path(report_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(out.suffix + ".tmp")
        tmp.write_text(json.dumps(report, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(out)

    if not accepted and strict:
        raise ValueError(f"silver_business_quality_gate:FAIL:{','.join(failed)}")
    return report
