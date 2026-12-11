/**
 * Content-Security-Policy for STOKORA (enforced). Pure functions so the policy is unit-testable.
 *
 * - Scripts: same-origin bundles and inline scripts carrying the per-request nonce. 'strict-dynamic' is deliberately
 *   NOT used: it would let any trusted script insert scripts from any origin, and every STOKORA chunk is same-origin.
 *   No 'unsafe-inline', no 'unsafe-eval' (production React/Next do not use eval; string timers are blocked too).
 * - Styles: same-origin stylesheets and nonce-bearing <style> elements (next/font, Next runtime).
 * - The one minimized exception: style ATTRIBUTES (style-src-attr 'unsafe-inline'). React server-renders dynamic
 *   style="" values (bar widths, chart colours, motion start states); measured: 88 blocked attributes over 11 pages x 2
 *   widths without it. Values are dynamic, so hashes are not applicable. A style attribute cannot run script, and with
 *   img-src/font-src 'self' a CSS url() cannot reach another origin. <style> elements remain nonce-only.
 * - Everything else defaults to same origin; no third-party origin is allowed anywhere (fonts are self-hosted by next/font,
 *   the browser only talks to the BFF on the same origin).
 * - upgrade-insecure-requests is intentionally absent: the approved deployment is http://127.0.0.1 behind no TLS terminator.
 */
export const STYLE_ATTR_EXCEPTION = true;

export function generateNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

export function buildPageCsp(nonce: string): string {
  if (!/^[A-Za-z0-9+/]{22}==$/.test(nonce)) throw new Error("invalid CSP nonce");
  const directives = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}'`,
    `style-src 'self' 'nonce-${nonce}'`,
    ...(STYLE_ATTR_EXCEPTION ? ["style-src-attr 'unsafe-inline'"] : []),
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "script-src-attr 'none'",
    "worker-src 'none'",
    "manifest-src 'self'",
    "media-src 'none'",
    "object-src 'none'",
    "frame-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];
  return directives.join("; ");
}

/** API and auth routes return JSON only: nothing may load or execute from them, and they may not be framed. */
export const API_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";
