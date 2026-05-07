import { SignJWT, jwtVerify } from "jose"

const secret = () => {
  const s = process.env.AUTH0_SECRET
  if (!s) throw new Error("AUTH0_SECRET env var is required")
  return new TextEncoder().encode(s)
}

export type SessionUser = {
  sub: string
  email: string
  name: string
  picture?: string
  accessToken?: string
}

export async function createSessionToken(user: SessionUser): Promise<string> {
  return new SignJWT({ user })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuedAt()
    .setExpirationTime("7d")
    .sign(secret())
}

export async function verifySessionToken(token: string): Promise<SessionUser | null> {
  if (!process.env.AUTH0_SECRET) return null
  try {
    const { payload } = await jwtVerify(token, secret(), { algorithms: ["HS256"] })
    return (payload as { user: SessionUser }).user
  } catch {
    return null
  }
}

export const SESSION_COOKIE = "cc_auth_session"
