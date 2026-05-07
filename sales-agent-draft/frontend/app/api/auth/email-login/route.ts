// PLACEHOLDER ROPG route. If wired up, this MUST refuse to issue a session
// when userInfo.email_verified === false (mirror the Auth0Client onCallback
// gate in lib/auth0.ts). Email verification is the source of truth.
import { NextRequest, NextResponse } from "next/server"
import { createSessionToken, SESSION_COOKIE } from "@/lib/custom-session"

const AUTH0_DOMAIN   = process.env.AUTH0_ISSUER_BASE_URL?.replace(/\/$/, "") ?? ""
const CLIENT_ID      = process.env.AUTH0_CLIENT_ID ?? ""
const CLIENT_SECRET  = process.env.AUTH0_CLIENT_SECRET ?? ""

export async function POST(request: NextRequest) {
  const { email, password } = await request.json()

  if (!email || !password) {
    return NextResponse.json({ error: "Email and password are required" }, { status: 400 })
  }

  // Call Auth0 Resource Owner Password Grant
  // Requires "Password" grant type enabled in Auth0 dashboard:
  // Settings → Advanced → Grant Types → check "Password"
  const tokenRes = await fetch(`${AUTH0_DOMAIN}/oauth/token`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      grant_type: "http://auth0.com/oauth/grant-type/password-realm",
      realm: "Username-Password-Authentication",
      username: email,
      password,
      client_id: CLIENT_ID,
      client_secret: CLIENT_SECRET,
      scope: "openid profile email",
      audience: process.env.AUTH0_AUDIENCE,
    }),
  })

  if (!tokenRes.ok) {
    const err = await tokenRes.json().catch(() => ({}))
    const msg = (err as { error_description?: string }).error_description ?? "Invalid email or password"
    return NextResponse.json({ error: msg }, { status: 401 })
  }

  const tokens = await tokenRes.json() as { access_token: string }

  // Fetch user profile
  const userRes  = await fetch(`${AUTH0_DOMAIN}/userinfo`, {
    headers: { Authorization: `Bearer ${tokens.access_token}` },
  })
  const userInfo = await userRes.json() as {
    sub: string; email: string; name: string; picture?: string
  }

  const sessionToken = await createSessionToken({
    sub:         userInfo.sub,
    email:       userInfo.email,
    name:        userInfo.name,
    picture:     userInfo.picture,
    accessToken: tokens.access_token,
  })

  const response = NextResponse.json({ ok: true })
  response.cookies.set(SESSION_COOKIE, sessionToken, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 60 * 60 * 24 * 7, // 7 days
  })
  return response
}
