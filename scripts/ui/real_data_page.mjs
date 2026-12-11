/**
 * Browser acceptance of /donnees-reelles on a real integrated stack (API d2 + validated FRN serving snapshot).
 * Checks navigation, real figures and units, filters with real API requests, forecasts, server-authoritative
 * pipeline states, failure/unavailable/unauthorized states, keyboard access, reduced motion and layouts.
 * Failure injections are explicit and labelled (browser-side responses); backend corruption is done by the harness.
 * Credentials are read from the ephemeral env file and never printed.
 * Usage: node scripts/ui/real_data_page.mjs <outDir> [phase]   phase: main (default) | corrupt | recovered
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3013";
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const outDir = process.argv[2];
const phase = process.argv[3] || "main";
if (!outDir) throw new Error("usage: node real_data_page.mjs <outDir> [phase]");
fs.mkdirSync(outDir, { recursive: true });
const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
const users = JSON.parse(fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON=")).slice(24));
const user = users[0];
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function login(page) {
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  await page.waitForSelector("#username");
  await page.type("#username", user.username);
  await page.type("#password", user.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 20000 }), page.click("button[type=submit]")]);
}

async function settled(page) {
  await page.waitForFunction(() => !!document.querySelector("h1") && !document.querySelector('[aria-busy="true"]'), { timeout: 30000 });
  await sleep(500);
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-first-run"] });
const consoleErrors = [];
try {
  if (phase === "main") {
    // ---------------------------------------------------------------- desktop: navigation, content, filters
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text()); });
    const api = [];
    page.on("response", (r) => { if (r.url().includes("/api/proxy/api/v1/")) api.push({ url: r.url().split("/api/proxy")[1], status: r.status() }); });
    await page.setViewport({ width: 1440, height: 900 });
    await login(page);
    await settled(page);
    const navLink = await page.$('nav a[href="/donnees-reelles"]');
    check("desktop: 'Données réelles' present in application navigation", !!navLink);
    await Promise.all([page.waitForFunction(() => location.pathname === "/donnees-reelles", { timeout: 20000 }), navLink.click()]);
    await settled(page);
    await page.waitForFunction(() => /Ventes journalières/.test(document.body.innerText) && document.querySelectorAll("svg.recharts-surface").length > 0, { timeout: 30000 });
    await sleep(800);
    const text = await page.evaluate(() => document.body.innerText);
    check("desktop: navigation opened /donnees-reelles", page.url().endsWith("/donnees-reelles"));
    const ok = (p) => api.some((a) => a.url.startsWith(p) && a.status === 200);
    check("desktop: real API requests answered 200 (overview, daily, rankings, forecasts, capabilities)",
      ["/api/v1/frn/overview", "/api/v1/frn/sales/daily", "/api/v1/frn/rankings", "/api/v1/frn/forecasts", "/api/v1/datasets/capabilities"].every(ok),
      JSON.stringify(api.map((a) => `${a.status} ${a.url.split("?")[0]}`)));
    check("desktop: full-workload figures shown (22 939 séries, 7 869 549 observations)", /22\s?939 séries/.test(text) && /7\s?869\s?549 observations/.test(text));
    check("desktop: completeness — 9 793 481 missing cells, never zero", /9\s?793\s?481/.test(text) && /jamais comptées à zéro/.test(text));
    check("desktop: lifecycle classes with real counts", /2\s?558/.test(text) && /7\s?259/.test(text));
    check("desktop: normalized unit stated, no currency or physical quantity", /indice normalisé/.test(text) && !/\bMAD\b|€|\$|unités vendues/.test(text));
    check("desktop: shared level-3 category paths 3/13/37/161 and 3/23/59/161", /3\/13\/37\/161/.test(text) && /3\/23\/59\/161/.test(text));
    check("desktop: forecasts — random forest retained, baselines and GBT listed", /Spark MLlib — forêt aléatoire/.test(text) && /retenue/.test(text) && /Moyenne mobile 28 j/.test(text) && /Spark MLlib — GBT/.test(text));
    check("desktop: evaluation coverage per fold shown", /17 origines du pli/.test(text) && /Éligibles/.test(text) && /séries évaluées à l.origine de validation/.test(text));
    check("desktop: pipeline states from server incl. historical replay", /Rejeu historique Kafka/.test(text) && /Gold publié/.test(text) && /pas d.une capture de\s+changements/.test(text));
    check("desktop: locked test week never scored (forecast issued, targets locked)", /cibles verrouillées/.test(text));
    const replayState = await page.evaluate(async () => {
      const c = await (await fetch("/api/proxy/api/v1/datasets/capabilities", { credentials: "same-origin" })).json();
      return c.datasets.find((d) => d.identity === "freshretailnet_lt")?.pipeline_states?.historical_replay_available;
    });
    const replayPill = await page.evaluate(() => {
      const li = [...document.querySelectorAll("li")].find((x) => /Rejeu historique Kafka/.test(x.innerText));
      return li ? li.innerText : "";
    });
    const expected = { PASS: "Validé", PARTIAL: "Partiel", FAIL: "Échec", BLOCKED: "Bloqué" }[replayState] || "Non testé";
    check("desktop: replay status shown exactly as the server catalogue states it", replayPill.includes(expected), `${replayState} -> ${replayPill.replace(/\s+/g, " ")}`);
    check("desktop: attribution and snapshot hash shown", /CC BY 4\.0/.test(text) && /instantané [0-9a-f]{6,}/.test(text));
    await page.screenshot({ path: path.join(outDir, "donnees_reelles_desktop_1440.png"), fullPage: true });
    // filter: category -> one real request with the parameter, chart still rendered
    const before = api.length;
    const sel = await page.$$("select");
    await sel[0].select((await page.evaluate((s) => s.options[1].value, sel[0])));
    await page.waitForFunction((n) => performance.getEntriesByType("resource").filter((e) => /first_category_id=/.test(e.name)).length > 0, { timeout: 20000 }, before);
    await sleep(800);
    const filtered = api.slice(before).find((a) => /first_category_id=\d+/.test(a.url));
    check("desktop: category filter issues a real filtered request (200)", !!filtered && filtered.status === 200, filtered?.url);
    check("desktop: chart rendered after filter", (await page.$$("svg.recharts-surface")).length > 0);
    await sel[1].select((await page.evaluate((s) => s.options[1].value, sel[1])));
    await sleep(1500);
    check("desktop: city filter clears the category filter (one filter at a time)",
      await page.evaluate(() => { const s = document.querySelectorAll("select"); return s[0].value === "" && s[1].value !== ""; }));
    check("desktop: no horizontal overflow", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    // keyboard: the nav link is reachable and activable with the keyboard
    await page.goto(`${BASE}/`, { waitUntil: "load" });
    await settled(page);
    let reached = false;
    for (let i = 0; i < 40 && !reached; i++) {
      await page.keyboard.press("Tab");
      reached = await page.evaluate(() => document.activeElement?.getAttribute("href") === "/donnees-reelles");
    }
    check("keyboard: nav link reachable with Tab", reached);
    if (reached) {
      const focusVisible = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== "none" || s.boxShadow !== "none"; });
      check("keyboard: focus indicator visible on nav link", focusVisible);
      await Promise.all([page.waitForFunction(() => location.pathname === "/donnees-reelles", { timeout: 20000 }), page.keyboard.press("Enter")]);
      check("keyboard: Enter opens /donnees-reelles", true);
    }
    await ctx.close();

    // ---------------------------------------------------------------- layouts and reduced motion
    for (const vp of [{ name: "tablet-768", width: 768, height: 1024, mobile: true }, { name: "mobile-390", width: 390, height: 844, mobile: true }]) {
      const c = await browser.createBrowserContext();
      const p = await c.newPage();
      await p.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
      await p.setViewport({ width: vp.width, height: vp.height, deviceScaleFactor: 2, isMobile: vp.mobile, hasTouch: vp.mobile });
      await login(p);
      await settled(p);
      await p.goto(`${BASE}/donnees-reelles`, { waitUntil: "load" });
      await settled(p);
      await p.waitForFunction(() => document.querySelectorAll("svg.recharts-surface").length > 0, { timeout: 30000 });
      await sleep(800);
      const lay = await p.evaluate(() => ({ overflow: document.documentElement.scrollWidth - window.innerWidth, h1: document.querySelector("h1")?.innerText,
        // visible tables only (the chart's textual-alternative table is hidden until toggled)
        tables: [...document.querySelectorAll("table")].filter((t) => t.offsetParent !== null && !t.closest(".sr-only") && t.getBoundingClientRect().width > 1)
          .map((t) => ({ inScroller: !!t.closest(".overflow-x-auto"), cls: (t.parentElement?.className || "").slice(0, 60), caption: t.querySelector("caption")?.innerText || "" })) }));
      check(`${vp.name}: page renders with reduced motion`, !!lay.h1, lay.h1);
      check(`${vp.name}: no page-level horizontal overflow`, lay.overflow <= 0, `overflowX=${lay.overflow}`);
      const loose = lay.tables.filter((t) => !t.inScroller);
      check(`${vp.name}: visible wide tables scroll inside their container`, lay.tables.length > 0 && loose.length === 0, JSON.stringify(loose).slice(0, 300));
      await p.screenshot({ path: path.join(outDir, `donnees_reelles_${vp.name}.png`), fullPage: true });
      await c.close();
    }

    // ---------------------------------------------------------------- injected failure states (browser-side, labelled)
    for (const [status, expect, name] of [[503, /momentanément indisponible|indisponible/, "503 backend failure"], [409, /Capacité non disponible/, "409 capability unavailable"]]) {
      const c = await browser.createBrowserContext();
      const p = await c.newPage();
      await p.setViewport({ width: 1440, height: 900 });
      await login(p);
      await settled(p);
      await p.setRequestInterception(true);
      p.on("request", (req) => req.url().includes("/api/v1/frn/overview")
        ? req.respond({ status, contentType: "application/json", body: JSON.stringify({ error: { code: status === 409 ? "capability_unavailable" : "snapshot_unavailable", message: "injected" } }) })
        : req.continue());
      await p.goto(`${BASE}/donnees-reelles`, { waitUntil: "load" });
      await p.waitForFunction((re) => new RegExp(re).test(document.body.innerText), { timeout: 20000 }, expect.source);
      const t = await p.evaluate(() => document.body.innerText);
      check(`injected ${name}: explicit state, no figures shown`, expect.test(t) && !/7\s?869\s?549 observations/.test(t));
      await p.screenshot({ path: path.join(outDir, `donnees_reelles_injected_${status}.png`) });
      await c.close();
    }

    // ---------------------------------------------------------------- unauthenticated access
    const anon = await browser.createBrowserContext();
    const ap = await anon.newPage();
    await ap.goto(`${BASE}/donnees-reelles`, { waitUntil: "networkidle2" });
    check("unauthenticated: /donnees-reelles redirects to /connexion", ap.url().includes("/connexion"), ap.url());
    // do not follow the proxy's redirect to /connexion: the refusal itself is what is checked
    const r = await ap.evaluate(async () => { const x = await fetch("/api/proxy/api/v1/frn/overview", { credentials: "same-origin", redirect: "manual" });
      return { status: x.status, type: x.type }; });
    check("unauthenticated: FRN API refused through the proxy (no data, redirect to login)", r.type === "opaqueredirect" || [401, 403].includes(r.status), JSON.stringify(r));
    await anon.close();
    check("no console errors on the real-data page", consoleErrors.filter((e) => !/Failed to load resource/.test(e)).length === 0, consoleErrors.slice(0, 3).join(" | "));
  } else {
    // ---------------------------------------------------------------- backend snapshot corruption / recovery (real API)
    const c = await browser.createBrowserContext();
    const p = await c.newPage();
    await p.setViewport({ width: 1440, height: 900 });
    await login(p);
    await settled(p);
    const statuses = [];
    p.on("response", (res) => { if (res.url().includes("/api/v1/frn/overview")) statuses.push(res.status()); });
    await p.goto(`${BASE}/donnees-reelles`, { waitUntil: "load" });
    if (phase === "corrupt") {
      await p.waitForFunction(() => /indisponible/i.test(document.body.innerText), { timeout: 30000 });
      const t = await p.evaluate(() => document.body.innerText);
      check("corrupt snapshot (real backend): API 503 and no figures", statuses.includes(503) && !/7\s?869\s?549 observations/.test(t), JSON.stringify(statuses));
      await p.screenshot({ path: path.join(outDir, "donnees_reelles_corrupt_snapshot.png") });
    } else {
      await p.waitForFunction(() => /7\s?869\s?549 observations/.test(document.body.innerText), { timeout: 30000 });
      check("recovered snapshot (real backend): figures served again", statuses.includes(200), JSON.stringify(statuses));
    }
    await c.close();
  }
} finally {
  await browser.close();
}
const pass = results.filter((r) => r.status === "PASS").length;
fs.writeFileSync(path.join(outDir, `real_data_page_${phase}.json`), JSON.stringify(results, null, 2));
console.log(`TOTAL ${results.length} PASS ${pass} FAIL ${results.length - pass}`);
process.exit(pass === results.length ? 0 : 1);
