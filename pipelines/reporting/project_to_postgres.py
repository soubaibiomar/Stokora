"""STEP 11B: Atomic Delta-to-PostgreSQL reporting projection with exact row-count & value reconciliation.

Projects the four committed Delta Gold/Forecast marts (A01, A02, P01, P02) and, when decision DB
credentials are supplied, operational D01 decisions from ``step09.decisions`` into
``reporting.decisions_summary_d01`` inside one ACID transaction.
"""

from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

MINOR_TO_MAJOR = Decimal("100")
# The reporting columns are named *_mad: no other currency may ever be written into them.
REPORTING_CURRENCY = "MAD"

# final_* are the figures after the human decision (NULL until decided, see compliance_01_decision_modification.sql).
# `currencies` gathers every currency recorded for the decision: scenario, optimizer result and modified lines.
DECISION_SOURCE_SQL = """
    SELECT
        d.decision_id,
        d.scenario_id,
        d.tenant_id,
        d.site_id,
        d.dataset,
        d.forecast_snapshot_id,
        d.status,
        d.solver_status,
        d.total_budget_minor,
        d.total_expenditure_minor,
        d.total_recommended_units,
        d.total_uncovered_units,
        d.created_at,
        d.final_expenditure_minor,
        d.final_total_units,
        ARRAY(
            SELECT s.currency
            UNION
            SELECT COALESCE(d.result_json->>'currency', s.currency)
            UNION
            SELECT m.currency FROM step09.decision_modifications m WHERE m.decision_id = d.decision_id
        ) AS currencies
    FROM step09.decisions d
    LEFT JOIN step09.decision_scenarios s ON s.scenario_id = d.scenario_id
    ORDER BY d.created_at ASC, d.decision_id ASC
"""

# Computed by PostgreSQL in the same snapshot as DECISION_SOURCE_SQL, independently of the Python row mapping.
DECISION_TOTALS_SQL = """
    SELECT
        COUNT(*),
        COALESCE(SUM(total_budget_minor), 0),
        COALESCE(SUM(COALESCE(final_expenditure_minor, total_expenditure_minor)), 0),
        COALESCE(SUM(COALESCE(final_total_units, total_recommended_units)), 0),
        COALESCE(SUM(total_uncovered_units), 0)
    FROM step09.decisions
"""

D01_TARGET_TOTALS_SQL = """
    SELECT
        COUNT(*),
        COALESCE(SUM(total_budget_mad), 0) * 100,
        COALESCE(SUM(total_expenditure_mad), 0) * 100,
        COALESCE(SUM(total_recommended_units), 0),
        COALESCE(SUM(total_uncovered_units), 0)
    FROM reporting.decisions_summary_d01
"""

D01_TOTAL_KEYS = ("rows", "budget_minor", "expenditure_minor", "units", "uncovered_units")


class CurrencyProjectionError(ValueError):
    """A decision is not (or not provably) in MAD and must not reach the *_mad columns."""


class DecisionProjectionError(ValueError):
    """A decision marked as modified carries no final figures."""


def _exact_totals(row) -> dict[str, int]:
    """Exact integer totals; a fractional centime is an error, never rounded away."""
    totals = {}
    for key, value in zip(D01_TOTAL_KEYS, row, strict=True):
        exact = Decimal(str(value))
        if exact != exact.to_integral_value():
            raise ValueError(f"Non-integral {key} total: {value}")
        totals[key] = int(exact)
    return totals


def _minor_to_mad(value: int | str | Decimal) -> str:
    """Convert exact integer minor units (centimes) to a 2-decimal MAD string."""
    return f"{(Decimal(str(value)) / MINOR_TO_MAJOR).quantize(Decimal('0.01')):.2f}"


