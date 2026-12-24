// Unit tests of the telemetry status mapping and of the CSV truncation header, through the real route handlers.
// Run: node --test services/web/tests/telemetry-export.test.ts (Node >= 22.18, type stripping)
import { afterEach, test } from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import { registerHooks } from "node:module";
import { fetchCsvExport, truncationWarning } from "../src/lib/export.ts";
import { derivePipelineState, describeDatabase, describeDegraded, parseComponents } from "../src/lib/telemetry.ts";

registerHooks({
  resolve(specifier, context, next) {
    if (specifier.startsWith("@/")) return next(new URL(`../src/${specifier.slice(2)}.ts`, import.meta.url).href, context);
    return next(specifier === "next/server" ? "next/server.js" : specifier, context);
  },
});
const SECRET = crypto.randomBytes(32).toString("hex");
process.env.STOKORA_API_INTERNAL_URL = "http://api.test:8000";
process.env.STOKORA_API_JWT_SECRET = SECRET;
const { NextRequest } = await import("next/server");
const telemetry = await import("../src/app/api/telemetry/status/route.ts");
const proxy = await import("../src/app/api/proxy/[...path]/route.ts");
const { SESSION_COOKIE } = await import("../src/lib/server-auth.ts");

const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });

const live = () => Response.json({ status: "ok" });
const up = { snapshot: "ready", database: "ready" };
const dbDown = { snapshot: "ready", database: "unreachable" };
const notReady = (components: object) => Response.json({ error: { code: "not_ready", message: "x", components } }, { status: 503 });

async function telemetryStatus(ready: () => Response | Promise<Response>, liveness: () => Response | Promise<Response> = live) {
  globalThis.fetch = (async (url: string) => (String(url).endsWith("/health/live") ? liveness() : ready())) as typeof fetch;
  return (await telemetry.GET()).json();
}

test("telemetry: ready only when the API reports both the snapshot and the database ready", async () => {
  const s = await telemetryStatus(() => Response.json({ status: "ready", components: up }));
  assert.equal(s.pipelineState, "ready");
  assert.deepEqual(s.components, up);
  assert.match(s.projection.note, /PostgreSQL joint/);
});

test("telemetry: PostgreSQL stopped with the API up is degraded, database offline, snapshot still ready", async () => {
  const s = await telemetryStatus(() => notReady(dbDown));
  assert.equal(s.apiLive.reachable, true);
  assert.equal(s.pipelineState, "degraded");
  assert.deepEqual(s.components, dbDown);
  assert.match(s.projection.note, /PostgreSQL hors ligne/);
  assert.deepEqual(describeDatabase(s.components.database), { status: "offline", label: "Base hors ligne" });
  assert.equal(describeDegraded(s.components), "API vivante · PostgreSQL hors ligne");
});

test("telemetry: a 200 without a confirmed database is never ready", async () => {
  const old = await telemetryStatus(() => Response.json({ status: "ready", snapshot_ready: true }));
  assert.equal(old.pipelineState, "degraded");
  assert.deepEqual(old.components, { snapshot: "unknown", database: "unknown" });
  const none = await telemetryStatus(() => Response.json({ status: "ready", components: { snapshot: "ready", database: "not_configured" } }));
  assert.equal(none.pipelineState, "degraded");
  assert.deepEqual(describeDatabase("not_configured"), { status: "offline", label: "Base non configurée" });
  assert.equal(describeDatabase("unknown").status, "offline");
});

test("telemetry: API down is offline and nothing is reported as ready", async () => {
  const down = () => Promise.reject(new Error("connect ECONNREFUSED"));
  const s = await telemetryStatus(down, down);
  assert.equal(s.pipelineState, "offline");
  assert.deepEqual(s.components, { snapshot: "unknown", database: "unknown" });
});

test("telemetry: unrecognised component values are unknown", () => {
  for (const body of [null, "x", {}, { components: { snapshot: true, database: "OK" } }])
    assert.deepEqual(parseComponents(body), { snapshot: "unknown", database: "unknown" });
  assert.equal(derivePipelineState(true, true, { snapshot: "ready", database: "unreachable" }), "degraded");
});

function sessionToken() {
  const b64 = (v: object) => Buffer.from(JSON.stringify(v)).toString("base64url");
  const now = Math.floor(Date.now() / 1000);
  const head = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({ sub: "u", tenant_id: "SIM_A", roles: ["analyst"], sites: ["*"], datasets: ["*"], products: ["*"], iat: now, exp: now + 600 })}`;
  return `${head}.${crypto.createHmac("sha256", SECRET).update(head).digest("base64url")}`;
}

async function exportThroughProxy(headers: Record<string, string>) {
  globalThis.fetch = (async () => new Response("a;b\r\n1;2\r\n", { headers: { "content-type": "text/csv; charset=utf-8", ...headers } })) as typeof fetch;
  const req = new NextRequest("http://web.test/api/proxy/api/v1/exports/recommendations.csv", { headers: { cookie: `${SESSION_COOKIE}=${sessionToken()}` } });
  return proxy.GET(req, { params: Promise.resolve({ path: ["api", "v1", "exports", "recommendations.csv"] }) });
}

test("export: the proxy keeps the API truncation header and the UI handler warns", async () => {
  const res = await exportThroughProxy({
    "X-Stokora-Rows": "5000", "X-Stokora-Truncated": "true",
    "Content-Disposition": 'attachment; filename="stokora_recommandations_x.csv"', "X-Internal": "no",
  });
  assert.equal(res.status, 200);
  assert.equal(res.headers.get("x-stokora-truncated"), "true");
  assert.equal(res.headers.get("x-stokora-rows"), "5000");
  assert.equal(res.headers.get("x-internal"), null);

  globalThis.fetch = (async () => res) as typeof fetch;
  const file = await fetchCsvExport("/api/proxy/api/v1/exports/recommendations.csv");
  assert.equal(file.filename, "stokora_recommandations_x.csv");
  assert.equal(file.truncated, true);
  assert.match(truncationWarning(file) ?? "", /5\s000 premières lignes/);
});

test("export: a complete file gives no warning, a refused one gives the API message", async () => {
  const res = await exportThroughProxy({ "X-Stokora-Rows": "2", "X-Stokora-Truncated": "false" });
  globalThis.fetch = (async () => res) as typeof fetch;
  assert.equal(truncationWarning(await fetchCsvExport("/x")), null);
  globalThis.fetch = (async () => Response.json({ error: { message: "Decision database unreachable" } }, { status: 503 })) as typeof fetch;
  await assert.rejects(fetchCsvExport("/x"), /Decision database unreachable/);
});
