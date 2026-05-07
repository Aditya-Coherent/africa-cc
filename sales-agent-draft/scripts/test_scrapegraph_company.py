"""Standalone test of ScrapeGraphAI on real company sites.

Pipeline:
  1. Discover the site's sitemap (no API: try /sitemap.xml, /sitemap_index.xml,
     /robots.txt). Returns a flat list of URLs.
  2. From that list, pick the most-likely URL for each role:
       about | contact | press_releases | news | investor
     using cheap regex matching on the path.
  3. Run ScrapeGraphAI (gpt-4o-mini) twice per company:
       a. on the About page → company profile + leadership + revenue + contact
       b. on the Press/News page → list of recent press releases (title, date, url)
  4. Print everything + total token usage + estimated cost.

Does NOT touch any existing pipeline code. New file only.
"""
from __future__ import annotations

import gzip
import io
import json
import re
import sys
import time
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree as ET

import requests

# UTF-8 stdout for Windows console
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# Project root on path
sys.path.insert(0, r"c:/Users/aditya.jha/Desktop/sales agent")
from backend.config import get_settings  # noqa: E402

from scrapegraphai.graphs import SmartScraperGraph  # noqa: E402

USER_AGENT = "Mozilla/5.0 (compatible; SalesAgentTest/1.0)"
TIMEOUT = 15

# gpt-4o-mini pricing (USD per 1M tokens) — update if OpenAI changes them
PRICE_INPUT_PER_1M = 0.150
PRICE_OUTPUT_PER_1M = 0.600


# ─── 1. Sitemap discovery ───────────────────────────────────────────────────

def _fetch(url: str) -> bytes | None:
    try:
        r = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": USER_AGENT})
        if r.status_code == 200 and r.content:
            return r.content
    except Exception:
        pass
    return None


def _parse_sitemap_xml(xml_bytes: bytes, base: str) -> list[str]:
    """Parse a sitemap or sitemap-index, recursing one level. Returns flat URL list."""
    urls: list[str] = []
    try:
        # Handle gzipped sitemaps
        if xml_bytes[:2] == b"\x1f\x8b":
            xml_bytes = gzip.decompress(xml_bytes)
        root = ET.fromstring(xml_bytes)
    except Exception:
        return urls

    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    # If it's a sitemap-index, recurse into each child sitemap (cap depth at 1)
    for sm in root.findall("sm:sitemap/sm:loc", ns):
        child_url = (sm.text or "").strip()
        if child_url:
            child_bytes = _fetch(child_url)
            if child_bytes:
                urls.extend(_parse_sitemap_xml(child_bytes, base))
    # If it's a urlset, collect each url/loc
    for loc in root.findall("sm:url/sm:loc", ns):
        u = (loc.text or "").strip()
        if u:
            urls.append(u)
    return urls


def discover_sitemap(domain: str) -> list[str]:
    """Try common sitemap paths + robots.txt. Returns deduped URL list."""
    parsed = urlparse(domain)
    base = f"{parsed.scheme}://{parsed.netloc}"

    candidates: list[str] = []

    # 1. robots.txt
    robots = _fetch(urljoin(base, "/robots.txt"))
    if robots:
        for line in robots.decode("utf-8", errors="ignore").splitlines():
            if line.lower().startswith("sitemap:"):
                candidates.append(line.split(":", 1)[1].strip())

    # 2. Standard fallback paths
    for path in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml"):
        candidates.append(urljoin(base, path))

    # Dedupe, preserve order
    seen: set[str] = set()
    candidates = [c for c in candidates if not (c in seen or seen.add(c))]

    all_urls: list[str] = []
    for cand in candidates:
        body = _fetch(cand)
        if body:
            urls = _parse_sitemap_xml(body, base)
            if urls:
                all_urls.extend(urls)

    # Dedupe
    final_seen: set[str] = set()
    return [u for u in all_urls if not (u in final_seen or final_seen.add(u))]


# ─── 2. Pick relevant pages by URL pattern ──────────────────────────────────

# Each role: list of (regex, score). Higher score wins; ties broken by shorter path
# (index pages are shorter than individual articles).
ROLE_PATTERNS: dict[str, list[tuple[str, int]]] = {
    "about": [
        (r"^/about[-_]?us/?$", 100),
        (r"^/about/?$", 95),
        (r"^/our[-_]story/?$", 90),
        (r"^/who[-_]we[-_]are/?$", 90),
        (r"^/company[-_]?profile/?$", 85),
    ],
    "contact": [
        (r"^/contact[-_]?us/?$", 100),
        (r"^/contact/?$", 95),
        (r"^/get[-_]in[-_]touch/?$", 80),
    ],
    "press_releases": [
        (r"^/press[-_]?releases?/?$", 100),
        (r"^/newsroom/?$", 95),
        (r"^/media[-_/]center/?$", 90),
        (r"^/press/?$", 85),
        (r"/press[-_]?releases?/?$", 70),  # only as fallback
    ],
    "news": [
        (r"^/news/?$", 100),
        (r"^/blog/?$", 90),
        (r"^/insights/?$", 85),
        (r"^/latest[-_]news/?$", 80),
    ],
    "leadership": [
        (r"^/our[-_]leadership/board[-_]of[-_]directors/?$", 100),
        (r"^/leadership/?$", 95),
        (r"^/our[-_]leadership/?$", 95),
        (r"^/board[-_]of[-_]directors/?$", 90),
        (r"^/management[-_]team/?$", 90),
        (r"^/our[-_]team/?$", 85),
        (r"^/team/?$", 80),
        (r"/leadership/?$", 60),
    ],
}


