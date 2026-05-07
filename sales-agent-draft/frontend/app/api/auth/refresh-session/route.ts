import { NextRequest, NextResponse } from "next/server"
import { auth0 } from "@/lib/auth0"

// Returns fresh email_verified state for the current Auth0 session AND
// writes the updated value back into the session cookie so middleware
// stops bouncing the user.
//
// Background: /auth/profile returns the cached cookie session (the ID-token
// claims captured at /auth/callback time), which never reflects post-callback
// verification. To pick up Auth0's latest server-side state we:
//
//   1. (Manual click only) Try refresh-token rotation via getAccessToken({
//      refresh: true }). With Auth0's RT rotation enabled (the recommended
//      default), each rotation invalidates the previous RT — so we ONLY do
//      this when the caller explicitly asks (manual=1) to avoid the 10-second
//      poll burning through refresh tokens and racing the user.
//   2. Otherwise (and as a fallback) call Auth0 /userinfo with the current
//      access token, which always returns the latest claims, and merge
//      email_verified into the session cookie via updateSession().
//
// Trust note: /userinfo is fetched over TLS to the Auth0 issuer; we trust its
// response to flip email_verified in the local session. The stronger guarantee
// would be the rotated ID token's verified JWT signature (path #1), but path
// #2 is acceptable because the access token in our session is itself bound to
// this user and Auth0 won't return claims for anyone else.

function isSameOrigin(req: NextRequest): boolean {
  const origin = req.headers.get("origin")
  if (!origin) return false
  const expected = process.env.APP_BASE_URL || ""
  if (expected) {
    try { return new URL(origin).origin === new URL(expected).origin } catch { return false }
  }
  try { return new URL(origin).origin === new URL(req.url).origin } catch { return false }
}

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 })
  }

  const session = await auth0.getSession()
  if (!session?.user?.sub) {
    return NextResponse.json({ error: "Not signed in" }, { status: 401 })
  }

  // Already verified? Short-circuit. No token rotation, no /userinfo call.
  if (session.user.email_verified === true) {
    return NextResponse.json({ email_verified: true, email: session.user.email ?? null })
  }

  // Only rotate the refresh token on explicit manual user action — the 10s
  // poll must NOT burn through RTs.
  const url = new URL(request.url)
  const allowRotation = url.searchParams.get("manual") === "1"

  let accessToken: string | undefined
  if (allowRotation) {
    try {
      const result = await auth0.getAccessToken({ refresh: true })
      accessToken = result.token
    } catch { /* fall through */ }
  }
  if (!accessToken) {
    try {
      const result = await auth0.getAccessToken()
      accessToken = result.token
    } catch { /* no usable token */ }
  }

  // After (any) refresh, the cookie session may carry updated claims already.
  let refreshed = await auth0.getSession()
  if (refreshed?.user?.email_verified === true) {
    return NextResponse.json({ email_verified: true, email: refreshed.user.email ?? null })
  }

  // Fallback: query /userinfo directly for the latest claims.
  if (accessToken) {
    const issuer = process.env.AUTH0_ISSUER_BASE_URL || ""
    if (issuer) {
      try {
        const res = await fetch(`${issuer.replace(/\/$/, "")}/userinfo`, {
          headers: { authorization: `Bearer ${accessToken}` },
          cache: "no-store",
        })
        if (res.ok) {
          const userinfo = (await res.json()) as { email_verified?: boolean; email?: string }
          if (userinfo.email_verified === true && refreshed) {
            // Persist into the cookie session so middleware lets the next
            // request through.
            await auth0.updateSession({
              ...refreshed,
              user: { ...refreshed.user, email_verified: true },
            })
            refreshed = await auth0.getSession()
          }
          return NextResponse.json({
            email_verified: userinfo.email_verified === true,
            email: userinfo.email ?? refreshed?.user?.email ?? null,
          })
        }
      } catch { /* ignore */ }
    }
  }

  return NextResponse.json({
    email_verified: refreshed?.user?.email_verified === true,
    email: refreshed?.user?.email ?? session.user.email ?? null,
  })
}
