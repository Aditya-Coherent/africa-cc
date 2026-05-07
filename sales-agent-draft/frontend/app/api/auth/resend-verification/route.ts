import { NextRequest, NextResponse } from "next/server"
import { auth0 } from "@/lib/auth0"

// Same-origin guard. SameSite=lax cookies block cross-site form-style POSTs,
// but a malicious page could still trigger this via fetch() if the user is
// authenticated. Verifying the Origin header (which the browser sets and
// pages cannot forge) makes this same-origin only.
function isSameOrigin(req: NextRequest): boolean {
  const origin = req.headers.get("origin")
  if (!origin) return false
  const expected = process.env.APP_BASE_URL || ""
  if (expected) {
    try { return new URL(origin).origin === new URL(expected).origin } catch { return false }
  }
  // Fallback: compare against the request URL's own origin.
  try { return new URL(origin).origin === new URL(req.url).origin } catch { return false }
}

// Per-sub rate limit (in-memory; resets on server restart, fine for our scale).
// Auth0 itself throttles POST /api/v2/jobs/verification-email; this is just UX-level.
const COOLDOWN_MS = 60_000
const lastSent = new Map<string, number>()

let cachedToken: { token: string; expiresAt: number } | null = null

async function getMgmtToken(domain: string, clientId: string, clientSecret: string): Promise<string> {
  const now = Date.now()
  if (cachedToken && cachedToken.expiresAt > now + 60_000) return cachedToken.token

  const res = await fetch(`https://${domain}/oauth/token`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      grant_type: "client_credentials",
      client_id: clientId,
      client_secret: clientSecret,
      audience: `https://${domain}/api/v2/`,
    }),
    cache: "no-store",
  })
  if (!res.ok) {
    throw new Error(`Management token request failed: ${res.status}`)
  }
  const data = (await res.json()) as { access_token: string; expires_in: number }
  cachedToken = {
    token: data.access_token,
    expiresAt: now + data.expires_in * 1000,
  }
  return data.access_token
}

export async function POST(request: NextRequest) {
  if (!isSameOrigin(request)) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 })
  }
  const session = await auth0.getSession()
  if (!session?.user?.sub) {
    return NextResponse.json({ error: "Not signed in" }, { status: 401 })
  }
  if (session.user.email_verified === true) {
    return NextResponse.json({ error: "Already verified" }, { status: 400 })
  }

  const sub = session.user.sub
  const now = Date.now()
  const last = lastSent.get(sub) ?? 0
  const remaining = COOLDOWN_MS - (now - last)
  if (remaining > 0) {
    return NextResponse.json(
      { error: "Too many requests", retry_after: Math.ceil(remaining / 1000) },
      { status: 429 }
    )
  }

  // Auth0 domain is what the SDK reads as AUTH0_DOMAIN. Fall back to issuer URL host.
  const issuer = process.env.AUTH0_ISSUER_BASE_URL || ""
  const domain =
    process.env.AUTH0_DOMAIN ||
    (issuer ? new URL(issuer).host : "")
  const clientId = process.env.AUTH0_MGMT_CLIENT_ID || ""
  const clientSecret = process.env.AUTH0_MGMT_CLIENT_SECRET || ""

  if (!domain || !clientId || !clientSecret) {
    return NextResponse.json(
      { error: "Resend not configured" },
      { status: 503 }
    )
  }

  try {
    const token = await getMgmtToken(domain, clientId, clientSecret)
    const res = await fetch(`https://${domain}/api/v2/jobs/verification-email`, {
      method: "POST",
      headers: {
        "content-type": "application/json",
        authorization: `Bearer ${token}`,
      },
      body: JSON.stringify({ user_id: sub }),
      cache: "no-store",
    })

    if (res.status === 429) {
      return NextResponse.json(
        { error: "Auth0 rate limit", retry_after: 60 },
        { status: 429 }
      )
    }
    if (!res.ok) {
      // Don't echo Auth0's status code — would let a caller probe whether
      // the M2M token is bad vs. the user_id is bad. Generic error only.
      return NextResponse.json(
        { error: "Failed to send verification email" },
        { status: 502 }
      )
    }

    lastSent.set(sub, now)
    return NextResponse.json({ ok: true })
  } catch {
    return NextResponse.json({ error: "Failed to send verification email" }, { status: 500 })
  }
}