def pick_relevant_pages(urls: list[str]) -> dict[str, str]:
    """For each role, return the BEST-scoring URL based on path regex.

    Index pages (e.g. /press-releases) win over individual articles
    (e.g. /press-releases/dabur-ventures) because the regex anchors require
    the path to END after the role name.
    """
    out: dict[str, str] = {}
    for role, patterns in ROLE_PATTERNS.items():
        compiled = [(re.compile(p, re.IGNORECASE), s) for p, s in patterns]
        best_score = -1
        best_url = ""
        for u in urls:
            path = urlparse(u).path.rstrip("/").lower() or "/"
            for rx, score in compiled:
                if rx.search(path):
                    # Prefer higher score; on tie, prefer shorter path (more index-like)
                    if score > best_score or (score == best_score and len(path) < len(urlparse(best_url).path)):
                        best_score = score
                        best_url = u
                    break
        if best_url:
            out[role] = best_url
    return out


# ─── 3. ScrapeGraphAI runners ───────────────────────────────────────────────

def _make_config(api_key: str) -> dict:
    return {
        "llm": {
            "api_key": api_key,
            "model": "openai/gpt-4o-mini",
            "temperature": 0.0,
        },
        "verbose": False,
        "headless": True,
    }


COMPANY_PROFILE_PROMPT = """Extract a structured company profile from this page. Return JSON with these EXACT fields:

- company_name (string)
- tagline (string)
- about_us (string, 3-5 sentences describing the company)
- what_they_do (string, what products/services they sell)
- founded_year (string, just the year)
- industry (string)
- headquarters (string, full address if available)
- revenue (string, latest revenue figure with year, e.g. "INR 1,234 Cr FY24" — empty if not present)
- employee_count (string)
- leadership: array of {name, role} for EVERY named executive on the page
- key_products: array of strings
- services: array of strings
- contact_email (string)
- contact_phone (string)
- contact_address (string)
- social_links: array of {platform, url}

CRITICAL: Use ONLY information visible on the page. NEVER invent names, numbers, or facts.
If a field is not on the page, return empty string or empty array."""


LEADERSHIP_PROMPT = """Extract every named executive / board member / leader visible on this page.
Return JSON:

{
  "leadership": [
    {"name": "...", "role": "...", "bio_snippet": "1 sentence if visible"}
  ]
}

Include EVERY person on the page. NEVER invent names. If no people are listed, return {"leadership": []}."""


PRESS_RELEASES_PROMPT = """Extract recent press releases / news posts from this page. Return JSON:

{
  "press_releases": [
    {
      "title": "...",
      "date": "YYYY-MM-DD or as shown",
      "url": "absolute or relative URL",
      "summary": "1 sentence if visible"
    }
  ]
}

Return up to 15 most recent items. ONLY include items actually visible on the page.
If the page has no press releases, return {"press_releases": []}."""


def run_scrapegraph(prompt: str, url: str, api_key: str) -> tuple[dict, dict]:
    """Returns (extracted_dict, execution_info_with_token_counts)."""
    graph = SmartScraperGraph(
        prompt=prompt,
        source=url,
        config=_make_config(api_key),
    )
    result = graph.run()
    try:
        info = graph.get_execution_info()
    except Exception:
        info = []
    return result, info


def _sum_tokens(execution_info) -> tuple[int, int, float]:
    """Walk execution_info (list of dicts from langchain callbacks) and sum tokens.

    ScrapeGraphAI returns each node's stats. We pull prompt+completion totals.
    """
    p_tot = c_tot = 0
    cost_reported = 0.0
    if isinstance(execution_info, list):
        for step in execution_info:
            if not isinstance(step, dict):
                continue
            p_tot += int(step.get("prompt_tokens") or 0)
            c_tot += int(step.get("completion_tokens") or 0)
            try:
                cost_reported += float(step.get("total_cost_USD") or 0)
            except Exception:
                pass
    return p_tot, c_tot, cost_reported


def _estimate_cost(p_tokens: int, c_tokens: int) -> float:
    return (p_tokens / 1_000_000) * PRICE_INPUT_PER_1M + (c_tokens / 1_000_000) * PRICE_OUTPUT_PER_1M


# ─── 4. End-to-end per company ──────────────────────────────────────────────

