import { NextRequest, NextResponse } from "next/server";
import { API_CSP, buildPageCsp, generateNonce } from "@/lib/csp";

const PUBLIC_PATHS = ["/connexion", "/api/auth/", "/api/proxy/health/", "/_next/", "/brand/", "/favicon.ico"];

function withCsp(res: NextResponse, csp: string): NextResponse {
  res.headers.set("Content-Security-Policy", csp);
  return res;
}

export function proxy(req: NextRequest) {
  const { pathname } = req.nextUrl;
  const isApi = pathname.startsWith("/api/");
  const nonce = isApi ? "" : generateNonce();
  const csp = isApi ? API_CSP : buildPageCsp(nonce);

  if (!PUBLIC_PATHS.some((p) => pathname.startsWith(p))) {
    const session = req.cookies.get("stokora_session")?.value;
    if (!session) {
      const loginUrl = new URL("/connexion", req.url);
      loginUrl.searchParams.set("next", pathname);
      return withCsp(NextResponse.redirect(loginUrl), csp);
    }
  }

  // Next.js reads the nonce from the request CSP header while rendering and stamps it on its own scripts and styles.
  const requestHeaders = new Headers(req.headers);
  requestHeaders.set("Content-Security-Policy", csp);
  if (nonce) requestHeaders.set("x-nonce", nonce);
  return withCsp(NextResponse.next({ request: { headers: requestHeaders } }), csp);
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico).*)"],
};
