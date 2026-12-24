import crypto from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import { CSRF_COOKIE, getApiBaseUrl, loadJwtSecret, SESSION_COOKIE, verifyHs256Jwt } from "@/lib/server-auth";

const ALLOWED_GET_STATIC = new Set([
  "health/live",
  "health/ready",
  "api/v1/snapshots/current",
  "api/v1/metadata/filters",
  "api/v1/dashboard/overview",
  "api/v1/inventory/metrics",
  "api/v1/inventory/stockouts",
  "api/v1/inventory/overstock",
  "api/v1/sales/seasonality",
  "api/v1/sales/events",
  "api/v1/products/rankings",
  "api/v1/sales/summary",
  "api/v1/inventory/trend",
  "api/v1/forecasts/metadata",
  "api/v1/forecasts/daily",
  "api/v1/forecasts/weekly",
  "api/v1/forecasts/seasonal",
  "api/v1/forecasts/models",
  "api/v1/decisions",
  "api/v1/alerts",
  "api/v1/kpis/stockout-episodes",
  "api/v1/kpis/decisions",
  "api/v1/exports/alerts.csv",
  "api/v1/exports/recommendations.csv",
  "api/v1/datasets/capabilities",
  "api/v1/frn/overview",
  "api/v1/frn/sales/daily",
  "api/v1/frn/rankings",
  "api/v1/frn/forecasts",
]);

const ALLOWED_POST_STATIC = new Set([
  "api/v1/decisions/scenarios",
  "api/v1/decisions/optimize",
]);

const DECISION_GET_RE = /^api\/v1\/decisions\/dec-[a-f0-9]{16}(\/(audit|modifications))?$/;
const DECISION_POST_RE = /^api\/v1\/decisions\/dec-[a-f0-9]{16}\/(approve|reject|modify)$/;

function isAllowed(method: "GET" | "POST", joined: string): boolean {
  if (method === "GET") {
    return ALLOWED_GET_STATIC.has(joined) || DECISION_GET_RE.test(joined);
  }
  return ALLOWED_POST_STATIC.has(joined) || DECISION_POST_RE.test(joined);
}

function timingSafeMatch(a: string, b: string): boolean {
  if (!a || !b) return false;
  const ab = Buffer.from(a, "utf8");
  const bb = Buffer.from(b, "utf8");
  return ab.length === bb.length && crypto.timingSafeEqual(ab, bb);
}

async function handleProxy(
  req: NextRequest,
  method: "GET" | "POST",
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const joined = path.join("/");

  if (!isAllowed(method, joined)) {
    return NextResponse.json(
      { error: { code: "not_found", message: "Endpoint API non autorisé." } },
      { status: 404, headers: { "Cache-Control": "no-store" } }
    );
  }

  // Block client-supplied tenant_id override at BFF boundary
  if (req.nextUrl.searchParams.has("tenant_id")) {
    return NextResponse.json(
      { error: { code: "tenant_override_forbidden", message: "Le périmètre tenant est dérivé uniquement de la session." } },
      { status: 403, headers: { "Cache-Control": "no-store" } }
    );
  }

  const isHealth = method === "GET" && joined.startsWith("health/");
  const token = req.cookies.get(SESSION_COOKIE)?.value || "";

  if (!isHealth) {
    if (!token) {
      return NextResponse.json(
        { error: { code: "unauthenticated", message: "Authentification requise." } },
        { status: 401, headers: { "Cache-Control": "no-store" } }
      );
    }
    try {
      const secret = loadJwtSecret();
      const claims = verifyHs256Jwt(token, secret);
      if (!claims) {
        return NextResponse.json(
          { error: { code: "session_expired", message: "Votre session a expiré." } },
          { status: 401, headers: { "Cache-Control": "no-store" } }
        );
      }
    } catch {
      return NextResponse.json(
        { error: { code: "auth_unavailable", message: "Service d'authentification indisponible." } },
        { status: 503, headers: { "Cache-Control": "no-store" } }
      );
    }
  }

  // Double-submit CSRF enforcement on every state-changing BFF POST route
  if (method === "POST") {
    const csrfCookie = req.cookies.get(CSRF_COOKIE)?.value || "";
    const csrfHeader = req.headers.get("x-stokora-csrf") || "";
    if (!timingSafeMatch(csrfCookie, csrfHeader)) {
      return NextResponse.json(
        { error: { code: "csrf_invalid", message: "Jeton CSRF manquant ou invalide." } },
        { status: 403, headers: { "Cache-Control": "no-store" } }
      );
    }
  }

  const targetUrl = new URL(`${getApiBaseUrl()}/${joined}`);
  req.nextUrl.searchParams.forEach((value, key) => {
    targetUrl.searchParams.append(key, value);
  });

  const controller = new AbortController();
  const timeoutMs = Number(process.env.STOKORA_PROXY_TIMEOUT_MS || 22000);
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const headers: Record<string, string> = { Accept: "application/json" };
    if (token && !isHealth) {
      headers.Authorization = `Bearer ${token}`;
    }
    let bodyPayload: string | undefined;
    if (method === "POST") {
      headers["Content-Type"] = "application/json";
      const idem = req.headers.get("idempotency-key");
      if (idem) headers["Idempotency-Key"] = idem;
      const corr = req.headers.get("x-correlation-id");
      if (corr) headers["X-Correlation-ID"] = corr;
      bodyPayload = await req.text();
    }

    const upstream = await fetch(targetUrl.toString(), {
      method,
      headers,
      body: bodyPayload,
      cache: "no-store",
      signal: controller.signal,
    });
    const body = await upstream.arrayBuffer();
    return new NextResponse(body, {
      status: upstream.status,
      headers: {
        "Content-Type": upstream.headers.get("content-type") || "application/json",
        "Cache-Control": "no-store",
        ...Object.fromEntries(
          ["content-disposition", "x-stokora-rows", "x-stokora-truncated"]
            .map((name) => [name, upstream.headers.get(name)] as const)
            .filter((pair): pair is readonly [string, string] => pair[1] !== null)
        ),
      },
    });
  } catch (err) {
    const isAbort = err instanceof Error && err.name === "AbortError";
    return NextResponse.json(
      {
        error: {
          code: isAbort ? "gateway_timeout" : "api_unavailable",
          message: isAbort
            ? "Le serveur analytique a dépassé le délai de réponse."
            : "Le serveur analytique STOKORA est temporairement indisponible.",
        },
      },
      { status: isAbort ? 504 : 503, headers: { "Cache-Control": "no-store" } }
    );
  } finally {
    clearTimeout(timer);
  }
}

export async function GET(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return handleProxy(req, "GET", context);
}

export async function POST(req: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  return handleProxy(req, "POST", context);
}
