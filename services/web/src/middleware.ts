import { NextRequest, NextResponse } from "next/server";

const PUBLIC_PATHS = ["/connexion", "/api/auth/", "/api/proxy/health/", "/_next/", "/brand/", "/favicon.ico"];

export function middleware(req: NextRequest) {
  const { pathname } = req.nextUrl;
  if (PUBLIC_PATHS.some((p) => pathname.startsWith(p))) {
    return NextResponse.next();
  }

  const session = req.cookies.get("stokora_session")?.value;
  if (!session) {
    const loginUrl = new URL("/connexion", req.url);
    loginUrl.searchParams.set("next", pathname);
    return NextResponse.redirect(loginUrl);
  }

  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
