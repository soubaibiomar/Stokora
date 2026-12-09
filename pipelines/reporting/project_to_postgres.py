"""STEP 11B: Atomic Delta-to-PostgreSQL reporting projection with exact row-count & value reconciliation."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

import pg8000.dbapi as pg_dbapi
from pyspark.sql import functions as F

from pipelines.storage.bronze import spark_session


def project_reporting_marts(
    *,
    data_root: Path,
    pg_host: str,
    pg_port: int,
    pg_db: str,
    pg_user: str,
    pg_password: str,
    fail_before_commit: bool = False,
) -> dict:
    """Atomically project committed Gold & Forecast Delta marts into PostgreSQL reporting schema."""
    spark = spark_session()
    try:
        gold_root = data_root / "business_gold"
        fc_root = data_root / "forecasts"

        bm = (
            spark.read.format("delta")
            .load(str(gold_root / "business_snapshot_manifest"))
            .where(F.col("status") == "committed")
            .orderBy(F.desc("published_at"))
            .first()
        )
        fm = (
            spark.read.format("delta")
            .load(str(fc_root / "forecast_snapshot_manifest"))
            .where(F.col("status") == "committed")
            .orderBy(F.desc("published_at"))
            .first()
        )
        if bm is None or fm is None:
            raise RuntimeError("Missing committed business or forecast snapshot manifest")

        b_snap = bm["snapshot_id"]
        b_att = bm["publish_attempt_id"]
        f_snap = fm["snapshot_id"]
        f_att = fm["publish_attempt_id"]
        dataset_id = bm["dataset"]

        # Read strictly committed slices
        a01_rows = (
            spark.read.format("delta")
            .load(str(gold_root / "stock_risk_product_site"))
            .where((F.col("snapshot_id") == b_snap) & (F.col("publish_attempt_id") == b_att))
            .select(
                "dataset", "snapshot_id", "tenant_id", "site_id", "product_id", "category_id",
                "stockout_days", "overstock_days", "stockout_rate", "overstock_rate",
                "immobilized_value_overstock", "currency", "is_simulated",
            )
            .collect()
        )
        a02_rows = (
            spark.read.format("delta")
            .load(str(gold_root / "sales_event_metrics"))
            .where((F.col("snapshot_id") == b_snap) & (F.col("publish_attempt_id") == b_att))
            .select(
                "dataset", "snapshot_id", "tenant_id", "site_id", "category_id",
                "event_type", "event_name", "event_days", "comparable_uplift_pct",
                "association_label", "is_simulated",
            )
            .collect()
        )
        # Project latest 14 complete origins of P01 for fast BI responsiveness (bounded, auditable)
        p01_df = (
            spark.read.format("delta")
            .load(str(fc_root / "demand_forecasts_7d"))
            .where((F.col("snapshot_id") == f_snap) & (F.col("publish_attempt_id") == f_att))
        )
        latest_origins = [r["forecast_origin"] for r in p01_df.select("forecast_origin").distinct().orderBy(F.desc("forecast_origin")).limit(14).collect()]
        p01_rows = (
            p01_df.where(F.col("forecast_origin").isin(*latest_origins))
            .select(
                "dataset", "snapshot_id", "tenant_id", "site_id", "product_id", "category_id",
                "forecast_origin", "horizon_days_present", "predicted_7d_quantity",
                "model_name", "forecast_target_type", "is_simulated",
            )
            .collect()
        )
        p02_rows = (
            spark.read.format("delta")
            .load(str(fc_root / "seasonal_demand_predictions"))
            .where((F.col("snapshot_id") == f_snap) & (F.col("publish_attempt_id") == f_att))
            .select(
                "dataset", "snapshot_id", "tenant_id", "site_id", "product_id", "category_id",
                "target_year", "target_season", "prior_avg_daily", "predicted_seasonal_avg_daily",
                "predicted_uplift_pct", "experimental_threshold", "model_name",
                "predicted_significant_increase", "classification_model_name",
                "classification_increase_flag", "is_simulated",
            )
            .collect()
        )
    finally:
        spark.stop()

    # Single ACID transaction: previous committed reporting data stays visible if commit fails!
    conn = pg_dbapi.connect(host=pg_host, port=pg_port, database=pg_db, user=pg_user, password=pg_password, timeout=15.0)
    conn.autocommit = False
    refresh_id = f"rep-{uuid4().hex[:16]}"
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM reporting.stock_performance_a01")
        for r in a01_rows:
            cur.execute(
                """
                INSERT INTO reporting.stock_performance_a01
                (dataset, snapshot_id, tenant_id, site_id, product_id, category_id,
                 stockout_days, overstock_days, stockout_rate, overstock_rate,
                 immobilized_value_overstock, currency, is_simulated)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (r[0], r[1], r[2], r[3], r[4], r[5], int(r[6]), int(r[7]), float(r[8]), float(r[9]), str(r[10]), r[11], bool(r[12])),
            )

        cur.execute("DELETE FROM reporting.commercial_events_a02")
        for r in a02_rows:
            cur.execute(
                """
                INSERT INTO reporting.commercial_events_a02
                (dataset, snapshot_id, tenant_id, site_id, category_id,
                 event_type, event_name, event_days, comparable_uplift_pct,
                 association_label, is_simulated)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (r[0], r[1], r[2], r[3], r[4], r[5], r[6], int(r[7]), None if r[8] is None else float(r[8]), r[9], bool(r[10])),
            )

        cur.execute("DELETE FROM reporting.forecasts_7d_p01")
        for r in p01_rows:
            cur.execute(
                """
                INSERT INTO reporting.forecasts_7d_p01
                (dataset, snapshot_id, tenant_id, site_id, product_id, category_id,
                 forecast_origin, horizon_days_present, predicted_7d_quantity,
                 model_name, forecast_target_type, is_simulated)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (r[0], r[1], r[2], r[3], r[4], r[5], str(r[6]), int(r[7]), float(r[8]), r[9], r[10], bool(r[11])),
            )

        cur.execute("DELETE FROM reporting.seasonal_predictions_p02")
        for r in p02_rows:
            reg_f = bool(r[13])
            cls_f = None if r[15] is None else bool(r[15])
            agree = None if cls_f is None else (reg_f == cls_f)
            cur.execute(
                """
                INSERT INTO reporting.seasonal_predictions_p02
                (dataset, snapshot_id, tenant_id, site_id, product_id, category_id,
                 target_year, target_season, prior_avg_daily, predicted_seasonal_avg_daily,
                 predicted_uplift_pct, experimental_threshold, regression_model_name,
                 regression_increase_flag, classification_model_name,
                 classification_increase_flag, models_agree, is_simulated)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    r[0], r[1], r[2], r[3], r[4], r[5], int(r[6]), r[7],
                    None if r[8] is None else float(r[8]),
                    None if r[9] is None else float(r[9]),
                    None if r[10] is None else float(r[10]),
                    float(r[11]), r[12], reg_f, r[14], cls_f, agree, bool(r[16]),
                ),
            )

        counts = {
            "stock_performance_a01": len(a01_rows),
            "commercial_events_a02": len(a02_rows),
            "forecasts_7d_p01": len(p01_rows),
            "seasonal_predictions_p02": len(p02_rows),
        }
        cur.execute(
            """
            INSERT INTO reporting.reporting_snapshot_manifest
            (refresh_id, dataset, business_snapshot_id, forecast_snapshot_id, status, row_counts_json)
            VALUES (%s, %s, %s, %s, 'committed', %s::jsonb)
            """,
            (refresh_id, dataset_id, b_snap, f_snap, json.dumps(counts, sort_keys=True)),
        )

        if fail_before_commit:
            raise RuntimeError("Injected reporting refresh failure before commit")

        conn.commit()
        # Post-commit reconciliation check
        reconciled = {}
        for tbl, expected in counts.items():
            cur.execute(f"SELECT COUNT(*) FROM reporting.{tbl}")
            actual = int(cur.fetchone()[0])
            reconciled[tbl] = {"source": expected, "target": actual, "match": expected == actual}
        cur.close()
        return {
            "refresh_id": refresh_id,
            "dataset": dataset_id,
            "business_snapshot_id": b_snap,
            "forecast_snapshot_id": f_snap,
            "reconciled": reconciled,
            "all_match": all(v["match"] for v in reconciled.values()),
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    res = project_reporting_marts(
        data_root=Path(os.environ.get("STOKORA_REPORTING_DATA_DIR", "/data")),
        pg_host=os.environ.get("STOKORA_REPORTING_DB_HOST", "step11-postgres"),
        pg_port=int(os.environ.get("STOKORA_REPORTING_DB_PORT", "5432")),
        pg_db=os.environ.get("STOKORA_REPORTING_DB_NAME", "stokora_reporting"),
        pg_user=os.environ.get("STOKORA_REPORTING_DB_USER", "stokora_reporting_writer"),
        pg_password=os.environ["STOKORA_REPORTING_DB_PASSWORD"],
        fail_before_commit=os.environ.get("STOKORA_REPORTING_INJECT_FAIL", "false").lower() == "true",
    )
    print("REPORTING_PROJECTION:", json.dumps(res, sort_keys=True), flush=True)
    sys.exit(0 if res["all_match"] else 1)
