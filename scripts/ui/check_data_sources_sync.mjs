// Verifies that services/web/src/lib/data-sources.ts mirrors contracts/datasets/registry.json:
// same identities (M5 excluded), same selectability (derived from gates), same capability states.
// Usage: node scripts/ui/check_data_sources_sync.mjs   (exit 1 on drift)
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const registry = JSON.parse(readFileSync(resolve(root, "contracts/datasets/registry.json"), "utf8"));
const source = readFileSync(resolve(root, "services/web/src/lib/data-sources.ts"), "utf8");
const ts = source.slice(source.indexOf("export const DATA_SOURCES"), source.indexOf("export const CAPABILITY_LABEL"));
const required = registry.required_gates_for_selection;
const failures = [];

for (const d of registry.datasets) {
  const archived = d.identity === "m5" || d.lifecycle === "ARCHIVED";
  const block = ts.split(/\n  \{\n/).find((b) => b.includes(`identity: "${d.identity}"`));
  if (archived) {
    if (block) failures.push(`${d.identity}: archived source must not appear in the UI catalogue`);
    continue;
  }
  if (!block) { failures.push(`${d.identity}: missing from UI catalogue`); continue; }
  const selectable = required.every((g) => d.gates[g] === "PASS");
  if (!block.includes(`selectable: ${selectable}`)) failures.push(`${d.identity}: selectable must be ${selectable}`);
  if (!block.includes(`lifecycle: "${d.lifecycle}"`)) failures.push(`${d.identity}: lifecycle drift`);
  for (const [q, state] of Object.entries(d.capabilities)) {
    if (!new RegExp(`${q}: "${state}"`).test(block)) failures.push(`${d.identity}: capability ${q} must be ${state}`);
  }
}
if (/identity: "m5"/.test(ts)) failures.push("m5 present in UI catalogue");
console.log(failures.length ? `FAIL\n${failures.join("\n")}` : `PASS ${registry.datasets.length} registry entries checked`);
process.exit(failures.length ? 1 : 0);
