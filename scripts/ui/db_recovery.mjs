/**
 * STOKORA — decision-store database recovery, browser-driven (real stack: web BFF -> API -> PostgreSQL, no mocks).
 *
 * Complements decision_workflow.mjs (single outage/recovery) with the connection-pool scenarios of the 84e74cb fix:
 * healthy concurrent burst, stale pooled connections after a PostgreSQL restart (first requests must not answer 500 and
 * the service must reconnect by itself), concurrent requests during the outage (503 only), concurrent requests while
 * the database comes back (503 then 200, never 500), and no leaked connections (server-side count of the API role's
 * sessions stays bounded by the pool size after repeated bursts). Requests are issued from an authenticated browser
 * page through the BFF, as the application does. Credentials come from the ephemeral env file and are NEVER printed;
 * the database password reaches psql only through the docker exec environment. Disposable stack only.
 *
 * The script stops and restarts the database container it is given, so STOKORA_DB_CONTAINER has no default.
 * STOKORA_CONTAINER_PREFIX (default "stokora-") is the only accepted name prefix; the API container defaults to the
 * "-api" container of the same project.
 *
 * Usage: STOKORA_DB_CONTAINER=stokora-qa-postgres node scripts/ui/db_recovery.mjs <outDir>
 */
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { execFileSync } from "node:child_process";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const npmRoot = process.env.NPM_GLOBAL_ROOT || path.join(os.homedir(), "AppData", "Roaming", "npm", "node_modules");
const puppeteer = require(path.join(npmRoot, "puppeteer-core"));
const BASE = process.env.STOKORA_UI_BASE || "http://127.0.0.1:3014";
const DB = process.env.STOKORA_DB_CONTAINER;
const PREFIX = process.env.STOKORA_CONTAINER_PREFIX || "stokora-";
const API = process.env.STOKORA_API_CONTAINER || DB?.replace(/postgres$/, "api");
const POOL = Number(process.env.STOKORA_DECISION_DB_POOL_SIZE || 8);
const CHROME = process.env.CHROME_PATH || path.join(os.homedir(), "AppData", "Local", "ms-playwright", "chromium-1243", "chrome-win64", "chrome.exe");
const outDir = process.argv[2];
if (!outDir || !DB || !DB.startsWith(PREFIX)) throw new Error(`usage: STOKORA_DB_CONTAINER=${PREFIX}... node db_recovery.mjs <outDir>`);
fs.mkdirSync(outDir, { recursive: true });

const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, status: ok ? "PASS" : "FAIL", detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const envFile = process.env.STOKORA_UI_ENV_FILE || path.join(os.tmpdir(), "stokora-step12-demo.env");
const envLine = (k) => fs.readFileSync(envFile, "utf8").split(/\r?\n/).find((l) => l.startsWith(k + "="))?.slice(k.length + 1);
const users = JSON.parse(envLine("STOKORA_DEMO_USERS_JSON"));
const U = (n) => users.find((u) => u.username === n);
const docker = (args, env) => execFileSync("docker", args, { encoding: "utf8", env: { ...process.env, MSYS_NO_PATHCONV: "1", ...(env || {}) } }).trim();
const health = (c) => docker(["inspect", "-f", "{{.State.Health.Status}}", c]);

/** Sessions of the API role opened over TCP (the API), excluding this psql session (unix socket). */
function apiSessions() {
  const out = docker(["exec", "-e", "PGPASSWORD", DB, "/usr/pgsql-16/bin/psql", "-h", "/tmp", "-U", "stokora_api_user", "-d", "stokora_step09", "-Atc",
    "select count(*) from pg_stat_activity where usename = current_user and client_addr is not null and pid <> pg_backend_pid()"],
    { PGPASSWORD: envLine("STOKORA_DEMO_DB_API_PW") });
  return Number(out);
}
const tally = (statuses) => statuses.reduce((m, s) => ((m[s] = (m[s] || 0) + 1), m), {});

