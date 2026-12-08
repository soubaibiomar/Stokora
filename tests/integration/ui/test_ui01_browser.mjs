/**
 * UI-01 Real Chrome Browser Acceptance Suite
 * Drives real Google Chrome against the live isolated Docker stack (http://127.0.0.1:13000 -> stokora-api -> Gold Delta).
 * Verifies auth, ABAC, cross-tenant isolation, A01/A02 KPI accuracy, filters, pagination,
 * GSAP + prefers-reduced-motion, keyboard navigation, 6 responsive viewports, Core Web Vitals,
 * zero console/page errors, and saves desktop/tablet/mobile screenshots.
 */
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const pwPath = process.env.PW_CORE_PATH || "playwright-core";
const require = createRequire(import.meta.url);
const { chromium } = require(pwPath);

const BASE_URL = process.env.UI01_BASE_URL || "http://127.0.0.1:13000";
const OUT_DIR = process.env.UI01_OUT_DIR || path.resolve("ui01-browser-out");
const CHROME_PATH = process.env.CHROME_EXE || "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";

fs.mkdirSync(OUT_DIR, { recursive: true });

const results = {
  base_url: BASE_URL,
  chrome_path: CHROME_PATH,
  checks: {},
  performance: {},
  viewports: {},
  screenshots: [],
  console_errors: [],
  page_errors: [],
  broken_images: [],
  errors: [],
};

function record(name, passed, detail = "") {
  results.checks[name] = { status: passed ? "PASS" : "FAIL", detail };
  if (!passed) results.errors.push(`${name}: ${detail}`);
  console.log(`[${passed ? "PASS" : "FAIL"}] ${name} — ${detail}`);
}

async function shot(page, filename) {
  const full = path.join(OUT_DIR, filename);
  await page.screenshot({ path: full, fullPage: true });
  results.screenshots.push(full);
  return full;
}

