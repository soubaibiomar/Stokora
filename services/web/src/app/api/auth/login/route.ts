import crypto from "node:crypto";
import { NextRequest, NextResponse } from "next/server";
import {
  authenticateDemoUser,
  CSRF_COOKIE,
  loadJwtSecret,
  SESSION_COOKIE,
  signHs256Jwt,
} from "@/lib/server-auth";

export async function POST(req: NextRequest) {
  let body: { username?: unknown; password?: unknown } = {};
  try {
    body = await req.json();
  } catch {
    return NextResponse.json(
      { error: { code: "invalid_json", message: "Corps de requête invalide." } },
      { status: 400 }
    );
  }

  const username = typeof body.username === "string" ? body.username.trim() : "";
  const password = typeof body.password === "string" ? body.password : "";
  if (!username || !password || username.length > 64 || password.length > 128) {
    return NextResponse.json(
      { error: { code: "invalid_credentials", message: "Identifiant ou mot de passe invalide." } },
      { status: 400 }
    );
  }

  if (process.env.STOKORA_DEMO_AUTH_ENABLED !== "true") {
    return NextResponse.json(
      {
        error: {
          code: "auth_disabled",
          message: "Le mode d'authentification de démonstration isolé n'est pas activé sur ce serveur.",
        },
      },
      { status: 503 }
    );
  }

  const user = authenticateDemoUser(username, password);
  if (!user) {
    return NextResponse.json(
      { error: { code: "invalid_credentials", message: "Identifiants incorrects." } },
      { status: 401 }
    );
  }

  let secret: Buffer;
  try {
    secret = loadJwtSecret();
  } catch {
    return NextResponse.json(
      { error: { code: "auth_misconfigured", message: "Configuration d'authentification serveur indisponible." } },
      { status: 503 }
    );
  }

  const ttlSeconds = Math.max(60, Math.min(7200, Number(process.env.STOKORA_SESSION_TTL_S || 3600)));
  const now = Math.floor(Date.now() / 1000);
  const exp = now + ttlSeconds;
  const token = signHs256Jwt(
    {
      sub: user.username,
      tenant_id: user.tenant_id,
      roles: user.roles,
      sites: user.sites,
      datasets: user.datasets,
      products: user.products ?? [],
      iat: now,
      exp,
    },
    secret
  );

  const csrfToken = crypto.randomBytes(24).toString("hex");
  const secureCookie = process.env.STOKORA_COOKIE_SECURE !== "false";

  const res = NextResponse.json(
    {
      authenticated: true,
      sub: user.username,
      tenant_id: user.tenant_id,
      roles: user.roles,
      sites: user.sites,
      datasets: user.datasets,
      products: user.products ?? [],
      exp,
      auth_mode: "isolated_demo",
    },
    { status: 200, headers: { "Cache-Control": "no-store" } }
  );

  res.cookies.set(SESSION_COOKIE, token, {
    httpOnly: true,
    sameSite: "strict",
    secure: secureCookie,
    path: "/",
    maxAge: ttlSeconds,
  });
  res.cookies.set(CSRF_COOKIE, csrfToken, {
    httpOnly: false,
    sameSite: "strict",
    secure: secureCookie,
    path: "/",
    maxAge: ttlSeconds,
  });

  return res;
}
