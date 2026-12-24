import { execFileSync } from "node:child_process";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const chrome = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const origin = process.env.STOKORA_ACCEPTANCE_ORIGIN || "http://127.0.0.1:18117";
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

const csvLines = (text) => text.trimEnd().split(/\r?\n/);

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

async function verifyDashboard(browser, page, oraclePath) {
  const oracle = JSON.parse(fs.readFileSync(oraclePath, "utf8"));
  const metrics = await request(page, "inventory/metrics?site_id=SIM_SITE_1&sort_by=period_month&sort_dir=desc");
  assert.equal(metrics.status, 200);
  assert.equal(metrics.body.snapshot_id, oracle.snapshot);
  assert.equal(metrics.body.is_simulated, true);
  const records = metrics.body.items;
  assert.ok(records.length);
  for (const record of records) {
    const expected = oracle.inventory[[record.site_id, record.product_id, record.period_month].join("/")];
    assert.equal(record.site_id, "SIM_SITE_1");
    for (const [field, value] of Object.entries(expected)) {
      if (value === null) assert.equal(record[field], null, field);
      else {
        const tolerance = field === "avg_inventory_value_at_cost" ? 0.01 : 0.0001;
        assert.notEqual(record[field], null, field);
        assert.ok(Math.abs(Number(record[field]) - value) <= tolerance, field);
      }
    }
  }
  await page.goto(origin + "/stocks");
  const record = records[0];
  const row = await page.waitForFunction((product) => Array.from(document.querySelectorAll("tbody tr"))
    .find((entry) => entry.querySelector("button")?.textContent === product), {}, record.product_id);
  const values = await row.evaluate((entry) => Object.fromEntries(Array.from(entry.querySelectorAll("[data-label]"),
    (cell) => [cell.dataset.label, cell.textContent])));
  const format = (value, digits) => new Intl.NumberFormat("fr-FR", {
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  }).format(value);
  const strip = (value) => value.replace(/\s/g, "");
  assert.equal(strip(values["Disponibilité"]), strip(format(record.availability_rate * 100, 1) + " %"));
  assert.equal(strip(values["Stock moyen au coût"]), strip(format(Number(record.avg_inventory_value_at_cost), 2) + " " + record.currency));
  if (record.inventory_turnover !== null) assert.equal(strip(values.Rotation), strip(format(record.inventory_turnover, 2) + "×"));
  await row.evaluate((entry) => entry.querySelector("button").click());
  await page.waitForFunction((expected) => document.body.innerText.replace(/\s/g, "").includes(expected),
    {}, strip(format(record.avg_coverage_days, 1) + " jours"));
  await page.goto(origin + "/ruptures-surstocks");
  const episode = await request(page, "kpis/stockout-episodes?site_id=SIM_SITE_1");
  assert.equal(episode.status, 200);
  assert.equal(episode.body.summary.cumulative_stockout_days, oracle.cumulative_stockout_days);
  await page.waitForFunction((expected) => Array.from(document.querySelectorAll("dt")).some(
    (term) => term.textContent === "Jours cumulés" && Number(term.nextElementSibling.textContent.replace(/\s/g, "")) === expected),
  {}, oracle.cumulative_stockout_days);
  const denied = await login(browser, "compliance_denied");
  const metadata = await request(denied, "metadata/filters");
  assert.equal(metadata.status, 200);
  assert.deepEqual(metadata.body.products, []);
  assert.deepEqual(metadata.body.sites, []);
  const csv = await request(denied, "exports/alerts.csv");
  assert.equal(csv.status, 200);
  assert.equal(csvLines(csv.body).length, 1);
  assert.equal((await request(page, "inventory/metrics?site_id=SIM_SITE_2")).status, 403);
  console.log("PASS Gold/API/browser inventory values and stockout duration; scoped metadata and alert export");
}

