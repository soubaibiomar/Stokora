import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { createRequire } from "node:module";
import { setTimeout as delay } from "node:timers/promises";

const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = createRequire(import.meta.url)(path.join(npmRoot, "puppeteer-core"));
const chrome = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const base = "http://127.0.0.1:13080";
const password = process.env.STOKORA_GRAFANA_PASSWORD;
const headers = { Authorization: "Basic " + Buffer.from("admin:" + password).toString("base64") };
const dashboard = "/api/dashboards/uid/stokora-compliance";
const expected = JSON.parse(fs.readFileSync(path.join(process.env.STOKORA_AIRFLOW_EVIDENCE_DIR, "pipeline.json"), "utf8"));
const compose = process.argv.slice(2);

async function wait(description, query) {
  const deadline = Date.now() + 65000;
  while (Date.now() < deadline) {
    try {
      const value = await query();
      if (value !== undefined && value !== false) return value;
    } catch (error) {
      if (!(error instanceof TypeError)) throw error;
    }
    await delay(1250);
  }
  throw new Error("Timed out waiting for " + description);
}

async function sample(expression, expectedValue) {
  return wait(expression, async () => {
    const target = base + "/api/datasources/proxy/uid/stokora-compliance-prometheus/api/v1/query?" +
      new URLSearchParams({ query: expression });
    const response = await fetch(target, { headers });
    if (!response.ok) return undefined;
    const value = (await response.json()).data?.result?.[0]?.value?.[1];
    return value !== undefined && Math.abs(Number(value) - expectedValue) < 0.000001 ? Number(value) : undefined;
  });
}

await wait("Grafana readiness", async () => (await fetch(base + "/api/health")).ok);
assert.equal((await fetch(base + dashboard)).status, 401);
assert.equal((await fetch(base + "/api/datasources/proxy/uid/stokora-compliance-prometheus/api/v1/query?query=up")).status, 401);
const installed = await fetch(base + "/api/plugins", { headers });
assert.equal(installed.status, 200);
assert.ok(!(await installed.json()).some((plugin) => plugin.id === "tempo"));
const provisioned = await fetch(base + dashboard, { headers });
assert.equal(provisioned.status, 200);
const body = await provisioned.json();
assert.equal(body.meta.provisioned, true);
assert.equal(body.dashboard.panels.length, 7);

await sample('up{job="stokora_api"}', 1);
await sample("stokora_airflow_last_dag_success", 1);
await sample("stokora_airflow_training_seconds", expected.training_seconds);
await sample("stokora_airflow_model_validation_mae", expected.model_validation_mae);
await sample("stokora_airflow_baseline_validation_mae", expected.baseline_validation_mae);
execFileSync("docker", [...compose, "exec", "-T", "api", "python", "-c", `
from http.client import HTTPConnection
conn = HTTPConnection('127.0.0.1', 8000, timeout=10)
for path, status in [('/health/live', 200), ('/health/ready', 503), ('/missing-acceptance-route', 404)]:
    conn.request('GET', path)
    response = conn.getresponse()
    response.read()
    assert response.status == status, (path, response.status)
`], { stdio: "inherit" });
await sample("sum(stokora_api_errors_total)", 2);
await sample("sum(stokora_api_request_duration_seconds_count)", 3);

const browser = await puppeteer.launch({ executablePath: chrome, headless: true });
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1600, height: 1350 });
  await page.goto(base + "/d/stokora-compliance");
  await page.locator('input[name="user"]').fill("admin");
  await page.locator('input[name="password"]').fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForFunction(() => !location.pathname.includes("/login"));
  await page.goto(base + "/d/stokora-compliance");
  await page.waitForFunction(() => ["Disponibilité de l’API", "Durée de l’entraînement", "MAE sur validation"]
    .every((title) => document.body.innerText.includes(title)));
  const values = [expected.model_validation_mae, expected.baseline_validation_mae].map((value) => value.toFixed(2));
  try {
    await page.waitForFunction((samples) => samples.every((value) => document.body.innerText.replaceAll(",", ".").includes(value)),
      { timeout: 10000 }, values);
  } catch (error) {
    console.error(await page.evaluate(() => document.body.innerText));
    throw error;
  }
  await page.screenshot({ path: path.join(process.env.STOKORA_AIRFLOW_EVIDENCE_DIR, "grafana-dashboard.png"), fullPage: true });
  console.log("PASS authenticated browser dashboard renders with live MLlib and baseline data");

  execFileSync("docker", [...compose, "stop", "api"], { stdio: "inherit" });
  await sample('up{job="stokora_api"}', 0);
  const alert = 'max(ALERTS{alertname="StokoraApiDown",alertstate="firing"}) or vector(0)';
  await sample(alert, 1);
  execFileSync("docker", [...compose, "start", "api"], { stdio: "inherit" });
  await sample('up{job="stokora_api"}', 1);
  await sample(alert, 0);
  console.log("PASS Grafana query path observes outage, firing alert and recovery");
} finally {
  await browser.close();
}