def map_decision_row(row: tuple) -> tuple:
    """Map one ``step09.decisions`` row to ``reporting.decisions_summary_d01`` column order.

    Expenditure and units are the final human-decided figures; the recommendation is used only while no final figure
    exists (pending, expired, superseded, or approved before final figures were recorded).
    """
    currencies = sorted({str(c) for c in row[15]})
    if currencies != [REPORTING_CURRENCY]:
        raise CurrencyProjectionError(
            f"unsupported_currency: decision {row[0]} has currency {currencies}, only {REPORTING_CURRENCY} can be projected"
        )
    final_minor, final_units = row[13], row[14]
    if row[6] == "modified" and (final_minor is None or final_units is None):
        raise DecisionProjectionError(f"missing_final_values: decision {row[0]} is modified without final figures")
    return (
        str(row[0]),                # decision_id
        str(row[1]),                # scenario_id
        str(row[2]),                # tenant_id
        str(row[3]),                # site_id
        str(row[4]),                # dataset
        str(row[5]),                # forecast_snapshot_id
        str(row[6]),                # approval_status <- step09.decisions.status
        str(row[7]),                # solver_status
        _minor_to_mad(row[8]),      # total_budget_mad
        _minor_to_mad(row[9] if final_minor is None else final_minor),  # total_expenditure_mad (final)
        int(row[10] if final_units is None else final_units),           # total_recommended_units (final)
        int(row[11]),               # total_uncovered_units
        row[12],                    # created_at (TIMESTAMPTZ)
    )


def fetch_decision_rows(
    *,
    pg_host: str,
    pg_port: int,
    pg_db: str,
    pg_user: str,
    pg_password: str,
    connect_fn=None,
) -> tuple[list[tuple], dict[str, int]]:
    """Read operational D01 decisions and their exact totals from one read-only snapshot of ``step09``."""
    if connect_fn is None:
        import pg8000.dbapi as pg_dbapi
        connect_fn = pg_dbapi.connect
    conn = connect_fn(host=pg_host, port=pg_port, database=pg_db, user=pg_user, password=pg_password, timeout=15.0)
    try:
        conn.autocommit = False
        cur = conn.cursor()
        try:
            cur.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            cur.execute(DECISION_SOURCE_SQL)
            rows = [map_decision_row(r) for r in cur.fetchall()]
            cur.execute(DECISION_TOTALS_SQL)
            return rows, _exact_totals(cur.fetchone())
        finally:
            cur.close()
    finally:
        conn.close()


def project_reporting_marts(
    *,
    data_root: Path,
    pg_host: str,
    pg_port: int,
    pg_db: str,
    pg_user: str,
    pg_password: str,
    decision_db: dict | None = None,
    fail_before_commit: bool = False,
) -> dict:
    """Atomically project committed Gold/Forecast Delta marts and optional D01 decisions into PostgreSQL."""
    import pg8000.dbapi as pg_dbapi
    from pyspark.sql import functions as F
    from pipelines.storage.bronze import spark_session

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
        latest_origins = [
            r["forecast_origin"]
            for r in p01_df.select("forecast_origin").distinct().orderBy(F.desc("forecast_origin")).limit(14).collect()
        ]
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

    d01_rows: list[tuple] = []
    d01_totals: dict[str, int] | None = None
    if decision_db is not None:
        d01_rows, d01_totals = fetch_decision_rows(
            pg_host=decision_db["host"],
            pg_port=int(decision_db["port"]),
            pg_db=decision_db["db"],
            pg_user=decision_db["user"],
            pg_password=decision_db["password"],
        )

    return _write_reporting_transaction(
        connect_fn=pg_dbapi.connect,
        pg_host=pg_host,
        pg_port=pg_port,
        pg_db=pg_db,
        pg_user=pg_user,
        pg_password=pg_password,
        dataset_id=dataset_id,
        b_snap=b_snap,
        f_snap=f_snap,
        a01_rows=a01_rows,
        a02_rows=a02_rows,
        p01_rows=p01_rows,
        p02_rows=p02_rows,
        d01_rows=d01_rows,
        d01_totals=d01_totals,
        include_d01=decision_db is not None,
        fail_before_commit=fail_before_commit,
    )


