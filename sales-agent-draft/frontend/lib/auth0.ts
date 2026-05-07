import { NextResponse } from "next/server"
import { Auth0Client } from "@auth0/nextjs-auth0/server"

const APP_BASE_URL = process.env.APP_BASE_URL ?? process.env.AUTH0_BASE_URL ?? "http://localhost:3000"

export const auth0 = new Auth0Client({
  appBaseUrl: APP_BASE_URL,
  // Single-transaction mode: prevents stale __txn_{state} cookies from
  // accumulating across abandoned login attempts. With parallel transactions
  // (the v4 default), each /auth/login creates its own __txn_{state} cookie,
  // and hitting an old /auth/callback?state=... URL fails with
  // "state parameter is invalid". Single mode keeps exactly one active
  // transaction at a time, which is what we want for a dev/single-user setup.
  enableParallelTransactions: false,
  authorizationParameters: {
    // audience is only set when the Auth0 API resource server exists;
    // without it Auth0 issues an opaque access token but we still get
    // user claims from the ID token / session — the proxy forwards those.
    ...(process.env.AUTH0_AUDIENCE ? { audience: process.env.AUTH0_AUDIENCE } : {}),
    scope: "openid profile email offline_access",
  },
  async onCallback(error, context, session) {
    const appBaseUrl = context.appBaseUrl ?? process.env.APP_BASE_URL ?? ""
    if (error) {
      return NextResponse.redirect(
        new URL(`/login?error=${encodeURIComponent(error.message)}`, appBaseUrl)
      )
    }
    // Block the login if the user's email isn't verified. They keep the session
    // (so /verify-email can read their email + sub for the resend flow), but the
    // middleware enforces /verify-email as the only reachable route.
    // Use !== true so a missing claim is also treated as unverified (fail closed).
    if (session?.user && session.user.email_verified !== true) {
      return NextResponse.redirect(new URL("/verify-email", appBaseUrl))
    }
    return NextResponse.redirect(
      new URL(context.returnTo || "/dashboard", appBaseUrl)
    )
  },
})
