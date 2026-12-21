"""STEP 09E: Live 22-scenario HTTP + PostgreSQL E2E qualification & performance benchmark suite."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import json
import os
from pathlib import Path
import statistics
import sys
import time
import urllib.error
import urllib.request

from services.api.auth import issue_token


def _req(
    base_url: str,
    method: str,
    path: str,
    *,
    token: str | None = None,
    body: dict | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
) -> tuple[int, dict, float]:
    hdrs = {"Accept": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    raw = None
    if body is not None:
        raw = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(f"{base_url}{path}", data=raw, headers=hdrs, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ms = (time.perf_counter() - t0) * 1000.0
            return resp.status, json.loads(resp.read().decode("utf-8")), ms
    except urllib.error.HTTPError as exc:
        ms = (time.perf_counter() - t0) * 1000.0
        txt = exc.read().decode("utf-8")
        try:
            payload = json.loads(txt)
        except Exception:
            payload = {"raw": txt}
        return exc.code, payload, ms


def main() -> int:
    base_url = os.environ.get("STEP09_API_URL", "http://step09-api:8000")
    secret = os.environ["STOKORA_STEP09_JWT_SECRET"].encode("utf-8")
    summary_path = Path(os.environ.get("STEP09_MAT_SUMMARY", "/data/step09_materialize_summary.json"))
    out_dir = Path(os.environ.get("STEP09_OUT_DIR", "/out"))
    out_dir.mkdir(parents=True, exist_ok=True)

    mat = json.loads(summary_path.read_text(encoding="utf-8"))
    inc_sample = mat["incomplete_horizon_sample_sim_a"]

    now = int(time.time())
    tok_a_analyst = issue_token({"sub": "alice_analyst", "tenant_id": "SIM_A", "roles": ["analyst"], "sites": ["SIM_SITE_1", "SIM_SITE_2"], "datasets": ["*"], "products": ["*"], "iat": now, "exp": now + 3600}, secret)
    tok_a_site1_only = issue_token({"sub": "alice_site1", "tenant_id": "SIM_A", "roles": ["analyst"], "sites": ["SIM_SITE_1"], "datasets": ["*"], "products": ["*"], "iat": now, "exp": now + 3600}, secret)
    tok_a_approver = issue_token({"sub": "bob_approver", "tenant_id": "SIM_A", "roles": ["approver"], "sites": ["SIM_SITE_1"], "datasets": ["*"], "products": ["*"], "iat": now, "exp": now + 3600}, secret)
    tok_b_approver = issue_token({"sub": "carol_b_approver", "tenant_id": "SIM_B", "roles": ["approver"], "sites": ["SIM_SITE_1"], "datasets": ["*"], "products": ["*"], "iat": now, "exp": now + 3600}, secret)
    tok_expired = issue_token({"sub": "expired_user", "tenant_id": "SIM_A", "roles": ["approver"], "sites": ["SIM_SITE_1"], "datasets": ["*"], "products": ["*"], "iat": now - 120, "exp": now - 60}, secret)

    checks: dict[str, dict] = {}
    errors: list[str] = []
    perf: dict[str, object] = {}

    def record(name: str, ok: bool, detail: str):
        checks[name] = {"status": "PASS" if ok else "FAIL", "detail": detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}", flush=True)
        if not ok:
            errors.append(f"{name}: {detail}")

    # Export actual live OpenAPI contract
    rc_oa, openapi_doc, _ = _req(base_url, "GET", "/openapi.json")
    if rc_oa == 200:
        (out_dir / "openapi_step09.json").write_text(json.dumps(openapi_doc, indent=2), encoding="utf-8")

    # 1. Load committed forecast snapshot metadata (cold & warm latency)
    rc1, meta_c, ms_meta_cold = _req(base_url, "GET", "/api/v1/forecasts/metadata", token=tok_a_analyst)
    rc1w, meta_w, ms_meta_warm = _req(base_url, "GET", "/api/v1/forecasts/metadata", token=tok_a_analyst)
    snap_id = meta_c.get("snapshot_id")
    origin_valid = meta_c.get("latest_complete_origins", ["2025-12-25"])[0]
    record("s01_committed_forecast_metadata", rc1 == 200 and rc1w == 200 and bool(snap_id) and meta_w.get("cache_hit") is True, f"snap={str(snap_id)[:12]} origin={origin_valid} cold={ms_meta_cold:.1f}ms warm={ms_meta_warm:.1f}ms")
    perf["forecasts_metadata_cold_ms"] = round(ms_meta_cold, 2)
    perf["forecasts_metadata_warm_ms"] = round(ms_meta_warm, 2)

    # 2. Retrieve authorized 7-day weekly & daily predictions (cold & warm)
    rc2, wk_c, ms_wk_cold = _req(base_url, "GET", f"/api/v1/forecasts/weekly?site_id=SIM_SITE_1&forecast_origin={origin_valid}&limit=20", token=tok_a_analyst)
    rc2w, wk_w, ms_wk_warm = _req(base_url, "GET", f"/api/v1/forecasts/weekly?site_id=SIM_SITE_1&forecast_origin={origin_valid}&limit=20", token=tok_a_analyst)
    rc2d, d_c, ms_d_cold = _req(base_url, "GET", f"/api/v1/forecasts/daily?site_id=SIM_SITE_1&forecast_origin={origin_valid}&limit=50", token=tok_a_analyst)
    wk_items = wk_c.get("items", [])
    record(
        "s02_authorized_7d_and_daily_forecasts",
        rc2 == 200 and rc2w == 200 and rc2d == 200 and len(wk_items) >= 5 and all(it["tenant_id"] == "SIM_A" and it["horizon_completeness"] == "complete_7d" for it in wk_items),
        f"weekly={len(wk_items)} daily={len(d_c.get('items', []))} wk_cold={ms_wk_cold:.1f}ms wk_warm={ms_wk_warm:.1f}ms",
    )
    perf["forecasts_weekly_cold_ms"] = round(ms_wk_cold, 2)
    perf["forecasts_weekly_warm_ms"] = round(ms_wk_warm, 2)
    perf["forecasts_daily_cold_ms"] = round(ms_d_cold, 2)

    # 3. Reject incomplete forecast horizon (never return partial sum as complete 7-day forecast!)
    rc3, inc_resp, _ = _req(
        base_url, "GET",
        f"/api/v1/forecasts/weekly?site_id={inc_sample['site_id']}&product_id={inc_sample['product_id']}&forecast_origin={inc_sample['forecast_origin']}",
        token=tok_a_analyst,
    )
    record("s03_reject_incomplete_forecast_horizon", rc3 == 422 and inc_resp.get("error", {}).get("code") == "incomplete_forecast_horizon", f"rc={rc3} err={inc_resp.get('error')}")

    # 4 & 5. Retrieve seasonal predictions & verify model identity + target semantics
    rc4, seas, ms_seas = _req(base_url, "GET", "/api/v1/forecasts/seasonal?site_id=SIM_SITE_1&limit=20", token=tok_a_analyst)
    rc5, mods, _ = _req(base_url, "GET", "/api/v1/forecasts/models", token=tok_a_analyst)
    s_items = seas.get("items", [])
    ok_s45 = (
        rc4 == 200 and rc5 == 200 and len(s_items) > 0
        and all(it["regression_model_name"] == "p02_rf_regressor" and it["classification_model_name"] == "p02_logistic_classifier" and it["probability_calibrated"] is False for it in s_items)
        and len(mods.get("items", [])) == 1
        and mods["items"][0]["sample_count"] > 0 and mods["items"][0]["baseline_mae"] >= 0
        and mods["items"][0]["model_role"] == "selected_7d_forecaster"
    )
    record("s04_s05_seasonal_dual_model_and_model_registry", ok_s45, f"seasonal_rows={len(s_items)} models={len(mods.get('items', []))} ms={ms_seas:.1f}ms")
    perf["forecasts_seasonal_cold_ms"] = round(ms_seas, 2)

    # Pick 5 complete-horizon SKUs from origin_valid for binding-budget scenario
    sample_pids = [it["product_id"] for it in wk_items[:5]]
    op_prods = [
        {
            "product_id": pid,
            "unit_acquisition_cost": "25.00" if i < 2 else "15.00",
            "currency": "MAD",
            "available_inventory": 5,
            "expected_receipts": 0,
            "safety_stock_units": 10,
            "lead_time_days": 2,
            "moq_units": 5,
            "order_multiple": 5,
            "product_priority_tier": "A" if i < 2 else ("B" if i < 4 else "C"),
            "is_eligible": True,
        }
        for i, pid in enumerate(sample_pids)
    ]

    # 6. Create constrained replenishment scenario (binding budget 2,500.00 MAD)
    sc_body = {
        "site_id": "SIM_SITE_1",
        "forecast_origin": origin_valid,
        "budget_cap": "2500.00",
        "budget_allocation_key": "week-2025-52-sim-a",
        "currency": "MAD",
        "decision_timestamp": f"{origin_valid}T06:00:00+00:00",
        "max_forecast_age_days": 7,
        "time_limit_s": 5.0,
        "products": op_prods,
    }
    rc6, sc_resp, ms_sc = _req(base_url, "POST", "/api/v1/decisions/scenarios", token=tok_a_analyst, body=sc_body)
    sc_id = sc_resp.get("scenario_id")
    record("s06_create_constrained_scenario", rc6 == 201 and bool(sc_id), f"scenario_id={sc_id} ms={ms_sc:.1f}ms")
    perf["create_scenario_ms"] = round(ms_sc, 2)

    # 7, 8, 9, 10. Execute actual HiGHS solver, verify budget & supplier constraints, persist recommendation
    rc7, dec_resp, ms_opt = _req(
        base_url, "POST", "/api/v1/decisions/optimize",
        token=tok_a_analyst, body={"scenario_id": sc_id},
        headers={"Idempotency-Key": "idem-step09e-main-1", "X-Correlation-ID": "corr-step09e-1"},
    )
    dec_id = dec_resp.get("decision_id")
    res_obj = dec_resp.get("result", {})
    exp_dec = Decimal(str(res_obj.get("total_expenditure", "999999")))
    rem_dec = Decimal(str(res_obj.get("remaining_budget", "-1")))
    recs = res_obj.get("recommendations", [])
    moq_mult_ok = all((r["recommended_order_qty"] == 0) or (r["recommended_order_qty"] >= r["moq_units"] and r["recommended_order_qty"] % r["order_multiple"] == 0) for r in recs)
    record(
        "s07_s10_optimize_verify_and_persist",
        rc7 == 201 and res_obj.get("status") == "OPTIMAL" and Decimal("0") < exp_dec <= Decimal("2500.00")
        and exp_dec + rem_dec == Decimal("2500.00") and moq_mult_ok
        and dec_resp.get("approval_status") == "pending_human_approval",
        f"decision_id={dec_id} status={res_obj.get('status')} exp={exp_dec}/2500.00 units={res_obj.get('total_recommended_units')} ms={ms_opt:.1f}ms",
    )
    perf["optimize_and_persist_ms"] = round(ms_opt, 2)
    perf["solver_internal_ms"] = res_obj.get("solve_time_ms")

    # 11. Retrieve persisted decision by decision_id & list
    rc11, get_dec, ms_get = _req(base_url, "GET", f"/api/v1/decisions/{dec_id}", token=tok_a_analyst)
    rc11l, list_dec, _ = _req(base_url, "GET", "/api/v1/decisions?site_id=SIM_SITE_1", token=tok_a_analyst)
    record("s11_retrieve_and_list_decision", rc11 == 200 and rc11l == 200 and get_dec.get("decision_id") == dec_id and list_dec.get("total_count", 0) >= 1, f"ms={ms_get:.1f}ms total={list_dec.get('total_count')}")
    perf["get_decision_ms"] = round(ms_get, 2)

    # 12 & 13. Reject unauthorized access, expired token, analyst approval, cross-tenant approval, arbitrary status injection
    rc12a, _, _ = _req(base_url, "GET", f"/api/v1/decisions/{dec_id}")  # no token -> 401
    rc12b, _, _ = _req(base_url, "GET", f"/api/v1/decisions/{dec_id}", token=tok_expired)  # expired -> 401
    rc12c, _, _ = _req(base_url, "POST", f"/api/v1/decisions/{dec_id}/approve", token=tok_a_analyst, body={"reason": "analyst trying to approve"})  # 403
    rc13, _, _ = _req(base_url, "POST", f"/api/v1/decisions/{dec_id}/approve", token=tok_b_approver, body={"reason": "cross tenant"})  # 403
    rc13b, _, _ = _req(base_url, "POST", f"/api/v1/decisions/{dec_id}/approve", token=tok_a_approver, body={"reason": "ok", "status": "approved"})  # extra field forbidden -> 422
    record("s12_s13_authz_and_cross_tenant_rejection", rc12a == 401 and rc12b == 401 and rc12c == 403 and rc13 == 403 and rc13b == 422, f"no_tok={rc12a} exp={rc12b} analyst_approve={rc12c} cross_tenant={rc13} extra_status={rc13b}")

    # 14 & 15 & 16. Concurrent approval consistency + duplicate approval prevention!
    # Launch 4 parallel approve calls on the SAME decision_id -> EXACTLY 1 must return 200 and 3 must return 409!
    rec_digest = dec_resp["recommendation_digest"]
    def _do_approve(idx: int):
        return _req(
            base_url, "POST", f"/api/v1/decisions/{dec_id}/approve",
            token=tok_a_approver,
            body={"reason": f"concurrent approval attempt {idx}", "expected_recommendation_digest": rec_digest},
            headers={"X-Correlation-ID": f"corr-approve-{idx}"},
        )
    with ThreadPoolExecutor(max_workers=4) as ex:
        app_results = list(ex.map(_do_approve, range(4)))
    codes_app = sorted(r[0] for r in app_results)
    ms_app = [r[2] for r in app_results if r[0] == 200]
    rc15_dup, dup_body, _ = _req(base_url, "POST", f"/api/v1/decisions/{dec_id}/approve", token=tok_a_approver, body={"reason": "duplicate after commit"})
    record(
        "s14_s16_concurrent_and_duplicate_approval",
        codes_app == [200, 409, 409, 409] and rc15_dup == 409,
        f"parallel_4_codes={codes_app} dup_after={rc15_dup} approve_ms={round(ms_app[0], 2) if ms_app else None}",
    )
    perf["approve_tx_ms"] = round(ms_app[0], 2) if ms_app else None

    # 17. Shared-budget concurrency consistency:
    # Create 2 pending decisions sharing the SAME budget_allocation_key ('shared-cap-2500') with cap=2500 MAD,
    # each spending ~2000+ MAD. Approve both concurrently -> EXACTLY ONE succeeds (200), the other returns 409 shared_budget_exceeded!
    sc_sh_body = dict(sc_body, budget_allocation_key="shared-cap-2500", budget_cap="2500.00")
    _, sc_sh1, _ = _req(base_url, "POST", "/api/v1/decisions/scenarios", token=tok_a_analyst, body=sc_sh_body)
    _, sc_sh2, _ = _req(base_url, "POST", "/api/v1/decisions/scenarios", token=tok_a_analyst, body=sc_sh_body)
    _, d_sh1, _ = _req(base_url, "POST", "/api/v1/decisions/optimize", token=tok_a_analyst, body={"scenario_id": sc_sh1["scenario_id"]})
    _, d_sh2, _ = _req(base_url, "POST", "/api/v1/decisions/optimize", token=tok_a_analyst, body={"scenario_id": sc_sh2["scenario_id"]})
    def _approve_id(did: str):
        return _req(base_url, "POST", f"/api/v1/decisions/{did}/approve", token=tok_a_approver, body={"reason": "shared budget race"})
    with ThreadPoolExecutor(max_workers=2) as ex:
        sh_res = list(ex.map(_approve_id, [d_sh1["decision_id"], d_sh2["decision_id"]]))
    sh_codes = sorted(r[0] for r in sh_res)
    sh_err_codes = [r[1].get("error", {}).get("code") for r in sh_res if r[0] == 409]
    record("s17_shared_budget_concurrency_protection", sh_codes == [200, 409] and sh_err_codes == ["shared_budget_exceeded"], f"codes={sh_codes} err={sh_err_codes}")

    # 18. Reject stale decision (forecast snapshot mismatch at approval time)
    _, sc_st, _ = _req(base_url, "POST", "/api/v1/decisions/scenarios", token=tok_a_analyst, body=dict(sc_body, budget_allocation_key="stale-test-alloc"))
    _, d_st, _ = _req(base_url, "POST", "/api/v1/decisions/optimize", token=tok_a_analyst, body={"scenario_id": sc_st["scenario_id"], "override_forecast_snapshot_id": "old-superseded-snapshot-000"})
    rc18, st_resp, _ = _req(base_url, "POST", f"/api/v1/decisions/{d_st['decision_id']}/approve", token=tok_a_approver, body={"reason": "approve stale"})
    record("s18_stale_decision_rejected", rc18 == 409 and st_resp.get("error", {}).get("code") == "stale_decision", f"rc={rc18} err={st_resp.get('error')}")

    # 19 & 20. Rollback after injected persistence failure + idempotent replay recovery!
    rc19_fail, fail_resp, _ = _req(
        base_url, "POST", "/api/v1/decisions/optimize",
        token=tok_a_analyst, body={"scenario_id": sc_id},
        headers={"Idempotency-Key": "idem-rollback-recover-1", "X-Test-Inject-Persist-Fail": "before_commit"},
    )
    # Retry with SAME Idempotency-Key without fault injection -> succeeds cleanly (no partial row left behind!)
    rc20_ok, rec_ok, _ = _req(
        base_url, "POST", "/api/v1/decisions/optimize",
        token=tok_a_analyst, body={"scenario_id": sc_id},
        headers={"Idempotency-Key": "idem-rollback-recover-1"},
    )
    # Replay again with SAME Idempotency-Key -> returns identical decision_id with idempotent_replay=True!
    rc20_rep, rec_rep, _ = _req(
        base_url, "POST", "/api/v1/decisions/optimize",
        token=tok_a_analyst, body={"scenario_id": sc_id},
        headers={"Idempotency-Key": "idem-rollback-recover-1"},
    )
    record(
        "s19_s20_rollback_and_idempotent_replay",
        rc19_fail == 500 and rc20_ok == 201 and rec_ok.get("idempotent_replay") is False
        and rc20_rep == 201 and rec_rep.get("idempotent_replay") is True and rec_rep.get("decision_id") == rec_ok.get("decision_id"),
        f"fail_rc={rc19_fail} retry_id={rec_ok.get('decision_id')} replay_same={rec_rep.get('decision_id') == rec_ok.get('decision_id')}",
    )

    # Also test explicit rejection transition on recovered decision
    rc_rej, rej_resp, _ = _req(base_url, "POST", f"/api/v1/decisions/{rec_ok['decision_id']}/reject", token=tok_a_approver, body={"reason": "manual rejection test"})
    record("s20b_explicit_reject_transition", rc_rej == 200 and rej_resp.get("approval_status") == "rejected", f"rc={rc_rej} status={rej_resp.get('approval_status')}")

    # 21. Retrieve append-only audit history
    rc21, aud_resp, _ = _req(base_url, "GET", f"/api/v1/decisions/{dec_id}/audit", token=tok_a_analyst)
    aud_items = aud_resp.get("items", [])
    ok_aud = (
        rc21 == 200 and len(aud_items) == 2
        and aud_items[0]["new_status"] == "pending_human_approval" and aud_items[0]["actor_sub"] == "alice_analyst"
        and aud_items[1]["previous_status"] == "pending_human_approval" and aud_items[1]["new_status"] == "approved" and aud_items[1]["actor_sub"] == "bob_approver"
    )
    record("s21_audit_history_complete", ok_aud, f"entries={len(aud_items)} actors={[a['actor_sub'] for a in aud_items]}")

    # 22. Verify existing A01 and A02 API endpoints remain healthy & authorized!
    rc_a01_dash, dash_r, _ = _req(base_url, "GET", "/api/v1/dashboard/overview?site_id=SIM_SITE_1", token=tok_a_analyst)
    rc_a01_inv, inv_r, _ = _req(base_url, "GET", "/api/v1/inventory/metrics?site_id=SIM_SITE_1&limit=10", token=tok_a_analyst)
    rc_a02_seas, a02_r, _ = _req(base_url, "GET", "/api/v1/sales/seasonality?site_id=SIM_SITE_1&limit=10", token=tok_a_analyst)
    record(
        "s22_existing_a01_a02_api_regression",
        rc_a01_dash == 200 and rc_a01_inv == 200 and rc_a02_seas == 200,
        f"dashboard={rc_a01_dash} inventory={rc_a01_inv} seasonality={rc_a02_seas}",
    )

    # Warm concurrent read benchmark (20 requests across 4 workers on weekly forecasts)
    t_b0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=4) as ex:
        bench_res = list(ex.map(lambda _: _req(base_url, "GET", f"/api/v1/forecasts/weekly?site_id=SIM_SITE_1&forecast_origin={origin_valid}&limit=20", token=tok_a_analyst), range(20)))
    b_wall = time.perf_counter() - t_b0
    b_lat = [r[2] for r in bench_res]
    b_err = sum(1 for r in bench_res if r[0] != 200)
    perf["warm_concurrent_20_req_s"] = round(20.0 / b_wall, 2)
    perf["warm_concurrent_p50_ms"] = round(statistics.median(b_lat), 2)
    perf["warm_concurrent_p95_ms"] = round(sorted(b_lat)[int(0.95 * len(b_lat)) - 1], 2)
    perf["warm_concurrent_errors"] = b_err

    out_summary = {
        "checks": checks,
        "errors": errors,
        "passed": sum(1 for v in checks.values() if v["status"] == "PASS"),
        "total": len(checks),
        "performance": perf,
        "openapi_paths_count": len(openapi_doc.get("paths", {})) if rc_oa == 200 else 0,
    }
    (out_dir / "step09e_live_results.json").write_text(json.dumps(out_summary, indent=2), encoding="utf-8")
    print(f"STEP09E_SUMMARY: {out_summary['passed']}/{out_summary['total']} PASS, errors={len(errors)}, openapi_paths={out_summary['openapi_paths_count']}", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
