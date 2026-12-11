/**
 * STOKORA visual-redesign V2 — motion evidence capture (local only, 127.0.0.1).
 *
 *   node scripts/ui/motion_v2.mjs <outDir> [--user approver_a]
 *
 * No video encoder is required: frames are recorded with the Chrome DevTools screencast (Page.startScreencast),
 * each stored with its browser timestamp. A companion script (motion_assemble.py) builds animated GIFs and
 * contact sheets from the frames. Headless screencast only emits a frame when pixels change, so the stored
 * timestamps (not a fixed fps) are the source of truth for timing.
 */
import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3012";
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");

const args = process.argv.slice(2);
const outDir = args[0];
if (!outDir) {
  console.error("usage: node motion_v2.mjs <outDir> [--user approver_a]");
  process.exit(2);
}
const userName = args.includes("--user") ? args[args.indexOf("--user") + 1] : "approver_a";
fs.mkdirSync(outDir, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
function loadUser(name) {
  const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
  const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
  const u = JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length)).find((x) => x.username === name);
  if (!u) throw new Error("demo user not found");
  return u;
}

async function startRecording(page, name) {
  const dir = path.join(outDir, name);
  fs.rmSync(dir, { recursive: true, force: true });
  fs.mkdirSync(dir, { recursive: true });
  const cdp = await page.createCDPSession();
  const frames = [];
  let n = 0;
  cdp.on("Page.screencastFrame", async (f) => {
    const file = `f${String(n++).padStart(4, "0")}.jpg`;
    fs.writeFileSync(path.join(dir, file), Buffer.from(f.data, "base64"));
    frames.push({ file, t: f.metadata.timestamp });
    cdp.send("Page.screencastFrameAck", { sessionId: f.sessionId }).catch(() => {});
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality: 82, everyNthFrame: 1 });
  return async () => {
    await cdp.send("Page.stopScreencast").catch(() => {});
    await cdp.detach().catch(() => {});
    const t0 = frames[0]?.t ?? 0;
    const manifest = frames.map((f) => ({ file: f.file, ms: Math.round((f.t - t0) * 1000) }));
    fs.writeFileSync(path.join(dir, "manifest.json"), JSON.stringify(manifest));
    console.log(`${name}: ${manifest.length} frames, ${manifest.at(-1)?.ms ?? 0} ms`);
    return manifest;
  };
}

async function clickText(page, selector, text) {
  const ok = await page.evaluate(
    (sel, txt) => {
      const el = [...document.querySelectorAll(sel)].find((e) => (e.textContent || "").trim().includes(txt));
      if (!el) return false;
      el.click();
      return true;
    },
    selector,
    text
  );
  if (!ok) throw new Error(`clickText: ${selector} / ${text} not found`);
}

