"""STEP 09A & 09B verification: horizon reconciliation, forward inference, eligibility, P02 dual-model, and time-phased MILP oracles."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import itertools
import json
import os
from pathlib import Path
import sys
import tempfile

from pipelines.ml.step09.forecast_serving import (
    assess_forecast_eligibility,
    build_p02_dual_contract,
    reconcile_forecast_horizons,
    run_forward_inference,
)
from services.decision.adapter import build_integrated_scenario
from services.decision.models import (
    ForecastInputRecord,
    OptimizationScenario,
    ProductReplenishmentInput,
    SolverStatus,
    to_minor_units,
)
from services.decision.solver import solve_replenishment


def _brute_force_timephased_oracle(
    items: list[dict],
    budget_minor: int,
) -> tuple[float, int, dict[str, int]]:
    """Independent exhaustive enumerator verifying exact optimality on time-phased replenishment instances."""
    choices_per_item = []
    for it in items:
        opts = [0]
        if it["can_order"]:
            z_min = (max(it["moq"], 1) + it["mult"] - 1) // it["mult"]
            z_max = max(z_min, (it["net_req"] + it["mult"] - 1) // it["mult"])
            for z in range(z_min, z_max + 1):
                opts.append(z * it["mult"])
        choices_per_item.append(opts)

    best_key = None
    best_qty = None
    best_exp = 0
    for combo in itertools.product(*choices_per_item):
        exp = sum(q * it["cost_minor"] for q, it in zip(combo, items))
        if exp > budget_minor:
            continue
        weighted_unc = sum(it["weight"] * max(0, it["net_req"] - q) for q, it in zip(combo, items))
        tie = tuple(max(0, it["net_req"] - q) for q, it in zip(combo, items))
        key = (round(weighted_unc, 6), exp, tie)
        if best_key is None or key < best_key:
            best_key = key
            best_qty = {it["pid"]: q for it, q in zip(items, combo)}
            best_exp = exp
    assert best_key is not None and best_qty is not None
    return best_key[0], best_exp, best_qty


def main() -> int:
    checks: dict[str, dict] = {}
    errors: list[str] = []

    def record(name: str, ok: bool, detail: str):
        checks[name] = {"status": "PASS" if ok else "FAIL", "detail": detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}", flush=True)
        if not ok:
            errors.append(f"{name}: {detail}")

    # 1. Time-phased lead-time & receipt-timing exhaustive oracle
    # SKU_EARLY: daily=[4,4,4,4,4,4,4], inv=6, lead_time=2 -> days 1-2 demand=8, inv=6 => 2u UNPREVENTABLE pre-arrival shortage!
    #            days 3-7 demand=20, inv_at_arrival=0, receipt on day 4 = 5, ss=3 => actionable net_req = 20+3-0-5 = 18.
    # SKU_LATE_REC: daily=[2,2,2,2,2,2,2], inv=2, lead_time=2 -> day 1-2 demand=4, inv=2, receipt on day 5 (NOT day 1!)=4
    #               => pre-arrival unpreventable shortage=2u (receipt on day 5 cannot prevent day 2 shortage!),
    #               days 3-7 demand=10, inv_at_arrival=0, post_receipts=4, ss=2 => actionable net_req = 10+2-0-4 = 8.
    # SKU_TOO_LATE: lead_time=7 >= horizon 7 => earliest_arrival_day=None, can_order=False, pre-arrival shortage counted!
    tp_prods = (
        ProductReplenishmentInput(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_EARLY",
            unit_acquisition_cost=Decimal("10.00"), currency="MAD",
            available_inventory=6, expected_receipts=5, expected_receipts_by_day=(0, 0, 0, 5, 0, 0, 0),
            safety_stock_units=3, lead_time_days=2, moq_units=5, order_multiple=5, product_priority_tier="A",
        ),
        ProductReplenishmentInput(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_LATE_REC",
            unit_acquisition_cost=Decimal("12.00"), currency="MAD",
            available_inventory=2, expected_receipts=4, expected_receipts_by_day=(0, 0, 0, 0, 4, 0, 0),
            safety_stock_units=2, lead_time_days=2, moq_units=4, order_multiple=2, product_priority_tier="B",
        ),
        ProductReplenishmentInput(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_TOO_LATE",
            unit_acquisition_cost=Decimal("8.00"), currency="MAD",
            available_inventory=5, expected_receipts=0, expected_receipts_by_day=(0, 0, 0, 0, 0, 0, 0),
            safety_stock_units=2, lead_time_days=7, moq_units=2, order_multiple=2, product_priority_tier="A",
        ),
    )
    tp_fcs = (
        ForecastInputRecord(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_EARLY",
            forecast_origin="2025-12-25", horizon_days=7, forecast_quantity=Decimal("28"),
            daily_quantities=(Decimal("4"),) * 7,
            forecast_source="step08:mllib_gbt_regressor:run1", snapshot_id="snap-1",
            is_simulated=True, available_at="2025-12-25T00:00:00+00:00",
        ),
        ForecastInputRecord(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_LATE_REC",
            forecast_origin="2025-12-25", horizon_days=7, forecast_quantity=Decimal("14"),
            daily_quantities=(Decimal("2"),) * 7,
            forecast_source="step08:mllib_gbt_regressor:run1", snapshot_id="snap-1",
            is_simulated=True, available_at="2025-12-25T00:00:00+00:00",
        ),
        ForecastInputRecord(
            tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_TOO_LATE",
            forecast_origin="2025-12-25", horizon_days=7, forecast_quantity=Decimal("21"),
            daily_quantities=(Decimal("3"),) * 7,
            forecast_source="step08:mllib_gbt_regressor:run1", snapshot_id="snap-1",
            is_simulated=True, available_at="2025-12-25T00:00:00+00:00",
        ),
    )
    # Binding budget: 220.00 MAD (SKU_EARLY full=20u=200 MAD + SKU_LATE_REC full=8u=96 MAD = 296 MAD > 220 MAD)
    sc_tp = OptimizationScenario(
        scenario_id="step09b-timephased-oracle", dataset="sim", snapshot_id="snap-1",
        tenant_id="SIM_A", site_id="SIM_SITE_1", currency="MAD", budget_cap=Decimal("220.00"),
        horizon_days=7, decision_timestamp="2025-12-25T06:00:00+00:00", is_simulated=True,
        products=tp_prods, forecasts=tp_fcs, max_forecast_age_days=7,
    )
    res_tp = solve_replenishment(sc_tp)
    oracle_items = [
        {"pid": "SKU_EARLY", "can_order": True, "moq": 5, "mult": 5, "net_req": 18, "cost_minor": 1000, "weight": 3.0},
        {"pid": "SKU_LATE_REC", "can_order": True, "moq": 4, "mult": 2, "net_req": 8, "cost_minor": 1200, "weight": 2.0},
        {"pid": "SKU_TOO_LATE", "can_order": False, "moq": 2, "mult": 2, "net_req": 0, "cost_minor": 800, "weight": 3.0},
    ]
    o_unc, o_exp, o_qtys = _brute_force_timephased_oracle(oracle_items, 22000)
    by_id = {r.product_id: r for r in res_tp.recommendations}
    got_qtys = {pid: r.recommended_order_qty for pid, r in by_id.items()}
    ok_tp = (
        res_tp.status == SolverStatus.OPTIMAL
        and got_qtys == o_qtys
        and to_minor_units(res_tp.total_expenditure) == o_exp
        and by_id["SKU_EARLY"].pre_arrival_unpreventable_shortage == 2
        and by_id["SKU_EARLY"].earliest_arrival_day == 3
        and by_id["SKU_LATE_REC"].pre_arrival_unpreventable_shortage == 2
        and by_id["SKU_TOO_LATE"].earliest_arrival_day is None
        and by_id["SKU_TOO_LATE"].pre_arrival_unpreventable_shortage == 16
        and by_id["SKU_TOO_LATE"].recommended_order_qty == 0
    )
    record(
        "step09b_timephased_lead_time_receipt_oracle",
        ok_tp,
        f"solver={got_qtys} oracle={o_qtys} exp={res_tp.total_expenditure}/220.00 pre_short=(E:{by_id['SKU_EARLY'].pre_arrival_unpreventable_shortage},L:{by_id['SKU_LATE_REC'].pre_arrival_unpreventable_shortage},T:{by_id['SKU_TOO_LATE'].pre_arrival_unpreventable_shortage})",
    )

    # 2. Missing receipt schedule conservative treatment + MOQ > net_req overstock explanation
    sc_moq = OptimizationScenario(
        scenario_id="step09b-moq-and-conservative-receipt", dataset="sim", snapshot_id="snap-1",
        tenant_id="SIM_A", site_id="SIM_SITE_1", currency="MAD", budget_cap=Decimal("500.00"),
        horizon_days=7, decision_timestamp="2025-12-25T06:00:00+00:00", is_simulated=True,
        products=(
            ProductReplenishmentInput(
                tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_MOQ_BIG",
                unit_acquisition_cost=Decimal("10.00"), currency="MAD",
                available_inventory=5, expected_receipts=3, expected_receipts_by_day=None,
                safety_stock_units=2, lead_time_days=2, moq_units=20, order_multiple=10, product_priority_tier="A",
            ),
        ),
        forecasts=(
            ForecastInputRecord(
                tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_MOQ_BIG",
                forecast_origin="2025-12-25", horizon_days=7, forecast_quantity=Decimal("14"),
                daily_quantities=(Decimal("2"),) * 7,
                forecast_source="step08:mllib_gbt_regressor:run1", snapshot_id="snap-1",
                is_simulated=True, available_at="2025-12-25T00:00:00+00:00",
                eligibility_status="eligible_with_censoring_warning", censoring_warning=True,
            ),
        ),
    )
    res_moq = solve_replenishment(sc_moq)
    rm = res_moq.recommendations[0]
    ok_moq = (
        res_moq.status == SolverStatus.OPTIMAL
        and "receipt_schedule_missing_conservative_treatment" in rm.constraint_explanations
        and "historical_stockout_censoring_warning" in rm.constraint_explanations
        and rm.moq_overstock_units > 0
        and any("overstock=" in e for e in rm.constraint_explanations)
    )
    record("step09b_conservative_receipt_and_moq_overstock_flag", ok_moq, f"qty={rm.recommended_order_qty} net={rm.net_requirement_units} overstock={rm.moq_overstock_units} expl={rm.constraint_explanations}")

    # 3. Incomplete horizon & stale forecast rejection
    sc_inc = OptimizationScenario(
        scenario_id="step09a-incomplete-reject", dataset="sim", snapshot_id="snap-1",
        tenant_id="SIM_A", site_id="SIM_SITE_1", currency="MAD", budget_cap=Decimal("500.00"),
        horizon_days=7, decision_timestamp="2025-12-25T06:00:00+00:00", is_simulated=True,
        products=(tp_prods[0],),
        forecasts=(
            ForecastInputRecord(
                tenant_id="SIM_A", site_id="SIM_SITE_1", product_id="SKU_EARLY",
                forecast_origin="2025-12-25", horizon_days=7, forecast_quantity=Decimal("20"),
                forecast_source="step08:mllib_gbt_regressor:run1", snapshot_id="snap-1",
                is_simulated=True, available_at="2025-12-25T00:00:00+00:00",
                horizon_completeness="incomplete_horizon",
            ),
        ),
    )
    res_inc = solve_replenishment(sc_inc)
    record("step09a_incomplete_horizon_rejected", res_inc.status == SolverStatus.UNAVAILABLE and not res_inc.has_feasible_incumbent, f"status={res_inc.status.value} msg={res_inc.error_message}")

    sc_stale = OptimizationScenario(
        scenario_id="step09a-stale-reject", dataset="sim", snapshot_id="snap-1",
        tenant_id="SIM_A", site_id="SIM_SITE_1", currency="MAD", budget_cap=Decimal("500.00"),
        horizon_days=7, decision_timestamp="2026-01-15T06:00:00+00:00", is_simulated=True,
        products=(tp_prods[0],), forecasts=(tp_fcs[0],), max_forecast_age_days=7,
    )
    res_stale = solve_replenishment(sc_stale)
    record("step09a_stale_forecast_rejected", res_stale.status == SolverStatus.UNAVAILABLE, f"status={res_stale.status.value} msg={res_stale.error_message}")

    # 4. Eligibility rules (decision-time only: censoring warning vs severe censoring ineligible vs cold start)
    e_warn = assess_forecast_eligibility(
        horizon_days_present=7, distinct_horizons=7, date_span_days=6,
        forecast_origin="2025-12-25", available_at="2025-12-25T00:00:00+00:00",
        decision_timestamp="2025-12-25T10:00:00+00:00", snapshot_consistent=True, model_compatible=True,
        hist_missing_rate_28=0.0, hist_stockout_rate_28=0.10, last_stockout_censored=1,
    )
    e_sev = assess_forecast_eligibility(
        horizon_days_present=7, distinct_horizons=7, date_span_days=6,
        forecast_origin="2025-12-25", available_at="2025-12-25T00:00:00+00:00",
        decision_timestamp="2025-12-25T10:00:00+00:00", snapshot_consistent=True, model_compatible=True,
        hist_missing_rate_28=0.0, hist_stockout_rate_28=0.35, last_stockout_censored=1,
    )
    e_cold = assess_forecast_eligibility(
        horizon_days_present=7, distinct_horizons=7, date_span_days=6,
        forecast_origin="2025-12-25", available_at="2025-12-25T00:00:00+00:00",
        decision_timestamp="2025-12-25T10:00:00+00:00", snapshot_consistent=True, model_compatible=True,
        has_sufficient_history=False,
    )
    ok_elig = (
        e_warn.eligibility_status == "eligible_with_censoring_warning" and e_warn.is_replenishment_eligible
        and e_sev.eligibility_status == "ineligible" and not e_sev.is_replenishment_eligible
        and e_cold.eligibility_status == "ineligible" and "cold_start_insufficient_history" in e_cold.eligibility_reasons
    )
    record("step09a_eligibility_rules_and_censoring", ok_elig, f"warn={e_warn.eligibility_status} sev={e_sev.eligibility_status} cold={e_cold.eligibility_status}")

    # 5. P02 dual-model contract & disagreement handling
    dual = build_p02_dual_contract(
        reg_row={
            "dataset": "simulator:sim-spec-v1-seasonal_ml-42", "tenant_id": "SIM_A", "site_id": "SIM_SITE_1",
            "product_id": "SKU_01", "category_id": "CAT_BEV", "target_year": 2025, "target_season": "summer",
            "prior_avg_daily": 10.0, "predicted_seasonal_avg_daily": 11.8, "predicted_uplift_pct": 0.18,
            "predicted_significant_increase": False, "is_simulated": True,
        },
        cls_increase_flag=True, cls_raw_score=0.73,
        reg_model_name="p02_rf_regressor", reg_mlflow_run_id="e36d5eb6",
        cls_model_name="p02_logistic_classifier", cls_mlflow_run_id="525939d2",
    )
    ok_p02 = (
        dual["regression_model_name"] == "p02_rf_regressor"
        and dual["classification_model_name"] == "p02_logistic_classifier"
        and dual["models_agree"] is False
        and dual["disagreement_note"] == "regression_threshold_and_classifier_disagree"
        and dual["probability_calibrated"] is False
    )
    record("step09a_p02_dual_model_disagreement", ok_p02, f"agree={dual['models_agree']} note={dual['disagreement_note']}")

    # 6. Spark-backed horizon reconciliation + forward-looking inference + binding-budget integrated D01 solve
    datasets_dir = Path(os.environ.get("STEP08_DATASETS_DIR", "/datasets"))
    step08_run_dir = Path(os.environ.get("STEP08_RUN_DIR", "/step08_run"))
    step09_data_dir = Path(os.environ.get("STEP09_DATA_DIR", "/step09_data"))
    if (datasets_dir / "seasonal_ml_s42").is_dir() and (step09_data_dir / "forecasts" / "demand_forecasts_daily" / "_delta_log").is_dir():
        from pipelines.storage.bronze import spark_session
        from pyspark.sql import functions as F

        spark = spark_session()
        try:
            f_root = step09_data_dir / "forecasts"
            daily_df = spark.read.format("delta").load(str(f_root / "demand_forecasts_daily"))
            agg7_df = spark.read.format("delta").load(str(f_root / "demand_forecasts_7d"))
            manifest_row = (
                spark.read.format("delta")
                .load(str(f_root / "forecast_snapshot_manifest"))
                .where(F.col("status") == "committed")
                .orderBy(F.desc("published_at"))
                .first()
            )
            snap_id = manifest_row["snapshot_id"]
            att_id = manifest_row["publish_attempt_id"]
            daily_comm = daily_df.where((F.col("snapshot_id") == snap_id) & (F.col("publish_attempt_id") == att_id))
            agg7_comm = agg7_df.where((F.col("snapshot_id") == snap_id) & (F.col("publish_attempt_id") == att_id))

            recon = reconcile_forecast_horizons(daily_comm, agg7_comm)
            ok_rec = (
                recon["total_daily_rows"] == 197984
                and recon["published_7d_rows"] == 25824
                and recon["published_matches_complete_exactly"]
                and recon["accounting_reconciles"]
                and recon["duplicate_horizon_groups"] == 0
                and recon["continuity_violations"] == 0
            )
            record("step09a_horizon_cardinality_reconciliation", ok_rec, json.dumps(recon, sort_keys=True))

            # Forward-looking inference: reload persisted MLflow Spark PipelineModel
            ds_root = datasets_dir / "seasonal_ml_s42"
            sales_df = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_sales_daily.csv"))
            inv_df = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_inventory_daily.csv"))
            cal_df = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_calendar_events.csv"))
            prod_df = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_product_catalog.csv"))

            p01_run_id = manifest_row["p01_mlflow_run_id"]
            mlruns = step08_run_dir / "mlruns"
            for candidate_model in mlruns.rglob("spark_pipeline_model"):
                if p01_run_id in str(candidate_model):
                    model_dir = candidate_model
                    break
            else:
                raise RuntimeError(f"Persisted MLflow model artifact not found for {p01_run_id}")

            # 6a. Valid forward inference on 2025-12-24 (targets 2025-12-25..2025-12-31, no future target needed!)
            fwd_ok = run_forward_inference(
                spark, model_path=model_dir, model_name="mllib_gbt_regressor", mlflow_run_id=p01_run_id,
                sales_df=sales_df, inv_df=inv_df, calendar_df=cal_df, products_df=prod_df,
                forecast_origin="2025-12-24", dataset_id="simulator:sim-spec-v1-seasonal_ml-42",
            )
            # 6b. Boundary beyond calendar (2025-12-28 -> needs 2026-01-01..04 missing from calendar -> MUST return unavailable!)
            fwd_unavail = run_forward_inference(
                spark, model_path=model_dir, model_name="mllib_gbt_regressor", mlflow_run_id=p01_run_id,
                sales_df=sales_df, inv_df=inv_df, calendar_df=cal_df, products_df=prod_df,
                forecast_origin="2025-12-28", dataset_id="simulator:sim-spec-v1-seasonal_ml-42",
            )
            ok_fwd = (
                fwd_ok["status"] == "ok"
                and fwd_ok["daily_count"] == 560  # 80 series x 7 complete horizons (zero dropped!)
                and fwd_ok["weekly_count"] == 80
                and fwd_ok["simulated_business_date"] == "2025-12-24"
                and fwd_unavail["status"] == "unavailable"
                and fwd_unavail["reason"] == "known_future_calendar_unavailable"
            )
            record(
                "step09a_forward_inference_and_calendar_boundary",
                ok_fwd,
                f"2025-12-24 daily={fwd_ok['daily_count']} weekly={fwd_ok['weekly_count']}; 2025-12-28={fwd_unavail['status']}({fwd_unavail.get('reason')})",
            )

            # Save incomplete horizon sample for STEP 09E HTTP 422 test
            inc_sample = (
                daily_comm.where(F.col("tenant_id") == "SIM_A")
                .groupBy("site_id", "product_id", "forecast_origin")
                .count()
                .where(F.col("count") < 7)
                .orderBy(F.desc("forecast_origin"), "site_id", "product_id")
                .first()
            )
            mat_summary = {
                "reconciliation": recon,
                "forward_inference_2025_12_24": {k: v for k, v in fwd_ok.items() if k not in ("daily_df", "weekly_df")},
                "forward_inference_2025_12_28": {k: v for k, v in fwd_unavail.items() if k not in ("daily_df", "weekly_df")},
                "incomplete_horizon_sample_sim_a": {
                    "site_id": inc_sample["site_id"],
                    "product_id": inc_sample["product_id"],
                    "forecast_origin": str(inc_sample["forecast_origin"]),
                    "days_present": int(inc_sample["count"]),
                } if inc_sample else None,
            }
            (step09_data_dir / "step09_materialize_summary.json").write_text(json.dumps(mat_summary, indent=2), encoding="utf-8")

            # 7. Binding-budget real forecast-to-solver integration on SIM_A / SIM_SITE_1 (20 SKUs)
            daily_rows = [
                r.asDict()
                for r in fwd_ok["daily_df"]
                .where((F.col("tenant_id") == "SIM_A") & (F.col("site_id") == "SIM_SITE_1"))
                .collect()
            ]
            for r in daily_rows:
                r["snapshot_id"] = snap_id

            inv_latest = {
                r["product_id"]: int(r["closing_inventory"])
                for r in inv_df.where(
                    (F.col("tenant_id") == "SIM_A") & (F.col("site_id") == "SIM_SITE_1") & (F.col("business_date").cast("string") == "2025-12-23")
                ).collect()
            }
            supp_df = spark.read.option("header", True).option("inferSchema", True).csv(str(ds_root / "sim_supplier_constraints.csv"))
            supp_map = {
                r["product_id"]: r.asDict()
                for r in supp_df.where((F.col("tenant_id") == "SIM_A") & (F.col("site_id") == "SIM_SITE_1")).collect()
            }

            op_prods = []
            for pid in sorted(inv_latest.keys()):
                s = supp_map[pid]
                op_prods.append({
                    "tenant_id": "SIM_A",
                    "site_id": "SIM_SITE_1",
                    "product_id": pid,
                    "unit_acquisition_cost": Decimal(str(s["unit_acquisition_cost"])).quantize(Decimal("0.01")),
                    "currency": "MAD",
                    "available_inventory": max(0, inv_latest[pid] // 3),
                    "expected_receipts": 0,
                    "safety_stock_units": 15,
                    "lead_time_days": min(int(s["lead_time_days"]), 5),
                    "moq_units": int(s["moq_units"]),
                    "order_multiple": int(s["order_multiple"]),
                    "product_priority_tier": str(s["product_priority_tier"]),
                    "is_eligible": True,
                })

            # First solve unconstrained (huge budget) to find full expenditure, then bind budget to 45% of full cost!
            sc_unb, elig_rep = build_integrated_scenario(
                scenario_id="step09b-unconstrained-ref", dataset="simulator:sim-spec-v1-seasonal_ml-42",
                forecast_snapshot_id=snap_id, tenant_id="SIM_A", site_id="SIM_SITE_1",
                currency="MAD", budget_cap=Decimal("500000.00"),
                decision_timestamp="2025-12-24T06:00:00+00:00",
                forecast_rows_daily=daily_rows, operational_products=op_prods,
            )
            res_unb = solve_replenishment(sc_unb)
            full_exp = Decimal(res_unb.total_expenditure)
            binding_budget = (full_exp * Decimal("0.45")).quantize(Decimal("0.01"))

            sc_bind, _ = build_integrated_scenario(
                scenario_id="step09b-binding-budget-45pct", dataset="simulator:sim-spec-v1-seasonal_ml-42",
                forecast_snapshot_id=snap_id, tenant_id="SIM_A", site_id="SIM_SITE_1",
                currency="MAD", budget_cap=binding_budget,
                decision_timestamp="2025-12-24T06:00:00+00:00",
                forecast_rows_daily=daily_rows, operational_products=op_prods,
            )
            res_bind = solve_replenishment(sc_bind)
            bind_exp = Decimal(res_bind.total_expenditure)
            tier_a_cov = sum(r.recommended_order_qty for r in res_bind.recommendations if r.priority_tier == "A")
            tier_c_unc = sum(r.remaining_uncovered_units for r in res_bind.recommendations if r.priority_tier == "C")
            ok_bind = (
                res_bind.status == SolverStatus.OPTIMAL
                and Decimal("0") < bind_exp <= binding_budget
                and res_bind.total_remaining_uncovered_units > 0
                and res_bind.approval_status == "pending_human_approval"
                and res_bind.has_feasible_incumbent is True
            )
            record(
                "step09b_real_forecast_binding_budget_d01",
                ok_bind,
                f"full_exp={full_exp} binding_budget={binding_budget} spent={bind_exp} rem={res_bind.remaining_budget} rec={res_bind.total_recommended_units}u unc={res_bind.total_remaining_uncovered_units}u tierA_rec={tier_a_cov}u tierC_unc={tier_c_unc}u ms={res_bind.solve_time_ms}",
            )
        finally:
            spark.stop()

    out_dir = Path(os.environ.get("STEP09_OUT_DIR", "/tmp"))
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"checks": checks, "errors": errors, "passed": sum(1 for v in checks.values() if v["status"] == "PASS"), "total": len(checks)}
    (out_dir / "step09ab_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"STEP09AB_SUMMARY: {summary['passed']}/{summary['total']} PASS, errors={len(errors)}", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
