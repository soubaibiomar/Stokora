/**
 * STOKORA visual-redesign V2 — scripted accessibility audit (local only, 127.0.0.1). Not a substitute for axe-core
 * or a manual screen-reader pass; it checks a fixed rule set on every route of the running app:
 *   - <html lang>, one <main>, one <h1>, no skipped heading levels
 *   - every button / link / form control has an accessible name (Chrome accessibility tree)
 *   - every <img> has an alt attribute; decorative SVGs are aria-hidden or labelled
 *   - text contrast (WCAG 2.2 AA: 4.5:1, 3:1 for large text) against the nearest opaque background;
 *     over a CSS gradient the worst ratio across all colour stops is used (also for gradient-clipped text);
 *     absolutely positioned earlier siblings covering the text (e.g. an active-item pill) count as its background;
 *     text over images is "unresolved"
 *
 *   node scripts/ui/a11y_v2.mjs <outDir> [--user approver_a]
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
const outDir = process.argv[2];
if (!outDir) throw new Error("usage: node a11y_v2.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });
const USER = process.argv.includes("--user") ? process.argv[process.argv.indexOf("--user") + 1] : "approver_a";
const ROUTES = ["/", "/stocks", "/ruptures-surstocks", "/ventes", "/saisonnalite-evenements", "/previsions", "/previsions-saisonnieres", "/reapprovisionnement", "/decisions", "/parametres"];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function loadUser(name) {
  const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
  const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
  const u = JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length)).find((x) => x.username === name);
  if (!u) throw new Error("demo user not found");
  return u;
}

function audit() {
  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number);
    return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 };
  };
  const lum = ({ r, g, b }) => {
    const f = (v) => ((v /= 255) <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const ratio = (a, b) => {
    const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  // All opaque colours that can sit behind the element. A CSS gradient yields one candidate per colour stop
  // (translucent stops blended onto what lies beneath); the WORST ratio across candidates is used, so a gradient
  // passes only if every stop passes. Images (url()) still make the node unresolved.
  // An absolutely positioned earlier sibling that covers the text (e.g. a sliding active-item pill) paints under it.
  const overlayUnder = (n, pt) => {
    for (let s = n.previousElementSibling; s; s = s.previousElementSibling) {
      const cs = getComputedStyle(s);
      if (!["absolute", "fixed"].includes(cs.position) || Number(cs.opacity) < 0.05) continue;
      const hasBg = (cs.backgroundImage && cs.backgroundImage !== "none") || (parse(cs.backgroundColor)?.a ?? 0) > 0;
      if (!hasBg) continue;
      const r = s.getBoundingClientRect();
      if (pt.x >= r.left && pt.x <= r.right && pt.y >= r.top && pt.y <= r.bottom) return s;
    }
    return null;
  };
  const layerColours = (n, underFn) => {
    const cs = getComputedStyle(n);
    const base = parse(cs.backgroundColor);
    const img = cs.backgroundImage && cs.backgroundImage !== "none" && n !== document.body ? cs.backgroundImage : null;
    if (img && /url\(/.test(img)) return [];
    if (img) {
      let under = base && base.a >= 1 ? [base] : underFn();
      if (base && base.a > 0 && base.a < 1) under = under.map((u) => blend(base, u));
      const stops = (img.match(/rgba?\([^)]+\)/g) || []).map(parse).filter(Boolean);
      if (!stops.length || !under.length) return [];
      const outc = [];
      for (const st of stops) for (const u of under) outc.push(st.a < 1 ? blend(st, u) : st);
      if (stops.some((st) => st.a < 1)) outc.push(...under);
      return outc;
    }
    if (base && base.a >= 1) return [base];
    if (base && base.a > 0) return underFn().map((u) => blend(base, u));
    return null; // transparent layer
  };
  const bgsOf = (el, pt) => {
    for (let n = el; n; n = n.parentElement) {
      if (pt) {
        const ov = overlayUnder(n, pt);
        if (ov) {
          const parent = n.parentElement || document.body;
          const c = layerColours(ov, () => bgsOf(parent, pt));
          if (c) return c;
        }
      }
      const cs = getComputedStyle(n);
      const base = parse(cs.backgroundColor);
      const img = cs.backgroundImage && cs.backgroundImage !== "none" && n !== document.body ? cs.backgroundImage : null;
      if (img && /url\(/.test(img)) return [];
      if (img) {
        let under = base && base.a >= 1 ? [base] : bgsOf(n.parentElement || document.body, pt);
        if (base && base.a > 0 && base.a < 1) under = under.map((u) => blend(base, u));
        const stops = (img.match(/rgba?\([^)]+\)/g) || []).map(parse).filter(Boolean);
        if (!stops.length || !under.length) return [];
        const outc = [];
        for (const st of stops) for (const u of under) outc.push(st.a < 1 ? blend(st, u) : st);
        if (stops.some((st) => st.a < 1)) outc.push(...under);
        return outc;
      }
      if (base && base.a >= 1) return [base];
      if (base && base.a > 0) return bgsOf(n.parentElement || document.body, pt).map((u) => blend(base, u));
    }
    return [{ r: 255, g: 255, b: 255, a: 1 }];
  };
  const visible = (el) => {
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== "hidden" && cs.display !== "none" && Number(cs.opacity) > 0.05 && !el.closest("[aria-hidden='true'], .sr-only");
  };

  const out = { lang: document.documentElement.lang, mains: document.querySelectorAll("main").length, h1: document.querySelectorAll("h1").length, headingSkips: [], imgNoAlt: [], svgUnlabelled: 0, contrastFail: [], contrastUnresolved: 0, textNodes: 0 };
  let prev = 0;
  for (const h of document.querySelectorAll("h1,h2,h3,h4,h5,h6")) {
    if (!visible(h)) continue;
    const lvl = Number(h.tagName[1]);
    if (prev && lvl > prev + 1) out.headingSkips.push(`${h.tagName}:${h.textContent.trim().slice(0, 40)}`);
    prev = lvl;
  }
  for (const img of document.querySelectorAll("img")) if (!img.hasAttribute("alt")) out.imgNoAlt.push(img.src.slice(-60));
  for (const s of document.querySelectorAll("svg")) {
    if (s.closest("[aria-hidden='true']") || s.getAttribute("aria-hidden") === "true" || s.getAttribute("role") === "img" || s.getAttribute("aria-label") || s.closest(".recharts-wrapper")) continue;
    out.svgUnlabelled++;
  }
  const seen = new Set();
  for (const el of document.querySelectorAll("body *")) {
    const own = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length > 0);
    if (!own || !visible(el) || ["SCRIPT", "STYLE", "TITLE"].includes(el.tagName)) continue;
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    if (!fg) continue;
    out.textNodes++;
    const rr = el.getBoundingClientRect();
    const pt = { x: rr.left + Math.min(12, rr.width / 2), y: rr.top + rr.height / 2 };
    // Gradient-clipped text (background-clip: text): the glyphs ARE the gradient; check every stop against what is behind.
    let fgs = [fg];
    if (cs.backgroundClip === "text" || cs.webkitBackgroundClip === "text") {
      fgs = (cs.backgroundImage.match(/rgba?\([^)]+\)/g) || []).map(parse).filter(Boolean);
    }
    const bgs = cs.backgroundClip === "text" || cs.webkitBackgroundClip === "text" ? bgsOf(el.parentElement, pt) : bgsOf(el, pt);
    if (!bgs.length) {
      out.contrastUnresolved++;
      continue;
    }
    let r = Infinity;
    let bg = bgs[0];
    for (const b of bgs)
      for (const f of fgs) {
        const x = ratio(f.a < 1 ? blend(f, b) : f, b);
        if (x < r) [r, bg] = [x, b];
      }
    const size = parseFloat(cs.fontSize);
    const bold = Number(cs.fontWeight) >= 700;
    const large = size >= 24 || (bold && size >= 18.66);
    const need = large ? 3 : 4.5;
    if (r + 0.005 < need) {
      const key = `${cs.color}|${size}|${el.textContent.trim().slice(0, 30)}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.contrastFail.push({ text: el.textContent.trim().slice(0, 50), ratio: Math.round(r * 100) / 100, need, color: cs.color, bg: `rgb(${Math.round(bg.r)},${Math.round(bg.g)},${Math.round(bg.b)})`, size, cls: (el.className && el.className.baseVal === undefined ? el.className : "").toString().slice(0, 80) });
    }
  }
  return out;
}

async function unnamedControls(page) {
  const snap = await page.accessibility.snapshot({ interestingOnly: true });
  const bad = [];
  const walk = (n) => {
    if (!n) return;
    if (["button", "link", "textbox", "combobox", "checkbox", "radio", "searchbox", "switch", "tab", "menuitem"].includes(n.role) && !(n.name || "").trim()) bad.push(n.role);
    (n.children || []).forEach(walk);
  };
  walk(snap);
  return bad;
}

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox", "--force-color-profile=srgb"] });
const report = { capturedAt: new Date().toISOString(), base: BASE, routes: [] };
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "reduce" }]);
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle0" });
  await sleep(800);
  report.routes.push({ route: "/connexion", ...(await page.evaluate(audit)), unnamedControls: await unnamedControls(page) });
  const u = loadUser(USER);
  await page.type("#username", u.username);
  await page.type("#password", u.password);
  await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0", timeout: 30000 }).catch(() => {}), page.click("button[type=submit]")]);
  for (const r of ROUTES) {
    await page.goto(`${BASE}${r}`, { waitUntil: "networkidle0", timeout: 45000 });
    await sleep(1500);
    report.routes.push({ route: r, ...(await page.evaluate(audit)), unnamedControls: await unnamedControls(page) });
  }
} finally {
  await browser.close();
}
fs.writeFileSync(path.join(outDir, "a11y_audit.json"), JSON.stringify(report, null, 1));
for (const r of report.routes)
  console.log(
    `${r.route.padEnd(26)} lang=${r.lang} main=${r.mains} h1=${r.h1} skips=${r.headingSkips.length} imgNoAlt=${r.imgNoAlt.length} svgUnlabelled=${r.svgUnlabelled} unnamed=${r.unnamedControls.length} text=${r.textNodes} contrastFail=${r.contrastFail.length} unresolved=${r.contrastUnresolved}`
  );