async function verifyForecastMetrics(page, oraclePath) {
  const oracle = JSON.parse(fs.readFileSync(oraclePath, "utf8"));
  const results = await request(page, "forecasts/models");
  assert.equal(results.status, 200, JSON.stringify(results.body).slice(0,240));
  assert.ok(oracle.model.mae > 0);
  assert.equal(oracle.model_metrics_have_tenant, false);
  assert.equal(results.body.items?.length, 1, JSON.stringify(results.body).slice(0,250));
  const score = results.body.items[0];
  for (const [key, value] of Object.entries(oracle.accuracy)) {
    if (typeof value === "number") assert.ok(Math.abs(score[key] - value) < 1e-7, key);
    else assert.equal(score[key], value);
  }
  assert.equal(results.body.observation_snapshot_id, oracle.snapshot);
  await page.goto(origin + "/previsions");
  await page.waitForFunction(() => document.body.innerText.includes("MAE de référence"), {timeout:60000});
  const body = await page.evaluate(() => document.body.innerText);
  for (const value of [score.split, score.mlflow_run_id, String(score.sample_count),
      ...[score.mae, score.baseline_mae, score.rmse].map(x => x.toFixed(4).replace(".", ",")),
      (score.wape * 100).toFixed(2).replace(".", ",")]) assert.ok(body.includes(value), value);
  console.log("PASS independent forecast comparison and browser", JSON.stringify(oracle.accuracy));
}

async function verifyAlertDownload(page) {
  await page.goto(origin + "/ruptures-surstocks");
  const site = 'select:has(option[value="SIM_SITE_1"])';
  await page.waitForSelector(site);
  await page.select(site, "SIM_SITE_1");
  const link = 'a[href*="exports/alerts.csv"][href*="site_id=SIM_SITE_1"]';
  await page.waitForSelector(link);
  const query = await page.$eval(link, a => a.search);
  assert.match(query, /alert_type=rupture_et_risque/);
  const {status, body} = await request(page, "alerts" + query + "&limit=200");
  assert.equal(status, 200);
  assert.ok(body.items.length > 0);
  assert.equal(body.items.length, body.pagination.total_count);
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "stokora-alerts-"));
  const client = await page.createCDPSession();
  await client.send("Page.setDownloadBehavior", {behavior:"allow", downloadPath:dir});
  await page.click(link);
  let file;
  for (let i=0; i<300 && !file; i++) {
    await new Promise(resolve => setTimeout(resolve, 100));
    file = fs.readdirSync(dir).find(name => /^stokora_alertes_.*\.csv$/.test(name));
  }
  assert.ok(file);
  const csv = path.join(dir, file);
  assert.ok(fs.readFileSync(csv).subarray(0,3).equals(Buffer.from([239,187,191])));
  const [header,...rows] = JSON.parse(execFileSync("docker", ["exec","-i",process.env.STOKORA_TEST_API || "stokora-targeted-api","python","-c",
    "import csv,json,sys,io;print(json.dumps(list(csv.reader(io.TextIOWrapper(sys.stdin.buffer,encoding='utf-8-sig',newline=''),delimiter=';'))))"],{input:fs.readFileSync(csv)}));
  assert.deepEqual(header, "site_id product_id category_id alert_type priority priority_label observed_date closing_inventory safety_stock_units coverage_days ongoing_stockout_days inventory_value_at_cost currency explanation data_quality_warnings dataset snapshot_id is_simulated".split(" "));
  assert.equal(rows.length, body.items.length);
  rows.forEach((row,i) => {
    const item = body.items[i];
    assert.equal(item.site_id,"SIM_SITE_1");
    const expected = {...item, data_quality_warnings:item.data_quality_warnings.join("|"),
      snapshot_id:body.snapshot_id,dataset:body.dataset,is_simulated:body.is_simulated};
    assert.equal(row.length,header.length);
    header.forEach((key,j) => {
      const value = expected[key];
      if (typeof value === "number") assert.ok(row[j] !== "" && Number(row[j]) === value,key);
      else assert.equal(row[j],String(value ?? ""),key);
    });
  });
  console.log("PASS downloaded CSV",rows.length,body.dataset,body.snapshot_id);
  fs.unlinkSync(csv);
  fs.rmdirSync(dir);
}

