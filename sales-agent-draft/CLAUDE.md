# CoherentConnect — Project Rules

## What This Is
B2B sales intelligence SaaS for the Indian market. Backend: Python/FastAPI (`backend/`). Frontend: Next.js App Router (`frontend/`). Core engines: `smart_crawl.py` (web intelligence) and `free_deep_research.py` (company research). Pricing is **quota-based** — credits were removed.

## Architecture Quick Reference

| Layer | Stack |
|---|---|
| Backend | Python/FastAPI — `backend/` |
| Frontend | Next.js App Router — `frontend/` |
| Auth | Auth0 (Google SSO) + custom email/password dual-session |
| Crawl engine | `backend/enrichment/smart_crawl.py` |
| LLMs | GPT-4o-mini (extraction), Claude Haiku (some ops) |
| Scrapers | scrapling (curl_cffi) → Playwright fallback → crawl4ai |
| Cost tracking | `backend/cost/meter.py` — per-op INR cost (USD × 83) |
| Main branch | `feature/coherentconnect-v2` |

## Hard Rules — Auth

- **NEVER** use server-side `auth0.getSession()` alone for auth state — it misses email/password users who have a `SESSION_COOKIE` instead of an Auth0 cookie
- **ALWAYS** use client-side `listProfiles()` call for auth-aware UI: `useEffect(() => { listProfiles().then(() => setLoggedIn(true)).catch(() => setLoggedIn(false)) }, [])`
- **NEVER** add auth-aware UI without using `OpenAppNavButton` from `frontend/components/ui/open-app-button.tsx`
- **ALWAYS** check that `frontend/middleware.ts` matcher regex excludes all static file extensions (`.png`, `.jpg`, `.svg`, `.woff`, `.json`, etc.) when editing middleware

## Hard Rules — Smart Crawl

- **NEVER** remove `follow_redirects=False` from scrapling calls — this is an intentional SSRF defense
- **NEVER** remove cost tracking calls to `backend/cost/meter.py` from crawl operations
- Before any crawl change, check these known gaps first: sitemap discovery, link extraction (SPA/data-href/pagination), `_SKIP_RE` over-filtering, WordPress REST API, RSS/Atom feeds, JSON-LD URL extraction
- Sparse nav (<8 links) should escalate to Playwright for homepage — check before modifying threshold logic

## Hard Rules — Billing / Pricing

- **NEVER** expose `credits_per_month` or any credits field in `PlanResponse` or any public API response — pricing is quota-based only
- **NEVER** add billing/credits UI to any public-facing component

## Hard Rules — General

- **NEVER** add a new Python or npm dependency without first checking if equivalent functionality already exists in the project
- **NEVER** modify auth middleware without reading the full matcher regex first
- **NEVER** touch `_merge_intel()` in smart_crawl without understanding the chunk merge order

## Auto-Invocations (Project-Specific)

| When you detect | Auto-invoke |
|---|---|
| Any change to `smart_crawl.py` before deploying | `/pre-mortem` (once installed) |
| Any change to auth middleware or auth flow | Verify both Auth0 + email/password paths work |
| Any new API endpoint | Confirm auth guard is present — no unauthenticated access |
| Crawl quality regression | Check the 8 known gaps listed above before fixing |
| Adding new frontend page/component | Check if it needs auth-awareness → use `OpenAppNavButton` |

## Key File Locations

- Auth middleware: `frontend/middleware.ts`
- Auth-aware nav button: `frontend/components/ui/open-app-button.tsx`
- Crawl engine: `backend/enrichment/smart_crawl.py`
- Deep research: `backend/enrichment/free_deep_research.py`
- Cost meter: `backend/cost/meter.py`
- API routes: `backend/routers/`
