// Unit tests of the final expenditure shown on decisions. Run: node --test services/web/tests/decision-expenditure.test.ts
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { modifiedExpenditureMinor } from "../src/lib/decision-expenditure.ts";
import { formatMinor } from "../src/lib/format.ts";

test("modified decision: the backend amount is shown as is, zero included", () => {
  const minor = modifiedExpenditureMinor({ approval_status: "modified", final_expenditure_minor: 233750 });
  assert.equal(minor, 233750);
  assert.equal(formatMinor(minor).replace(/\s/g, " "), "2 337,50 MAD");
  assert.equal(modifiedExpenditureMinor({ approval_status: "modified", final_expenditure_minor: 0 }), 0);
});

test("unmodified decisions show no final expenditure", () => {
  for (const [approval_status, final_expenditure_minor] of [["pending_human_approval", null], ["approved", 246250], ["rejected", 0]] as const)
    assert.equal(modifiedExpenditureMinor({ approval_status, final_expenditure_minor }), null, approval_status);
});

test("missing backend amount is never guessed", () => {
  assert.equal(modifiedExpenditureMinor({ approval_status: "modified", final_expenditure_minor: null }), null);
  assert.equal(modifiedExpenditureMinor({ approval_status: "modified" }), null);
});

test("list and detail both label the final amount and use tabular figures", () => {
  const page = readFileSync(new URL("../src/app/decisions/page.tsx", import.meta.url), "utf8");
  assert.equal(page.match(/modifiedExpenditureMinor\(/g)?.length, 2);
  assert.match(page, /Dépense finale <span className="num [^"]*">\{formatMinor\(finalMinor\)\}/);
  assert.match(page, />Dépense finale<\/p>\s*<p className="num /);
});
