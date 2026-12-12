"""BUSINESS-01: Independent KPI oracles, tenant authorization, incremental equivalence, atomic publication, and benchmarks."""

import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time

from pyspark.sql import functions as F

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.gold.business_marts import BUSINESS_MARTS, business_view, publish_business_marts
from pipelines.storage.bronze import spark_session


def _write_csv(path: Path, rows: list[dict]) -> dict:
    fields = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    b = path.read_bytes()
    return {"file": path.name, "rows": len(rows), "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(), "columns": fields}


def _build_oracle_fixture(src: Path) -> str:
    """Create a deterministic hand-computed fixture exercising all 9 A01/A02/isolation/missing-data cases."""
    src.mkdir(parents=True, exist_ok=True)
    ds = "simulator:sim-spec-v1-oracle-1"
    av = "2024-01-01T00:00:00+00:00"
    days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]

    sites = [
        dict(dataset=ds, tenant_id="SIM_A", site_id="S1", region_code="R1", calendar_region="SIM", timezone="UTC", is_simulated="true", available_at=av),
        dict(dataset=ds, tenant_id="SIM_B", site_id="S1", region_code="R1", calendar_region="SIM", timezone="UTC", is_simulated="true", available_at=av),
    ]
    cal = [
        dict(dataset=ds, business_date="2024-01-01", day_of_week=1, month=1, quarter=1, season_label="winter", holiday_flag="false", holiday_name="", commercial_event_flag="false", commercial_event_name="", event_type="regular", region_code="SIM", event_start_date="", event_end_date="", calendar_source_type="simulated", is_simulated="true", available_at=av),
        dict(dataset=ds, business_date="2024-01-02", day_of_week=2, month=1, quarter=1, season_label="winter", holiday_flag="false", holiday_name="", commercial_event_flag="false", commercial_event_name="", event_type="regular", region_code="SIM", event_start_date="", event_end_date="", calendar_source_type="simulated", is_simulated="true", available_at=av),
        dict(dataset=ds, business_date="2024-01-03", day_of_week=3, month=1, quarter=1, season_label="winter", holiday_flag="false", holiday_name="", commercial_event_flag="true", commercial_event_name="PROMO_TEST", event_type="commercial_event", region_code="SIM", event_start_date="2024-01-03", event_end_date="2024-01-03", calendar_source_type="simulated", is_simulated="true", available_at=av),
        dict(dataset=ds, business_date="2024-01-04", day_of_week=4, month=1, quarter=1, season_label="winter", holiday_flag="true", holiday_name="HOL_TEST", commercial_event_flag="true", commercial_event_name="PROMO_TEST", event_type="holiday_and_promo", region_code="SIM", event_start_date="2024-01-04", event_end_date="2024-01-04", calendar_source_type="simulated", is_simulated="true", available_at=av),
    ]
    # Products: cost strictly < sell_price; overlapping SKU_SHARED across SIM_A and SIM_B
    cat_specs = [
        ("SIM_A", "SKU_CONT", "CAT_A", "10.00", "25.00"),
        ("SIM_A", "SKU_STOCKOUT", "CAT_A", "12.00", "30.00"),
        ("SIM_A", "SKU_OVERSTOCK", "CAT_A", "20.00", "50.00"),
        ("SIM_A", "SKU_ZERO", "CAT_A", "8.00", "16.00"),
        ("SIM_A", "SKU_ZERO_INV", "CAT_A", "15.00", "35.00"),
        ("SIM_A", "SKU_MISSING", "CAT_A", "10.00", "20.00"),
        ("SIM_A", "SKU_NO_SALES_OBSERVATIONS", "CAT_A", "10.00", "20.00"),
        ("SIM_A", "SKU_EVENT", "CAT_EV", "10.00", "20.00"),
        ("SIM_A", "SKU_SHARED", "CAT_SH", "10.00", "20.00"),
        ("SIM_B", "SKU_SHARED", "CAT_SH", "30.00", "60.00"),
    ]
    catalog = [
        dict(dataset=ds, tenant_id=t, product_id=p, category_id=c, unit="each", unit_acquisition_cost=ac, sell_price=sp, currency="MAD", product_priority_tier="A", launch_date="2024-01-01", supplier_id="SUP_1", is_simulated="true", available_at=av)
        for t, p, c, ac, sp in cat_specs
    ]
    suppliers = [
        dict(dataset=ds, tenant_id=t, site_id="S1", product_id=p, supplier_id="SUP_1", unit_acquisition_cost=ac, lead_time_days=3, moq_units=10, order_multiple=5, safety_stock_days=2, product_priority_tier="A", currency="MAD", is_simulated="true", available_at=av)
        for t, p, _, ac, _ in cat_specs
    ]
    budgets = [
        dict(dataset=ds, tenant_id=t, site_id="S1", scenario_id="BUD_1", scenario_regime="constrained", budget_cap="5000.00", currency="MAD", approval_status="pending_human_approval", is_simulated="true", available_at=av)
        for t in ("SIM_A", "SIM_B")
    ]

    sales, inv = [], []
    # (tenant, sku) -> list of 4 tuples: (open, rec, adj, ful, miss, stockout, overstock)
    daily_specs = {
        ("SIM_A", "SKU_CONT"):      [(20, 0, 0, 5, False, False, False), (15, 10, 0, 5, False, False, False), (20, 0, 0, 5, False, False, False), (15, 0, 0, 5, False, False, False)],
        ("SIM_A", "SKU_STOCKOUT"):  [(5, 0, 0, 5, False, True, False),   (0, 10, 0, 4, False, False, False),  (6, 0, 0, 6, False, True, False),   (0, 10, 0, 2, False, False, False)],
        ("SIM_A", "SKU_OVERSTOCK"): [(100, 0, 0, 2, False, False, True), (98, 0, 0, 2, False, False, True),   (96, 0, 0, 2, False, False, True),  (94, 0, 0, 2, False, False, True)],
        ("SIM_A", "SKU_ZERO"):      [(10, 0, 0, 0, False, False, False), (10, 0, 0, 0, False, False, False),  (10, 0, 0, 0, False, False, False), (10, 0, 0, 0, False, False, False)],
        ("SIM_A", "SKU_ZERO_INV"):  [(0, 0, 0, 0, False, True, False),   (0, 0, 0, 0, False, True, False),    (0, 0, 0, 0, False, True, False),   (0, 0, 0, 0, False, True, False)],
        ("SIM_A", "SKU_MISSING"):   [(20, 0, 0, 4, False, False, False), (16, 0, 0, 4, True, False, False),   (12, 0, 0, 4, True, False, False),  (8, 0, 0, 4, False, False, False)],
        ("SIM_A", "SKU_EVENT"):     [(50, 0, 0, 10, False, False, False),(40, 0, 0, 10, False, False, False), (30, 50, 0, 20, False, False, False),(60, 0, 0, 30, False, False, False)],
        ("SIM_A", "SKU_SHARED"):    [(30, 0, 0, 5, False, False, False), (25, 0, 0, 5, False, False, False),  (20, 0, 0, 5, False, False, False), (15, 0, 0, 5, False, False, False)],
        ("SIM_B", "SKU_SHARED"):    [(80, 0, 0, 15, False, False, False),(65, 0, 0, 15, False, False, False), (50, 0, 0, 15, False, False, False),(35, 0, 0, 15, False, False, False)],
    }
    daily_specs[("SIM_A", "SKU_NO_SALES_OBSERVATIONS")] = [(10, 0, 0, 0, True, False, False)] * 4
    for (t, p), entries in daily_specs.items():
        for d, (op, rec, adj, ful, miss, so, ov) in zip(days, entries):
            cl = op + rec + adj - ful
            sales.append(dict(
                dataset=ds, tenant_id=t, site_id="S1", product_id=p, business_date=d,
                units_sold="" if miss else str(ful), unit="each",
                is_missing_observation="true" if miss else "false",
                stockout_censored="false", is_simulated="true", available_at=f"{d}T23:59:00+00:00",
            ))
            inv.append(dict(
                dataset=ds, tenant_id=t, site_id="S1", product_id=p, business_date=d,
                opening_inventory=op, incoming_receipts=rec, stock_adjustments=adj,
                fulfilled_sales=ful, closing_inventory=cl, expected_receipts=0,
                safety_stock_units=5, coverage_days="25.00" if ov else "3.00",
                is_stockout="true" if so else "false", is_overstock="true" if ov else "false",
                is_simulated="true", available_at=f"{d}T23:59:00+00:00",
            ))

    # Add 1 orphan-FK sales row (unknown SKU_GHOST) to prove Silver FK quarantine!
    sales.append(dict(
        dataset=ds, tenant_id="SIM_A", site_id="S1", product_id="SKU_GHOST", business_date="2024-01-01",
        units_sold="3", unit="each", is_missing_observation="false", stockout_censored="false",
        is_simulated="true", available_at="2024-01-01T23:59:00+00:00",
    ))

    tables = {
        "sim_sites": _write_csv(src / "sim_sites.csv", sites),
        "sim_product_catalog": _write_csv(src / "sim_product_catalog.csv", catalog),
        "sim_calendar_events": _write_csv(src / "sim_calendar_events.csv", cal),
        "sim_sales_daily": _write_csv(src / "sim_sales_daily.csv", sales),
        "sim_inventory_daily": _write_csv(src / "sim_inventory_daily.csv", inv),
        "sim_supplier_constraints": _write_csv(src / "sim_supplier_constraints.csv", suppliers),
        "sim_budget_scenarios": _write_csv(src / "sim_budget_scenarios.csv", budgets),
    }
    (src / "manifest.json").write_text(json.dumps({
        "dataset": ds, "generator_version": "oracle-v1", "seed": 1, "is_simulated": True,
        "date_range": {"start": days[0], "end": days[-1], "days": 4},
        "total_bytes": sum(v["bytes"] for v in tables.values()), "tables": tables,
    }), encoding="utf-8")
    return ds


