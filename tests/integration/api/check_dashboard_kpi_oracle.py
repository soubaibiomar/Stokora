"""Compute independent inventory KPI expectations for the mounted STEP 09 synthetic fixture."""

from collections import defaultdict
import json
import math
from statistics import mean

from pyspark.sql import functions as F

from pipelines.storage.bronze import spark_session

spark = spark_session()
try:
    root = "/data/business_gold"
    load = lambda table: spark.read.format("delta").load(f"{root}/{table}")
    manifest = (load("business_snapshot_manifest").where("is_simulated AND status = 'committed'")
                .orderBy(F.desc("published_at"), F.desc("publish_attempt_id")).first())
    selection = (F.col("tenant_id") == "SIM_A") & (F.col("snapshot_id") == manifest.snapshot_id)
    selection &= F.col("publish_attempt_id") == manifest.publish_attempt_id
    groups = defaultdict(list)
    for row in load("inventory_daily_metrics").where(selection).collect():
        groups[(row.site_id, row.product_id, row.period_month)].append(row)
    assert groups and any(row.is_missing_observation for rows in groups.values() for row in rows)
    total_days = 0
    expected = {}
    for key, rows in groups.items():
        sales = [row.units_sold for row in rows if not row.is_missing_observation]
        stock = mean(row.closing_inventory for row in rows)
        coverage = [float(row.coverage_days) for row in rows if row.coverage_days is not None]
        if key[0] == "SIM_SITE_1":
            total_days += sum(row.is_stockout and not row.is_missing_observation for row in rows)
        expected["/".join(key)] = {
            "availability_rate": 1 - sum(row.is_stockout for row in rows) / len(rows),
            "inventory_turnover": sum(sales) / stock if sales and stock else None,
            "avg_inventory_value_at_cost": float(mean(row.closing_inventory * row.unit_acquisition_cost for row in rows)),
            "avg_coverage_days": mean(coverage) if coverage else None,
            "missing_days": len(rows) - len(sales),
        }
    published = load("inventory_period_metrics").where(selection).collect()
    assert len(published) == len(expected)
    for row in published:
        item = expected["/".join((row.site_id, row.product_id, row.period_month))]
        for field, value in item.items():
            actual = row[field]
            if field == "inventory_turnover" and row.observed_days == 0:
                continue  # Old snapshots precede the all-missing guard; the API must normalize them.
            assert actual is None if value is None else math.isclose(float(actual), value, abs_tol=0.000001), (field, actual, value)
    forecast = "/data/forecasts"
    forecast_manifest = (spark.read.format("delta").load(f"{forecast}/forecast_snapshot_manifest")
                         .where("is_simulated AND status = 'committed'")
                         .orderBy(F.desc("published_at"), F.desc("publish_attempt_id")).first())
    model_metrics = spark.read.format("delta").load(f"{forecast}/model_evaluation_metrics")
    model = (model_metrics.where((F.col("snapshot_id") == forecast_manifest.snapshot_id)
                    & (F.col("publish_attempt_id") == forecast_manifest.publish_attempt_id)
                    & (F.col("model_role") == "selected_7d_forecaster"))
             .select("model_name", "mae", "rmse", "wape", "mase").first())
    print(json.dumps({"snapshot": manifest.snapshot_id, "inventory": expected,
                      "cumulative_stockout_days": total_days, "model": model.asDict(),
                      "model_metrics_have_tenant": "tenant_id" in model_metrics.columns}))
finally:
    spark.stop()