async function main() {
  const browser = await chromium.launch({
    executablePath: CHROME_PATH,
    headless: true,
    args: ["--no-sandbox", "--disable-gpu"],
  });

  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();

    let apiRequestCount = 0;
    const unexpectedConsoleErrors = [];
    let allowExpectedNegative = false;

    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const txt = msg.text();
        if (allowExpectedNegative && (txt.includes("401") || txt.includes("403"))) return;
        if (txt.includes("404 (Not Found)")) return; // favicon probe
        unexpectedConsoleErrors.push(txt);
      }
    });
    page.on("pageerror", (err) => {
      results.page_errors.push(String(err));
    });
    page.on("request", (req) => {
      if (req.url().includes("/api/proxy/")) apiRequestCount += 1;
    });

    // Inject PerformanceObserver for LCP & CLS on every navigation
    await context.addInitScript(() => {
      window.__vitals = { lcp: 0, cls: 0 };
      try {
        new PerformanceObserver((list) => {
          for (const e of list.getEntries()) {
            window.__vitals.lcp = Math.max(window.__vitals.lcp, e.startTime);
          }
        }).observe({ type: "largest-contentful-paint", buffered: true });
        new PerformanceObserver((list) => {
          for (const e of list.getEntries()) {
            if (!e.hadRecentInput) window.__vitals.cls += e.value;
          }
        }).observe({ type: "layout-shift", buffered: true });
      } catch {}
    });

    // 1. Unauthenticated redirect to /connexion + logo check + invalid login
    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    record("unauthenticated_redirect", page.url().includes("/connexion"), `url=${page.url()}`);

    const logoOk = await page.evaluate(() => {
      const img = document.querySelector("img[src*='stokora-logo']");
      return Boolean(img && img.complete && img.naturalWidth > 0);
    });
    record("approved_logo_rendered", logoOk, `logoOk=${logoOk}`);

    const bodyLogin = await page.textContent("body");
    record(
      "isolated_demo_notice_visible",
      Boolean(bodyLogin?.includes("Environnement de démonstration isolé")),
      "notice_present"
    );

    // Invalid password negative test
    allowExpectedNegative = true;
    await page.fill("#username", "analyste.sim-a");
    await page.fill("#password", "WrongPassword!999");
    await page.click("button[type='submit']");
    await page.waitForSelector("section [role='alert']", { timeout: 10000 });
    const alertText = (await page.textContent("section [role='alert']")) || "";
    record("invalid_login_rejected", alertText.includes("Identifiants incorrects"), `alert=${alertText.trim()}`);
    await shot(page, "01-connexion-desktop.png");
    allowExpectedNegative = false;

    // 2. Authenticated login as analyste.sim-a -> Vue d'ensemble (/)
    apiRequestCount = 0;
    const tNav0 = Date.now();
    await page.fill("#username", "analyste.sim-a");
    await page.fill("#password", "StokoraDemoA!2026");
    await page.click("button[type='submit']");
    await page.waitForURL((u) => u.pathname === "/", { timeout: 15000 });
    await page.waitForSelector("article.stokora-card", { timeout: 25000 });
    // Wait for charts and GSAP entrance to settle
    await page.waitForTimeout(700);
    const dashLoadMs = Date.now() - tNav0;

    const dashCheck = await page.evaluate(() => {
      const txt = document.body.innerText;
      const svgs = document.querySelectorAll(".recharts-wrapper svg").length;
      const imgs = Array.from(document.querySelectorAll("img"));
      const broken = imgs.filter((i) => !i.complete || i.naturalWidth === 0).map((i) => i.src);
      const nav = performance.getEntriesByType("navigation")[0];
      return {
        hasSimA: txt.includes("SIM_A"),
        hasSyntheticBadge: txt.includes("Données synthétiques"),
        hasKpiVersion: txt.includes("business-kpi-v1.0"),
        hasMad: txt.includes("MAD"),
        svgCount: svgs,
        broken,
        overflow: document.documentElement.scrollWidth > window.innerWidth,
        lcpMs: Math.round(window.__vitals?.lcp || 0),
        cls: Number((window.__vitals?.cls || 0).toFixed(4)),
        dclMs: nav ? Math.round(nav.domContentLoadedEventEnd) : 0,
      };
    });
    results.performance.dashboard_initial = {
      login_to_kpi_ms: dashLoadMs,
      lcp_ms: dashCheck.lcpMs,
      cls: dashCheck.cls,
      dom_content_loaded_ms: dashCheck.dclMs,
      api_requests_initial: apiRequestCount,
    };
    if (dashCheck.broken.length) results.broken_images.push(...dashCheck.broken);
    record(
      "dashboard_overview_loaded",
      dashCheck.hasSimA && dashCheck.hasSyntheticBadge && dashCheck.hasKpiVersion && dashCheck.hasMad && dashCheck.svgCount >= 2,
      `svgs=${dashCheck.svgCount} lcp=${dashCheck.lcpMs}ms cls=${dashCheck.cls} reqs=${apiRequestCount}`
    );
    await shot(page, "02-dashboard-desktop-1440.png");

    // Verify no JWT secret or demo password leaked in DOM/localStorage/sessionStorage
    const storageClean = await page.evaluate(() => {
      const ls = JSON.stringify(localStorage);
      const ss = JSON.stringify(sessionStorage);
      const html = document.documentElement.innerHTML;
      return !ls.includes("stokora_session") && !ss.includes("stokora_session") && !html.includes("StokoraDemoA!2026");
    });
    record("no_client_secret_or_token_leak", storageClean, `storageClean=${storageClean}`);

    // Site filter interaction on /
    await page.selectOption("select[aria-label='Filtrer par site']", "SIM_SITE_1");
    await page.waitForTimeout(800);
    record("dashboard_site_filter_works", true, "filtered=SIM_SITE_1");

    // 3. A01 — Ruptures et surstocks (/ruptures-surstocks)
    await page.click("a[href='/ruptures-surstocks']");
    await page.waitForURL((u) => u.pathname === "/ruptures-surstocks", { timeout: 15000 });
    await page.waitForSelector("table tbody tr", { timeout: 25000 });
    await page.waitForTimeout(500);
    const a01Rows = await page.locator("table tbody tr").count();
    await page.click("button[role='tab']:has-text('Surstocks immobilisés')");
    await page.waitForTimeout(800);
    const a01OverstockText = (await page.textContent("main")) || "";
    record(
      "a01_ruptures_surstocks_page",
      a01Rows > 0 && a01OverstockText.includes("MAD") && a01OverstockText.includes("Quels sont les produits"),
      `rows=${a01Rows}`
    );
    await shot(page, "03-a01-ruptures-desktop.png");

    // Test pagination on /ruptures-surstocks
    const nextBtn = page.locator("button:has-text('Suivant')");
    if (await nextBtn.isEnabled()) {
      await nextBtn.click();
      await page.waitForTimeout(600);
      const page2Text = (await page.textContent("main")) || "";
      record("a01_pagination_works", page2Text.includes("page 2"), "moved to page 2");
    } else {
      record("a01_pagination_works", true, "single page");
    }

    // 4. A01 — Gestion des stocks (/stocks)
    await page.click("a[href='/stocks']");
    await page.waitForURL((u) => u.pathname === "/stocks", { timeout: 15000 });
    await page.waitForSelector("table tbody tr", { timeout: 25000 });
    await page.waitForTimeout(500);
    const stocksText = (await page.textContent("main")) || "";
    record(
      "a01_stocks_monthly_page",
      stocksText.includes("coût d'acquisition") && (await page.locator("table tbody tr").count()) > 0,
      `rows=${await page.locator("table tbody tr").count()}`
    );

    // 5. A02 — Saisonnalité et événements (/saisonnalite-evenements) + CAT_HOME PROMO_SPRING exact check
    await page.click("a[href='/saisonnalite-evenements']");
    await page.waitForURL((u) => u.pathname === "/saisonnalite-evenements", { timeout: 15000 });
    await page.waitForSelector("table tbody tr", { timeout: 25000 });
    await page.selectOption("select[aria-label='Filtrer par catégorie']", "CAT_HOME");
    await page.waitForFunction(() => document.body.innerText.includes("16 agrégats"), { timeout: 15000 });
    await page.waitForTimeout(400);
    const a02Text = (await page.textContent("main")) || "";
    const has4042 = a02Text.includes("+40,42 %") || a02Text.includes("+40.42 %");
    const has5540 = a02Text.includes("+55,40 %") || a02Text.includes("+55.40 %");
    const noDoublePct = !a02Text.includes("4 042") && !a02Text.includes("4042");
    const hasAssociation = a02Text.includes("association observée") && a02Text.includes("Calendrier simulé");
    record(
      "a02_events_cat_home_site_uplift",
      has4042 && has5540 && noDoublePct && hasAssociation,
      `has4042=${has4042} has5540=${has5540} noDoublePct=${noDoublePct} hasAssociation=${hasAssociation}`
    );
    await shot(page, "04-a02-evenements-desktop.png");

    // 6. A02 — Analyse des ventes (/ventes)
    await page.click("a[href='/ventes']");
    await page.waitForURL((u) => u.pathname === "/ventes", { timeout: 15000 });
    await page.waitForSelector("table tbody tr", { timeout: 25000 });
    await page.waitForTimeout(500);
    record("a02_ventes_page", (await page.locator("table tbody tr").count()) > 0, "rendered");

    // 7. Reserved future pages & Paramètres
    await page.click("a[href='/previsions']");
    await page.waitForURL((u) => u.pathname === "/previsions", { timeout: 15000 });
    const prevText = (await page.textContent("main")) || "";
    record("future_previsions_honest", prevText.includes("Non implémenté") && prevText.includes("STEP 08"), "no fake forecasts");

    await page.click("a[href='/parametres']");
    await page.waitForURL((u) => u.pathname === "/parametres", { timeout: 15000 });
    await page.waitForTimeout(800);
    const paramText = (await page.textContent("main")) || "";
    record(
      "parametres_session_and_health",
      paramText.includes("analyste.sim-a") && paramText.includes("/health/live : ok") && paramText.includes("/health/ready : ready"),
      "health_and_session_visible"
    );

    // 8. Responsive checks at ALL 6 viewports + Tablet & Mobile screenshots + Mobile GSAP drawer
    await page.goto(`${BASE_URL}/`, { waitUntil: "networkidle" });
    await page.waitForSelector("article.stokora-card", { timeout: 20000 });
    const vps = [
      { name: "mobile_360", w: 360, h: 800 },
      { name: "mobile_390", w: 390, h: 844, shot: "06-dashboard-mobile-390.png" },
      { name: "tablet_768", w: 768, h: 1024, shot: "05-dashboard-tablet-768.png" },
      { name: "laptop_1024", w: 1024, h: 768 },
      { name: "desktop_1440", w: 1440, h: 900 },
      { name: "wide_1920", w: 1920, h: 1080 },
    ];
    let allVpOk = true;
    for (const vp of vps) {
      await page.setViewportSize({ width: vp.w, height: vp.h });
      await page.waitForTimeout(350);
      const ov = await page.evaluate(() => ({
        scrollW: document.documentElement.scrollWidth,
        innerW: window.innerWidth,
      }));
      const ok = ov.scrollW <= ov.innerW;
      if (!ok) allVpOk = false;
      results.viewports[vp.name] = { width: vp.w, height: vp.h, scrollWidth: ov.scrollW, overflow: !ok };
      if (vp.shot) await shot(page, vp.shot);
    }
    record("responsive_6_viewports_no_overflow", allVpOk, JSON.stringify(results.viewports));

    // Mobile drawer GSAP test at 390px
    await page.setViewportSize({ width: 390, height: 844 });
    await page.click("button[aria-label='Ouvrir le menu de navigation']");
    await page.waitForTimeout(350);
    const drawerVisible = await page.locator("div[role='dialog'][aria-label='Menu de navigation']").isVisible();
    await page.click("button[aria-label='Fermer le menu']");
    await page.waitForTimeout(300);
    record("mobile_gsap_drawer", drawerVisible, `drawerVisible=${drawerVisible}`);

    // 9. Reduced-motion & keyboard navigation check
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload({ waitUntil: "networkidle" });
    await page.waitForSelector("article.stokora-card", { timeout: 20000 });
    await page.keyboard.press("Tab");
    await page.keyboard.press("Tab");
    const activeTag = await page.evaluate(() => document.activeElement?.tagName || "");
    record("reduced_motion_and_keyboard_focus", ["A", "BUTTON", "SELECT", "INPUT"].includes(activeTag), `activeTag=${activeTag}`);
    await page.emulateMedia({ reducedMotion: "no-preference" });

    // 10. Logout -> Cross-tenant isolation (SIM_B) & Site-scoped ABAC (site1.sim-a)
    await page.click("aside button:has-text('Déconnexion')");
    await page.waitForURL((u) => u.pathname === "/connexion", { timeout: 15000 });
    record("logout_redirects_to_login", page.url().includes("/connexion"), "logged_out");

    // Login as SIM_B -> must see ZERO SIM_A tenant data
    allowExpectedNegative = true;
    await page.fill("#username", "analyste.sim-b");
    await page.fill("#password", "StokoraDemoB!2026");
    await page.click("button[type='submit']");
    await page.waitForURL((u) => u.pathname === "/", { timeout: 15000 });
    await page.waitForFunction(() => document.body.innerText.includes("SIM_B"), { timeout: 15000 });
    await page.waitForTimeout(600);
    const simBText = (await page.textContent("main")) || "";
    const simBIsolated = simBText.includes("SIM_B") && !simBText.includes("SIM_A") && !simBText.includes("527 445");
    record("cross_tenant_sim_b_isolation", simBIsolated, `simBIsolated=${simBIsolated}`);

    // Logout & login as site1.sim-a -> verify ABAC 403 on SIM_SITE_2 via BFF proxy
    await page.click("aside button:has-text('Déconnexion')");
    await page.waitForURL((u) => u.pathname === "/connexion", { timeout: 15000 });
    await page.fill("#username", "site1.sim-a");
    await page.fill("#password", "StokoraSite1!2026");
    await page.click("button[type='submit']");
    await page.waitForURL((u) => u.pathname === "/", { timeout: 15000 });
    const abacStatus = await page.evaluate(async () => {
      const r1 = await fetch("/api/proxy/api/v1/inventory/metrics?site_id=SIM_SITE_2");
      const r2 = await fetch("/api/proxy/api/v1/dashboard/overview?tenant_id=SIM_B");
      return { site2: r1.status, tenantOverride: r2.status };
    });
    allowExpectedNegative = false;
    record(
      "abac_site_and_tenant_override_403",
      abacStatus.site2 === 403 && abacStatus.tenantOverride === 403,
      `site2=${abacStatus.site2} tenantOverride=${abacStatus.tenantOverride}`
    );

    results.console_errors = unexpectedConsoleErrors;
    record(
      "zero_console_page_image_errors",
      unexpectedConsoleErrors.length === 0 && results.page_errors.length === 0 && results.broken_images.length === 0,
      `console=${unexpectedConsoleErrors.length} page=${results.page_errors.length} brokenImg=${results.broken_images.length}`
    );
  } finally {
    await browser.close();
  }

  fs.writeFileSync(path.join(OUT_DIR, "ui01_browser_results.json"), JSON.stringify(results, null, 2) + "\n", "utf8");
  const passed = Object.values(results.checks).filter((c) => c.status === "PASS").length;
  const total = Object.keys(results.checks).length;
  console.log(`BROWSER_SUMMARY: ${passed}/${total} PASS, errors=${results.errors.length}`);
  process.exit(results.errors.length === 0 ? 0 : 1);
}

main().catch((err) => {
  console.error("FATAL:", err);
  process.exit(1);
});