async function login(page, u) {
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle0" });
  await sleep(2200);
  await page.type("#username", u.username);
  await page.type("#password", u.password);
  await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0", timeout: 30000 }).catch(() => {}), page.click("button[type=submit]")]);
  await sleep(1500);
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox", "--force-color-profile=srgb"] });
const errors = [];
const summary = {};
try {
  const u = loadUser(userName);
  const page = await browser.newPage();
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });

  // 01 — login entrance incl. logo reveal (no session). The route is loaded once beforehand so its JS is cached:
  // on a cold load the headless screencast drops frames while the main thread parses chunks, which hides the
  // first 0.3 s of the reveal in the recording (the animation itself still plays).
  {
    await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle0" });
    await page.goto("about:blank");
    const stop = await startRecording(page, "01_login_entrance_logo_reveal");
    await page.goto(`${BASE}/connexion`, { waitUntil: "domcontentloaded" });
    await sleep(3600);
    summary["01"] = await stop();
  }

  // 02 — logo reveal with prefers-reduced-motion (final logo must be shown at once)
  {
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
    await page.goto("about:blank");
    const stop = await startRecording(page, "02_login_reduced_motion");
    await page.goto(`${BASE}/connexion`, { waitUntil: "domcontentloaded" });
    await sleep(1800);
    summary["02"] = await stop();
    await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "no-preference" }]);
  }

  // 03 — error nudge + successful login exit timeline
  {
    await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle0" });
    await sleep(2200);
    await page.type("#username", u.username);
    await page.type("#password", u.password);
    const stop = await startRecording(page, "03_login_success_transition");
    await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0", timeout: 30000 }).catch(() => {}), page.click("button[type=submit]")]);
    await sleep(2600);
    summary["03"] = await stop();
  }

  // 04 — dashboard entrance (KPI + panels + chart reveal)
  {
    await page.goto("about:blank");
    const stop = await startRecording(page, "04_dashboard_entrance");
    await page.goto(`${BASE}/`, { waitUntil: "domcontentloaded" });
    await sleep(3200);
    summary["04"] = await stop();
  }

  // 05 — sidebar navigation: active indicator slide + route transition
  {
    await page.goto(`${BASE}/`, { waitUntil: "networkidle0" });
    await sleep(1800);
    const stop = await startRecording(page, "05_sidebar_route_transition");
    await clickText(page, "nav[aria-label='Sections'] a", "Ruptures et surstocks");
    await sleep(1800);
    await clickText(page, "nav[aria-label='Sections'] a", "Analyse des ventes");
    await sleep(1800);
    summary["05"] = await stop();
  }

  // 06 — sidebar collapse / expand
  {
    await sleep(300);
    const stop = await startRecording(page, "06_sidebar_collapse_expand");
    await page.click("button[aria-label='Replier la navigation']");
    await sleep(1100);
    await page.click("button[aria-label='Déplier la navigation']");
    await sleep(1100);
    summary["06"] = await stop();
  }

  // 07 — profile menu
  {
    await sleep(300);
    const stop = await startRecording(page, "07_profile_menu");
    await page.click("button[aria-label^='Profil ']");
    await sleep(1000);
    await page.keyboard.press("Escape");
    await sleep(700);
    summary["07"] = await stop();
  }

  // 08 — replenishment stepper transition (step 1 -> 2)
  {
    await page.goto(`${BASE}/reapprovisionnement`, { waitUntil: "networkidle0" });
    await sleep(1800);
    const stop = await startRecording(page, "08_replenishment_step_transition");
    await clickText(page, "button", "Continuer");
    await sleep(1800);
    summary["08"] = await stop();
  }

  // 09 — decisions: queue selection swaps the detail panel
  {
    await page.goto(`${BASE}/decisions`, { waitUntil: "networkidle0" });
    await sleep(1800);
    const stop = await startRecording(page, "09_decisions_selection");
    const clicked = await page.evaluate(() => {
      const items = [...document.querySelectorAll("button")].filter((b) => /dec-[0-9a-f]{8}/.test(b.textContent || ""));
      if (items.length < 2) return false;
      items[1].click();
      return true;
    });
    if (!clicked) console.log("09: second decision item not found");
    await sleep(1600);
    summary["09"] = await stop();
  }

  // 10 — mobile drawer
  {
    await page.setViewport({ width: 390, height: 844, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
    await page.goto(`${BASE}/`, { waitUntil: "networkidle0" });
    await sleep(1800);
    const stop = await startRecording(page, "10_mobile_drawer");
    await page.click("button[aria-label='Ouvrir le menu de navigation']");
    await sleep(1100);
    await page.click("button[aria-label='Fermer le menu']").catch(() => {});
    await sleep(900);
    summary["10"] = await stop();
  }
} finally {
  await browser.close();
}
fs.writeFileSync(path.join(outDir, "motion_summary.json"), JSON.stringify({ clips: summary, consoleErrors: errors.slice(0, 10), errorCount: errors.length }, null, 1));
console.log(JSON.stringify({ errorCount: errors.length, first: errors.slice(0, 3) }));
