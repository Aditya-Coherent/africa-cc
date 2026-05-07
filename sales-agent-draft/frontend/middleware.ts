import { NextRequest, NextResponse } from "next/server"
import { auth0 } from "./lib/auth0"
import { verifySessionToken, SESSION_COOKIE } from "./lib/custom-session"

// Routes that are publicly accessible (no session required)
const PUBLIC_PATHS = [
  "/",
  "/login",
  "/verify-email",
  "/about",
  "/contact",
  "/help",
  "/pricing",
  "/terms",
  "/terms-and-conditions",
  "/privacy-policy",
  "/return-policy",
  "/disclaimer",
]

// Route prefixes that bypass auth entirely (OAuth callbacks, static assets)
const PUBLIC_PREFIXES = ["/api/email/callback"]

// Exact API paths that are publicly accessible (landing-page data, health checks)
const PUBLIC_API_PATHS = [
  "/api/health",
  "/api/proxy/api/v1/pipeline/globe-signals",
  "/api/proxy/api/v1/pipeline/public-trends",
  "/api/proxy/api/v1/pipeline/public-latest-run",
]

export async function middleware(request: NextRequest) {
  // Auth0 can throw (missing/invalid env, cold start). If this fails, public
  // marketing routes and APIs would 500 on every request — use next() and continue.
  let authRes: NextResponse
  try {
    authRes = (await auth0.middleware(request)) as NextResponse
  } catch {
    authRes = NextResponse.next()
  }

  // Auth0 SDK handles /auth/* routes automatically — do not intercept
  if (
    request.nextUrl.pathname === "/auth" ||
    request.nextUrl.pathname.startsWith("/auth/")
  ) {
    return authRes
  }

  // Nylas OAuth callback and other public API routes — no session required
  if (PUBLIC_PREFIXES.some(p => request.nextUrl.pathname.startsWith(p))) {
    return authRes
  }

  // Public routes — no session required
  if (PUBLIC_PATHS.includes(request.nextUrl.pathname)) {
    return authRes
  }

  // Public API paths (landing-page globe data) — no session required
  if (PUBLIC_API_PATHS.includes(request.nextUrl.pathname)) {
    return authRes
  }

  // Check Auth0 session first
  let session = null
  try { session = await auth0.getSession(request) } catch { /* treat as no session */ }

  if (session) return authRes

  // Fall back to custom session (email/password login).
  // When verified, forward the user identity as request headers so server
  // components (layout.tsx) can build backend auth headers without re-reading cookies.
  const customToken = request.cookies.get(SESSION_COOKIE)?.value
  if (customToken) {
    const customSession = await verifySessionToken(customToken)
    if (customSession) {
      // Attach verified identity to request headers so server components can read it
      const requestHeaders = new Headers(request.headers)
      requestHeaders.set("x-cc-user-id", customSession.sub)
      requestHeaders.set("x-cc-user-email", customSession.email ?? "")
      requestHeaders.set("x-cc-user-name", customSession.name ?? "")
      return NextResponse.next({ request: { headers: requestHeaders } })
    }
  }

  // No valid session — redirect to custom login page
  return NextResponse.redirect(new URL("/login", request.nextUrl.origin))
}

export const config = {
  matcher: [
    // Skip Next.js internals, static files, and all public assets
    "/((?!_next/static|_next/image|favicon\\.ico|sitemap\\.xml|robots\\.txt|.*\\.(?:png|jpg|jpeg|gif|svg|ico|webp|avif|woff2?|ttf|eot|otf|json|geojson|csv|pdf)).*)",
  ],
}
