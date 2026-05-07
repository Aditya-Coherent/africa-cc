import { auth0 } from "@/lib/auth0"
import type { NextRequest } from "next/server"
import { verifySessionToken, SESSION_COOKIE } from "@/lib/custom-session"

const PROXY_SECRET = process.env.PROXY_SECRET ?? ""
if (!PROXY_SECRET && process.env.NODE_ENV !== "test") {
  console.warn(
    "[server-auth] PROXY_SECRET is not set. Proxy-header auth mode will accept any request. " +
    "Set PROXY_SECRET in your .env file.",
  )
}

/**
 * Build auth headers for server-side backend requests.
 *
 * Four-tier resolution:
 *  0. x-cc-user-id header set by middleware (custom session users in server components)
 *  1. JWT access token from Auth0 (when AUTH0_AUDIENCE is configured) → Bearer
 *  2. Auth0 session claims → X-User-* proxy headers
 *  3. Custom session cookie (API route / middleware context where req is available)
 *
 * @param session  Auth0 session if already fetched (avoids a second getSession call).
 * @param req      Pass from API route handlers / middleware to read custom session cookie.
 */
export async function buildAuthHeaders(
  session?: { user: Record<string, unknown> } | null,
  req?: NextRequest,
): Promise<Record<string, string>> {
  // Tier 0: middleware verified a custom session and set x-cc-user-id on the request.
  // Available in server components (layout.tsx) via next/headers.
  // This is reading a request header the middleware wrote — NOT doing session verification.
  try {
    const { headers: nextHeaders } = await import("next/headers")
    const reqHeaders = await nextHeaders()
    const ccUserId = reqHeaders.get("x-cc-user-id")
    if (ccUserId) {
      return {
        "X-User-Id":      ccUserId,
        "X-User-Email":   reqHeaders.get("x-cc-user-email") ?? "",
        "X-User-Name":    reqHeaders.get("x-cc-user-name") ?? "",
        "X-Proxy-Secret": PROXY_SECRET,
      }
    }
  } catch { /* not in a server component context (e.g. middleware itself) — skip */ }

  // Tier 1: JWT access token (when AUTH0_AUDIENCE is configured → real Bearer JWT)
  try {
    const { token } = await auth0.getAccessToken()
    const dotCount = (token?.match(/\./g) || []).length
    if (token && dotCount === 2) return { Authorization: `Bearer ${token}` }
  } catch { /* fall through */ }

  // Tier 2: Auth0 session → trusted proxy headers
  const s = session ?? (await auth0.getSession())
  if (s?.user) {
    return {
      "X-User-Id":      s.user.sub as string,
      "X-User-Email":   (s.user.email as string) ?? "",
      "X-User-Name":    (s.user.name as string) ?? "",
      "X-Proxy-Secret": PROXY_SECRET,
    }
  }

  // Tier 3: Custom session cookie — only when req is available (API routes, proxy)
  if (req) {
    const cookieVal = req.cookies.get(SESSION_COOKIE)?.value
    const custom = cookieVal ? await verifySessionToken(cookieVal) : null
    if (custom) {
      if (custom.accessToken) return { Authorization: `Bearer ${custom.accessToken}` }
      return {
        "X-User-Id":      custom.sub,
        "X-User-Email":   custom.email ?? "",
        "X-User-Name":    custom.name ?? "",
        "X-Proxy-Secret": PROXY_SECRET,
      }
    }
  }

  return {}
}
