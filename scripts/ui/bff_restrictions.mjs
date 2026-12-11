/**
 * STOKORA — authenticated BFF proxy restrictions and response headers, against a running web image.
 * An authenticated analyst must not reach any upstream path outside the allowlist (metrics, docs, OpenAPI, traversal,
 * encoded traversal, unsupported methods), must not use an approver-only transition, and every page carries the
 * baseline security headers. Credentials come from the ephemeral env file and are NEVER printed.
 * Usage: node scripts/ui/bff_restrictions.mjs
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3014";
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
const analyst = JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length)).find((u) => u.username === "analyst_a");

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
try {
  const page = await browser.newPage();
  const nav = await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  const h = nav.headers();
  check("Headers: X-Content-Type-Options nosniff", h["x-content-type-options"] === "nosniff");
  check("Headers: X-Frame-Options DENY", h["x-frame-options"] === "DENY");
  check("Headers: Referrer-Policy set", !!h["referrer-policy"], h["referrer-policy"]);
  check("Headers: Permissions-Policy denies camera/microphone/geolocation", /camera=\(\)/.test(h["permissions-policy"] || ""));
  check("Headers: no X-Powered-By disclosure", !h["x-powered-by"]);
  console.log(`INFO  Content-Security-Policy: ${h["content-security-policy"] ? "present" : "absent"}`);
  await page.type("#username", analyst.username);
  await page.type("#password", analyst.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 25000 }), page.click("button[type=submit]")]);
  const probe = (u, m = "GET", body = "{}") => page.evaluate(async (u, m, body) => {
    const c = document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/);
    const init = { method: m, credentials: "same-origin", redirect: "manual", headers: {} };
    if (m !== "GET" && m !== "HEAD") {
      init.headers = { "Content-Type": "application/json", "x-stokora-csrf": c ? decodeURIComponent(c[1]) : "" };
      init.body = body;
    }
    return (await fetch(u, init)).status;
  }, u, m, body);
  check("Authenticated baseline: allowlisted GET reaches API (200)", (await probe("/api/proxy/api/v1/decisions")) === 200);
  for (const p of ["metrics", "docs", "openapi.json", "api/v1/admin", "api/v1/decisions/dec-zz/approve", "api/v1/%2e%2e/metrics",
    "api/v1/decisions/..%2f..%2fmetrics", "health/../metrics"]) {
    const s = await probe(`/api/proxy/${p}`);
    check(`Allowlist: GET /api/proxy/${p} refused`, s === 403 || s === 404, String(s));
  }
  for (const m of ["PUT", "DELETE", "PATCH"]) {
    const s = await probe("/api/proxy/api/v1/decisions", m);
    check(`Methods: ${m} refused`, s === 405 || s === 403 || s === 404, String(s));
  }
  // Well-formed approval (valid reason + current digest) so a refusal can only come from the role check.
  const pending = await page.evaluate(async () => {
    const l = await (await fetch("/api/proxy/api/v1/decisions?limit=200")).json();
    const d = (l.items || []).find((x) => x.approval_status === "pending_human_approval");
    if (!d) return null;
    const det = await (await fetch(`/api/proxy/api/v1/decisions/${d.decision_id}`)).json();
    return { id: d.decision_id, digest: det.recommendation_digest };
  });
  check("Role: a pending SIM_A decision exists for the role probe", !!pending);
  if (pending) {
    const s = await probe(`/api/proxy/api/v1/decisions/${pending.id}/approve`, "POST",
      JSON.stringify({ reason: "tentative analyste (recette BFF)", expected_recommendation_digest: pending.digest }));
    check("Role: well-formed analyst approval refused server-side (403)", s === 403, String(s));
  }
} catch (e) {
  check("Unexpected error", false, String(e?.message || e));
} finally {
  await browser.close();
  const pass = results.filter(Boolean).length;
  console.log(`TOTAL ${results.length} PASS ${pass} FAIL ${results.length - pass}`);
  process.exitCode = pass === results.length ? 0 : 1;
}
