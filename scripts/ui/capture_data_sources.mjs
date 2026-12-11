/**
 * Captures the header data-source selector (desktop 1440 and mobile 390) on the real stack and checks
 * its contract: synthetic active, real sources listed as non-selectable with a blocker, M5 absent,
 * no monetary value for real sources, Escape closes and returns focus. Credentials are read from the
 * ephemeral env file used by functional_ui.mjs and never printed.
 * Usage: node scripts/ui/capture_data_sources.mjs <outDir>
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
if (!outDir) throw new Error("usage: node capture_data_sources.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });

const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
const users = JSON.parse(fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON=")).slice(24));
const user = users[0];
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, status: ok ? "PASS" : "FAIL", detail }); console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`); };

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-first-run"] });
try {
  for (const vp of [{ name: "desktop-1440", width: 1440, height: 900, mobile: false }, { name: "mobile-390", width: 390, height: 844, mobile: true },
                    { name: "fallback-desktop-1440", width: 1440, height: 900, mobile: false, failCatalogue: true }]) {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: vp.width, height: vp.height, deviceScaleFactor: vp.mobile ? 2 : 1, isMobile: vp.mobile, hasTouch: vp.mobile });
    const catalogueStatus = [];
    if (vp.failCatalogue) {
      // Explicit, labelled failure injection: only the capability request is answered 503 in the browser.
      await page.setRequestInterception(true);
      page.on("request", (req) => req.url().includes("/datasets/capabilities")
        ? req.respond({ status: 503, contentType: "application/json", body: '{"detail":{"code":"registry_unavailable"}}' })
        : req.continue());
    }
    page.on("response", (res) => { if (res.url().includes("/datasets/capabilities")) catalogueStatus.push(res.status()); });
    await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
    await page.waitForSelector("#username");
    await page.type("#username", user.username);
    await page.type("#password", user.password);
    await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 20000 }), page.click("button[type=submit]")]);
    await page.waitForFunction(() => !!document.querySelector("h1") && !document.querySelector('[aria-busy="true"]'), { timeout: 20000 });
    await new Promise((r) => setTimeout(r, 600));
    await page.click('button[aria-controls="data-source-menu"]');
    await page.waitForSelector("#data-source-menu");
    await new Promise((r) => setTimeout(r, 700));
    await page.screenshot({ path: path.join(outDir, `data_source_menu_${vp.name}.png`) });
    const info = await page.evaluate(() => {
      const panel = document.querySelector("#data-source-menu");
      const items = [...panel.querySelectorAll("[data-source-item]")].map((li) => ({ text: li.innerText, disabled: li.getAttribute("aria-disabled") === "true", realLink: li.querySelector("[data-real-data-link]")?.getAttribute("href") ?? null }));
      const r = panel.getBoundingClientRect();
      const origin = panel.querySelector("[data-catalogue-origin]")?.getAttribute("data-catalogue-origin");
      return { items, origin, text: panel.innerText, right: r.right, left: r.left, vw: window.innerWidth, overflowX: document.documentElement.scrollWidth - window.innerWidth };
    });
    if (vp.failCatalogue) {
      check(`${vp.name}: capability request failed (injected 503)`, catalogueStatus.includes(503), JSON.stringify(catalogueStatus));
      check(`${vp.name}: fallback labelled unconfirmed`, info.origin === "static" && /non confirmée par le serveur/.test(info.text), String(info.origin));
    } else {
      check(`${vp.name}: server capability catalogue answered 200`, catalogueStatus.includes(200), JSON.stringify(catalogueStatus));
      check(`${vp.name}: availability confirmed by server`, info.origin === "server" && /confirmée par le serveur/.test(info.text), String(info.origin));
    }
    check(`${vp.name}: no local path or secret-like text`, !/[A-Za-z]:\\|\/data\/|\/home\/|\/opt\/|secret|token|password/i.test(info.text));
    check(`${vp.name}: three sources listed`, info.items.length === 3, String(info.items.length));
    const selectable = info.items.filter((i) => !i.disabled).map((i) => (/synthétiques/.test(i.text) ? "synthetic" : /FreshRetailNet/.test(i.text) ? "frn" : "other"));
    if (vp.failCatalogue) {
      // Without server confirmation no real source is selectable or linked (conservative fallback).
      check(`${vp.name}: only synthetic selectable without server confirmation`, selectable.join() === "synthetic", selectable.join());
      check(`${vp.name}: no real-data link without server confirmation`, info.items.every((i) => i.realLink === null));
    } else {
      // FRN is selectable only because the server says so (gates bound to the RD2-SEC-01 clearance record).
      check(`${vp.name}: synthetic and FreshRetailNet-LT selectable (server)`, selectable.join() === "synthetic,frn", selectable.join());
      check(`${vp.name}: FreshRetailNet-LT links to /donnees-reelles`, info.items.find((i) => /FreshRetailNet/.test(i.text))?.realLink === "/donnees-reelles");
    }
    check(`${vp.name}: M5 absent`, !/M5/.test(info.text));
    check(`${vp.name}: every non-selectable source carries a blocker`, info.items.filter((i) => i.disabled).length >= 1 && info.items.filter((i) => i.disabled).every((i) => /bloqu|refus|non confirmée/i.test(i.text)));
    const frn = info.items.find((i) => /FreshRetailNet/.test(i.text)).text;
    check(`${vp.name}: FreshRetailNet-LT sales normalized, money unavailable`, /normalisées/.test(frn) && /Montants : Indisponible/.test(frn));
    check(`${vp.name}: CC BY attribution shown`, /Dingdong/.test(frn) && /CC BY 4\.0/.test(frn));
    check(`${vp.name}: panel within viewport, no horizontal overflow`, info.left >= 0 && info.right <= info.vw && info.overflowX <= 0, `left=${Math.round(info.left)} right=${Math.round(info.right)} vw=${info.vw} overflowX=${info.overflowX}`);
    await page.keyboard.press("Escape");
    await new Promise((r) => setTimeout(r, 200));
    const closed = await page.evaluate(() => !document.querySelector("#data-source-menu") && document.activeElement?.getAttribute("aria-controls") === "data-source-menu");
    check(`${vp.name}: Escape closes and restores focus`, closed);
    await ctx.close();
  }
} finally {
  await browser.close();
}
const summary = { total: results.length, pass: results.filter((r) => r.status === "PASS").length };
fs.writeFileSync(path.join(outDir, "data_source_menu_results.json"), JSON.stringify({ summary, results }, null, 2));
console.log(`TOTAL ${summary.total} PASS ${summary.pass} FAIL ${summary.total - summary.pass}`);
process.exit(summary.total === summary.pass ? 0 : 1);
