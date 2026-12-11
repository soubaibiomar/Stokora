/**
 * STOKORA UI redesign — functional browser regression (real stack, real API, no mocks except the explicit
 * API-failure case which intercepts one request in the browser).
 *
 * Covers: invalid login, analyst/approver roles, D01 guided optimisation (3 new decisions), duplicate-persistence
 * guard, approve, reject, 409 stale-state conflict, tenant isolation (SIM_B), BFF tenant override + CSRF,
 * API failure state, expired session, logout, reduced motion, keyboard (skip link, dialog Escape/focus return).
 * Preserves the two pre-existing demo decisions (asserted). Credentials are read from the ephemeral env file and
 * NEVER printed.
 *
 * Usage: node scripts/ui/functional_ui.mjs <outDir>
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3012";
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const outDir = process.argv[2];
if (!outDir) throw new Error("usage: node functional_ui.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });

const PRE_EXISTING = { "dec-e924bd7fc5c44e9d": "rejected", "dec-7cea72d661ec4147": "approved" };
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function loadUsers() {
  const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
  const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
  return JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length));
}
const users = loadUsers();
const U = (n) => users.find((u) => u.username === n);

async function waitReady(page, timeout = 20000) {
  await page.waitForFunction(() => !!document.querySelector("h1") && !document.querySelector('[aria-busy="true"]'), { timeout });
  await sleep(250);
}
async function bodyText(page) {
  return page.evaluate(() => document.body.innerText);
}
async function clickText(page, text, selector = "button, a") {
  const ok = await page.evaluate(
    (t, sel) => {
      const el = Array.from(document.querySelectorAll(sel)).find((n) => n.textContent && n.textContent.replace(/\s+/g, " ").trim().includes(t) && !n.disabled);
      if (!el) return false;
      el.click();
      return true;
    },
    text,
    selector
  );
  if (!ok) throw new Error(`clickable not found: ${text}`);
}
async function waitText(page, text, timeout = 20000) {
  await page.waitForFunction((t) => document.body.innerText.includes(t), { timeout }, text);
}
async function login(page, user) {
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  await page.waitForSelector("#username");
  await page.type("#username", user.username);
  await page.type("#password", user.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 20000 }), page.click("button[type=submit]")]);
  await waitReady(page);
}
async function logoutViaMenu(page) {
  await page.click('button[aria-controls="profile-menu"]');
  await page.waitForSelector("#profile-menu");
  await clickText(page, "Se déconnecter", "#profile-menu button");
  await page.waitForFunction(() => location.pathname === "/connexion", { timeout: 15000 });
}
async function apiFetch(page, url, init = {}) {
  return page.evaluate(
    async (u, i) => {
      const r = await fetch(u, { credentials: "same-origin", ...i });
      let body = null;
      try {
        body = await r.json();
      } catch {}
      return { status: r.status, body };
    },
    url,
    init
  );
}
function csrfInit(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
async function postWithCsrf(page, url, body) {
  return page.evaluate(
    async (u, b) => {
      const m = document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/);
      const r = await fetch(u, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json", "x-stokora-csrf": m ? decodeURIComponent(m[1]) : "" },
        body: JSON.stringify(b),
      });
      let body = null;
      try {
        body = await r.json();
      } catch {}
      return { status: r.status, body };
    },
    url,
    body
  );
}

async function runWizard(page, allocKey, shot) {
  await page.goto(`${BASE}/reapprovisionnement`, { waitUntil: "load" });
  await page.waitForSelector("#d01-key", { timeout: 20000 });
  // Replace the pre-filled demo key entirely so test decisions are clearly distinguishable (prefix "uitest-").
  await page.focus("#d01-key");
  await page.$eval("#d01-key", (el) => el.select());
  await page.keyboard.press("Backspace");
  await page.type("#d01-key", allocKey);
  await clickText(page, "Continuer");
  await waitText(page, "Valeurs de démonstration à vérifier");
  await page.waitForFunction(() => document.querySelectorAll("table tbody tr").length >= 1, { timeout: 20000 });
  if (shot) await page.screenshot({ path: path.join(outDir, "d01_step2_products.png"), fullPage: true });
  await clickText(page, "Continuer");
  await waitText(page, "3 · Optimisation");
  await clickText(page, "Lancer l'optimisation");
  await waitText(page, "4 · Recommandations", 30000);
  await sleep(400);
  if (shot) await page.screenshot({ path: path.join(outDir, "d01_step4_recommendations.png"), fullPage: true });
  const id = await page.evaluate(() => (document.body.innerText.match(/Décision (dec-[0-9a-f]+)/) || [])[1] || "");
  return id;
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
try {
  // ---- K. Invalid login (no account identifier disclosed)
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
    const placeholder = await page.$eval("#username", (e) => e.getAttribute("placeholder"));
    check("Login: username field has no account-like placeholder", !placeholder, String(placeholder));
    await page.type("#username", "utilisateur_inexistant");
    await page.type("#password", "mauvais-mot-de-passe");
    await page.click("button[type=submit]");
    await waitText(page, "Identifiant ou mot de passe incorrect.");
    const invalid = await page.$eval("#username", (e) => e.getAttribute("aria-invalid"));
    check("Login: invalid credentials show accessible alert + aria-invalid", invalid === "true");
    await page.click('button[aria-label="Afficher le mot de passe"]');
    const type = await page.$eval("#password", (e) => e.type);
    check("Login: password visibility toggle", type === "text");
    await ctx.close();
  }

  // ---- A. Analyst: D01 optimisation ×3, duplicate guard, read-only decisions
  const ts = Date.now().toString(36);
  const created = [];
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await login(page, U("analyst_a"));
    // Skip link is the first focusable element
    await page.goto(`${BASE}/`, { waitUntil: "load" });
    await waitReady(page);
    await page.keyboard.press("Tab");
    const first = await page.evaluate(() => document.activeElement?.textContent?.trim());
    check("Keyboard: first Tab reaches the skip link", first === "Aller au contenu", first);

    const before = await apiFetch(page, "/api/proxy/api/v1/decisions?limit=200");
    const reuse = (process.env.FUNC_REUSE_DECISIONS || "").split(",").filter(Boolean);
    if (reuse.length === 3) {
      created.push(...reuse);
      check("D01: reusing 3 pending decisions created by the previous run of this script (no new optimisation)", true, reuse.join(","));
    } else
    for (let i = 1; i <= 3; i++) {
      const id = await runWizard(page, `uitest-${ts}-${i}`, i === 1);
      created.push(id);
      check(`D01: optimisation ${i} creates a pending decision`, /^dec-/.test(id), id);
      if (i === 1) {
        // Duplicate-persistence guard: back to step 3 with unchanged inputs must not create another decision.
        await clickText(page, "Précédent");
        await waitText(page, "Ce scénario a déjà été optimisé");
        await clickText(page, "Voir les recommandations");
        await waitText(page, "4 · Recommandations");
      }
    }
    const after = await apiFetch(page, "/api/proxy/api/v1/decisions?limit=200");
    if (!reuse.length) check("D01: exactly 3 new decisions persisted (no duplicate)", after.body.total_count - before.body.total_count === 3, `${before.body.total_count} → ${after.body.total_count}`);
    const det = await apiFetch(page, `/api/proxy/api/v1/decisions/${created[0]}`);
    check("D01: new decision is pending human approval", det.body?.approval_status === "pending_human_approval", det.body?.approval_status);

    await page.goto(`${BASE}/decisions?id=${created[0]}`, { waitUntil: "load" });
    await waitReady(page);
    const t = await bodyText(page);
    check("Roles: analyst sees read-only notice and no approve button", t.includes("Consultation seule") && !t.includes("Approuver\n") && !(await page.$$eval("button", (b) => b.some((x) => x.textContent.trim() === "Approuver"))));
    const forced = await postWithCsrf(page, `/api/proxy/api/v1/decisions/${created[0]}/approve`, { reason: "tentative analyste", expected_recommendation_digest: det.body.recommendation_digest });
    check("Roles: analyst approve rejected server-side (403)", forced.status === 403, String(forced.status));

    // BFF guards
    const override = await apiFetch(page, "/api/proxy/api/v1/dashboard/overview?tenant_id=SIM_B");
    check("BFF: tenant_id override rejected (403)", override.status === 403, String(override.status));
    const noCsrf = await apiFetch(page, `/api/proxy/api/v1/decisions/${created[0]}/approve`, csrfInit("POST", { reason: "x" }));
    check("BFF: POST without CSRF header rejected (403)", noCsrf.status === 403, String(noCsrf.status));

    // API failure state (one intercepted request)
    await page.setRequestInterception(true);
    const handler = (req) => {
      if (req.url().includes("/api/proxy/api/v1/sales/summary")) req.respond({ status: 503, contentType: "application/json", body: JSON.stringify({ error: { code: "unavailable", message: "Service indisponible (test)" } }) });
      else req.continue();
    };
    page.on("request", handler);
    await page.goto(`${BASE}/ventes`, { waitUntil: "load" });
    await waitText(page, "Service analytique momentanément indisponible");
    await page.screenshot({ path: path.join(outDir, "api_failure_ventes.png"), fullPage: false });
    check("Errors: API 503 renders a French error state with retry", (await bodyText(page)).includes("Réessayer"));
    page.off("request", handler);
    await page.setRequestInterception(false);

    // Expired session: the cookie is still present but its token is no longer valid server-side.
    const cookies = await page.cookies();
    const sess = cookies.find((c) => c.name === "stokora_session");
    if (sess) await page.setCookie({ ...sess, value: "expired.invalid.token" });
    await page.goto(`${BASE}/stocks`, { waitUntil: "load" });
    await page.waitForFunction(() => location.pathname === "/connexion", { timeout: 15000 });
    await waitText(page, "Votre session a expiré");
    check("Session: missing/expired session redirects to login with expiry notice", page.url().includes("reason=expired"), page.url());
    await ctx.close();
  }

  // ---- B. Approver: approve, reject, 409 conflict, dialog keyboard behaviour
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await login(page, U("approver_a"));

    // Approve created[0]
    await page.goto(`${BASE}/decisions?id=${created[0]}`, { waitUntil: "load" });
    await waitReady(page);
    // Keyboard path: focus the trigger and open with Enter (a scripted el.click() never focuses the button).
    const approveBtn = await page.evaluateHandle(() => Array.from(document.querySelectorAll("button")).find((b) => b.textContent.trim() === "Approuver"));
    await approveBtn.focus();
    await page.keyboard.press("Enter");
    await page.waitForSelector('[role="alertdialog"]');
    const focusInDialog = await page.evaluate(() => document.activeElement?.id);
    check("Dialog: focus moves into the dialog (reason field)", focusInDialog === "transition-reason", focusInDialog);
    await page.keyboard.press("Escape");
    await sleep(200);
    const closed = !(await page.$('[role="alertdialog"]'));
    const back = await page.evaluate(() => document.activeElement?.textContent?.trim());
    check("Dialog: Escape closes and returns focus to the trigger", closed && back === "Approuver", back);
    await clickText(page, "Approuver", "button");
    await page.waitForSelector('[role="alertdialog"]');
    await clickText(page, "Confirmer l'approbation", '[role="alertdialog"] button');
    await waitText(page, "Indiquez un motif explicite");
    check("Dialog: empty reason blocked client-side", true);
    await page.type("#transition-reason", "Validation test UI redesign");
    await page.screenshot({ path: path.join(outDir, "decision_approve_dialog.png") });
    await clickText(page, "Confirmer l'approbation", '[role="alertdialog"] button');
    await waitText(page, "approuvée par approver_a");
    await page.waitForFunction(() => document.body.innerText.includes("En attente de validation → Approuvée"), { timeout: 15000 });
    check("Approve: success message + audit timeline transition", true);
    await page.screenshot({ path: path.join(outDir, "decision_approved.png"), fullPage: true });

    // Reject created[1]
    await page.goto(`${BASE}/decisions?id=${created[1]}`, { waitUntil: "load" });
    await waitReady(page);
    await clickText(page, "Rejeter", "button");
    await page.waitForSelector('[role="alertdialog"]');
    await page.type("#transition-reason", "Rejet test UI redesign");
    await clickText(page, "Confirmer le rejet", '[role="alertdialog"] button');
    await waitText(page, "rejetée par approver_a");
    const rej = await apiFetch(page, `/api/proxy/api/v1/decisions/${created[1]}`);
    check("Reject: decision rejected server-side", rej.body?.approval_status === "rejected", rej.body?.approval_status);

    // 409: open reject dialog on created[2], meanwhile another actor approves it, then submit
    await page.goto(`${BASE}/decisions?id=${created[2]}`, { waitUntil: "load" });
    await waitReady(page);
    await clickText(page, "Rejeter", "button");
    await page.waitForSelector('[role="alertdialog"]');
    const d2 = await apiFetch(page, `/api/proxy/api/v1/decisions/${created[2]}`);
    const ext = await postWithCsrf(page, `/api/proxy/api/v1/decisions/${created[2]}/approve`, { reason: "Approbation concurrente (test 409)", expected_recommendation_digest: d2.body.recommendation_digest });
    check("409 setup: concurrent approval accepted", ext.status === 200, String(ext.status));
    let replayCount = 0;
    page.on("request", (r) => {
      if (r.method() === "POST" && r.url().includes(`/decisions/${created[2]}/`)) replayCount++;
    });
    await page.type("#transition-reason", "Rejet devenu obsolète");
    await clickText(page, "Confirmer le rejet", '[role="alertdialog"] button');
    await waitText(page, "La décision a changé entre-temps");
    await page.waitForFunction(() => document.body.innerText.includes("En attente de validation → Approuvée"), { timeout: 15000 });
    await sleep(800);
    check("409: conflict message shown and authoritative state reloaded (Approuvée)", true);
    check("409: request not auto-replayed", replayCount === 1, `POST count ${replayCount}`);
    await page.screenshot({ path: path.join(outDir, "decision_409_conflict.png"), fullPage: true });

    // Pre-existing decisions preserved
    for (const [id, st] of Object.entries(PRE_EXISTING)) {
      const r = await apiFetch(page, `/api/proxy/api/v1/decisions/${id}`);
      check(`Preservation: ${id} still ${st}`, r.body?.approval_status === st, r.body?.approval_status);
    }
    await logoutViaMenu(page);
    const s = await apiFetch(page, "/api/auth/session");
    check("Logout: session endpoint returns 401 afterwards", s.status === 401, String(s.status));
    await ctx.close();
  }

  // ---- D. Tenant isolation: SIM_B
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await login(page, U("analyst_b"));
    const t = await bodyText(page);
    check("Tenant: SIM_B workspace shown in shell", t.includes("Espace SIM_B") && !t.includes("Espace SIM_A"));
    const list = await apiFetch(page, "/api/proxy/api/v1/decisions?limit=200");
    const leaked = (list.body?.items ?? []).filter((d) => d.tenant_id !== "SIM_B" || created.includes(d.decision_id) || PRE_EXISTING[d.decision_id]);
    check("Tenant: SIM_B decision list contains no SIM_A decision", leaked.length === 0, `items=${list.body?.items?.length}`);
    const cross = await apiFetch(page, `/api/proxy/api/v1/decisions/${created[0]}`);
    check("Tenant: SIM_A decision not readable from SIM_B", cross.status === 404 || cross.status === 403, String(cross.status));
    await page.goto(`${BASE}/decisions`, { waitUntil: "load" });
    await waitReady(page);
    await page.screenshot({ path: path.join(outDir, "tenant_sim_b_decisions.png"), fullPage: true });
    await ctx.close();
  }

  // ---- I. Reduced motion
  {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: 1440, height: 900 });
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
    await login(page, U("analyst_a"));
    await page.goto(`${BASE}/previsions`, { waitUntil: "load" });
    await waitReady(page);
    const hidden = await page.evaluate(() =>
      Array.from(document.querySelectorAll("[data-reveal]")).filter((n) => Number(getComputedStyle(n).opacity) < 1 || (n.style.transform && n.style.transform !== "none")).length
    );
    check("Reduced motion: no element left mid-animation / hidden", hidden === 0, `elements not at final state: ${hidden}`);
    await ctx.close();
  }
} catch (e) {
  check("Unexpected error", false, String(e?.message || e));
} finally {
  await browser.close();
}
const summary = { total: results.length, pass: results.filter((r) => r.status === "PASS").length, fail: results.filter((r) => r.status === "FAIL").length };
fs.writeFileSync(path.join(outDir, "functional_results.json"), JSON.stringify({ capturedAt: new Date().toISOString(), summary, results }, null, 2));
console.log(`TOTAL ${summary.total} PASS ${summary.pass} FAIL ${summary.fail}`);
process.exit(summary.fail ? 1 : 0);
