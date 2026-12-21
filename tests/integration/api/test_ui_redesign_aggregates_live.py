"""UI-REDESIGN live regression for the narrow aggregate endpoints added to the STOKORA API.

Runs INSIDE the running `stokora-api` container (it reads STOKORA_API_JWT_SECRET from the container env and
calls http://127.0.0.1:8000). It never prints the secret or tokens.

Oracle: the new aggregates must equal sums recomputed from the existing, already-qualified paginated endpoints
(`/api/v1/sales/seasonality`, `/api/v1/inventory/metrics`) for the same principal and snapshot. Authorization:
two tenants, a site-restricted principal, unauthenticated calls, out-of-scope site and tenant isolation.

Usage:
  docker exec stokora-api python /app/tests/integration/api/test_ui_redesign_aggregates_live.py
(the file is mounted/copied for the run; see reports/audits/UI_REDESIGN_ACCEPTANCE.md)
"""
from __future__ import annotations

from decimal import Decimal
import json
import os
import sys
import time
import urllib.error
import urllib.request

from services.api.auth import issue_token

BASE = "http://127.0.0.1:8000"
SECRET = os.environ["STOKORA_API_JWT_SECRET"].encode("utf-8")
RESULTS: list[tuple[str, str, str]] = []


def token(sub: str, tenant: str, sites: list[str] | None = None, roles: list[str] | None = None) -> str:
    now = int(time.time())
    return issue_token(
        {"sub": sub, "tenant_id": tenant, "roles": roles or ["analyst"], "sites": ["*"] if sites is None else sites, "datasets": ["*"], "products": ["*"],
         "iat": now, "exp": now + 600},
        SECRET,
    )


def get(path: str, tok: str | None):
    req = urllib.request.Request(BASE + path, headers={"Accept": "application/json", **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8")
        try:
            return e.code, json.loads(body)
        except Exception:
            return e.code, {"raw": body[:200]}


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, "PASS" if cond else "FAIL", detail))


def all_rows(path: str, tok: str) -> tuple[list[dict], str]:
    rows: list[dict] = []
    offset = 0
    snap = ""
    while True:
        sep = "&" if "?" in path else "?"
        st, body = get(f"{path}{sep}limit=200&offset={offset}", tok)
        assert st == 200, (path, st, body)
        snap = snap or body["snapshot_id"]
        assert body["snapshot_id"] == snap, "snapshot changed during oracle pagination"
        rows.extend(body["items"])
        offset += 200
        if offset >= body["pagination"]["total_count"]:
            return rows, snap


