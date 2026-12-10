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
  for (const vp of [{ name: "desktop-1440", width: 1440, height: 900, mobile: false }, { name: "mobile-390", width: 390, height: 844, mobile: true }]) {
    const ctx = await browser.createBrowserContext();
    const page = await ctx.newPage();
    await page.setViewport({ width: vp.width, height: vp.height, deviceScaleFactor: vp.mobile ? 2 : 1, isMobile: vp.mobile, hasTouch: vp.mobile });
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
      const items = [...panel.querySelectorAll("[data-source-item]")].map((li) => ({ text: li.innerText, disabled: li.getAttribute("aria-disabled") === "true" }));
      const r = panel.getBoundingClientRect();
      return { items, text: panel.innerText, right: r.right, left: r.left, vw: window.innerWidth, overflowX: document.documentElement.scrollWidth - window.innerWidth };
    });
    check(`${vp.name}: three sources listed`, info.items.length === 3, String(info.items.length));
    check(`${vp.name}: only synthetic selectable`, info.items.filter((i) => !i.disabled).length === 1 && /synthétiques/.test(info.items.find((i) => !i.disabled).text));
    check(`${vp.name}: M5 absent`, !/M5/.test(info.text));
    check(`${vp.name}: real sources carry a blocker`, info.items.filter((i) => i.disabled).every((i) => /bloqu|refus/i.test(i.text)));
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
