"""Validate Silver sales facts via distributed Spark SQL (SCALE-01B) or legacy pandas GX."""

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
