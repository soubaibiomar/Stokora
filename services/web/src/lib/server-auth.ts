/**
 * Server-side ONLY HS256 JWT signing, verification, and isolated demo identity validation.
 * NEVER import this module in any "use client" component.
 */
import crypto from "node:crypto";
import fs from "node:fs";

export const SESSION_COOKIE = "stokora_session";
export const CSRF_COOKIE = "stokora_csrf";

export interface JwtClaims {
  sub: string;
  tenant_id: string;
  roles: string[];
  sites: string[];
  datasets: string[];
  products?: string[];
  iat: number;
  exp: number;
}

interface DemoUserRecord {
  username: string;
  password: string;
  tenant_id: string;
  roles: string[];
  sites: string[];
  datasets: string[];
  products?: string[];
}

function b64uEncode(buf: Buffer): string {
  return buf.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function b64uDecode(str: string): Buffer {
  const pad = "=".repeat((4 - (str.length % 4)) % 4);
  return Buffer.from(str.replace(/-/g, "+").replace(/_/g, "/") + pad, "base64");
}

export function loadJwtSecret(): Buffer {
  let raw = (process.env.STOKORA_API_JWT_SECRET || "").trim();
  if (!raw) {
    const file = (process.env.STOKORA_API_JWT_SECRET_FILE || "").trim();
    if (file && fs.existsSync(file)) {
      raw = fs.readFileSync(file, "utf8").trim();
    }
  }
  if (raw.length < 32) {
    throw new Error("STOKORA_API_JWT_SECRET or STOKORA_API_JWT_SECRET_FILE must be configured (>= 32 chars)");
  }
  return Buffer.from(raw, "utf8");
}

export function signHs256Jwt(claims: JwtClaims, secret: Buffer): string {
  const header = b64uEncode(Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" }), "utf8"));
  const sortedKeys = Object.keys(claims).sort();
  const ordered: Record<string, unknown> = {};
  for (const k of sortedKeys) {
    ordered[k] = claims[k as keyof JwtClaims];
  }
  const payload = b64uEncode(Buffer.from(JSON.stringify(ordered), "utf8"));
  const signingInput = `${header}.${payload}`;
  const sig = b64uEncode(crypto.createHmac("sha256", secret).update(signingInput, "ascii").digest());
  return `${signingInput}.${sig}`;
}

export function verifyHs256Jwt(token: string, secret: Buffer, nowSec?: number): JwtClaims | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;
  try {
    const header = JSON.parse(b64uDecode(parts[0]).toString("utf8"));
    if (header?.alg !== "HS256") return null;
    const expected = b64uEncode(
      crypto.createHmac("sha256", secret).update(`${parts[0]}.${parts[1]}`, "ascii").digest()
    );
    const a = Buffer.from(expected, "utf8");
    const b = Buffer.from(parts[2], "utf8");
    if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return null;

    const claims = JSON.parse(b64uDecode(parts[1]).toString("utf8")) as JwtClaims;
    const now = nowSec ?? Math.floor(Date.now() / 1000);
    if (typeof claims.exp !== "number" || claims.exp <= now) return null;
    if (typeof claims.sub !== "string" || !claims.sub) return null;
    if (typeof claims.tenant_id !== "string" || !claims.tenant_id) return null;
    if (!Array.isArray(claims.roles) || claims.roles.length === 0) return null;
    return claims;
  } catch {
    return null;
  }
}

export function loadDemoUsers(): DemoUserRecord[] {
  if (process.env.STOKORA_DEMO_AUTH_ENABLED !== "true") {
    return [];
  }
  const jsonFile = (process.env.STOKORA_DEMO_USERS_FILE || "").trim();
  const rawJson = jsonFile && fs.existsSync(jsonFile)
    ? fs.readFileSync(jsonFile, "utf8")
    : (process.env.STOKORA_DEMO_USERS_JSON || "").trim();
  if (!rawJson) return [];
  try {
    const parsed = JSON.parse(rawJson);
    return Array.isArray(parsed) ? (parsed as DemoUserRecord[]) : [];
  } catch {
    return [];
  }
}

export function authenticateDemoUser(username: string, password: string): DemoUserRecord | null {
  const users = loadDemoUsers();
  const uNorm = username.trim().toLowerCase();
  const pBuf = Buffer.from(password, "utf8");
  for (const rec of users) {
    if (rec.username.toLowerCase() !== uNorm) continue;
    const expectedBuf = Buffer.from(rec.password, "utf8");
    if (pBuf.length === expectedBuf.length && crypto.timingSafeEqual(pBuf, expectedBuf)) {
      return rec;
    }
  }
  return null;
}

export function getApiBaseUrl(): string {
  return (process.env.STOKORA_API_INTERNAL_URL || "http://127.0.0.1:18000").replace(/\/+$/, "");
}