async function verifyRestricted(browser,page) {
  const meta = (await request(page,"forecasts/metadata")).body;
  assert.deepEqual(meta.available_sites,["SIM_SITE_1"]);
  assert.deepEqual(meta.mart_counts,{});
  assert.ok(!JSON.stringify(meta).includes("10.5988"));
  const denied = await login(browser,"compliance_denied");
  for (const route of ["forecasts/models","forecasts/daily","forecasts/weekly","forecasts/seasonal",
      "inventory/metrics","inventory/stockouts","inventory/overstock","inventory/trend","sales/seasonality",
      "sales/events","products/rankings","alerts","decisions","sales/summary","dashboard/overview",
      "forecasts/metadata","datasets/capabilities","exports/alerts.csv","exports/recommendations.csv"]) {
    const {status,body} = await request(denied,route);
    assert.equal(status,200,route);
    if (route.endsWith(".csv")) assert.equal(csvLines(body).length,1,route);
    else if (route === "sales/summary") {
      assert.equal(body.source_row_count,0);
      assert.deepEqual(body.top_products_by_revenue,[]);
    } else if (route === "dashboard/overview") assert.equal(body.total_sku_days,0);
    else if (route === "forecasts/metadata") assert.deepEqual(body.available_sites,[]);
    else if (route === "datasets/capabilities") assert.deepEqual(body.datasets,[]);
    else {
      assert.deepEqual(body.items,[],route);
      if (body.pagination || "total_count" in body) assert.equal((body.pagination ?? body).total_count,0);
    }
    console.log("PASS empty product scope",route);
  }
  assert.equal((await request(page,"forecasts/daily?site_id=SIM_SITE_2")).status,403);
  assert.equal((await request(denied,"forecasts/daily?product_id=P1")).status,403);
}

async function verifyRevocation(browser,page,policy) {
  assert.equal(new URL(origin).hostname,"127.0.0.1");
  const grants = JSON.parse(fs.readFileSync(policy,"utf8"));
  const grant = grants.SIM_A.compliance_approver;
  const write = enabled => {
    grant.enabled = enabled;
    fs.writeFileSync(policy+".tmp",JSON.stringify(grants),{flag:"wx"});
    fs.renameSync(policy+".tmp",policy);
  };
  assert.equal((await request(page,"forecasts/models")).status,200);
  grant.revoked_through = Math.floor(Date.now()/1000);
  write(false);
  try {
    for (const route of ["forecasts/models","metadata/filters","exports/alerts.csv","forecasts/models"])
      assert.equal((await request(page,route)).status,403,route);
  } finally { write(true); }
  assert.equal((await request(page,"forecasts/models")).status,403);
  await new Promise(resolve => setTimeout(resolve,1500));
  const fresh = await login(browser,"compliance_approver");
  assert.equal((await request(fresh,"forecasts/models")).body.items.length,1);
  console.log("PASS revocation, repeated denial, restoration requires fresh login");
}

async function verifyDecisionFlow(browser, page) {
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
}

const browser = await puppeteer.launch({ executablePath: chrome, headless: true });
try {
  const page = await login(browser, "compliance_approver");
  if (process.argv[4] === "forecast") {
    await verifyForecastMetrics(page, process.argv[3]);
    await verifyAlertDownload(page);
    await verifyRestricted(browser,page);
    if (process.argv[5]) await verifyRevocation(browser,page,process.argv[5]);
  } else if (process.argv[3]) {
    await verifyDashboard(browser, page, process.argv[3]);
  } else {
    await verifyDecisionFlow(browser, page);
  }
} finally {
  await browser.close();
}
