/**
 * STOKORA — decision-approval workflow, complementary browser acceptance (real stack: web BFF -> API -> PostgreSQL).
 *
 * Complements functional_ui.mjs (login, roles, optimisation, approve, reject, 409, tenant list isolation, CSRF) with:
 * healthy /api/v1/decisions response, forecast and scenario assumptions displayed, simulated-input disclosure on every
 * decision, persistence across a full page reload, duplicate approval refused, approve/reject race (exactly one wins),
 * stale digest refused, cross-tenant approval refused, unauthenticated access refused, database outage (503 shown, no
 * 500) and recovery after the database is restored. No mocks. Credentials are read from the ephemeral env file and
 * NEVER printed. The database container is stopped/started by name (STOKORA_DB_CONTAINER) — disposable stack only.
 *
 * Usage: node scripts/ui/decision_workflow.mjs <outDir>
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3014";
const DB = process.env.STOKORA_DB_CONTAINER;
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const outDir = process.argv[2];
if (!outDir || !DB || !DB.startsWith("finalui-")) throw new Error("usage: STOKORA_DB_CONTAINER=finalui-... node decision_workflow.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const users = (() => {
  const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
  const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
  return JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length));
})();
const U = (n) => users.find((u) => u.username === n);
const docker = (...args) => execFileSync("docker", args, { encoding: "utf8" }).trim();

async function waitReady(page, timeout = 25000) {
  await page.waitForFunction(() => !!document.querySelector("h1") && !document.querySelector('[aria-busy="true"]'), { timeout });
  await sleep(300);
}
const bodyText = (page) => page.evaluate(() => document.body.innerText);
async function waitText(page, text, timeout = 25000) {
  await page.waitForFunction((t) => document.body.innerText.includes(t), { timeout }, text);
}
async function clickText(page, text, selector = "button, a") {
  const ok = await page.evaluate((t, sel) => {
    const el = Array.from(document.querySelectorAll(sel)).find((n) => n.textContent && n.textContent.replace(/\s+/g, " ").trim().includes(t) && !n.disabled);
    if (!el) return false;
    el.click();
    return true;
  }, text, selector);
  if (!ok) throw new Error(`clickable not found: ${text}`);
}
async function login(page, user) {
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  await page.waitForSelector("#username");
  await page.type("#username", user.username);
  await page.type("#password", user.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 25000 }), page.click("button[type=submit]")]);
  await waitReady(page);
}
async function api(page, url, method = "GET", body) {
  return page.evaluate(async (u, m, b) => {
    const c = document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/);
    const init = { method: m, credentials: "same-origin", headers: {} };
    if (b !== undefined) {
      init.headers = { "Content-Type": "application/json", "x-stokora-csrf": c ? decodeURIComponent(c[1]) : "" };
      init.body = JSON.stringify(b);
    }
    const r = await fetch(u, init);
    let j = null;
    try { j = await r.json(); } catch {}
    return { status: r.status, body: j };
  }, url, method, body);
}
async function runWizard(page, allocKey) {
  await page.goto(`${BASE}/reapprovisionnement`, { waitUntil: "load" });
  await page.waitForSelector("#d01-key", { timeout: 25000 });
  await page.focus("#d01-key");
  await page.$eval("#d01-key", (el) => el.select());
  await page.keyboard.press("Backspace");
  await page.type("#d01-key", allocKey);
  await clickText(page, "Continuer");
  await waitText(page, "Valeurs de démonstration à vérifier");
  await page.waitForFunction(() => document.querySelectorAll("table tbody tr").length >= 1, { timeout: 25000 });
  const step2 = await bodyText(page);
  await clickText(page, "Continuer");
  await waitText(page, "3 · Optimisation");
  await clickText(page, "Lancer l'optimisation");
  await waitText(page, "4 · Recommandations", 40000);
  await sleep(400);
  const id = await page.evaluate(() => (document.body.innerText.match(/Décision (dec-[0-9a-f]+)/) || [])[1] || "");
  return { id, step2 };
}
const auditCount = async (page, id) => (await api(page, `/api/proxy/api/v1/decisions/${id}/audit`)).body?.count;

const run = `wf${Date.now().toString(36)}`;
const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
try {
  // ---- unauthenticated
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
    // The edge middleware refuses before the API is reached: 307 to /connexion (or 401), never decision data.
    const r = await page.evaluate(async () => {
      const m = await fetch("/api/proxy/api/v1/decisions", { redirect: "manual", credentials: "same-origin" });
      const f = await fetch("/api/proxy/api/v1/decisions", { credentials: "same-origin" });
      let json = true;
      try { await f.json(); } catch { json = false; }
      return { type: m.type, status: m.status, finalUrl: f.url, json };
    });
    check("Unauthenticated: decisions API refused (redirect to sign-in or 401, no data)",
      (r.type === "opaqueredirect" && new URL(r.finalUrl).pathname === "/connexion" && !r.json) || r.status === 401, JSON.stringify(r));
    await page.goto(`${BASE}/decisions`, { waitUntil: "networkidle2" });
    check("Unauthenticated: /decisions redirects to sign-in", new URL(page.url()).pathname === "/connexion", page.url());
    await ctx.close();
  }

  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  await login(page, U("approver_a"));

  // ---- healthy database: real successful response (not the 503 dependency path)
  const list = await api(page, "/api/proxy/api/v1/decisions?limit=200");
  check("Healthy DB: GET /api/v1/decisions returns 200 with items", list.status === 200 && Array.isArray(list.body?.items) && list.body.total_count >= 1,
    `status=${list.status} total=${list.body?.total_count}`);
  check("Healthy DB: every listed decision belongs to SIM_A", (list.body?.items ?? []).every((d) => d.tenant_id === "SIM_A"));

  // ---- forecasts and assumptions displayed before a decision exists
  await page.goto(`${BASE}/previsions`, { waitUntil: "load" });
  await waitReady(page);
  const fc = await bodyText(page);
  check("Forecasts: forecast page renders with simulated-data disclosure", fc.includes("Données simulées"));
  await page.screenshot({ path: path.join(outDir, "wf_forecasts.png"), fullPage: true });

  const a = await runWizard(page, `${run}-a`);
  check("Scenario: input assumptions shown and labelled as demonstration hypotheses",
    a.step2.includes("Valeurs de démonstration à vérifier") && a.step2.includes("hypothèses"));
  check("Optimisation: a pending decision is created", /^dec-/.test(a.id), a.id);
  const det = await api(page, `/api/proxy/api/v1/decisions/${a.id}`);
  check("Decision: persisted as pending_human_approval, simulated, synthetic dataset",
    det.body?.approval_status === "pending_human_approval" && det.body?.result?.is_simulated === true && /synthetic|simulator/.test(det.body?.dataset || ""),
    `${det.body?.approval_status} sim=${det.body?.result?.is_simulated} ds=${det.body?.dataset}`);

  // ---- detail view: explanation, assumptions disclosure, approval
  await page.goto(`${BASE}/decisions?id=${a.id}`, { waitUntil: "load" });
  await waitReady(page);
  const t = await bodyText(page);
  const tc = await page.evaluate(() => document.body.textContent); // table headers are CSS-uppercased in innerText
  check("Detail: recommendation lines, digest, forecast model and snapshot shown",
    tc.includes("Recommandation examinée") && tc.includes("Modèle de prévision") && tc.includes("Snapshot des prévisions") && tc.includes("Besoin net"));
  check("Detail: simulated-input disclosure present on the decision", (await page.$("[data-decision-provenance]")) !== null && t.includes("Recommandation simulée"));
  await page.screenshot({ path: path.join(outDir, "wf_detail_pending.png"), fullPage: true });
  await clickText(page, "Approuver", "button");
  await page.waitForSelector('[role="alertdialog"]');
  await page.type("#transition-reason", "Recette navigateur : approbation");
  await clickText(page, "Confirmer l'approbation", '[role="alertdialog"] button');
  await waitText(page, "approuvée par approver_a");
  await page.reload({ waitUntil: "load" });
  await waitReady(page);
  await page.waitForFunction(() => document.body.innerText.includes("En attente de validation → Approuvée"), { timeout: 20000 });
  const after = await api(page, `/api/proxy/api/v1/decisions/${a.id}`);
  check("Persistence: approved status and audit transition survive a full reload",
    after.body?.approval_status === "approved" && after.body?.decided_by === "approver_a", `${after.body?.approval_status} by ${after.body?.decided_by}`);
  const auditBefore = await auditCount(page, a.id);
  const dup = await api(page, `/api/proxy/api/v1/decisions/${a.id}/approve`, "POST", { reason: "double approbation", expected_recommendation_digest: det.body.recommendation_digest });
  check("Duplicate approval refused (409) and audit unchanged", dup.status === 409 && (await auditCount(page, a.id)) === auditBefore, `status=${dup.status} audit=${auditBefore}`);
  const rej = await api(page, `/api/proxy/api/v1/decisions/${a.id}/reject`, "POST", { reason: "rejet après approbation", expected_recommendation_digest: det.body.recommendation_digest });
  check("Terminal state: rejecting an approved decision refused (409)", rej.status === 409, String(rej.status));
  await page.screenshot({ path: path.join(outDir, "wf_detail_approved_after_reload.png"), fullPage: true });

  // ---- race: approve and reject at the same time, exactly one transition wins
  const b = await runWizard(page, `${run}-b`);
  const db = await api(page, `/api/proxy/api/v1/decisions/${b.id}`);
  const stale = await api(page, `/api/proxy/api/v1/decisions/${b.id}/approve`, "POST", { reason: "empreinte obsolète", expected_recommendation_digest: "0".repeat(64) });
  check("Stale recommendation digest refused (409)", stale.status === 409, String(stale.status));
  const [r1, r2] = await page.evaluate(async (id, digest) => {
    const c = document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/);
    const h = { "Content-Type": "application/json", "x-stokora-csrf": c ? decodeURIComponent(c[1]) : "" };
    const go = (act) => fetch(`/api/proxy/api/v1/decisions/${id}/${act}`, { method: "POST", credentials: "same-origin", headers: h,
      body: JSON.stringify({ reason: `course ${act}`, expected_recommendation_digest: digest }) }).then((r) => r.status);
    return Promise.all([go("approve"), go("reject")]);
  }, b.id, db.body.recommendation_digest);
  const fin = await api(page, `/api/proxy/api/v1/decisions/${b.id}`);
  const winner = r1 === 200 ? "approved" : r2 === 200 ? "rejected" : "none";
  check("Concurrent approve/reject: exactly one 200 and one 409", [r1, r2].sort().join(",") === "200,409", `approve=${r1} reject=${r2}`);
  check("Concurrent approve/reject: final state is the winner, one audit transition", fin.body?.approval_status === winner && (await auditCount(page, b.id)) === 2,
    `${fin.body?.approval_status}`);

  // ---- cross-tenant approval
  {
    const c2 = await browser.createBrowserContext();
    const p2 = await c2.newPage();
    await login(p2, U("approver_b"));
    const x = await api(p2, `/api/proxy/api/v1/decisions/${b.id}/approve`, "POST", { reason: "autre locataire", expected_recommendation_digest: db.body.recommendation_digest });
    check("Cross-tenant: SIM_B approver cannot transition a SIM_A decision", x.status === 404 || x.status === 403, String(x.status));
    const y = await api(p2, `/api/proxy/api/v1/decisions/${a.id}/audit`);
    check("Cross-tenant: SIM_A audit not readable from SIM_B", y.status === 404 || y.status === 403, String(y.status));
    await c2.close();
  }

  // ---- database outage then recovery
  docker("stop", "-t", "10", DB);
  const down = await api(page, "/api/proxy/api/v1/decisions?limit=50");
  check("DB outage: API answers 503 decision_store_unreachable (never 500)", down.status === 503 && JSON.stringify(down.body).includes("decision_store_unreachable"),
    `status=${down.status}`);
  await page.goto(`${BASE}/decisions`, { waitUntil: "load" });
  await sleep(2500);
  const td = await bodyText(page);
  check("DB outage: decisions page shows an error state, not a blank page", /503|indisponible|erreur|Réessayer/i.test(td));
  await page.screenshot({ path: path.join(outDir, "wf_db_outage.png"), fullPage: true });
  docker("start", DB);
  let healthy = false;
  for (let i = 0; i < 60 && !healthy; i++) {
    await sleep(2000);
    healthy = docker("inspect", "-f", "{{.State.Health.Status}}", DB) === "healthy";
  }
  let recovered = null;
  for (let i = 0; i < 20; i++) {
    recovered = await api(page, "/api/proxy/api/v1/decisions?limit=200");
    if (recovered.status === 200) break;
    await sleep(1500);
  }
  check("DB recovery: API returns 200 after the database is restored", healthy && recovered.status === 200, `healthy=${healthy} status=${recovered.status}`);
  const keep = (recovered.body?.items ?? []).find((d) => d.decision_id === a.id);
  check("DB recovery: committed decisions intact (approved one still approved)", keep?.approval_status === "approved", keep?.approval_status);
  await page.goto(`${BASE}/decisions?id=${a.id}`, { waitUntil: "load" });
  await waitReady(page);
  check("DB recovery: decisions page renders the queue again", (await bodyText(page)).includes("File de décisions"));
  await page.screenshot({ path: path.join(outDir, "wf_db_recovered.png"), fullPage: true });
  fs.writeFileSync(path.join(outDir, "wf_created.json"), JSON.stringify({ run, created: [a.id, b.id], race: { approve: r1, reject: r2 } }, null, 2));
  await ctx.close();
} catch (e) {
  check("Unexpected error", false, String(e?.message || e));
} finally {
  await browser.close();
}
const summary = { total: results.length, pass: results.filter((r) => r.status === "PASS").length, fail: results.filter((r) => r.status === "FAIL").length };
fs.writeFileSync(path.join(outDir, "decision_workflow_results.json"), JSON.stringify({ capturedAt: new Date().toISOString(), summary, results }, null, 2));
console.log(`TOTAL ${summary.total} PASS ${summary.pass} FAIL ${summary.fail}`);
process.exit(summary.fail ? 1 : 0);