def process_company(homepage: str, api_key: str) -> dict:
    print(f"\n{'='*70}")
    print(f"COMPANY: {homepage}")
    print('=' * 70)

    t0 = time.time()

    # Step 1: sitemap discovery
    print("[1/4] Discovering sitemap...")
    sm_t0 = time.time()
    urls = discover_sitemap(homepage)
    print(f"      Found {len(urls)} URLs in sitemap ({time.time() - sm_t0:.1f}s)")

    # Step 2: pick relevant pages
    print("[2/4] Picking relevant pages by URL pattern...")
    picks = pick_relevant_pages(urls)
    if not picks:
        # Fallback: just use the homepage
        picks = {"about": homepage}
        print("      No about/press URLs matched in sitemap — falling back to homepage")
    for role, u in picks.items():
        print(f"      {role:15s} -> {u}")

    # Choose URLs to actually scrape
    about_url = picks.get("about") or homepage
    leadership_url = picks.get("leadership")
    press_url = picks.get("press_releases") or picks.get("news")

    total_p = total_c = 0
    total_reported_cost = 0.0
    result: dict = {"homepage": homepage, "sitemap_count": len(urls), "selected_urls": picks}

    # Step 3a: scrape About page
    print(f"\n[3a/5] Scraping ABOUT page: {about_url}")
    sg_t0 = time.time()
    try:
        profile, info = run_scrapegraph(COMPANY_PROFILE_PROMPT, about_url, api_key)
        p, c, reported = _sum_tokens(info)
        total_p += p
        total_c += c
        total_reported_cost += reported
        print(f"      done in {time.time() - sg_t0:.1f}s | prompt={p} completion={c} tokens")
        result["profile"] = profile
    except Exception as e:
        print(f"      ERROR: {type(e).__name__}: {e}")
        result["profile"] = {"error": str(e)}

    # Step 3b: scrape dedicated Leadership page (if found and different from about)
    if leadership_url and leadership_url != about_url:
        print(f"\n[3b/5] Scraping LEADERSHIP page: {leadership_url}")
        sg_t0 = time.time()
        try:
            ld, info = run_scrapegraph(LEADERSHIP_PROMPT, leadership_url, api_key)
            p, c, reported = _sum_tokens(info)
            total_p += p
            total_c += c
            total_reported_cost += reported
            print(f"      done in {time.time() - sg_t0:.1f}s | prompt={p} completion={c} tokens")
            result["leadership_page"] = ld
        except Exception as e:
            print(f"      ERROR: {type(e).__name__}: {e}")
            result["leadership_page"] = {"error": str(e)}
    else:
        print("\n[3b/5] No dedicated leadership URL — skipping")
        result["leadership_page"] = None

    # Step 4: scrape Press / News page
    if press_url:
        print(f"\n[4/5] Scraping PRESS page: {press_url}")
        sg_t0 = time.time()
        try:
            press, info = run_scrapegraph(PRESS_RELEASES_PROMPT, press_url, api_key)
            p, c, reported = _sum_tokens(info)
            total_p += p
            total_c += c
            total_reported_cost += reported
            print(f"      done in {time.time() - sg_t0:.1f}s | prompt={p} completion={c} tokens")
            result["press_releases"] = press
        except Exception as e:
            print(f"      ERROR: {type(e).__name__}: {e}")
            result["press_releases"] = {"error": str(e)}
    else:
        print("\n[4/5] No press/news URL found in sitemap — skipping")
        result["press_releases"] = None

    estimated = _estimate_cost(total_p, total_c)
    result["_meta"] = {
        "total_time_sec": round(time.time() - t0, 1),
        "prompt_tokens": total_p,
        "completion_tokens": total_c,
        "total_tokens": total_p + total_c,
        "estimated_cost_usd": round(estimated, 6),
        "scrapegraph_reported_cost_usd": round(total_reported_cost, 6),
    }
    return result


# ─── 5. Main ────────────────────────────────────────────────────────────────

def main() -> None:
    api_key = get_settings().openai_api_key
    if not api_key:
        print("ERROR: OPENAI_API_KEY not configured in backend/config.py settings")
        sys.exit(1)

    targets = [
        "https://www.dabur.com/",
        "https://www.coherentmarketinsights.com/",
    ]

    all_results = []
    for url in targets:
        all_results.append(process_company(url, api_key))

    # Pretty-print results
    print("\n\n" + "=" * 70)
    print("FULL EXTRACTED DATA")
    print("=" * 70)
    for r in all_results:
        print()
        print(json.dumps(r, indent=2, ensure_ascii=False, default=str))

    # Cost summary
    print("\n\n" + "=" * 70)
    print("COST SUMMARY")
    print("=" * 70)
    total_cost = 0.0
    for r in all_results:
        meta = r.get("_meta", {})
        print(
            f"{r['homepage']:55s} | "
            f"{meta.get('total_time_sec',0):6.1f}s | "
            f"{meta.get('total_tokens',0):>6} tok | "
            f"${meta.get('estimated_cost_usd',0):.4f}"
        )
        total_cost += float(meta.get("estimated_cost_usd", 0))
    print(f"\nTOTAL across {len(all_results)} companies: ${total_cost:.4f}")
    print(f"Average per company:                ${total_cost/max(len(all_results),1):.4f}")


if __name__ == "__main__":
    main()
