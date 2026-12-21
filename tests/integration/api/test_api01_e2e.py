"""API-01 live HTTP end-to-end, security, oracle reconciliation, and latency benchmark suite.

Runs inside the isolated stokora-api:api01-s1 container against disposable /tmp Bronze/Gold
Delta tables built from:
  1. The exact hand-computed BUSINESS-01 multi-tenant oracle fixture (with simulated pre-manifest
     crash & retry proving unique publish_attempt_id isolation).
  2. Materialized DATA-01 datasets: business_demo_s42 (730d) and seasonal_ml_s42 (1,096d).
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from decimal import Decimal
import importlib.util
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from pipelines.batch.import_business_sim import ingest_business_sim
from pipelines.gold.business_marts import publish_business_marts
from pipelines.storage.bronze import spark_session
from services.api.auth import issue_token


def _load_oracle_builder():
    spec = importlib.util.spec_from_file_location(
        "business01_marts_test",
        "/app/tests/integration/lambda/test_business01_marts.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod._build_oracle_fixture


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 3)


def _http_call(
    base_url: str,
    path: str,
    token: str | None = None,
    extra_headers: dict[str, str] | None = None,
    timeout: float = 30.0,
) -> tuple[int, dict[str, str], bytes, float]:
    headers: dict[str, str] = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(f"{base_url}{path}", headers=headers, method="GET")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, body, dt_ms
    except urllib.error.HTTPError as exc:
        body = exc.read()
        dt_ms = (time.perf_counter() - t0) * 1000.0
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, body, dt_ms


def _wait_ready(base_url: str, timeout_s: float = 60.0) -> tuple[float, int, dict]:
    t0 = time.perf_counter()
    last_code = 0
    last_body: dict = {}
    while time.perf_counter() - t0 < timeout_s:
        try:
            code, _, body, _ = _http_call(base_url, "/health/ready", timeout=5.0)
            last_code = code
            last_body = json.loads(body.decode("utf-8"))
            if code == 200:
                return time.perf_counter() - t0, code, last_body
        except Exception:
            pass
        time.sleep(0.25)
    return time.perf_counter() - t0, last_code, last_body


def _make_token(
    secret: str,
    *,
    sub: str,
    tenant_id: str,
    roles: list[str],
    sites: list[str] | None = None,
    datasets: list[str] | None = None,
    ttl_seconds: int = 3600,
) -> str:
    now = int(time.time())
    claims: dict = {
        "sub": sub,
        "tenant_id": tenant_id,
        "roles": roles,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    claims["sites"] = ["*"] if sites is None else sites
    claims["datasets"] = ["*"] if datasets is None else datasets
    claims["products"] = ["*"]
    return issue_token(claims, secret.encode("utf-8"))


def _read_dataset_id(ds_dir: Path) -> str:
    manifest = json.loads((ds_dir / "manifest.json").read_text(encoding="utf-8"))
    return str(manifest["dataset"])


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="api01_e2e_", dir="/tmp"))
    out_dir = Path(os.environ.get("API01_OUT_DIR", str(work / "out")))
    out_dir.mkdir(parents=True, exist_ok=True)
    datasets_root = Path(os.environ.get("API01_DATASETS_DIR", "/datasets"))

    results: dict = {
        "image_env": {
            "python": sys.version.split()[0],
            "uid": os.getuid(),
            "gid": os.getgid(),
        },
        "checks": {},
        "benchmarks": {},
        "errors": [],
    }

    def record(name: str, passed: bool, detail: str = "") -> None:
        results["checks"][name] = {"status": "PASS" if passed else "FAIL", "detail": detail}
        if not passed:
            results["errors"].append(f"{name}: {detail}")
        print(f"[{'PASS' if passed else 'FAIL'}] {name} — {detail}", flush=True)

    # 1. Ingest & publish oracle (with pre-manifest crash + retry), business_demo, seasonal_ml
    bronze_root = work / "bronze"
    gold_root = work / "gold"
    gold_empty = work / "gold_empty"
    gold_empty.mkdir(parents=True, exist_ok=True)

    oracle_src = work / "oracle_src"
    build_oracle = _load_oracle_builder()
    ds_oracle = build_oracle(oracle_src)
    ds_demo_dir = datasets_root / "business_demo_s42"
    ds_seas_dir = datasets_root / "seasonal_ml_s42"
    ds_demo = _read_dataset_id(ds_demo_dir)
    ds_seas = _read_dataset_id(ds_seas_dir)

    spark = spark_session()
    try:
        ingest_business_sim(spark, oracle_src, bronze_root)

        # Simulate pre-manifest crash on oracle, then retry cleanly with SAME bronze versions & snapshot_id
        crashed = False
        try:
            def _boom():
                raise RuntimeError("simulated_pre_manifest_crash")
            publish_business_marts(spark, bronze_root, gold_root, ds_oracle, allow_incremental=False, before_manifest_commit=_boom)
        except RuntimeError:
            crashed = True
        m_oracle = publish_business_marts(spark, bronze_root, gold_root, ds_oracle, allow_incremental=False)
        record(
            "publish_attempt_id_crash_recovery",
            crashed and m_oracle.get("written") is True and len(m_oracle.get("publish_attempt_id", "")) == 32,
            f"crashed={crashed} attempt_id={m_oracle.get('publish_attempt_id', '')[:8]}",
        )

        # Publish real DATA-01 datasets into the SAME Gold root (separate dataset_id partitions)
        ingest_business_sim(spark, ds_demo_dir, bronze_root)
        m_demo = publish_business_marts(spark, bronze_root, gold_root, ds_demo, allow_incremental=False)

        ingest_business_sim(spark, ds_seas_dir, bronze_root)
        m_seas = publish_business_marts(spark, bronze_root, gold_root, ds_seas, allow_incremental=False)
        record(
            "datasets_published",
            bool(m_demo.get("publish_attempt_id")) and bool(m_seas.get("publish_attempt_id")),
            f"demo={ds_demo} ({m_demo['publish_attempt_id'][:8]}) seasonal={ds_seas} ({m_seas['publish_attempt_id'][:8]})",
        )
    finally:
        spark.stop()

    # High-entropy ephemeral JWT secret file (never committed or logged)
    jwt_secret = secrets.token_hex(32)
    secret_file = work / "jwt_secret"
    secret_file.write_text(jwt_secret, encoding="utf-8")

    # 2. Upstream unavailability check (empty Gold root -> 503 on /health/ready and API)
    port_empty = 18001
    env_empty = os.environ.copy()
    env_empty.update({
        "STOKORA_API_GOLD_ROOT": str(gold_empty),
        "STOKORA_API_JWT_SECRET_FILE": str(secret_file),
        "STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS": "1",
        "STOKORA_API_CORS_ORIGINS": "http://localhost:3000",
    })
    proc_empty = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.app:app", "--host", "127.0.0.1", "--port", str(port_empty), "--workers", "1", "--no-server-header"],
        env=env_empty,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        base_empty = f"http://127.0.0.1:{port_empty}"
        t0 = time.perf_counter()
        live_ok = False
        while time.perf_counter() - t0 < 30.0:
            try:
                c, _, _, _ = _http_call(base_empty, "/health/live", timeout=3.0)
                if c == 200:
                    live_ok = True
                    break
            except Exception:
                time.sleep(0.2)
        c_ready, _, _, _ = _http_call(base_empty, "/health/ready", timeout=10.0)
        tok_a = _make_token(jwt_secret, sub="analyst-a", tenant_id="SIM_A", roles=["analyst"], datasets=[ds_demo])
        c_api, _, _, _ = _http_call(base_empty, f"/api/v1/dashboard/overview?dataset={urllib.parse.quote(ds_demo)}", token=tok_a, timeout=10.0)
        record(
            "upstream_unavailable_503",
            live_ok and c_ready == 503 and c_api == 503,
            f"live={live_ok} ready={c_ready} api={c_api}",
        )
    finally:
        proc_empty.terminate()
        proc_empty.wait(timeout=15)

    # 3. Start main live Uvicorn server against populated Gold root
    port = 18000
    base = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env.update({
        "STOKORA_API_GOLD_ROOT": str(gold_root),
        "STOKORA_API_JWT_SECRET_FILE": str(secret_file),
        "STOKORA_ALLOW_STATELESS_JWT_FOR_TESTS": "1",
        "STOKORA_API_CORS_ORIGINS": "http://localhost:3000",
    })
    t_start = time.perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "services.api.app:app", "--host", "127.0.0.1", "--port", str(port), "--workers", "1", "--no-server-header"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _, ready_code, ready_payload = _wait_ready(base, timeout_s=60.0)
        cold_startup_s = round(time.perf_counter() - t_start, 3)
        results["benchmarks"]["cold_startup_ready_s"] = cold_startup_s
        record(
            "live_server_ready",
            ready_code == 200 and ready_payload.get("status") == "ready",
            f"cold_startup_s={cold_startup_s} snapshot_ready={ready_payload.get('snapshot_ready')}",
        )

        # Export live OpenAPI JSON
        c_oa, _, b_oa, _ = _http_call(base, "/openapi.json")
        oa_doc = json.loads(b_oa.decode("utf-8"))
        (out_dir / "openapi.json").write_text(json.dumps(oa_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        record("openapi_live_export", c_oa == 200 and len(oa_doc.get("paths", {})) == 11, f"paths={len(oa_doc.get('paths', {}))}")

        # Tokens
        tok_a_all = _make_token(jwt_secret, sub="analyst-a", tenant_id="SIM_A", roles=["analyst"], datasets=[ds_oracle, ds_demo, ds_seas])
        tok_b_all = _make_token(jwt_secret, sub="analyst-b", tenant_id="SIM_B", roles=["analyst"], datasets=[ds_oracle])
        tok_a_site1 = _make_token(jwt_secret, sub="site1-a", tenant_id="SIM_A", roles=["analyst"], sites=["SIM_SITE_1"], datasets=[ds_demo, ds_seas])
        tok_a_demo_only = _make_token(jwt_secret, sub="demo-only", tenant_id="SIM_A", roles=["analyst"], datasets=[ds_demo])
        tok_guest = _make_token(jwt_secret, sub="guest-1", tenant_id="SIM_A", roles=["guest"], datasets=[ds_demo])
        tok_expired = _make_token(jwt_secret, sub="expired-a", tenant_id="SIM_A", roles=["analyst"], ttl_seconds=-10)
        tok_bad_sig = _make_token("wrong-secret-012345678901234567890123456789", sub="bad", tenant_id="SIM_A", roles=["analyst"])

        q_oracle = urllib.parse.quote(ds_oracle)
        q_demo = urllib.parse.quote(ds_demo)
        q_seas = urllib.parse.quote(ds_seas)

        # 4. Security headers & CORS
        _, h_live, _, _ = _http_call(base, "/health/live", extra_headers={"Origin": "http://localhost:3000"})
        _, h_cors_bad, _, _ = _http_call(base, "/health/live", extra_headers={"Origin": "https://evil.example.com"})
        sec_headers_ok = (
            h_live.get("x-content-type-options") == "nosniff"
            and h_live.get("x-frame-options") == "DENY"
            and h_live.get("cache-control") == "no-store"
            and "server" not in h_live
            and h_live.get("access-control-allow-origin") == "http://localhost:3000"
            and "access-control-allow-origin" not in h_cors_bad
        )
        record("security_headers_and_cors", sec_headers_ok, f"headers_ok={sec_headers_ok}")

        # 5. Auth & ABAC negative controls
        auth_cases = [
            ("missing_token", f"/api/v1/dashboard/overview?dataset={q_demo}", None, 401),
            ("malformed_token", f"/api/v1/dashboard/overview?dataset={q_demo}", "not.a.valid.jwt.token", 401),
            ("bad_signature", f"/api/v1/dashboard/overview?dataset={q_demo}", tok_bad_sig, 401),
            ("expired_token", f"/api/v1/dashboard/overview?dataset={q_demo}", tok_expired, 401),
            ("forbidden_role", f"/api/v1/dashboard/overview?dataset={q_demo}", tok_guest, 403),
            ("tenant_override_rejected", f"/api/v1/dashboard/overview?dataset={q_oracle}&tenant_id=SIM_B", tok_a_all, 403),
            ("unauthorized_site", f"/api/v1/inventory/metrics?dataset={q_demo}&site_id=SIM_SITE_2", tok_a_site1, 403),
            ("unauthorized_dataset", f"/api/v1/dashboard/overview?dataset={q_seas}", tok_a_demo_only, 403),
        ]
        for cname, path, tok, expected in auth_cases:
            code, _, body, _ = _http_call(base, path, token=tok)
            body_txt = body.decode("utf-8", errors="replace")
            no_leak = ("Traceback" not in body_txt) and ("/app/" not in body_txt) and (jwt_secret not in body_txt)
            record(f"auth_{cname}", code == expected and no_leak, f"http={code} expected={expected} no_leak={no_leak}")

        # 6. Input validation negative controls
        val_cases = [
            ("sql_injection_product", f"/api/v1/inventory/metrics?dataset={q_demo}&product_id=" + urllib.parse.quote("SKU_1' OR '1'='1"), 422),
            ("path_traversal_dataset", "/api/v1/dashboard/overview?dataset=" + urllib.parse.quote("../../etc/passwd"), 422),
            ("invalid_month_range", f"/api/v1/inventory/metrics?dataset={q_demo}&month_from=2025-12&month_to=2025-01", 422),
            ("oversized_limit", f"/api/v1/inventory/metrics?dataset={q_demo}&limit=5000", 422),
            ("negative_offset", f"/api/v1/inventory/metrics?dataset={q_demo}&offset=-1", 422),
            ("invalid_season_label", f"/api/v1/sales/seasonality?dataset={q_demo}&season_label=MONSOON", 422),
        ]
        for cname, path, expected in val_cases:
            code, _, body, _ = _http_call(base, path, token=tok_a_all)
            body_txt = body.decode("utf-8", errors="replace")
            no_leak = ("Traceback" not in body_txt) and ("/app/" not in body_txt)
            record(f"validation_{cname}", code == expected and no_leak, f"http={code} expected={expected}")

        # 7. Cross-tenant isolation on identical SKU_SHARED + cache key isolation
        c_sa, _, b_sa, _ = _http_call(base, f"/api/v1/inventory/metrics?dataset={q_oracle}&product_id=SKU_SHARED", token=tok_a_all)
        c_sb, _, b_sb, _ = _http_call(base, f"/api/v1/inventory/metrics?dataset={q_oracle}&product_id=SKU_SHARED", token=tok_b_all)
        ja = json.loads(b_sa.decode("utf-8"))
        jb = json.loads(b_sb.decode("utf-8"))
        # SIM_A SKU_SHARED closing = [25,20,15,10] avg=17.5 * cost 10.00 = 175.00
        # SIM_B SKU_SHARED closing = [65,50,35,20] avg=42.5 * cost 30.00 = 1275.00
        iso_ok = (
            c_sa == 200 and c_sb == 200
            and ja["tenant_id"] == "SIM_A"
            and jb["tenant_id"] == "SIM_B"
            and len(ja["items"]) == 1 and len(jb["items"]) == 1
            and Decimal(ja["items"][0]["avg_inventory_value_at_cost"]) == Decimal("175.00")
            and Decimal(jb["items"][0]["avg_inventory_value_at_cost"]) == Decimal("1275.00")
        )
        record(
            "cross_tenant_isolation_and_cache_key",
            iso_ok,
            f"SIM_A_val={ja['items'][0]['avg_inventory_value_at_cost']} SIM_B_val={jb['items'][0]['avg_inventory_value_at_cost']}",
        )

        # 8. Independent oracle KPI reconciliation via HTTP JSON
        c_om, _, b_om, _ = _http_call(base, f"/api/v1/inventory/metrics?dataset={q_oracle}&limit=50", token=tok_a_all)
        jm = json.loads(b_om.decode("utf-8"))
        by_sku = {row["product_id"]: row for row in jm["items"]}
        # Expect exactly 8 SIM_A SKUs (zero orphan duplicates from simulated pre-manifest crash!)
        sku_cont = by_sku["SKU_CONT"]
        sku_zero_inv = by_sku["SKU_ZERO_INV"]
        sku_miss = by_sku["SKU_MISSING"]
        # SKU_CONT closing = [15,20,15,10] avg=15.0 * unit_acquisition_cost=10.00 = 150.00 (NOT sell_price 25.00 -> 375.00!)
        oracle_inv_ok = (
            c_om == 200
            and len(jm["items"]) == 8
            and Decimal(sku_cont["avg_inventory_value_at_cost"]) == Decimal("150.00")
            and sku_zero_inv["stockout_rate"] == 1.0
            and sku_zero_inv["overstock_rate"] == 0.0
            and sku_zero_inv["inventory_turnover"] is None
            and sku_zero_inv["kpi_status"] == "unavailable_zero_denominator"
            and sku_miss["observed_days"] == 2
            and sku_miss["total_days"] == 4
            and sku_miss["completeness_rate"] == 0.5
        )
        record(
            "oracle_inventory_reconciliation",
            oracle_inv_ok,
            f"count={len(jm['items'])} SKU_CONT_val={sku_cont['avg_inventory_value_at_cost']} SKU_ZERO_INV_status={sku_zero_inv['kpi_status']} SKU_MISS_comp={sku_miss['completeness_rate']}",
        )

        c_oe, _, b_oe, _ = _http_call(base, f"/api/v1/sales/events?dataset={q_oracle}&category_id=CAT_EV", token=tok_a_all)
        je = json.loads(b_oe.decode("utf-8"))
        by_ev = {row["event_type"]: row for row in je["items"]}
        # comparable_uplift_pct is a fractional ratio per contracts/business_kpis.md: 0.0 = baseline, 1.0 = +100%, 2.0 = +200%
        oracle_ev_ok = (
            c_oe == 200
            and len(je["items"]) == 3
            and abs(by_ev["regular"]["comparable_uplift_pct"] - 0.0) < 1e-6
            and abs(by_ev["commercial_event"]["comparable_uplift_pct"] - 1.0) < 1e-6
            and abs(by_ev["holiday_and_promo"]["comparable_uplift_pct"] - 2.0) < 1e-6
            and by_ev["commercial_event"]["association_label"] == "association observée"
            and by_ev["commercial_event"]["calendar_source_type"] == "simulated"
        )
        record(
            "oracle_events_reconciliation",
            oracle_ev_ok,
            f"rows={len(je['items'])} regular={by_ev['regular']['comparable_uplift_pct']:.2f} commercial_event={by_ev['commercial_event']['comparable_uplift_pct']:.2f} (+100%) holiday_and_promo={by_ev['holiday_and_promo']['comparable_uplift_pct']:.2f} (+200%)",
        )

        # 9. All 11 endpoints on seasonal_ml (1,096d, 176,592 observable records) + cold-miss vs warm-hit latency
        endpoints = [
            ("health_live", "/health/live", None),
            ("health_ready", "/health/ready", None),
            ("snapshots_current", f"/api/v1/snapshots/current?dataset={q_seas}", tok_a_all),
            ("metadata_filters", f"/api/v1/metadata/filters?dataset={q_seas}", tok_a_all),
            ("dashboard_overview", f"/api/v1/dashboard/overview?dataset={q_seas}", tok_a_all),
            ("inventory_metrics", f"/api/v1/inventory/metrics?dataset={q_seas}&limit=50", tok_a_all),
            ("inventory_stockouts", f"/api/v1/inventory/stockouts?dataset={q_seas}&limit=20", tok_a_all),
            ("inventory_overstock", f"/api/v1/inventory/overstock?dataset={q_seas}&limit=20", tok_a_all),
            ("sales_seasonality", f"/api/v1/sales/seasonality?dataset={q_seas}&limit=50", tok_a_all),
            ("sales_events", f"/api/v1/sales/events?dataset={q_seas}&category_id=CAT_HOME&limit=50", tok_a_all),
            ("products_rankings", f"/api/v1/products/rankings?dataset={q_seas}&season_label=winter&limit=20", tok_a_all),
        ]
        ep_bench: dict[str, dict] = {}
        all_11_ok = True
        cat_home_events = None
        for ename, epath, etok in endpoints:
            c1, _, b1, dt1 = _http_call(base, epath, token=etok)
            c2, _, b2, dt2 = _http_call(base, epath, token=etok)
            j1 = json.loads(b1.decode("utf-8"))
            j2 = json.loads(b2.decode("utf-8"))
            if ename == "sales_events":
                cat_home_events = j1["items"]
            ok = c1 == 200 and c2 == 200
            if ename not in ("health_live", "health_ready", "snapshots_current"):
                ok = ok and (j1["cache_hit"] is False) and (j2["cache_hit"] is True) and (j1["is_simulated"] is True)
            all_11_ok = all_11_ok and ok
            ep_bench[ename] = {
                "http_status": c1,
                "first_miss_ms": round(dt1, 2),
                "warm_hit_ms": round(dt2, 2),
                "payload_bytes": len(b1),
            }
        results["benchmarks"]["endpoints_seasonal_ml"] = ep_bench
        record("all_11_endpoints_200_and_cache", all_11_ok, f"endpoints={len(endpoints)}")

        # Verify A02 CAT_HOME PROMO_SPRING site breakdown (explains the two uplift values: SIM_SITE_1 vs SIM_SITE_2)
        spring_rows = [r for r in (cat_home_events or []) if r["event_name"] == "PROMO_SPRING"]
        spring_sites = {r["site_id"]: round(r["comparable_uplift_pct"], 2) for r in spring_rows}
        record(
            "a02_cat_home_site_breakdown",
            len(spring_sites) == 2 and "SIM_SITE_1" in spring_sites and "SIM_SITE_2" in spring_sites,
            f"PROMO_SPRING_by_site={spring_sites}",
        )

        # 10. Concurrent mixed workload (8 threads x 25 requests = 200 HTTP requests)
        workload_paths = [
            f"/api/v1/dashboard/overview?dataset={q_seas}",
            f"/api/v1/dashboard/overview?dataset={q_demo}",
            f"/api/v1/inventory/stockouts?dataset={q_seas}&limit=20",
            f"/api/v1/inventory/overstock?dataset={q_seas}&limit=20",
            f"/api/v1/sales/seasonality?dataset={q_seas}&season_label=winter&limit=50",
            f"/api/v1/sales/events?dataset={q_seas}&event_type=commercial_event&limit=50",
            f"/api/v1/products/rankings?dataset={q_seas}&season_label=summer&limit=20",
            f"/api/v1/metadata/filters?dataset={q_seas}",
        ]
        latencies_ms: list[float] = []
        conc_errors = 0
        total_reqs = 200
        t_conc0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [
                pool.submit(_http_call, base, workload_paths[i % len(workload_paths)], tok_a_all)
                for i in range(total_reqs)
            ]
            for f in as_completed(futs):
                code, _, _, dt_ms = f.result()
                latencies_ms.append(dt_ms)
                if code != 200:
                    conc_errors += 1
        conc_wall_s = time.perf_counter() - t_conc0
        latencies_ms.sort()
        results["benchmarks"]["concurrent_200_8threads"] = {
            "total_requests": total_reqs,
            "concurrency": 8,
            "errors": conc_errors,
            "wall_s": round(conc_wall_s, 3),
            "throughput_rps": round(total_reqs / conc_wall_s, 2),
            "p50_ms": _percentile(latencies_ms, 50),
            "p95_ms": _percentile(latencies_ms, 95),
            "p99_ms": _percentile(latencies_ms, 99),
            "max_ms": round(max(latencies_ms), 2),
        }
        record(
            "concurrent_200_requests",
            conc_errors == 0,
            f"errors={conc_errors} rps={results['benchmarks']['concurrent_200_8threads']['throughput_rps']} p50={results['benchmarks']['concurrent_200_8threads']['p50_ms']}ms p95={results['benchmarks']['concurrent_200_8threads']['p95_ms']}ms p99={results['benchmarks']['concurrent_200_8threads']['p99_ms']}ms",
        )

        # 11. Warm steady-state concurrent workload (8 threads x 25 = 200 requests, all warmed)
        warm_lat: list[float] = []
        warm_err = 0
        t_w0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=8) as pool:
            futs = [
                pool.submit(_http_call, base, workload_paths[i % len(workload_paths)], tok_a_all)
                for i in range(total_reqs)
            ]
            for f in as_completed(futs):
                code, _, _, dt_ms = f.result()
                warm_lat.append(dt_ms)
                if code != 200:
                    warm_err += 1
        warm_wall_s = time.perf_counter() - t_w0
        warm_lat.sort()
        results["benchmarks"]["concurrent_200_8threads_warm"] = {
            "total_requests": total_reqs,
            "concurrency": 8,
            "errors": warm_err,
            "wall_s": round(warm_wall_s, 3),
            "throughput_rps": round(total_reqs / warm_wall_s, 2),
            "p50_ms": _percentile(warm_lat, 50),
            "p95_ms": _percentile(warm_lat, 95),
            "p99_ms": _percentile(warm_lat, 99),
            "max_ms": round(max(warm_lat), 2),
        }
        record(
            "concurrent_200_requests_warm",
            warm_err == 0,
            f"errors={warm_err} rps={results['benchmarks']['concurrent_200_8threads_warm']['throughput_rps']} p50={results['benchmarks']['concurrent_200_8threads_warm']['p50_ms']}ms p95={results['benchmarks']['concurrent_200_8threads_warm']['p95_ms']}ms p99={results['benchmarks']['concurrent_200_8threads_warm']['p99_ms']}ms",
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()

    # Read cgroup memory.peak if available
    for p in ("/sys/fs/cgroup/memory.peak", "/sys/fs/cgroup/memory/memory.max_usage_in_bytes"):
        if Path(p).exists():
            try:
                peak_b = int(Path(p).read_text().strip())
                results["benchmarks"]["cgroup_memory_peak_mib"] = round(peak_b / (1024 * 1024), 1)
                break
            except Exception:
                pass

    (out_dir / "api01_e2e_results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    passed_count = sum(1 for v in results["checks"].values() if v["status"] == "PASS")
    total_count = len(results["checks"])
    print(f"SUMMARY: {passed_count}/{total_count} PASS, errors={len(results['errors'])}", flush=True)
    return 0 if not results["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
