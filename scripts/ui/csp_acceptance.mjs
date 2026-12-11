/**
 * STOKORA — Content-Security-Policy browser acceptance against a running web image (isolated stack only).
 * Phase 1 (legitimate use): every page visited as an authenticated approver at desktop and mobile width; every
 *   securitypolicyviolation event is recorded. Any violation here is an UNEXPECTED application violation.
 * Phase 2 (harmless negative payloads, separate page): inline script, eval, foreign script/image/fetch, inline style
 *   attribute, base tag, form to a foreign origin, framing by another origin. These violations are EXPECTED and are
 *   reported apart. No payload does anything beyond setting a flag on window. Credentials are never printed.
 * Usage: node scripts/ui/csp_acceptance.mjs <outDir>
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import http from "node:http";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3014";
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const outDir = process.argv[2];
if (!outDir) throw new Error("usage: node csp_acceptance.mjs <outDir>");
fs.mkdirSync(outDir, { recursive: true });
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
const line = fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith("STOKORA_DEMO_USERS_JSON="));
const approver = JSON.parse(line.slice("STOKORA_DEMO_USERS_JSON=".length)).find((u) => u.username === "approver_a");
const ROUTES = ["/", "/stocks", "/ruptures-surstocks", "/ventes", "/saisonnalite-evenements", "/donnees-reelles", "/previsions",
  "/previsions-saisonnieres", "/reapprovisionnement", "/decisions", "/parametres"];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const VIOLATION_HOOK = () => {
  window.__cspViolations = [];
  document.addEventListener("securitypolicyviolation", (e) => {
    window.__cspViolations.push({ directive: e.effectiveDirective, blocked: e.blockedURI, sample: (e.sample || "").slice(0, 80), src: e.sourceFile });
  });
};
async function ready(page) {
  await page.waitForFunction(() => !!document.querySelector("h1") && !document.querySelector('[aria-busy="true"]'), { timeout: 30000 });
  await sleep(700);
}

// Foreign origin used by negative tests: a tiny local server on another port (never contacted if CSP works).
let foreignHits = 0;
const foreign = http.createServer((req, res) => {
  foreignHits++;
  if (req.url.startsWith("/frame")) {
    res.setHeader("Content-Type", "text/html");
    res.end(`<!doctype html><iframe id="f" src="${BASE}/connexion" width="400" height="300"></iframe>`);
    foreignHits--; // the framing host page itself is expected to load
    return;
  }
  res.end("window.__foreignLoaded = true;");
});
await new Promise((r) => foreign.listen(0, "127.0.0.1", r));
const FOREIGN = `http://127.0.0.1:${foreign.address().port}`;

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
const legit = [];
try {
  // ---- headers and nonce propagation
  const page = await browser.newPage();
  await page.evaluateOnNewDocument(VIOLATION_HOOK);
  const consoleErrors = [];
  page.on("console", (m) => { if (m.type() === "error") consoleErrors.push(m.text().slice(0, 160)); });
  const r1 = await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  const csp1 = r1.headers()["content-security-policy"] || "";
  check("Header: CSP enforced on the login page (not report-only)", !!csp1 && !r1.headers()["content-security-policy-report-only"]);
  const need = ["default-src 'self'", "object-src 'none'", "base-uri 'none'", "frame-ancestors 'none'", "form-action 'self'", "connect-src 'self'", "worker-src 'none'", "font-src 'self'"];
  check("Header: expected directives present", need.every((d) => csp1.includes(d)), need.filter((d) => !csp1.includes(d)).join(", "));
  check("Header: no wildcard, unsafe-eval, strict-dynamic or unsafe-inline for scripts", !/\*|unsafe-eval|strict-dynamic/.test(csp1) && !/script-src[^;]*unsafe-inline/.test(csp1) && csp1.includes("script-src-attr 'none'"), csp1.match(/script-src [^;]*/)?.[0]);
  check("Header: unsafe-inline confined to style attributes", (csp1.match(/unsafe-inline/g) || []).length === 1 && csp1.includes("style-src-attr 'unsafe-inline'"));
  const n1 = csp1.match(/'nonce-([^']+)'/)?.[1];
  const htmlNonces = await page.evaluate(() => [...new Set([...document.querySelectorAll("script")].map((s) => s.nonce))]);
  check("Nonce: every script element carries the header nonce", htmlNonces.length === 1 && htmlNonces[0] === n1, `${htmlNonces.length} distinct`);
  const r2 = await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  const n2 = (r2.headers()["content-security-policy"] || "").match(/'nonce-([^']+)'/)?.[1];
  check("Nonce: fresh per response (128-bit)", !!n1 && !!n2 && n1 !== n2 && Buffer.from(n1, "base64").length === 16);

  // ---- phase 1: legitimate application use (login, all pages, desktop and mobile)
  await page.type("#username", approver.username);
  await page.type("#password", approver.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 25000 }), page.click("button[type=submit]")]);
  await ready(page);
  check("Auth: login succeeds under the enforced policy", new URL(page.url()).pathname !== "/connexion", page.url());
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    await page.setViewport({ width: w, height: h });
    for (const r of ROUTES) {
      const resp = await page.goto(`${BASE}${r}`, { waitUntil: "networkidle2" });
      await ready(page);
      const v = await page.evaluate(() => window.__cspViolations);
      const hasCsp = !!resp.headers()["content-security-policy"];
      legit.push({ route: r, width: w, violations: v, hasCsp });
      if (w === 1440 && ["/", "/ventes", "/donnees-reelles", "/previsions"].includes(r)) {
        const charts = await page.evaluate(() => document.querySelectorAll("svg.recharts-surface").length);
        check(`Charts: ${r} renders charts under the policy`, charts > 0, `${charts} chart surfaces`);
      }
    }
  }
  const allV = legit.flatMap((l) => l.violations.map((v) => ({ ...v, route: l.route, width: l.width })));
  check("Policy: CSP header on every authenticated page", legit.every((l) => l.hasCsp));
  check("Legitimate use: zero CSP violations across 11 pages x 2 widths", allV.length === 0, `${allV.length} violations`);
  fs.writeFileSync(path.join(outDir, "legitimate_violations.json"), JSON.stringify(allV, null, 2));
  const byDir = {};
  for (const v of allV) byDir[v.directive] = (byDir[v.directive] || 0) + 1;
  if (allV.length) console.log("INFO  unexpected violations by directive:", JSON.stringify(byDir), "first:", JSON.stringify(allV.slice(0, 3)));

  // backend communication + decision workflow page interaction under the policy
  await page.setViewport({ width: 1440, height: 900 });
  const api = await page.evaluate(async () => (await fetch("/api/proxy/api/v1/decisions?limit=1")).status);
  check("Backend: same-origin BFF request allowed (200)", api === 200, String(api));
  const apiCsp = await page.evaluate(async () => (await fetch("/api/auth/session")).headers.get("content-security-policy"));
  check("API responses carry the locked-down JSON policy", (apiCsp || "").startsWith("default-src 'none'"), apiCsp || "absent");
  const err404 = await page.goto(`${BASE}/page-inexistante-csp`, { waitUntil: "networkidle2" });
  check("Error page (404) carries the enforced policy", err404.status() === 404 && !!err404.headers()["content-security-policy"], String(err404.status()));
  check("Console: no unexpected error during legitimate use", consoleErrors.filter((e) => !/404|Failed to load resource/.test(e)).length === 0, consoleErrors.slice(0, 2).join(" | "));

  // ---- phase 2: harmless negative payloads on a dedicated page
  const neg = await browser.newPage();
  await neg.evaluateOnNewDocument(VIOLATION_HOOK);
  const neg404 = [];
  neg.on("request", (q) => { if (q.url().startsWith(FOREIGN)) neg404.push(q.url()); });
  await neg.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  const out = await neg.evaluate(async (FOREIGN) => {
    const r = {};
    // Note: code evaluated through DevTools is exempt from CSP, so every payload below is executed BY THE PAGE
    // (element insertion, timer string, event handler, link activation), which is what CSP governs.
    const s = document.createElement("script"); s.textContent = "window.__inlineRan = true"; document.body.appendChild(s);
    const ex = document.createElement("script"); ex.src = `${FOREIGN}/x.js`; document.body.appendChild(ex);
    setTimeout("window.__timerStringRan = true", 0);
    const h = document.createElement("div"); h.innerHTML = '<img id="hx" src="/brand/stokora-symbol.png" onload="window.__handlerRan = true">'; document.body.appendChild(h);
    const a = document.createElement("a"); a.href = "javascript:window.__jsUrlRan = true"; document.body.appendChild(a); a.click();
    const img = document.createElement("img"); img.src = `${FOREIGN}/x.png`; document.body.appendChild(img);
    try { await fetch(`${FOREIGN}/data`); r.fetch = true; } catch { r.fetch = false; }
    const d = document.createElement("div"); d.innerHTML = `<span id="st" style="color: rgb(255, 0, 0); background-image: url(${FOREIGN}/css.png)">x</span>`; document.body.appendChild(d);
    r.styleAttr = getComputedStyle(document.getElementById("st")).color === "rgb(255, 0, 0)";
    const fr = document.createElement("iframe"); fr.srcdoc = "<p>x</p>"; document.body.appendChild(fr);
    const b = document.createElement("base"); b.href = FOREIGN; document.head.appendChild(b);
    r.baseApplied = document.baseURI.startsWith(FOREIGN);
    b.remove();
    await new Promise((res) => setTimeout(res, 1200));
    r.inline = !!window.__inlineRan; r.timer = !!window.__timerStringRan; r.handler = !!window.__handlerRan; r.jsUrl = !!window.__jsUrlRan;
    r.foreignLoaded = !!window.__foreignLoaded;
    return r;
  }, FOREIGN);
  check("Negative: injected inline script (no nonce) blocked", out.inline === false);
  check("Negative: foreign script not executed", out.foreignLoaded === false);
  check("Negative: string-to-code timer blocked (no unsafe-eval)", out.timer === false);
  check("Negative: inline event handler blocked (script-src-attr 'none')", out.handler === false);
  check("Negative: javascript: URL blocked", out.jsUrl === false);
  check("Negative: foreign fetch blocked by connect-src", out.fetch === false);
  check("Documented exception: inline style attribute applies (style-src-attr)", out.styleAttr === true);
  check("Negative: injected <base> to a foreign origin ignored", out.baseApplied === false);
  const negV = await neg.evaluate(() => window.__cspViolations);
  const dirs = [...new Set(negV.map((v) => v.directive))].sort();
  const want = ["base-uri", "connect-src", "img-src", "script-src-attr", "script-src-elem"]; // srcdoc is not a fetch: frame-src does not apply
  check("Negative: expected violations reported (" + want.join(", ") + ")", want.every((d) => dirs.includes(d)), dirs.join(","));
  check("Negative: CSS url() to a foreign origin blocked (img-src)", negV.some((v) => v.directive === "img-src" && /css\.png/.test(v.blocked)));
  check("Negative: no request reached the foreign origin", foreignHits === 0, `hits=${foreignHits}`);
  fs.writeFileSync(path.join(outDir, "negative_expected_violations.json"), JSON.stringify(negV, null, 2));

  // form-action: a form posting to a foreign origin must not navigate there
  await neg.evaluate((FOREIGN) => {
    const f = document.createElement("form"); f.method = "post"; f.action = `${FOREIGN}/steal`;
    document.body.appendChild(f); f.submit();
  }, FOREIGN);
  await sleep(1200);
  check("Negative: form submission to a foreign origin blocked (form-action)", !neg.url().startsWith(FOREIGN) && foreignHits === 0, neg.url());

  // frame-ancestors: another origin tries to frame the login page
  const fr = await browser.newPage();
  await fr.goto(`${FOREIGN}/frame`, { waitUntil: "networkidle2" });
  await sleep(800);
  const framed = fr.frames().find((f) => f !== fr.mainFrame());
  const framedOk = await framed?.evaluate(() => !!document.querySelector("#username")).catch(() => false);
  check("Negative: framing by another origin refused (frame-ancestors / X-Frame-Options)", !framedOk, framed ? framed.url() : "no frame");
} catch (e) {
  check("Unexpected error", false, String(e?.stack || e).slice(0, 300));
} finally {
  await browser.close();
  foreign.close();
  fs.writeFileSync(path.join(outDir, "csp_results.json"), JSON.stringify(results, null, 2));
  const pass = results.filter((r) => r.status === "PASS").length;
  console.log(`TOTAL ${results.length} PASS ${pass} FAIL ${results.length - pass}`);
  process.exitCode = pass === results.length ? 0 : 1;
}
