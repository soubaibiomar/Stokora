/**
 * STOKORA — decision status filter layout acceptance (regression for the clipped « Rejetées » tab at 1440 px).
 * At 360/390/768/1024/1280/1440/1920 px: no horizontal overflow, every tab fully inside the control, the indicator
 * sits exactly on the active tab (after click and after a resize), arrow-key navigation moves focus and selection,
 * focus is visible, and with reduced motion the indicator is placed without animation. Screenshots per width.
 * Usage: node scripts/ui/decision_filters_layout.mjs <outDir>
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
const outDir = process.argv[2];
if (!outDir) throw new Error("usage: node decision_filters_layout.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });
const results = [];
const check = (name, ok, detail = "") => {
  results.push(ok);
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const line = fs.readFileSync(process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env"), "utf8")
  .split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
const user = JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length)).find((u) => u.username === "approver_a");
const SEL = '[role="tablist"][aria-label="Filtrer par statut"]';
const geometry = (page) => page.evaluate((sel) => {
  const t = document.querySelector(sel);
  const tr = t.getBoundingClientRect();
  const tabs = [...t.querySelectorAll('[role="tab"]')];
  const active = tabs.find((b) => b.getAttribute("aria-selected") === "true").getBoundingClientRect();
  const ind = t.querySelector('span[aria-hidden="true"]').getBoundingClientRect();
  return {
    overflowX: t.scrollWidth - t.clientWidth,
    allInside: tabs.every((b) => { const r = b.getBoundingClientRect(); return r.left >= tr.left - 0.5 && r.right <= tr.right + 0.5 && r.top >= tr.top - 0.5 && r.bottom <= tr.bottom + 0.5; }),
    labels: tabs.map((b) => b.textContent.trim()),
    textClipped: tabs.some((b) => b.scrollWidth > b.clientWidth + 0.5),
    indicatorOff: Math.max(Math.abs(ind.left - active.left), Math.abs(ind.width - active.width), Math.abs(ind.top - active.top), Math.abs(ind.height - active.height)),
    pageOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
}, SEL);

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
try {
  const page = await browser.newPage();
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  await page.type("#username", user.username);
  await page.type("#password", user.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 25000 }), page.click("button[type=submit]")]);
  for (const w of [360, 390, 768, 1024, 1280, 1440, 1920]) {
    await page.setViewport({ width: w, height: 900 });
    await page.goto(`${BASE}/decisions`, { waitUntil: "networkidle2" });
    await page.waitForSelector(SEL);
    await sleep(500);
    let g = await geometry(page);
    check(`${w}px: all four filters fully visible, no overflow, no clipped label`, g.overflowX <= 0 && g.allInside && !g.textClipped && g.labels.join("|") === "Toutes|En attente|Approuvées|Rejetées" && g.pageOverflow <= 0,
      `overflowX=${g.overflowX} inside=${g.allInside} clippedText=${g.textClipped} page=${g.pageOverflow}`);
    await page.click(`${SEL} [data-value="rejected"]`);
    await sleep(600);
    g = await geometry(page);
    check(`${w}px: « Rejetées » selectable, indicator on it`, g.indicatorOff < 1.5, `offset=${g.indicatorOff.toFixed(2)}px`);
    await page.screenshot({ path: path.join(outDir, `decisions_filters_${w}.png`), clip: await page.evaluate((sel) => { const r = document.querySelector(sel).closest("section, div").getBoundingClientRect(); return { x: Math.max(0, r.left - 16), y: Math.max(0, r.top - 16), width: Math.min(window.innerWidth - Math.max(0, r.left - 16), r.width + 32), height: r.height + 32 }; }, SEL) });
    await page.screenshot({ path: path.join(outDir, `decisions_page_${w}.png`) });
  }
  // resize while « Rejetées » is active: indicator follows the new tab geometry
  await page.setViewport({ width: 1440, height: 900 });
  await sleep(500);
  await page.setViewport({ width: 390, height: 844 });
  await sleep(600);
  const gr = await geometry(page);
  check("Resize 1440 → 390: indicator re-placed on the active tab", gr.indicatorOff < 1.5, `offset=${gr.indicatorOff.toFixed(2)}px`);
  // keyboard: arrows move selection and focus, focus ring visible
  await page.setViewport({ width: 1440, height: 900 });
  await page.goto(`${BASE}/decisions`, { waitUntil: "networkidle2" });
  await page.waitForSelector(SEL);
  await page.focus(`${SEL} [aria-selected="true"]`);
  const seq = [];
  for (let i = 0; i < 4; i++) {
    await page.keyboard.press("ArrowRight");
    await sleep(250);
    seq.push(await page.evaluate(() => document.activeElement?.textContent?.trim() + ":" + document.activeElement?.getAttribute("aria-selected")));
  }
  check("Keyboard: ArrowRight cycles focus and selection through the four filters", seq.join(",") === "En attente:true,Approuvées:true,Rejetées:true,Toutes:true", seq.join(","));
  await page.keyboard.press("ArrowLeft");
  await sleep(250);
  const focusStyle = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return { outline: s.outlineStyle, width: s.outlineWidth, shadow: s.boxShadow, visible: document.activeElement.matches(":focus-visible") }; });
  check("Keyboard: focused filter has a visible focus indicator", focusStyle.visible && ((focusStyle.outline !== "none" && focusStyle.width !== "0px") || focusStyle.shadow !== "none"), JSON.stringify(focusStyle));
  // reduced motion: indicator placed immediately (no tween)
  await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
  await page.goto(`${BASE}/decisions`, { waitUntil: "networkidle2" });
  await page.waitForSelector(SEL);
  await sleep(300);
  await page.click(`${SEL} [data-value="approved"]`);
  await sleep(30);
  const gm = await geometry(page);
  check("Reduced motion: indicator on the new tab without animation (≤ 30 ms)", gm.indicatorOff < 1.5, `offset=${gm.indicatorOff.toFixed(2)}px`);
} catch (e) {
  check("Unexpected error", false, String(e?.message || e));
} finally {
  await browser.close();
  const pass = results.filter(Boolean).length;
  console.log(`TOTAL ${results.length} PASS ${pass} FAIL ${results.length - pass}`);
  process.exitCode = pass === results.length ? 0 : 1;
}
