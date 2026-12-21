import { NextRequest, NextResponse } from "next/server";
import { CSRF_COOKIE, SESSION_COOKIE } from "@/lib/server-auth";

export async function POST(req: NextRequest) {
  const csrfCookie = req.cookies.get(CSRF_COOKIE)?.value || "";
  const csrfHeader = req.headers.get("x-stokora-csrf") || "";
  if (csrfCookie && csrfHeader !== csrfCookie) {
    return NextResponse.json(
      { error: { code: "csrf_mismatch", message: "Jeton CSRF invalide." } },
      { status: 403 }
    );
  }

  const res = NextResponse.json(
    { authenticated: false },
    { status: 200, headers: { "Cache-Control": "no-store" } }
  );
  const secureCookie = process.env.STOKORA_COOKIE_SECURE !== "false";
  res.cookies.set(SESSION_COOKIE, "", { httpOnly: true, sameSite: "strict", secure: secureCookie, path: "/", maxAge: 0 });
  res.cookies.set(CSRF_COOKIE, "", { httpOnly: false, sameSite: "strict", secure: secureCookie, path: "/", maxAge: 0 });
  return res;
}