async function login(page, user) {
  await page.goto(`${BASE}/connexion`, { waitUntil: "networkidle2" });
  await page.waitForSelector("#username");
  await page.type("#username", user.username);
  await page.type("#password", user.password);
  await Promise.all([page.waitForFunction(() => location.pathname !== "/connexion", { timeout: 25000 }), page.click("button[type=submit]")]);
}
/** n concurrent GETs of the decision queue through the BFF; returns the HTTP statuses and the error codes. */
const burst = (page, n) => page.evaluate(async (k) => {
  const one = async () => {
    const r = await fetch("/api/proxy/api/v1/decisions?limit=50", { credentials: "same-origin" });
    let code = null;
    try { const j = await r.json(); code = j?.error?.code ?? null; } catch {}
    return { s: r.status, code };
  };
  return Promise.all(Array.from({ length: k }, one));
}, n);

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--no-sandbox"] });
const timeline = [];
try {
  const ctx = await browser.createBrowserContext();
  const page = await ctx.newPage();
  await login(page, U("approver_a"));

  // 1. healthy: concurrent burst larger than the pool, all served, sessions bounded by the pool size
  let r = await burst(page, 24);
  timeline.push({ phase: "healthy", statuses: tally(r.map((x) => x.s)) });
  check("Healthy: 24 concurrent requests all answer 200", r.every((x) => x.s === 200), JSON.stringify(tally(r.map((x) => x.s))));
  const s0 = apiSessions();
  check(`Healthy: API sessions bounded by the pool (${POOL})`, s0 >= 1 && s0 <= POOL, `sessions=${s0}`);

  // 2. stale pool: restart PostgreSQL behind the warm pool; requests after restart must reconnect, never 500
  docker(["restart", "-t", "10", DB]);
  for (let i = 0; i < 60 && health(DB) !== "healthy"; i++) await sleep(1000);
  check("Stale pool: database healthy again after restart", health(DB) === "healthy");
  r = await burst(page, 12);
  const stale1 = tally(r.map((x) => x.s));
  timeline.push({ phase: "after_restart_first_burst", statuses: stale1, codes: tally(r.map((x) => x.code ?? "-")) });
  check("Stale pool: first burst after restart has no HTTP 500", !r.some((x) => x.s >= 500 && x.s !== 503), JSON.stringify(stale1));
  let recovered = false;
  for (let i = 0; i < 10 && !recovered; i++) {
    r = await burst(page, 12);
    recovered = r.every((x) => x.s === 200);
    if (!recovered) await sleep(1000);
  }
  check("Stale pool: service reconnects by itself (12 concurrent 200 without API restart)", recovered, JSON.stringify(tally(r.map((x) => x.s))));
  check("Stale pool: API container was not restarted", docker(["inspect", "-f", "{{.RestartCount}}", API]) === "0");

  // 3. outage: concurrent requests answer 503 decision_store_unreachable, never 500
  docker(["stop", "-t", "10", DB]);
  r = await burst(page, 16);
  timeline.push({ phase: "outage", statuses: tally(r.map((x) => x.s)), codes: tally(r.map((x) => x.code ?? "-")) });
  check("Outage: 16 concurrent requests all answer 503", r.every((x) => x.s === 503), JSON.stringify(tally(r.map((x) => x.s))));
  check("Outage: error code decision_store_unreachable (or pool busy), no internal error",
    r.every((x) => ["decision_store_unreachable", "db_pool_exhausted"].includes(x.code)), JSON.stringify(tally(r.map((x) => x.code ?? "-"))));

  // 4. recovery under load: keep bursting while the database starts; only 503 then 200, never 500
  // requests start BEFORE the database process is started, so the window really covers its startup
  const during = [];
  let firstOk = null;
  const t0 = Date.now();
  const starting = new Promise((res) => setTimeout(() => { docker(["start", DB]); res(Date.now() - t0); }, 1500));
  for (let i = 0; i < 60; i++) {
    r = await burst(page, 8);
    during.push(...r.map((x) => x.s));
    if (r.every((x) => x.s === 200)) { firstOk = Date.now() - t0; break; }
    await sleep(750);
  }
  const startedAt = await starting;
  timeline.push({ phase: "recovery_under_load", statuses: tally(during), db_start_issued_ms: startedAt, first_full_200_ms: firstOk });
  check("Recovery under load: requests overlapped the outage and the restart (503 observed before 200)", during.includes(503) && firstOk > startedAt,
    `start_ms=${startedAt} first_full_200_ms=${firstOk}`);
  check("Recovery under load: only 503 or 200 while the database comes back (no 500)", during.every((x) => x === 200 || x === 503), JSON.stringify(tally(during)));
  check("Recovery under load: all requests 200 once the database is back", firstOk !== null, `first_full_200_ms=${firstOk}`);

  // 5. no leaked connections: repeated bursts after recovery keep the API sessions bounded and stable
  const counts = [];
  for (let i = 0; i < 5; i++) {
    r = await burst(page, 24);
    if (!r.every((x) => x.s === 200)) check(`Post-recovery burst ${i + 1}: all 200`, false, JSON.stringify(tally(r.map((x) => x.s))));
    await sleep(300);
    counts.push(apiSessions());
  }
  timeline.push({ phase: "post_recovery_sessions", counts });
  check(`No leak: API sessions after 5×24 requests stay ≤ pool (${POOL})`, counts.every((c) => c <= POOL), JSON.stringify(counts));
  check("No leak: session count does not grow across bursts", counts[counts.length - 1] <= Math.max(...counts.slice(0, 2)), JSON.stringify(counts));
  await page.goto(`${BASE}/decisions`, { waitUntil: "load" });
  await page.waitForFunction(() => document.body.innerText.includes("File de décisions"), { timeout: 25000 });
  check("Decisions page renders after the recovery scenarios", true);
  await page.screenshot({ path: path.join(outDir, "db_recovery_final.png"), fullPage: true });
  await ctx.close();
} catch (e) {
  check("Unexpected error", false, String(e?.message || e));
} finally {
  await browser.close();
  if (health(DB) !== "healthy") { try { docker(["start", DB]); } catch {} }
}
const summary = { total: results.length, pass: results.filter((x) => x.status === "PASS").length, fail: results.filter((x) => x.status === "FAIL").length };
fs.writeFileSync(path.join(outDir, "db_recovery_results.json"), JSON.stringify({ capturedAt: new Date().toISOString(), summary, timeline, results }, null, 2));
console.log(`TOTAL ${summary.total} PASS ${summary.pass} FAIL ${summary.fail}`);
process.exit(summary.fail ? 1 : 0);
