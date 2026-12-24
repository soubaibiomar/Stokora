// Unit tests of the grant rules shared by every page. Run: node --test services/web/tests/scope.test.ts (Node >= 22.18, type stripping)
import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describeGrant, grantedValues, isDenyAll, isUnrestricted, resolveDataset, selectableValues } from "../src/lib/scope.ts";
import { apiClient, clearClientCache } from "../src/lib/api-client.ts";

const DS = "simulator:sim-spec-v1-seasonal_ml-42";
const KNOWN = ["SIM_SITE_1", "SIM_SITE_2"];
const text = { all: "Tous", none: "Aucun site" };

test('["*"]: every known value, no dataset filter, never shown as an identifier', () => {
  assert.equal(isUnrestricted(["*"]), true);
  assert.equal(isDenyAll(["*"]), false);
  assert.deepEqual(selectableValues(["*"], KNOWN), KNOWN);
  assert.deepEqual(selectableValues(["*"], undefined), []);
  assert.deepEqual(grantedValues(["*"], KNOWN), KNOWN);
  assert.equal(resolveDataset(["*"]), "");
  assert.equal(resolveDataset(["*"], "*"), "");
  assert.equal(resolveDataset(["*"], DS), DS);
  assert.equal(describeGrant(["*"], text), "Tous");
});

test("explicit grant: only the granted values, first dataset by default, current choice kept while still granted", () => {
  assert.equal(isUnrestricted(["SIM_SITE_1"]), false);
  assert.deepEqual(selectableValues(["SIM_SITE_1"], KNOWN), ["SIM_SITE_1"]);
  assert.deepEqual(grantedValues(["SIM_SITE_1", "ELSEWHERE"], KNOWN), ["SIM_SITE_1"]);
  assert.equal(resolveDataset([DS, "other"]), DS);
  assert.equal(resolveDataset([DS, "other"], "other"), "other");
  assert.equal(resolveDataset([DS], "revoked"), DS);
  assert.equal(describeGrant(["a", "b"], { ...text, item: (v) => v.toUpperCase() }), "A, B");
});

test("[] or a missing grant: deny-all, never widened to every value", () => {
  for (const grant of [[], undefined, null]) {
    assert.equal(isDenyAll(grant), true);
    assert.equal(isUnrestricted(grant), false);
    assert.deepEqual(selectableValues(grant, KNOWN), []);
    assert.deepEqual(grantedValues(grant, KNOWN), []);
    assert.equal(resolveDataset(grant, DS), "");
    assert.equal(describeGrant(grant, text), "Aucun site");
  }
});

test('a malformed mixed grant ["*", x] is not a wildcard and "*" is never offered as a value', () => {
  assert.equal(isUnrestricted(["*", "SIM_SITE_1"]), false);
  assert.deepEqual(selectableValues(["*", "SIM_SITE_1"], KNOWN), ["SIM_SITE_1"]);
  assert.equal(resolveDataset(["*", DS]), DS);
});

/** Calls every dataset-aware read of the API client and returns the requested URLs. */
async function requestedUrls(datasets: string[]): Promise<URL[]> {
  const urls: URL[] = [];
  const realFetch = globalThis.fetch;
  globalThis.fetch = (async (url: string) => {
    urls.push(new URL(url, "http://bff.test"));
    return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
  }) as typeof fetch;
  try {
    clearClientCache();
    const dataset = resolveDataset(datasets) || undefined; // exactly what the pages do with `selectedDataset`
    const c = apiClient;
    await Promise.all([
      c.getCurrentSnapshot(dataset), c.getFilters(dataset), c.getForecastMetadata(dataset), c.getForecastModels(dataset),
      ...[c.getDashboardOverview, c.getInventoryMetrics, c.getInventoryTrend, c.getSalesSummary, c.getForecastsDaily,
        c.getForecastsWeekly, c.getForecastsSeasonal].map((read) => (read as (p: { dataset?: string }) => Promise<unknown>).call(c, { dataset })),
    ]);
  } finally {
    globalThis.fetch = realFetch;
    clearClientCache();
  }
  return urls;
}

test("API client: a wildcard session sends no dataset parameter, an explicit one sends its dataset", async () => {
  const wildcard = await requestedUrls(["*"]);
  assert.equal(wildcard.length, 11);
  for (const u of wildcard) assert.equal(u.searchParams.has("dataset"), false, u.href);
  for (const u of await requestedUrls([DS])) assert.equal(u.searchParams.get("dataset"), DS, u.href);
});

test("source guard: no page or component interprets a grant list by itself", () => {
  const src = path.join(import.meta.dirname, "..", "src");
  const files = ["app", "components"].flatMap((d) =>
    fs.readdirSync(path.join(src, d), { recursive: true, encoding: "utf8" }).filter((f) => f.endsWith(".tsx")).map((f) => path.join(src, d, f)));
  assert.ok(files.length > 20);
  // `datasets.length > 1` only decides whether the dataset selector is worth showing.
  const adHoc = /\b(?:session|s)\??\.(?:sites|datasets|products)(?:\[0\]|\.includes\(|\.length(?! > 1))/;
  for (const f of files) {
    const hits = fs.readFileSync(f, "utf8").split("\n").filter((l) => adHoc.test(l));
    assert.deepEqual(hits, [], path.relative(src, f));
  }
});
