// Unit tests of the enforced CSP builder. Run: node --test services/web/tests/csp.test.ts (Node >= 22.18, type stripping)
import { test } from "node:test";
import assert from "node:assert/strict";
import { API_CSP, buildPageCsp, generateNonce } from "../src/lib/csp.ts";

const directives = (csp: string) => new Map(csp.split(";").map((d) => d.trim().split(/\s+/)).map(([k, ...v]) => [k, v]));

test("nonce: 128-bit base64, fresh on every call", () => {
  const seen = new Set<string>();
  for (let i = 0; i < 1000; i++) {
    const n = generateNonce();
    assert.match(n, /^[A-Za-z0-9+/]{22}==$/);
    assert.equal(Buffer.from(n, "base64").length, 16);
    seen.add(n);
  }
  assert.equal(seen.size, 1000);
});

test("page policy: restrictive directives, nonce on scripts and style elements", () => {
  const n = generateNonce();
  const d = directives(buildPageCsp(n));
  assert.deepEqual(d.get("default-src"), ["'self'"]);
  assert.deepEqual(d.get("script-src"), ["'self'", `'nonce-${n}'`]);
  assert.deepEqual(d.get("script-src-attr"), ["'none'"]);
  assert.deepEqual(d.get("style-src"), ["'self'", `'nonce-${n}'`]);
  assert.deepEqual(d.get("style-src-attr"), ["'unsafe-inline'"]);
  for (const [k, v] of [["object-src", "'none'"], ["base-uri", "'none'"], ["frame-ancestors", "'none'"], ["frame-src", "'none'"],
    ["worker-src", "'none'"], ["form-action", "'self'"], ["connect-src", "'self'"], ["font-src", "'self'"]] as const) {
    assert.deepEqual(d.get(k), [v], k);
  }
  assert.deepEqual(d.get("img-src"), ["'self'", "data:"]);
});

test("page policy: no wildcard, no eval, no strict-dynamic, unsafe-inline only for style attributes", () => {
  const csp = buildPageCsp(generateNonce());
  assert.doesNotMatch(csp, /\*/);
  assert.doesNotMatch(csp, /unsafe-eval|strict-dynamic|unsafe-hashes|https?:/);
  assert.equal((csp.match(/unsafe-inline/g) || []).length, 1);
  assert.match(csp, /style-src-attr 'unsafe-inline'/);
});

test("page policy: refuses a malformed nonce (no header injection)", () => {
  for (const bad of ["", "abc", "x'; script-src *", "AAAAAAAAAAAAAAAAAAAAAA== extra"]) assert.throws(() => buildPageCsp(bad));
});

test("API policy: nothing loads, nothing frames", () => {
  const d = directives(API_CSP);
  assert.deepEqual(d.get("default-src"), ["'none'"]);
  assert.deepEqual(d.get("frame-ancestors"), ["'none'"]);
});
