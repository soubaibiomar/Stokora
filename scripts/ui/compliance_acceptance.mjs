import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const chrome = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const origin = "http://127.0.0.1:18117";
const key = "STOKORA_DEMO_USERS_JSON=";
const users = JSON.parse(fs.readFileSync(process.argv[2], "utf8").split(/\r?\n/).find((line) => line.startsWith(key)).slice(key.length));

async function login(browser, username) {
  const context = await browser.createBrowserContext();
  const page = await context.newPage();
  await page.goto(origin + "/connexion", { waitUntil: "networkidle2" });
  await page.waitForSelector("#username");
  const user = users.find((entry) => entry.username === username);
  await page.locator("#username").fill(user.username);
  await page.locator("#password").fill(user.password);
  await page.locator("button[type=submit]").click();
  await page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 30000 });
  return page;
}

async function request(page, route, payload) {
  return page.evaluate(async (route, payload) => {
    const options = payload === undefined ? {} : {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "x-stokora-csrf": decodeURIComponent(document.cookie.match(/(?:^|; )stokora_csrf=([^;]*)/)?.[1] ?? ""),
      },
      body: JSON.stringify(payload),
    };
    const response = await fetch("/api/proxy/api/v1/" + route, options);
    const mime = response.headers.get("content-type") ?? "";
    return { status: response.status, mime, body: mime.includes("json") ? await response.json() : await response.text() };
  }, route, payload);
}

const browser = await puppeteer.launch({ executablePath: chrome, headless: true });
try {
  const page = await login(browser, "compliance_approver");
  console.log("Browser login accepted");
  const meta = await request(page, "forecasts/metadata");
  assert.equal(meta.status, 200, "forecast metadata");
  const day = meta.body.latest_complete_origins[0];
  assert.ok(day, "eligible forecast origin");
  const query = new URLSearchParams({ site_id: "SIM_SITE_1", forecast_origin: day, limit: "20" });
  const weekly = await request(page, "forecasts/weekly?" + query);
  assert.equal(weekly.status, 200, "weekly forecast");
  const products = weekly.body.items.slice(0, 4).map(({ product_id }) => ({
    product_id, unit_acquisition_cost: "20.00", currency: "MAD", available_inventory: 5,
    expected_receipts: 0, safety_stock_units: 10, lead_time_days: 2, moq_units: 5,
    order_multiple: 5, product_priority_tier: "A", is_eligible: true,
  }));
  assert.ok(products.length);
  const scenario = await request(page, "decisions/scenarios", {
    site_id: "SIM_SITE_1", forecast_origin: day, budget_cap: "50000.00",
    budget_allocation_key: "compliance-browser-" + Date.now(), currency: "MAD",
    decision_timestamp: day + "T06:00:00+00:00", max_forecast_age_days: 7, time_limit_s: 5, products,
  });
  assert.equal(scenario.status, 201, scenario.body?.error?.code);
  const optimized = await request(page, "decisions/optimize", { scenario_id: scenario.body.scenario_id });
  assert.equal(optimized.status, 201, optimized.body?.error?.code);
  console.log("Recommendation created through the live BFF");
  const id = optimized.body.decision_id;
  const line = optimized.body.result.recommendations.find((value) => value.recommended_order_qty > 0);
  assert.ok(line, "nonzero recommendation");
  await page.goto(origin + "/decisions?id=" + id);
  await page.locator("::-p-text(Modifier)").filter((el) => el.tagName === "BUTTON").click();
  await page.waitForSelector("[role=alertdialog] input[type=number]");
  const index = optimized.body.result.recommendations.indexOf(line);
  const quantityInput = `[role=alertdialog] fieldset label:nth-of-type(${index + 1}) input`;
  const submit = "[role=alertdialog] button[type=submit]";
  await page.locator(quantityInput).fill("0");
  await page.locator("#transition-reason").fill("Vérification isolée du scénario");
  await page.waitForSelector(submit + ":not(:disabled)", { timeout: 12000 });
  console.log("Modification dialog is ready");
  const result = page.waitForResponse((r) => r.url().endsWith("/" + id + "/modify") && r.request().method() === "POST");
  await page.locator(submit).click();
  const modification = await result;
  const modificationBody = await modification.json();
  assert.equal(modification.status(), 200, modificationBody?.error?.code ?? "browser modification");
  const submitted = JSON.parse(modification.request().postData());
  const conflict = await request(page, "decisions/" + id + "/modify", submitted);
  assert.equal(conflict.status, 409, "an already-committed modification cannot be repeated");
  await page.reload();
  const saved = await request(page, "decisions/" + id);
  assert.equal(saved.body.approval_status, "modified");
  const csv = await request(page, "exports/recommendations.csv?site_id=SIM_SITE_1");
  assert.equal(csv.status, 200);
  assert.match(csv.mime, /text\/csv/);
  assert.ok(csv.body.includes(id), "CSV contains the scoped decision");
  console.log("PASS browser modification persisted after reload, rejected stale replay, and appeared in the scoped CSV");

  for (const route of ["alerts?site_id=SIM_SITE_1", "kpis/stockout-episodes?site_id=SIM_SITE_1", "kpis/decisions?site_id=SIM_SITE_1"]) {
    const response = await request(page, route);
    assert.equal(response.status, 200, route);
  }
  await page.goto(origin + "/ruptures-surstocks");
  await page.waitForSelector("h1");
  assert.match(await page.$eval("h1", (element) => element.textContent), /Ruptures et surstocks/);
  console.log("PASS risk page and its authenticated alerts and KPI endpoints");

  const denied = await login(browser, "compliance_denied");
  const deniedRead = await request(denied, "decisions/" + id);
  assert.ok([403, 404].includes(deniedRead.status), "empty product scope cannot read the decision");
  const deniedWrite = await request(denied, "decisions/" + id + "/modify", {
    reason: "Refus attendu", expected_recommendation_digest: saved.body.recommendation_digest,
    expected_row_version: saved.body.row_version, lines: [{ product_id: line.product_id, quantity: 0 }],
  });
  assert.equal(deniedWrite.status, 403);
  console.log("PASS empty product scope cannot read the decision and analyst cannot modify it");
} finally {
  await browser.close();
}
