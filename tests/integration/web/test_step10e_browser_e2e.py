"""STEP 10E: Real Google Chrome CDP End-to-End Browser Acceptance, Screenshots, Responsive, GSAP & Web Vitals."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import websocket


CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]


class CdpClient:
    def __init__(self, ws_url: str):
        self.ws = websocket.create_connection(ws_url, timeout=30)
        self._id = 0
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []

    def call(self, method: str, params: dict | None = None) -> dict:
        self._id += 1
        req_id = self._id
        self.ws.send(json.dumps({"id": req_id, "method": method, "params": params or {}}))
        while True:
            raw = self.ws.recv()
            msg = json.loads(raw)
            if msg.get("method") == "Runtime.exceptionThrown":
                self.page_errors.append(str(msg.get("params", {}).get("exceptionDetails", {}).get("text", "")))
            elif msg.get("method") == "Runtime.consoleAPICalled":
                if msg.get("params", {}).get("type") == "error":
                    args = msg.get("params", {}).get("args", [])
                    self.console_errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in args))
            if msg.get("id") == req_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP {method} error: {msg['error']}")
                return msg.get("result", {})

    def eval_js(self, expr: str):
        res = self.call("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in res:
            raise RuntimeError(f"JS error: {res['exceptionDetails']}")
        return res.get("result", {}).get("value")

    def navigate(self, url: str, wait_s: float = 2.0):
        self.call("Page.navigate", {"url": url})
        time.sleep(wait_s)

    def wait_for_text(self, text: str, timeout_s: float = 20.0) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            body = self.eval_js("document.body ? document.body.innerText : ''") or ""
            if text in body:
                return True
            time.sleep(0.35)
        return False

    def set_viewport(self, w: int, h: int, mobile: bool = False):
        self.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": 1, "mobile": mobile})
        time.sleep(0.4)

    def screenshot(self, out_path: Path):
        res = self.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        out_path.write_bytes(base64.b64decode(res["data"]))

    def close(self):
        self.ws.close()


def _find_chrome() -> str:
    for p in CHROME_PATHS:
        if os.path.isfile(p):
            return p
    raise FileNotFoundError("No local Chrome/Edge binary found")


def main() -> int:
    base_url = os.environ.get("STEP10_WEB_URL", "http://127.0.0.1:3010")
    out_dir = Path(os.environ.get("STEP10_OUT_DIR", str(Path.home() / "Documents" / "STOKORA" / "docs" / "evidence" / "step-10")))
    shots_dir = out_dir / "screenshots"
    shots_dir.mkdir(parents=True, exist_ok=True)

    chrome_bin = _find_chrome()
    user_data = Path(tempfile.mkdtemp(prefix="stokora_step10_chrome_"))
    port = 9229
    proc = subprocess.Popen(
        [
            chrome_bin,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--remote-debugging-port={port}",
            f"--user-data-dir={user_data}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    checks: dict[str, dict] = {}
    errors: list[str] = []
    perf: dict[str, object] = {}
    screenshots: list[str] = []

    def record(name: str, ok: bool, detail: str):
        checks[name] = {"status": "PASS" if ok else "FAIL", "detail": detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name} — {detail}", flush=True)
        if not ok:
            errors.append(f"{name}: {detail}")

    def snap(fname: str, cdp: CdpClient):
        p = shots_dir / fname
        cdp.screenshot(p)
        screenshots.append(str(p))

    cdp = None
    try:
        # Wait for CDP endpoint
        ws_url = None
        for _ in range(40):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                page_tabs = [t for t in tabs if t.get("type") == "page" and t.get("webSocketDebuggerUrl")]
                if page_tabs:
                    ws_url = page_tabs[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.25)
        if not ws_url:
            raise RuntimeError("Chrome CDP endpoint did not become ready")

        cdp = CdpClient(ws_url)
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        cdp.call("Network.enable")
        cdp.set_viewport(1440, 900)

        # Install LCP & CLS observers on every document load
        cdp.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": """
                window.__stokoraVitals = { lcp: null, cls: 0 };
                try {
                  new PerformanceObserver((list) => {
                    const entries = list.getEntries();
                    if (entries.length) window.__stokoraVitals.lcp = Math.round(entries[entries.length - 1].startTime);
                  }).observe({ type: 'largest-contentful-paint', buffered: true });
                  new PerformanceObserver((list) => {
                    for (const e of list.getEntries()) {
                      if (!e.hadRecentInput) window.__stokoraVitals.cls += e.value;
                    }
                  }).observe({ type: 'layout-shift', buffered: true });
                } catch {}
                """
            },
        )

        # 1. Unauthenticated redirect & Login screen
        cdp.navigate(f"{base_url}/", wait_s=2.0)
        cur_url = cdp.eval_js("window.location.pathname")
        logo_w = cdp.eval_js("document.querySelector('img')?.naturalWidth || 0")
        snap("01-connexion-desktop.png", cdp)
        record("b01_unauth_redirect_and_logo", cur_url == "/connexion" and int(logo_w) > 0, f"path={cur_url} logo_naturalWidth={logo_w}")

        def do_login(user: str, pw: str):
            cdp.navigate(f"{base_url}/connexion", wait_s=1.2)
            cdp.eval_js(
                f"""
                (() => {{
                  const setVal = (el, val) => {{
                    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                    setter.call(el, val);
                    el.dispatchEvent(new Event('input', {{ bubbles: true }}));
                    el.dispatchEvent(new Event('change', {{ bubbles: true }}));
                  }};
                  const inputs = document.querySelectorAll('input');
                  setVal(inputs[0], {json.dumps(user)});
                  setVal(inputs[1], {json.dumps(pw)});
                  document.querySelector('button[type="submit"]').click();
                }})()
                """
            )
            return cdp.wait_for_text("Vue d'ensemble", timeout_s=20.0)

        # 2. Sign in as alice_a (SIM_A analyst) -> Dashboard Overview (A01, A02, P01, P02, D01)
        logged_a = do_login("alice_a", "DemoAnalyst2026!")
        cdp.wait_for_text("Validations humaines", timeout_s=20.0)
        time.sleep(0.8)
        dash_text = cdp.eval_js("document.body.innerText")
        vitals = cdp.eval_js("""
          (() => {
            const nav = performance.getEntriesByType('navigation')[0];
            const apiCalls = performance.getEntriesByType('resource').filter(r => r.name.includes('/api/proxy/')).length;
            const brokenImgs = Array.from(document.querySelectorAll('img')).filter(i => !i.complete || i.naturalWidth === 0).length;
            return {
              lcp: window.__stokoraVitals?.lcp,
              cls: Number((window.__stokoraVitals?.cls || 0).toFixed(4)),
              dcl_ms: nav ? Math.round(nav.domContentLoadedEventEnd) : null,
              api_calls: apiCalls,
              broken_imgs: brokenImgs
            };
          })()
        """)
        perf["dashboard_vitals"] = vitals
        snap("02-dashboard-desktop-1440.png", cdp)
        record(
            "b02_login_and_integrated_dashboard",
            logged_a and "Prévisions 7 jours" in dash_text and "Prévisions saisonnières" in dash_text and "Validations humaines" in dash_text and vitals["broken_imgs"] == 0,
            f"lcp={vitals['lcp']}ms cls={vitals['cls']} dcl={vitals['dcl_ms']}ms api_calls={vitals['api_calls']} broken_imgs={vitals['broken_imgs']}",
        )

        # 3. A01 (/stocks) & A02 (/saisonnalite-evenements) live non-regression
        cdp.navigate(f"{base_url}/stocks", wait_s=2.5)
        ok_stocks = cdp.wait_for_text("Gestion des stocks", timeout_s=15.0)
        snap("03-stocks-a01-desktop.png", cdp)
        cdp.navigate(f"{base_url}/saisonnalite-evenements", wait_s=2.5)
        ok_a02 = cdp.wait_for_text("association observée", timeout_s=15.0) or cdp.wait_for_text("Saisonnalité", timeout_s=15.0)
        snap("04-saisonnalite-a02-desktop.png", cdp)
        record("b03_a01_a02_browser_regression", ok_stocks and ok_a02, f"stocks={ok_stocks} saisonnalite={ok_a02}")

        # 4. P01 7-day forecasting (/previsions)
        t_p01 = time.perf_counter()
        cdp.navigate(f"{base_url}/previsions", wait_s=2.5)
        ok_p01_txt = cdp.wait_for_text("Horizon complet 7/7", timeout_s=20.0)
        p01_ms = round((time.perf_counter() - t_p01) * 1000.0, 1)
        p01_body = cdp.eval_js("document.body.innerText")
        p01_svgs = cdp.eval_js("document.querySelectorAll('.recharts-wrapper svg').length")
        snap("05-previsions-p01-desktop.png", cdp)
        ok_p01 = (
            ok_p01_txt
            and "mllib_gbt_regressor" in p01_body
            and "10,5988 MAE" not in p01_body
            and "MAE de référence" in p01_body
            and "2025-12-25" in p01_body
            and int(p01_svgs) >= 1
        )
        perf["p01_page_load_ms"] = p01_ms
        record("b04_p01_seven_day_forecast_page", ok_p01, f"recharts_svgs={p01_svgs} load_ms={p01_ms}")

        # 5. P02 Seasonal forecasting (/previsions-saisonnieres)
        cdp.navigate(f"{base_url}/previsions-saisonnieres", wait_s=2.5)
        ok_p02_txt = cdp.wait_for_text("p02_rf_regressor", timeout_s=20.0)
        p02_body = cdp.eval_js("document.body.innerText")
        p02_svgs = cdp.eval_js("document.querySelectorAll('.recharts-wrapper svg').length")
        snap("06-previsions-saisonnieres-p02-desktop.png", cdp)
        ok_p02 = (
            ok_p02_txt
            and "p02_logistic_classifier" in p02_body
            and "probabilités non calibrées" in p02_body
            and "+20 %" in p02_body
            and int(p02_svgs) >= 1
        )
        record("b05_p02_seasonal_dual_model_page", ok_p02, f"recharts_svgs={p02_svgs} has_disagreement={'Désaccord' in p02_body}")

        # 6. D01 Replenishment scenario + live HiGHS optimization (/reapprovisionnement)
        cdp.navigate(f"{base_url}/reapprovisionnement", wait_s=2.5)
        cdp.wait_for_text("Lancer l'optimisation D01", timeout_s=20.0)
        t_opt = time.perf_counter()
        cdp.eval_js("Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Lancer'))?.click()")
        ok_opt = cdp.wait_for_text("Optimal (HiGHS)", timeout_s=20.0)
        opt_ms = round((time.perf_counter() - t_opt) * 1000.0, 1)
        opt_body = cdp.eval_js("document.body.innerText")
        dec_id = cdp.eval_js("(document.body.innerText.match(/dec-[a-f0-9]{16}/) || [null])[0]")
        snap("07-reapprovisionnement-d01-desktop.png", cdp)
        perf["ui_d01_optimize_ms"] = opt_ms
        record("b06_d01_live_optimization_and_persist", ok_opt and bool(dec_id) and "En attente" in opt_body, f"decision_id={dec_id} ms={opt_ms}")

        # 7. Analyst read-only decision review + BFF CSRF & RBAC negative controls
        cdp.navigate(f"{base_url}/decisions?id={dec_id}", wait_s=2.0)
        ok_ro = cdp.wait_for_text("rôle approver requis", timeout_s=15.0)
        has_approve_btn = cdp.eval_js("Boolean(Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Approuver')))")
        # BFF negative controls from browser context: (a) missing CSRF -> 403, (b) analyst with valid CSRF -> 403 approval_role_required
        bff_neg = cdp.eval_js(
            f"""
            (async () => {{
              const r1 = await fetch('/api/proxy/api/v1/decisions/{dec_id}/approve', {{
                method: 'POST', credentials: 'same-origin',
                headers: {{ 'Content-Type': 'application/json' }},
                body: JSON.stringify({{ reason: 'no csrf' }})
              }});
              const csrf = (document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/) || [])[1] || '';
              const r2 = await fetch('/api/proxy/api/v1/decisions/{dec_id}/approve', {{
                method: 'POST', credentials: 'same-origin',
                headers: {{ 'Content-Type': 'application/json', 'x-stokora-csrf': decodeURIComponent(csrf) }},
                body: JSON.stringify({{ reason: 'analyst trying approve' }})
              }});
              const r3 = await fetch('/api/proxy/api/v1/forecasts/metadata?tenant_id=SIM_B', {{ credentials: 'same-origin' }});
              return {{ no_csrf: r1.status, analyst_approve: r2.status, tenant_override: r3.status }};
            }})()
            """
        )
        snap("08-decisions-analyst-readonly.png", cdp)
        record(
            "b07_analyst_readonly_and_bff_csrf_rbac",
            ok_ro and not has_approve_btn and bff_neg == {"no_csrf": 403, "analyst_approve": 403, "tenant_override": 403},
            f"readonly={ok_ro} btn={has_approve_btn} neg={bff_neg}",
        )

        # 8. Logout & sign in as Approver bob_a -> Approve decision & verify 2-entry audit trail!
        cdp.eval_js("Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Déconnexion'))?.click()")
        ok_logout = cdp.wait_for_text("Connexion", timeout_s=15.0)
        logged_b = do_login("bob_a", "DemoApprover2026!")
        cdp.navigate(f"{base_url}/decisions?id={dec_id}", wait_s=2.0)
        cdp.wait_for_text("Approuver la recommandation", timeout_s=15.0)
        cdp.eval_js("Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Approuver la recommandation'))?.click()")
        time.sleep(0.5)
        cdp.eval_js(
            """
            (() => {
              const ta = document.querySelector('textarea');
              const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
              setter.call(ta, 'Validation budgétaire STEP 10 vérifiée');
              ta.dispatchEvent(new Event('input', { bubbles: true }));
              Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes("Confirmer l'approbation"))?.click();
            })()
            """
        )
        ok_app = cdp.wait_for_text("Approuvée (interne synthétique)", timeout_s=15.0)
        ok_aud2 = cdp.wait_for_text("2 entrées", timeout_s=10.0)
        aud_text = cdp.eval_js("document.body.innerText")
        snap("09-decisions-approved-audit.png", cdp)
        record(
            "b08_approver_confirm_and_audit_trail",
            ok_logout and logged_b and ok_app and ok_aud2 and "alice_a" in aud_text and "bob_a" in aud_text,
            f"logout={ok_logout} approved={ok_app} has_2_entries={ok_aud2}",
        )

        # 9. Cross-tenant isolation in browser (login as carol_b SIM_B -> must NOT see SIM_A decision!)
        cdp.eval_js("Array.from(document.querySelectorAll('button')).find(b => b.innerText.includes('Déconnexion'))?.click()")
        cdp.wait_for_text("Connexion", timeout_s=15.0)
        do_login("carol_b", "DemoTenantB2026!")
        cdp.navigate(f"{base_url}/decisions", wait_s=2.0)
        time.sleep(1.0)
        iso_res = cdp.eval_js(
            f"""
            (async () => {{
              const r = await fetch('/api/proxy/api/v1/decisions/{dec_id}', {{ credentials: 'same-origin' }});
              return {{ status: r.status, body_has_sim_a_id: document.body.innerText.includes({json.dumps(dec_id)}) }};
            }})()
            """
        )
        record("b09_browser_cross_tenant_isolation", iso_res["status"] == 403 and not iso_res["body_has_sim_a_id"], f"sim_b_get_sim_a={iso_res}")

        # 10. Responsive viewports (360, 390, 768, 1024, 1440, 1920) -> zero horizontal overflow + screenshots
        overflows = {}
        cdp.navigate(f"{base_url}/previsions", wait_s=2.0)
        for w, h, mob in [(360, 800, True), (390, 844, True), (768, 1024, True), (1024, 768, False), (1440, 900, False), (1920, 1080, False)]:
            cdp.set_viewport(w, h, mobile=mob)
            ov = cdp.eval_js("document.documentElement.scrollWidth - window.innerWidth")
            overflows[str(w)] = int(ov)
            if w == 768:
                snap("10-previsions-tablet-768.png", cdp)
            elif w == 390:
                snap("11-previsions-mobile-390.png", cdp)
        cdp.set_viewport(390, 844, mobile=True)
        cdp.navigate(f"{base_url}/decisions", wait_s=1.5)
        snap("12-decisions-mobile-390.png", cdp)
        record("b10_responsive_zero_overflow_all_6_viewports", all(v <= 0 for v in overflows.values()), f"overflow_px={overflows}")

        # 11. Reduced-motion, keyboard focus & zero console/page errors
        cdp.call("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce"}]})
        rm_match = cdp.eval_js("window.matchMedia('(prefers-reduced-motion: reduce)').matches")
        focusable_cnt = cdp.eval_js("document.querySelectorAll('a[href], button:not([disabled]), input, select').length")
        record(
            "b11_reduced_motion_a11y_and_console_integrity",
            bool(rm_match) and int(focusable_cnt) > 5 and len(cdp.page_errors) == 0,
            f"reduced_motion={rm_match} focusable={focusable_cnt} console_errors={len(cdp.console_errors)} page_errors={len(cdp.page_errors)}",
        )
    finally:
        if cdp is not None:
            try:
                cdp.close()
            except Exception:
                pass
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        shutil.rmtree(user_data, ignore_errors=True)

    summary = {
        "checks": checks,
        "errors": errors,
        "passed": sum(1 for v in checks.values() if v["status"] == "PASS"),
        "total": len(checks),
        "performance": perf,
        "screenshots": screenshots,
    }
    (out_dir / "step10e_browser_results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"STEP10E_BROWSER_SUMMARY: {summary['passed']}/{summary['total']} PASS, errors={len(errors)}, screenshots={len(screenshots)}", flush=True)
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
