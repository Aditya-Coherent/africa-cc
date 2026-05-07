import { NextRequest, NextResponse } from "next/server"
import { BACKEND_URL } from "@/lib/config"

const BACKEND = BACKEND_URL

/**
 * Nylas OAuth callback proxy.
 *
 * Nylas redirects the user here after authorization:
 *   GET /api/email/callback?code=xxx&state=xxx
 *
 * We forward code + state to the backend, which:
 *   - Verifies the HMAC-signed state (CSRF protection)
 *   - Exchanges the code for a Nylas grant
 *   - Persists the grant in the DB
 *
 * Then we redirect the user to /email/settings.
 * This keeps the OAuth redirect URI on the frontend domain so the backend
 * never needs to be publicly registered in Nylas — only the frontend URL is.
 */
export async function GET(req: NextRequest) {
  const { searchParams } = req.nextUrl
  const code  = searchParams.get("code")
  const state = searchParams.get("state")
  const error = searchParams.get("error")

  // User denied Nylas permission
  if (error) {
    return NextResponse.redirect(
      new URL("/email/settings?error=oauth_denied", req.nextUrl.origin)
    )
  }

  if (!code || !state) {
    return NextResponse.redirect(
      new URL("/email/settings?error=invalid_callback", req.nextUrl.origin)
    )
  }

  try {
    const upstream = await fetch(
      `${BACKEND}/api/v1/email/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`,
      {
        redirect: "manual",   // don't follow backend's own redirect
        cache:    "no-store",
      }
    )

    // 2xx or 3xx both mean success — backend handled the grant
    if (upstream.ok || (upstream.status >= 300 && upstream.status < 400)) {
      return NextResponse.redirect(
        new URL("/email/settings?connected=1", req.nextUrl.origin)
      )
    }

    // Backend returned an error (e.g. tampered state)
    return NextResponse.redirect(
      new URL("/email/settings?error=callback_failed", req.nextUrl.origin)
    )
  } catch {
    return NextResponse.redirect(
      new URL("/email/settings?error=callback_failed", req.nextUrl.origin)
    )
  }
}