def main() -> int:
    ta = token("ui_redesign_probe_a", "SIM_A")
    tb = token("ui_redesign_probe_b", "SIM_B")

    for label, tok in (("SIM_A", ta), ("SIM_B", tb)):
        for qs in ("", "?site_id=SIM_SITE_1", "?category_id=CAT_BEV", "?season_label=summer"):
            st, summ = get(f"/api/v1/sales/summary{qs}", tok)
            check(f"{label} sales/summary{qs} HTTP 200", st == 200, str(st))
            if st != 200:
                continue
            rows, snap = all_rows(f"/api/v1/sales/seasonality{qs}", tok)
            check(f"{label} sales/summary{qs} same snapshot", summ["snapshot_id"] == snap)
            check(f"{label} sales/summary{qs} tenant echo", summ["tenant_id"] == label)
            check(f"{label} sales/summary{qs} row count", summ["source_row_count"] == len(rows), f"{summ['source_row_count']} vs {len(rows)}")
            units = sum(r["units_sold_total"] for r in rows)
            rev = sum(Decimal(r["revenue_total"]) for r in rows)
            check(f"{label} sales/summary{qs} units oracle", summ["totals"]["units_sold_total"] == units, f"{summ['totals']['units_sold_total']} vs {units}")
            # Oracle revenue is a sum of per-row values already rounded to 0.01; the summary rounds once.
            diff = abs(Decimal(summ["totals"]["revenue_total"]) - rev)
            check(f"{label} sales/summary{qs} revenue oracle (|Δ| ≤ rows×0.005)", diff <= Decimal("0.005") * len(rows), f"Δ={diff}")
            per = {}
            for r in rows:
                k = (r["year"], r["season_label"])
                per[k] = per.get(k, 0) + r["units_sold_total"]
            got = {(p["year"], p["season_label"]): p["units_sold_total"] for p in summ["by_period"]}
            check(f"{label} sales/summary{qs} by_period oracle", got == per)
            cat = {}
            for r in rows:
                cat[r["category_id"]] = cat.get(r["category_id"], 0) + r["units_sold_total"]
            check(f"{label} sales/summary{qs} by_category oracle", {c["category_id"]: c["units_sold_total"] for c in summ["by_category"]} == cat)
            check(f"{label} sales/summary{qs} top products ≤ 10", len(summ["top_products_by_revenue"]) <= 10)

        st, trend = get("/api/v1/inventory/trend", tok)
        check(f"{label} inventory/trend HTTP 200", st == 200, str(st))
        if st == 200:
            rows, snap = all_rows("/api/v1/inventory/metrics", tok)
            check(f"{label} inventory/trend same snapshot", trend["snapshot_id"] == snap)
            agg: dict[str, list[int]] = {}
            for r in rows:
                a = agg.setdefault(r["period_month"], [0, 0, 0])
                a[0] += r["total_days"]
                a[1] += r["stockout_days"]
                a[2] += r["overstock_days"]
            ok = len(trend["items"]) == len(agg)
            for it in trend["items"]:
                td, so, ov = agg.get(it["period_month"], [0, 0, 0])
                ok = ok and it["total_sku_days"] == td and it["stockout_days"] == so and it["overstock_days"] == ov
                ok = ok and abs(it["stockout_rate"] - round(so / td, 6)) < 1e-9
            check(f"{label} inventory/trend ratio-of-sums oracle", ok)

        st, srt = get("/api/v1/inventory/metrics?sort_by=stockout_rate&sort_dir=desc&limit=50", tok)
        rates = [r["stockout_rate"] for r in srt.get("items", [])]
        check(f"{label} inventory sort stockout_rate desc", st == 200 and rates == sorted(rates, reverse=True))
        st, _ = get("/api/v1/inventory/metrics?sort_by=password&limit=5", tok)
        check(f"{label} inventory sort whitelist rejects unknown column (422)", st == 422, str(st))

    # Tenant isolation: SIM_A and SIM_B totals must be computed from their own rows only.
    _, sa = get("/api/v1/sales/summary", ta)
    _, sb = get("/api/v1/sales/summary", tb)
    check("tenant isolation: tenant echo differs", sa.get("tenant_id") == "SIM_A" and sb.get("tenant_id") == "SIM_B")

    # Site-restricted principal: aggregates limited to the granted site, other site refused.
    ts = token("ui_redesign_probe_site", "SIM_A", sites=["SIM_SITE_1"])
    st, s1 = get("/api/v1/sales/summary", ts)
    check("site-scoped principal summary only granted site", st == 200 and [x["site_id"] for x in s1["by_site"]] == ["SIM_SITE_1"])
    st, _ = get("/api/v1/sales/summary?site_id=SIM_SITE_2", ts)
    check("site-scoped principal refused other site (403)", st == 403, str(st))
    st, _ = get("/api/v1/inventory/trend?site_id=SIM_SITE_2", ts)
    check("site-scoped principal trend refused other site (403)", st == 403, str(st))

    # Unauthenticated + invalid input
    st, _ = get("/api/v1/sales/summary", None)
    check("unauthenticated summary refused (401)", st == 401, str(st))
    st, _ = get("/api/v1/inventory/trend", None)
    check("unauthenticated trend refused (401)", st == 401, str(st))
    st, _ = get("/api/v1/inventory/trend?month_from=2025-06&month_to=2024-01", ta)
    check("trend invalid date range (422)", st == 422, str(st))
    st, _ = get("/api/v1/sales/summary?season_label=monsoon", ta)
    check("summary invalid season (422)", st == 422, str(st))

    width = max(len(n) for n, _, _ in RESULTS)
    for n, s, d in RESULTS:
        print(f"{s:5} {n.ljust(width)} {d}")
    fails = [r for r in RESULTS if r[1] != "PASS"]
    print(f"\nTOTAL {len(RESULTS)} PASS {len(RESULTS) - len(fails)} FAIL {len(fails)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