def _dir_stats(root: Path):
    f_cnt, b_tot = 0, 0
    for dp, _, fns in os.walk(root):
        for fn in fns:
            f_cnt += 1
            b_tot += os.path.getsize(os.path.join(dp, fn))
    return f_cnt, b_tot


def main():
    spark = spark_session()
    grants = {"analyst_a": ("SIM_A",), "analyst_b": ("SIM_B",)}
    report = {"oracle": {}, "benchmarks": {}}

    try:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Independent Business KPI Oracle + Authorization + Atomic Barrier + Incremental/Fallback
            ora_src = root / "ora_src"
            ora_bronze = root / "ora_bronze"
            ora_gold = root / "ora_gold"
            ds = _build_oracle_fixture(ora_src)
            ing = ingest_business_sim(spark, ora_src, ora_bronze)
            assert ing["quarantined_rows"] == 0

            # Test atomic publication barrier (crash before manifest commit -> 0 visible rows!)
            try:
                publish_business_marts(
                    spark, ora_bronze, ora_gold, ds,
                    before_manifest_commit=lambda: (_ for _ in ()).throw(RuntimeError("crash_before_manifest")),
                )
                raise AssertionError("expected before_manifest_commit crash")
            except RuntimeError as err:
                assert "crash_before_manifest" in str(err)
            # Manifest does not exist yet -> business_view must deny uncommitted snapshot
            try:
                business_view(spark, ora_gold, "inventory_period_metrics", "any", principal="analyst_a", grants=grants, tenant="SIM_A")
                raise AssertionError("expected uncommitted denial")
            except PermissionError:
                pass

            # Clean publish
            pub = publish_business_marts(spark, ora_bronze, ora_gold, ds)
            snap = pub["snapshot_id"]
            assert pub["written"] is True and pub["processing_mode"] == "full_rebuild"
            # Idempotent re-run
            pub2 = publish_business_marts(spark, ora_bronze, ora_gold, ds)
            assert pub2["written"] is False and pub2["snapshot_id"] == snap

            # Verify Silver FK quarantine caught SKU_GHOST (1 row)
            q_rows = business_view(spark, ora_gold, "silver_business_quarantine", snap, principal="analyst_a", grants=grants, tenant="SIM_A").collect()
            assert len(q_rows) == 1 and q_rows[0].reason == "broken_referential_integrity", q_rows

            # Verify A01 exact hand-computed oracle values for SIM_A
            ip_a = {
                r.product_id: r
                for r in business_view(spark, ora_gold, "inventory_period_metrics", snap, principal="analyst_a", grants=grants, tenant="SIM_A").collect()
            }
            # SKU_CONT: closing = [15, 20, 15, 10] -> avg=15.0, sold=20, turnover=20/15=1.333333, value_at_cost=15*10=150.0 (NOT 15*25=375!)
            assert abs(ip_a["SKU_CONT"].avg_inventory_units - 15.0) < 1e-6
            assert abs(ip_a["SKU_CONT"].inventory_turnover - (20.0 / 15.0)) < 1e-6
            assert abs(ip_a["SKU_CONT"].avg_inventory_value_at_cost - 150.0) < 1e-6
            assert ip_a["SKU_CONT"].stockout_rate == 0.0 and ip_a["SKU_CONT"].availability_rate == 1.0
            # SKU_STOCKOUT: 2/4 stockout days
            assert abs(ip_a["SKU_STOCKOUT"].stockout_rate - 0.5) < 1e-6
            assert abs(ip_a["SKU_STOCKOUT"].availability_rate - 0.5) < 1e-6
            # SKU_OVERSTOCK: closing = [98, 96, 94, 92] -> avg=95.0, cost=20.00 -> immobilized=1900.0
            assert ip_a["SKU_OVERSTOCK"].overstock_rate == 1.0
            assert abs(ip_a["SKU_OVERSTOCK"].immobilized_value_overstock - 1900.0) < 1e-6
            # SKU_ZERO: sold=0, turnover=0.0
            assert ip_a["SKU_ZERO"].units_sold_total == 0 and ip_a["SKU_ZERO"].inventory_turnover == 0.0
            # SKU_ZERO_INV: avg_inv=0 -> turnover=None, kpi_status="unavailable_zero_denominator"
            assert ip_a["SKU_ZERO_INV"].inventory_turnover is None
            assert ip_a["SKU_ZERO_INV"].kpi_status == "unavailable_zero_denominator"
            # SKU_MISSING: 2 observed days (units 4+4=8), 2 missing days (NULL, NOT 0!), completeness=0.5
            assert ip_a["SKU_MISSING"].observed_days == 2 and ip_a["SKU_MISSING"].missing_days == 2
            assert ip_a["SKU_MISSING"].units_sold_total == 8 and abs(ip_a["SKU_MISSING"].completeness_rate - 0.5) < 1e-6
            unknown = ip_a["SKU_NO_SALES_OBSERVATIONS"]
            assert unknown.observed_days == 0 and unknown.avg_inventory_units == 10.0
            assert unknown.inventory_turnover is None and unknown.kpi_status == "unavailable_missing_observations"

            # Verify A02 exact hand-computed oracle for SKU_EVENT (CAT_EV): regular avg=10.0, commercial_event=20.0 (+100%), holiday_and_promo=30.0 (+200%)
            ev_a = {
                r.event_type: r
                for r in business_view(spark, ora_gold, "sales_event_metrics", snap, principal="analyst_a", grants=grants, tenant="SIM_A", filters={"category_id": "CAT_EV"}).collect()
            }
            assert abs(ev_a["regular"].avg_daily_units - 10.0) < 1e-6
            assert abs(ev_a["commercial_event"].comparable_uplift_pct - 1.0) < 1e-6
            assert abs(ev_a["holiday_and_promo"].comparable_uplift_pct - 2.0) < 1e-6
            assert ev_a["commercial_event"].association_label == "association observée"
            # Total observed sku-days across mutually exclusive event types == 4 (zero double counting!)
            assert sum(r.observed_sku_days for r in ev_a.values()) == 4

            # Verify tenant authorization & overlapping SKU_SHARED isolation (SIM_A avg_inv=17.5*10=175 vs SIM_B avg_inv=42.5*30=1275)
            ip_b = {
                r.product_id: r
                for r in business_view(spark, ora_gold, "inventory_period_metrics", snap, principal="analyst_b", grants=grants, tenant="SIM_B").collect()
            }
            assert set(ip_b) == {"SKU_SHARED"} and ip_b["SKU_SHARED"].units_sold_total == 60
            assert ip_a["SKU_SHARED"].units_sold_total == 20
            assert abs(ip_a["SKU_SHARED"].avg_inventory_value_at_cost - 175.0) < 1e-6
            assert abs(ip_b["SKU_SHARED"].avg_inventory_value_at_cost - 1275.0) < 1e-6
            # Cross-tenant denial
            try:
                business_view(spark, ora_gold, "inventory_period_metrics", snap, principal="analyst_a", grants=grants, tenant="SIM_B")
                raise AssertionError("expected cross-tenant denial")
            except PermissionError:
                pass
            # Dataset mismatch denial
            try:
                business_view(spark, ora_gold, "inventory_period_metrics", snap, principal="analyst_a", grants=grants, tenant="SIM_A", dataset="m5_fixture")
                raise AssertionError("expected dataset mismatch denial")
            except PermissionError:
                pass

            # Verify Incremental append vs Full-Rebuild oracle equivalence + dimension-change fallback!
            now_ts = datetime.now(timezone.utc)
            # Append a sales & inventory correction for SKU_CONT on 2024-01-04 (units 5 -> 7, closing 10 -> 8)
            spark.createDataFrame([{
                "dataset": ds, "tenant_id": "SIM_A", "site_id": "S1", "product_id": "SKU_CONT",
                "business_date": "2024-01-04", "units_sold": "7", "unit": "each",
                "is_missing_observation": "false", "stockout_censored": "false",
                "is_simulated": "true", "available_at": "2024-01-04T23:59:00+00:00",
                "source_sha256": "zzz_inc_fix", "ingested_at": now_ts,
            }]).write.format("delta").mode("append").save(str(ora_bronze / "sim_sales_daily"))
            spark.createDataFrame([{
                "dataset": ds, "tenant_id": "SIM_A", "site_id": "S1", "product_id": "SKU_CONT",
                "business_date": "2024-01-04", "opening_inventory": "15", "incoming_receipts": "0",
                "stock_adjustments": "0", "fulfilled_sales": "7", "closing_inventory": "8",
                "expected_receipts": "0", "safety_stock_units": "5", "coverage_days": "3.00",
                "is_stockout": "false", "is_overstock": "false", "is_simulated": "true",
                "available_at": "2024-01-04T23:59:00+00:00", "source_sha256": "zzz_inc_fix", "ingested_at": now_ts,
            }]).write.format("delta").mode("append").save(str(ora_bronze / "sim_inventory_daily"))

            pub_inc = publish_business_marts(spark, ora_bronze, ora_gold, ds, allow_incremental=True)
            ora_gold_full = root / "ora_gold_full"
            pub_full = publish_business_marts(spark, ora_bronze, ora_gold_full, ds, allow_incremental=False)
            assert pub_inc["processing_mode"] == "incremental" and pub_inc["mode_reason"] == "fact_append_delta", pub_inc
            assert pub_inc["snapshot_id"] == pub_full["snapshot_id"]
            for m in ("inventory_daily_metrics", "inventory_period_metrics", "stock_risk_product_site",
                      "sales_seasonal_metrics", "sales_event_metrics", "product_seasonal_rankings"):
                di = spark.read.format("delta").load(str(ora_gold / m)).where(F.col("snapshot_id") == pub_inc["snapshot_id"])
                df = spark.read.format("delta").load(str(ora_gold_full / m)).where(F.col("snapshot_id") == pub_full["snapshot_id"])
                cols = [c for c in df.columns if c not in ("published_at", "publish_attempt_id")]
                ri = sorted(tuple(str(r[c]) for c in cols) for r in di.select(*cols).collect())
                rf = sorted(tuple(str(r[c]) for c in cols) for r in df.select(*cols).collect())
                assert ri == rf, f"Incremental vs full mismatch on mart {m}"

            # Dimension change (cost change on SKU_CONT) -> must automatically fall back to full_rebuild!
            spark.createDataFrame([{
                "dataset": ds, "tenant_id": "SIM_A", "product_id": "SKU_CONT", "category_id": "CAT_A",
                "unit": "each", "unit_acquisition_cost": "12.00", "sell_price": "25.00", "currency": "MAD",
                "product_priority_tier": "A", "launch_date": "2024-01-01", "supplier_id": "SUP_1",
                "is_simulated": "true", "available_at": "2024-01-01T00:00:00+00:00",
                "source_sha256": "zzz_cost_fix", "ingested_at": now_ts,
            }]).write.format("delta").mode("append").save(str(ora_bronze / "sim_product_catalog"))
            pub_fb = publish_business_marts(spark, ora_bronze, ora_gold, ds, allow_incremental=True)
            assert pub_fb["processing_mode"] == "full_rebuild" and pub_fb["mode_reason"] == "dimension_or_calendar_changed", pub_fb
            print("PASS independent A01/A02 KPI oracles, tenant isolation, FK quarantine, atomic barrier, incremental equivalence & dimension fallback")

            # 2. Materialized real-profile benchmarks: business_demo (730d) & seasonal_ml (1,096d / 176,592 observable rows)
            for label, folder in (("business_demo", "/datasets/business_demo_s42"), ("seasonal_ml", "/datasets/seasonal_ml_s42")):
                src_p = Path(folder)
                if not src_p.is_dir():
                    continue
                m_info = json.loads((src_p / "manifest.json").read_text(encoding="utf-8"))
                ds_id = m_info["dataset"]
                b_dir = root / f"bronze_{label}"
                g_dir = root / f"gold_{label}"
                ing_r = ingest_business_sim(spark, src_p, b_dir)
                pub_r = publish_business_marts(spark, b_dir, g_dir, ds_id)

                # Analytical query latency & sample A01 / A02 results for SIM_A
                tq0 = time.perf_counter()
                top_so = (
                    business_view(spark, g_dir, "stock_risk_product_site", pub_r["snapshot_id"],
                                  principal="analyst_a", grants=grants, tenant="SIM_A", filters={"site_id": "SIM_SITE_1"})
                    .orderBy("stockout_rank").limit(3).collect()
                )
                a01_q_s = round(time.perf_counter() - tq0, 3)

                tq1 = time.perf_counter()
                ev_res = (
                    business_view(spark, g_dir, "sales_event_metrics", pub_r["snapshot_id"],
                                  principal="analyst_a", grants=grants, tenant="SIM_A", filters={"category_id": "CAT_HOME"})
                    .collect()
                )
                a02_q_s = round(time.perf_counter() - tq1, 3)

                g_files, g_bytes = _dir_stats(g_dir)
                report["benchmarks"][label] = {
                    "dataset": ds_id,
                    "bronze_ingest_s": ing_r["elapsed_s"],
                    "silver_s": pub_r["silver_s"],
                    "gold_s": pub_r["gold_s"],
                    "total_publish_s": pub_r["elapsed_s"],
                    "mart_counts": pub_r["mart_counts"],
                    "gold_files": g_files,
                    "gold_bytes": g_bytes,
                    "a01_query_s": a01_q_s,
                    "a02_query_s": a02_q_s,
                    "a01_top_stockout": [
                        {"product_id": r.product_id, "stockout_rate": round(r.stockout_rate, 4), "overstock_rate": round(r.overstock_rate, 4), "immobilized_value_overstock": round(r.immobilized_value_overstock, 2)}
                        for r in top_so
                    ],
                    "a02_cat_home_events": [
                        {"event_type": r.event_type, "event_name": r.event_name, "event_days": r.event_days, "avg_daily_units": round(r.avg_daily_units, 2), "uplift_pct": round(r.comparable_uplift_pct, 4) if r.comparable_uplift_pct is not None else None}
                        for r in ev_res
                    ],
                }

            peak = Path("/sys/fs/cgroup/memory.peak")
            report["peak_bytes"] = int(peak.read_text().strip()) if peak.exists() else -1
            print("BUSINESS01_JSON", json.dumps(report))
            print("PASS BUSINESS-01 full A01/A02 Silver/Gold qualification")
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