def _write_reporting_transaction(
    *,
    connect_fn,
    pg_host: str,
    pg_port: int,
    pg_db: str,
    pg_user: str,
    pg_password: str,
    dataset_id: str,
    b_snap: str,
    f_snap: str,
    a01_rows,
    a02_rows,
    p01_rows,
    p02_rows,
    d01_rows,
    include_d01: bool,
    d01_totals: dict[str, int] | None = None,
    fail_before_commit: bool = False,
) -> dict:
    """Single ACID transaction: previous committed reporting data stays visible if commit or reconciliation fails."""
    if include_d01 and d01_totals is None:
        raise ValueError("Source decision totals are required to reconcile decisions_summary_d01")
    conn = connect_fn(host=pg_host, port=pg_port, database=pg_db, user=pg_user, password=pg_password, timeout=15.0)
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

        if include_d01:
            cur.execute("DELETE FROM reporting.decisions_summary_d01")
            for r in d01_rows:
                cur.execute(
                    """
                    INSERT INTO reporting.decisions_summary_d01
                    (decision_id, scenario_id, tenant_id, site_id, dataset,
                     forecast_snapshot_id, approval_status, solver_status,
                     total_budget_mad, total_expenditure_mad,
                     total_recommended_units, total_uncovered_units, created_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    """,
                    r,
                )
            counts["decisions_summary_d01"] = len(d01_rows)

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

        # Reconcile inside the transaction: a mismatch is rolled back and never becomes visible.
        reconciled = {}
        for tbl, expected in counts.items():
            cur.execute(f"SELECT COUNT(*) FROM reporting.{tbl}")
            actual = int(cur.fetchone()[0])
            reconciled[tbl] = {"source": expected, "target": actual, "match": expected == actual}
        if include_d01:
            cur.execute(D01_TARGET_TOTALS_SQL)
            target_totals = _exact_totals(cur.fetchone())
            reconciled["decisions_summary_d01"].update(
                source_totals=d01_totals, target_totals=target_totals,
                match=reconciled["decisions_summary_d01"]["match"] and d01_totals == target_totals,
            )
        all_match = all(v["match"] for v in reconciled.values())
        if all_match:
            conn.commit()
        else:
            conn.rollback()
        cur.close()
        return {
            "refresh_id": refresh_id,
            "dataset": dataset_id,
            "business_snapshot_id": b_snap,
            "forecast_snapshot_id": f_snap,
            "decisions_projected": include_d01,
            "reconciled": reconciled,
            "all_match": all_match,
            "committed": all_match,
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _decision_db_from_env() -> dict | None:
    password = os.environ.get("STOKORA_DECISION_DB_PASSWORD")
    if not password:
        return None
    return {
        "host": os.environ.get("STOKORA_DECISION_DB_HOST", "postgres"),
        "port": int(os.environ.get("STOKORA_DECISION_DB_PORT", "5432")),
        "db": os.environ.get("STOKORA_DECISION_DB_NAME", "stokora_step09"),
        "user": os.environ.get("STOKORA_DECISION_DB_USER", "stokora_api_user"),
        "password": password,
    }


if __name__ == "__main__":
    res = project_reporting_marts(
        data_root=Path(os.environ.get("STOKORA_REPORTING_DATA_DIR", "/data")),
        pg_host=os.environ.get("STOKORA_REPORTING_DB_HOST", "step11-postgres"),
        pg_port=int(os.environ.get("STOKORA_REPORTING_DB_PORT", "5432")),
        pg_db=os.environ.get("STOKORA_REPORTING_DB_NAME", "stokora_reporting"),
        pg_user=os.environ.get("STOKORA_REPORTING_DB_USER", "stokora_reporting_writer"),
        pg_password=os.environ["STOKORA_REPORTING_DB_PASSWORD"],
        decision_db=_decision_db_from_env(),
        fail_before_commit=os.environ.get("STOKORA_REPORTING_INJECT_FAIL", "false").lower() == "true",
    )
    print("REPORTING_PROJECTION:", json.dumps(res, sort_keys=True), flush=True)
    sys.exit(0 if res["all_match"] else 1)
