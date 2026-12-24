// Unit tests of the telemetry copy and of the modal focus trap. Run: node --test services/web/tests/telemetry-ui.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { trapTarget } from "../src/lib/focus-trap.ts";
import { describeProjection } from "../src/lib/telemetry.ts";

const source = (path: string) => readFileSync(new URL(`../src/${path}`, import.meta.url), "utf8");

test("focus trap: wraps at both ends and leaves inner moves to the browser", () => {
  const nodes = ["close", "list", "link"];
  assert.equal(trapTarget(nodes, "link", false), "close");
  assert.equal(trapTarget(nodes, "close", true), "link");
  assert.equal(trapTarget(nodes, "close", false), null);
  assert.equal(trapTarget(nodes, "list", true), null);
});

test("focus trap: focus on the panel or outside the dialog comes back inside", () => {
  const nodes = ["close", "list"];
  for (const active of ["panel", null]) {
    assert.equal(trapTarget(nodes, active, false), "close");
    assert.equal(trapTarget(nodes, active, true), "list");
  }
  assert.equal(trapTarget(["only"], "only", false), "only");
  assert.equal(trapTarget(["only"], "only", true), "only");
});

test("telemetry copy: no raw backtick in quoted text, no development label", () => {
  for (const file of ["components/telemetry/GlassTelemetryView.tsx", "components/telemetry/LineageDrawer.tsx", "app/api/telemetry/status/route.ts"]) {
    const text = source(file);
    assert.doesNotMatch(text, /"[^"\n]*`[^"\n]*`[^"\n]*"/, file);
    assert.doesNotMatch(text, /PATCHÉ/, file);
  }
});

test("projection tile: follows the database state and never claims projected rows", () => {
  assert.equal(describeProjection("ready"), "DISPONIBLE");
  assert.equal(describeProjection("unreachable"), "HORS LIGNE");
  assert.equal(describeProjection("not_configured"), "NON VÉRIFIÉ");
  assert.equal(describeProjection("unknown"), "NON VÉRIFIÉ");
});
