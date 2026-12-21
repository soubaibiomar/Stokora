"""CDC F09 / R06 / R07 / R09 — live HTTP + PostgreSQL qualification of the human modification workflow.

Runs against a real API + PostgreSQL stack (isolated project, disposable volume). Data: the committed synthetic
STEP 09 forecast snapshot (is_simulated=true) and explicit operational test parameters below (simulated, declared).
Exit code 0 only when every check passes; a JSON summary is written to $OUT_DIR/f09_live_summary.json.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

from services.api.auth import issue_token


def _req(base, method, path, *, token=None, body=None, headers=None, timeout=30.0):
    hdrs = {"Accept": "application/json"}
    if token:
        hdrs["Authorization"] = f"Bearer {token}"
    raw = None
    if body is not None:
        raw = json.dumps(body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    hdrs.update(headers or {})
    req = urllib.request.Request(f"{base}{path}", data=raw, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        txt = exc.read().decode("utf-8")
        try:
            return exc.code, json.loads(txt)
        except Exception:
            return exc.code, {"raw": txt}


def _code(r):
    err = r.get("error") if isinstance(r, dict) else None
    return err.get("code") if isinstance(err, dict) else None


def main() -> int:
    base = os.environ.get("API_URL", "http://api:8000")
    secret = os.environ["STOKORA_API_JWT_SECRET"].encode("utf-8")
    out = Path(os.environ.get("OUT_DIR", "/out"))
    out.mkdir(parents=True, exist_ok=True)
    now = int(time.time())

    def tok(sub, tenant, roles, sites):
        return issue_token({"sub": sub, "tenant_id": tenant, "roles": roles, "sites": sites, "datasets": ["*"], "products": ["*"], "iat": now, "exp": now + 3600}, secret)

    analyst = tok("alice_analyst", "SIM_A", ["analyst"], ["SIM_SITE_1"])
    approver = tok("bob_approver", "SIM_A", ["approver"], ["SIM_SITE_1"])
    approver2 = tok("dan_approver", "SIM_A", ["approver"], ["SIM_SITE_1"])
    other_site = tok("erin_site2", "SIM_A", ["approver"], ["SIM_SITE_2"])
    other_tenant = tok("carol_b", "SIM_B", ["approver"], ["SIM_SITE_1"])

    checks: dict[str, dict] = {}

    def record(name, ok, detail):
        checks[name] = {"status": "PASS" if ok else "FAIL", "detail": detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}", flush=True)

    _, meta = _req(base, "GET", "/api/v1/forecasts/metadata", token=analyst)
    origin = meta.get("latest_complete_origins", ["2025-12-25"])[0]
    _, wk = _req(base, "GET", f"/api/v1/forecasts/weekly?site_id=SIM_SITE_1&forecast_origin={origin}&limit=20", token=analyst)
    pids = [it["product_id"] for it in wk.get("items", [])[:4]]

    def new_decision(alloc_key: str, budget: str = "50000.00"):
        products = [
            {
                "product_id": pid, "unit_acquisition_cost": "20.00", "currency": "MAD", "available_inventory": 5,
                "expected_receipts": 0, "safety_stock_units": 10, "lead_time_days": 2, "moq_units": 5,
                "order_multiple": 5, "product_priority_tier": "A", "is_eligible": True,
            }
            for pid in pids
        ]
        body = {
            "site_id": "SIM_SITE_1", "forecast_origin": origin, "budget_cap": budget, "budget_allocation_key": alloc_key,
            "currency": "MAD", "decision_timestamp": f"{origin}T06:00:00+00:00", "max_forecast_age_days": 7,
            "time_limit_s": 5.0, "products": products,
        }
        rc, sc = _req(base, "POST", "/api/v1/decisions/scenarios", token=analyst, body=body)
        assert rc == 201, (rc, sc)
        rc, dec = _req(base, "POST", "/api/v1/decisions/optimize", token=analyst, body={"scenario_id": sc["scenario_id"]})
        assert rc == 201, (rc, dec)
        return dec

    suffix = str(now)
    dec = new_decision(f"f09-main-{suffix}")
    did, digest = dec["decision_id"], dec["recommendation_digest"]
    recs = dec["result"]["recommendations"]
    target = next(r for r in recs if r["recommended_order_qty"] > 0)
    orig_qty = target["recommended_order_qty"]
    new_qty = orig_qty + target["order_multiple"]
    record("m00_setup_pending_recommendation", dec["approval_status"] == "pending_human_approval" and orig_qty > 0,
           f"decision={did} product={target['product_id']} recommended={orig_qty}")

    good = {"reason": "Promotion locale prévue : +1 colis", "expected_recommendation_digest": digest,
            "lines": [{"product_id": target["product_id"], "quantity": new_qty}]}
    path = f"/api/v1/decisions/{did}/modify"

    rc, r = _req(base, "POST", path, token=analyst, body=good)
    record("m01_analyst_cannot_modify", rc == 403 and _code(r) == "approval_role_required", f"rc={rc} code={_code(r)}")
    rc, r = _req(base, "POST", path, token=other_tenant, body=good)
    record("m02_cross_tenant_denied", rc == 403 and _code(r) == "tenant_scope_denied", f"rc={rc} code={_code(r)}")
    rc, r = _req(base, "POST", path, token=other_site, body=good)
    record("m03_cross_site_denied", rc == 403 and _code(r) == "site_scope_denied", f"rc={rc} code={_code(r)}")
    rc, r = _req(base, "POST", path, token=approver, body=dict(good, expected_recommendation_digest="0" * 64))
    record("m04_stale_digest_conflict", rc == 409 and _code(r) == "recommendation_digest_mismatch", f"rc={rc}")

    invalid = {
        "below_supplier_moq": [{"product_id": target["product_id"], "quantity": 3}],
        "not_order_multiple": [{"product_id": target["product_id"], "quantity": orig_qty + 1}],
        "product_not_in_recommendation": [{"product_id": "NOT_IN_REC", "quantity": 5}],
        "no_modification": [{"product_id": target["product_id"], "quantity": orig_qty}],
        "budget_cap_exceeded": [{"product_id": target["product_id"], "quantity": 999_995}],
    }
    for code, lines in invalid.items():
        rc, r = _req(base, "POST", path, token=approver, body=dict(good, lines=lines))
        record(f"m05_invalid_{code}", rc == 422 and _code(r) == code, f"rc={rc} body_code={_code(r)}")
    for label, body in {
        "negative": dict(good, lines=[{"product_id": target["product_id"], "quantity": -5}]),
        "string_quantity": dict(good, lines=[{"product_id": target["product_id"], "quantity": "40"}]),
        "extra_field": dict(good, status="approved"),
        "missing_reason": {k: v for k, v in good.items() if k != "reason"},
    }.items():
        rc, _ = _req(base, "POST", path, token=approver, body=body)
        record(f"m06_schema_rejects_{label}", rc == 422, f"rc={rc}")

    rc, _ = _req(base, "GET", f"/api/v1/decisions/{did}", token=approver)
    _, before = _req(base, "GET", f"/api/v1/decisions/{did}", token=approver)
    record("m07_invalid_attempts_left_decision_pending", before["approval_status"] == "pending_human_approval" and before["row_version"] == 1,
           f"status={before['approval_status']} row_version={before['row_version']}")

    rc, mod = _req(base, "POST", path, token=approver, body=dict(good, expected_row_version=1), headers={"X-Correlation-ID": "corr-f09-main"})
    record("m08_valid_modification", rc == 200 and mod.get("approval_status") == "modified" and mod.get("row_version") == 2
           and mod.get("final_total_units") == dec["result"]["total_recommended_units"] + target["order_multiple"]
           and mod.get("no_automatic_orders") is True,
           f"rc={rc} final_units={mod.get('final_total_units')} final_minor={mod.get('final_expenditure_minor')}")

    _, after = _req(base, "GET", f"/api/v1/decisions/{did}", token=approver)
    still = next(x for x in after["result"]["recommendations"] if x["product_id"] == target["product_id"])
    record("m09_original_recommendation_preserved", still["recommended_order_qty"] == orig_qty and after["recommendation_digest"] == digest
           and after["approval_status"] == "modified" and after["decided_by"] == "bob_approver" and after["modified_digest"] == mod.get("modified_digest"),
           f"original_qty={still['recommended_order_qty']} status={after['approval_status']} decided_by={after['decided_by']}")

    _, mods = _req(base, "GET", f"/api/v1/decisions/{did}/modifications", token=approver)
    m = mods["items"][0] if mods.get("items") else {}
    record("m10_modification_record", mods.get("count") == 1 and m.get("original_qty") == orig_qty and m.get("modified_qty") == new_qty
           and m.get("actor_sub") == "bob_approver" and m.get("reason") == good["reason"] and bool(m.get("created_at")),
           f"count={mods.get('count')} line={m.get('product_id')} {m.get('original_qty')}->{m.get('modified_qty')} at={m.get('created_at')}")
    _, mods_b = _req(base, "GET", f"/api/v1/decisions/{did}/modifications", token=other_tenant)
    record("m11_modifications_not_readable_cross_tenant", "items" not in mods_b, f"keys={sorted(mods_b)[:3]}")

    _, audit = _req(base, "GET", f"/api/v1/decisions/{did}/audit", token=approver)
    last = audit["items"][-1]
    record("m12_audit_entry", last["new_status"] == "modified" and last["previous_status"] == "pending_human_approval"
           and last["actor_sub"] == "bob_approver" and last["reason"] == good["reason"] and last["correlation_id"] == "corr-f09-main",
           f"entries={audit['count']} last={last['previous_status']}->{last['new_status']}")

    rc1, _ = _req(base, "POST", path, token=approver, body=good)
    rc2, _ = _req(base, "POST", f"/api/v1/decisions/{did}/approve", token=approver, body={"reason": "late approve"})
    rc3, _ = _req(base, "POST", f"/api/v1/decisions/{did}/reject", token=approver, body={"reason": "late reject"})
    record("m13_terminal_after_modify", (rc1, rc2, rc3) == (409, 409, 409), f"modify={rc1} approve={rc2} reject={rc3}")

    # Concurrency: modify, modify and approve race on a fresh decision — exactly one succeeds.
    dec2 = new_decision(f"f09-race-{suffix}")
    t2 = next(r for r in dec2["result"]["recommendations"] if r["recommended_order_qty"] > 0)
    body2 = {"reason": "race test modification", "expected_recommendation_digest": dec2["recommendation_digest"],
             "lines": [{"product_id": t2["product_id"], "quantity": t2["recommended_order_qty"] + t2["order_multiple"]}]}
    calls = [
        ("POST", f"/api/v1/decisions/{dec2['decision_id']}/modify", approver, body2),
        ("POST", f"/api/v1/decisions/{dec2['decision_id']}/modify", approver2, body2),
        ("POST", f"/api/v1/decisions/{dec2['decision_id']}/approve", approver2, {"reason": "race approve"}),
    ]
    with ThreadPoolExecutor(max_workers=3) as ex:
        codes = sorted(f.result()[0] for f in [ex.submit(_req, base, m_, p_, token=t_, body=b_) for m_, p_, t_, b_ in calls])
    _, d2 = _req(base, "GET", f"/api/v1/decisions/{dec2['decision_id']}/audit", token=approver)
    terminal = [e for e in d2["items"] if e["new_status"] in ("modified", "approved")]
    record("m14_concurrent_single_winner", codes.count(200) == 1 and codes.count(409) == 2 and len(terminal) == 1,
           f"codes={codes} terminal_audit_entries={len(terminal)}")

    # Approve unchanged on a third decision: final figures equal the recommendation (decision statistics input).
    dec3 = new_decision(f"f09-approve-{suffix}")
    rc, ap = _req(base, "POST", f"/api/v1/decisions/{dec3['decision_id']}/approve", token=approver, body={"reason": "conforme"})
    record("m15_approve_sets_final_figures", rc == 200 and ap.get("final_total_units") == dec3["result"]["total_recommended_units"] and ap.get("row_version") == 2,
           f"rc={rc} final_units={ap.get('final_total_units')}")

    failed = [k for k, v in checks.items() if v["status"] != "PASS"]
    summary = {"suite": "compliance_f09_live", "passed": len(checks) - len(failed), "total": len(checks), "failed": failed, "checks": checks,
               "decision_ids": [did, dec2["decision_id"], dec3["decision_id"]]}
    (out / "f09_live_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"SUMMARY {summary['passed']}/{summary['total']} failed={failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
