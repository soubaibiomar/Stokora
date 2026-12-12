"""Publication gate for accepted FreshRetailNet training observations."""

import json
from pathlib import Path
from sys import float_info

from pyspark.sql import functions as F

from pipelines.adapters import freshretailnet as frn


def validate_train_silver(silver, window, report_path: Path):
    """Evaluate Spark aggregates through GX and keep raw observations on Spark."""
    import great_expectations as gx
    import pandas as pd

    fields = {
        "dataset_identity": "string", "source_revision": "string", "source_split": "string",
        "observation_key": "string", "is_simulated": "boolean", "business_date": "date",
        "sales_unit": "string", "sales_normalized": "double",
        "stockout_hours_business": "int", "stockout_hours_24h": "int",
        "hourly_sales_normalized": "array<double>", "hourly_stockout_flag": "array<int>",
        **dict.fromkeys(("store_id", "city_id", "product_id", "management_group_id",
                         "first_category_id", "second_category_id", "third_category_id"), "bigint"),
    }
    actual = dict(silver.dtypes)
    schema_errors = [name for name, expected in fields.items() if actual.get(name) != expected]
    checks = {}
    if not schema_errors:
        null_fields = F.lit(False)
        for name in fields:
            null_fields = null_fields | F.col(name).isNull()
        failures = {
            "required_values": null_fields,
            "provenance": (F.col("dataset_identity") != frn.DATASET_IDENTITY)
            | (F.col("source_revision") != frn.PINNED_REVISION) | (F.col("source_split") != "train")
            | F.col("is_simulated") | (F.col("sales_unit") != frn.SALES_UNIT),
            "dates": ~F.col("business_date").between(*window),
            "sales": ~F.col("sales_normalized").between(0, float_info.max),
            "stockout": ~F.col("stockout_hours_business").between(0, frn.BUSINESS_HOURS)
            | ~F.col("stockout_hours_24h").between(0, 24)
            | (F.col("stockout_hours_business") > F.col("stockout_hours_24h"))
            | (F.size("hourly_sales_normalized") != frn.HOURS) | (F.size("hourly_stockout_flag") != frn.HOURS)
            | F.exists("hourly_stockout_flag", lambda item: item.isNull() | ~item.isin(0, 1))
            | F.exists("hourly_sales_normalized", lambda item: item.isNull() | ~item.between(0, float_info.max)),
        }
        summary = silver.agg(
            F.count("*").alias("rows"),
            (F.count("*") - F.countDistinct("observation_key")).alias("duplicate_observations"),
            (F.count("*") - F.countDistinct("store_id", "product_id", "business_date")).alias("duplicate_business_keys"),
            *(F.count(F.when(condition, 1)).alias(name) for name, condition in failures.items()),
        ).first().asDict()
        dimensions = (
            ("store_id", ("city_id",), "store_city_conflicts"),
            ("product_id", ("management_group_id", "first_category_id", "second_category_id",
                            "third_category_id"), "product_hierarchy_conflicts"),
        )
        for key, levels, name in dimensions:
            summary[name] = (silver.groupBy(key)
                             .agg(F.countDistinct(*levels).alias("definitions"))
                             .where(F.col("definitions") > 1).count())

        context = gx.get_context(mode="ephemeral")
        source = context.data_sources.add_pandas("freshretailnet_gate")
        batch = source.add_dataframe_asset("silver_summary").add_batch_definition_whole_dataframe("current").get_batch(
            batch_parameters={"dataframe": pd.DataFrame([summary])},
        )
        for name, value in summary.items():
            expectation = gx.expectations.ExpectColumnValuesToBeBetween(
                column=name, min_value=1 if name == "rows" else 0, max_value=None if name == "rows" else 0,
            )
            result = batch.validate(expectation, result_format="BOOLEAN_ONLY")
            checks[name] = {"observed": value, "success": bool(result.success)}

    accepted = not schema_errors and all(check["success"] for check in checks.values())
    report = {"gate": "PASS" if accepted else "FAIL", "great_expectations_version": gx.__version__,
              "schema_errors": schema_errors, "checks": checks}
    temporary = report_path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2), encoding="utf-8")
    temporary.replace(report_path)
    if not accepted:
        raise ValueError("FreshRetailNet Silver publication blocked by its quality gate")
    return report
