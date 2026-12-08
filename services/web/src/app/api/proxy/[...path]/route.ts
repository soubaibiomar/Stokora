import { NextRequest, NextResponse } from "next/server";
import { getApiBaseUrl, loadJwtSecret, SESSION_COOKIE, verifyHs256Jwt } from "@/lib/server-auth";

const ALLOWED_PATHS = new Set([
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
]);

export async function GET(
  req: NextRequest,
  context: { params: Promise<{ path: string[] }> }
) {
  const { path } = await context.params;
  const joined = path.join("/");
  if (!ALLOWED_PATHS.has(joined)) {
    return NextResponse.json(
      { error: { code: "not_found", message: "Endpoint analytique non autorisé." } },
      { status: 404, headers: { "Cache-Control": "no-store" } }
    );
  }

  const isHealth = joined.startsWith("health/");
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
    const upstream = await fetch(targetUrl.toString(), {
      method: "GET",
      headers,
      cache: "no-store",
      signal: controller.signal,
    });
    const body = await upstream.text();
    return new NextResponse(body, {
      status: upstream.status,
      headers: {
        "Content-Type": upstream.headers.get("content-type") || "application/json",
        "Cache-Control": "no-store",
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
