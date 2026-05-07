/** Plain HTTP 200 for load balancers / debugging — no auth, no backend. */
export function GET() {
  return new Response("ok", {
    status: 200,
    headers: { "content-type": "text/plain; charset=utf-8", "cache-control": "no-store" },
  })
}
