import { NextRequest, NextResponse } from "next/server";

// Block RFC-1918, loopback, link-local (AWS metadata), and all non-https schemes.
// This endpoint resolves redirect chains for RSS feed URLs — restrict to https only.
const BLOCKED_HOST = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|169\.254\.|0\.0\.0\.0|::1)/i;

function isSafeUrl(raw: string): boolean {
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "https:") return false;
    if (BLOCKED_HOST.test(parsed.hostname)) return false;
    return true;
  } catch {
    return false;
  }
}

export async function GET(req: NextRequest) {
  const url = req.nextUrl.searchParams.get("url");
  if (!url) return NextResponse.json({ resolved: null }, { status: 400 });

  if (!isSafeUrl(url)) {
    return NextResponse.json({ error: "Invalid URL" }, { status: 400 });
  }

  try {
    const res = await fetch(url, {
      method: "GET",
      redirect: "follow",
      headers: { "User-Agent": "Mozilla/5.0 (compatible; CoherentConnect/1.0)" },
      signal: AbortSignal.timeout(6000),
    });
    // Validate the resolved URL too — redirect chain may land on internal host
    if (!isSafeUrl(res.url)) {
      return NextResponse.json({ error: "Invalid URL" }, { status: 400 });
    }
    return NextResponse.json({ resolved: res.url });
  } catch {
    return NextResponse.json({ resolved: url });
  }
}
