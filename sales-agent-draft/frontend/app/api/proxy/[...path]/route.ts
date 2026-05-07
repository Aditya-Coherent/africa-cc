import { NextRequest, NextResponse } from "next/server"
import { BACKEND_URL } from "@/lib/config"
import { buildAuthHeaders } from "@/lib/server-auth"

// Prevent Next.js from statically caching authenticated proxy responses
export const dynamic = "force-dynamic"

type Params = { params: Promise<{ path: string[] }> }

export async function GET(req: NextRequest, { params }: Params) {
  return proxyRequest(req, (await params).path, "GET")
}
export async function POST(req: NextRequest, { params }: Params) {
  return proxyRequest(req, (await params).path, "POST")
}
export async function DELETE(req: NextRequest, { params }: Params) {
  return proxyRequest(req, (await params).path, "DELETE")
}
export async function PUT(req: NextRequest, { params }: Params) {
  return proxyRequest(req, (await params).path, "PUT")
}
export async function PATCH(req: NextRequest, { params }: Params) {
  return proxyRequest(req, (await params).path, "PATCH")
}

async function proxyRequest(req: NextRequest, path: string[], method: string) {
  const joinedPath = path.join("/")
  const PUBLIC_GET_PATHS = new Set([
    "api/v1/pipeline/globe-signals",
    "api/v1/pipeline/public-trends",
    "api/v1/pipeline/public-latest-run",
  ])
  const PUBLIC_POST_PATHS = new Set([
    "api/v1/contact",
  ])
  const isPublic =
    (method === "GET" && PUBLIC_GET_PATHS.has(joinedPath)) ||
    (method === "POST" && PUBLIC_POST_PATHS.has(joinedPath))

  const authHeaders = await buildAuthHeaders(null, req)
  if (!isPublic && !Object.keys(authHeaders).length) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 })
  }

  // Validate path before constructing URL — reject traversal and protocol injection
  if (/(\.\.|\/\/)/.test(joinedPath)) {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 })
  }

  // Block access to internal FastAPI docs/schema endpoints
  if (joinedPath === "docs" || joinedPath === "openapi.json" || joinedPath === "redoc") {
    return NextResponse.json({ error: "Forbidden" }, { status: 403 })
  }

  const url = `${BACKEND_URL}/${joinedPath}${req.nextUrl.search}`
  const hasBody = method !== "GET" && method !== "HEAD"
  const body = hasBody ? await req.arrayBuffer() : undefined

  const forwardHeaders: Record<string, string> = { ...authHeaders }
  const contentType = req.headers.get("Content-Type")
  if (hasBody && contentType) forwardHeaders["Content-Type"] = contentType
  else if (hasBody) forwardHeaders["Content-Type"] = "application/json"

  // Forward the originating client IP for backend rate-limiting on public routes.
  // Take only the first hop — defends against a hostile downstream prepending fake IPs.
  const fwd = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim()
  const peer = req.headers.get("x-real-ip") || ""
  const clientIp = fwd || peer
  if (clientIp) forwardHeaders["X-Forwarded-For"] = clientIp

  const upstream = await fetch(url, { method, headers: forwardHeaders, body, cache: "no-store" })

  // SSE streams must be passed through as raw body — calling .json() would buffer and hang
  if (upstream.headers.get("content-type")?.includes("text/event-stream")) {
    return new Response(upstream.body, {
      status: upstream.status,
      headers: {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
      },
    })
  }

  const data = await upstream.json().catch(() => ({}))
  const res = NextResponse.json(data, { status: upstream.status })
  res.headers.set("Cache-Control", "no-store, no-cache, must-revalidate")
  res.headers.set("Pragma", "no-cache")
  return res
}
