import { NextRequest, NextResponse } from "next/server";
import { loadJwtSecret, SESSION_COOKIE, verifyHs256Jwt } from "@/lib/server-auth";

export async function GET(req: NextRequest) {
  const token = req.cookies.get(SESSION_COOKIE)?.value || "";
  if (!token) {
    return NextResponse.json(
      { error: { code: "unauthenticated", message: "Session absente." } },
      { status: 401, headers: { "Cache-Control": "no-store" } }
    );
  }

  try {
    const secret = loadJwtSecret();
    const claims = verifyHs256Jwt(token, secret);
    if (!claims) {
      const res = NextResponse.json(
        { error: { code: "session_expired", message: "Session expirée ou invalide." } },
        { status: 401, headers: { "Cache-Control": "no-store" } }
      );
      res.cookies.set(SESSION_COOKIE, "", { httpOnly: true, sameSite: "strict", path: "/", maxAge: 0 });
      return res;
    }
    return NextResponse.json(
      {
        authenticated: true,
        sub: claims.sub,
        tenant_id: claims.tenant_id,
        roles: claims.roles,
        sites: claims.sites ?? [],
        datasets: claims.datasets ?? [],
        products: claims.products ?? [],
        exp: claims.exp,
        auth_mode: "isolated_demo",
      },
      { status: 200, headers: { "Cache-Control": "no-store" } }
    );
  } catch {
    return NextResponse.json(
      { error: { code: "auth_unavailable", message: "Vérification de session indisponible." } },
      { status: 503, headers: { "Cache-Control": "no-store" } }
    );
  }
}
