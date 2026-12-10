// Unit test for the server-authoritative catalogue merge (services/web/src/lib/data-sources.ts).
// Usage: node scripts/ui/test_data_sources_merge.mjs   (Node >= 23.6 strips TypeScript types natively)
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const lib = await import(pathToFileURL(resolve(root, "services/web/src/lib/data-sources.ts")).href);
const registry = JSON.parse(readFileSync(resolve(root, "contracts/datasets/registry.json"), "utf8"));
const required = registry.required_gates_for_selection;

// Server body shaped like pipelines.realdata.api_contracts.capability_catalogue()
const server = {
  authority: "server",
  catalogue_version: 1,
  registry_version: registry.registry_version,
  datasets: registry.datasets.filter((d) => d.identity !== "m5").map((d) => ({
    identity: d.identity, label_fr: d.label_fr, kind: d.kind, is_simulated: d.is_simulated, lifecycle: d.lifecycle,
    license: d.license, units: d.units, capabilities: d.capabilities, blocker: d.blocker,
    selectable: required.every((g) => d.gates[g] === "PASS"),
  })),
};
let passed = 0;
const check = (name, fn) => { fn(); passed += 1; console.log(`PASS ${name}`); };

check("server catalogue accepted; selectability from server", () => {
  const merged = lib.mergeServerCatalogue(server);
  assert.ok(merged);
  assert.deepEqual(merged.map((s) => [s.identity, s.selectable]),
    [["synthetic_demo", true], ["freshretailnet_lt", false], ["rts_mendeley", false]]);
  assert.equal(lib.activeDataSource(merged).identity, "synthetic_demo");
});

check("server wins over a drifted local mirror", () => {
  const drifted = lib.DATA_SOURCES.map((s) => (s.identity === "freshretailnet_lt" ? { ...s, selectable: true } : s));
  const merged = lib.mergeServerCatalogue(server, drifted);
  assert.equal(merged.find((s) => s.identity === "freshretailnet_lt").selectable, false);
});

check("server can block every source: no active source, nothing assumed", () => {
  const none = { ...server, datasets: server.datasets.map((d) => ({ ...d, selectable: false })) };
  const merged = lib.mergeServerCatalogue(none);
  assert.equal(lib.activeDataSource(merged), null);
  assert.ok(merged.every((s) => s.blocker));
});

check("lifecycle change on server drops stale local facts and status", () => {
  const moved = { ...server, datasets: server.datasets.map((d) => (d.identity === "freshretailnet_lt" ? { ...d, lifecycle: "BRONZE_READY" } : d)) };
  const frn = lib.mergeServerCatalogue(moved).find((s) => s.identity === "freshretailnet_lt");
  assert.equal(frn.facts, undefined);
  assert.match(frn.statusLabel, /BRONZE_READY/);
});

check("invalid or non-server bodies rejected", () => {
  for (const bad of [null, {}, { ...server, authority: "client" }, { ...server, datasets: "x" },
    { ...server, datasets: [{ ...server.datasets[0], selectable: "yes" }] },
    { ...server, datasets: [{ ...server.datasets[0], capabilities: { A01: "MAYBE" } }] },
    { ...server, datasets: [...server.datasets, { ...server.datasets[0], identity: "m5" }] }]) {
    assert.equal(lib.mergeServerCatalogue(bad), null);
  }
});

console.log(`PASS ${passed}/5 data-source merge checks`);
