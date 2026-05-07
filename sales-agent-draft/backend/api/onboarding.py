import asyncio
import json
import logging
import re
from typing import Any

from bs4 import BeautifulSoup
from fastapi import APIRouter, Depends, HTTPException

from backend.accounts.auth import get_current_user
from backend.cache import cache_key, cached_get, cached_set
from backend.config import get_settings
from backend.enrichment.smart_crawl import smart_crawl
from backend.utils.domain import normalize_domain, safe_fetch, validate_domain
from backend.utils.domain_to_profile import intel_to_suggestions

logger = logging.getLogger(__name__)
router = APIRouter(tags=["onboarding"])

# Onboarding scrape cache — keyed by normalized domain, shared across users
# (output is public web data; per-user suggestion mapping still runs fresh).
# 30 days: long enough that re-clicks/retries during onboarding are free,
# short enough that someone re-onboarding months later gets refreshed data.
_ONBOARDING_TTL = 30 * 24 * 3600
_ONBOARDING_CACHE_VERSION = "v2"  # v2: target-industries disambiguation + client-logo evidence

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; CoherentBot/1.0)",
    "Accept": "text/html,application/xhtml+xml",
}


async def _extract_logo_url(domain: str) -> str | None:
    """Pull the best logo URL from the homepage HTML.

    Prefers (in order): apple-touch-icon → og:image → link rel=icon. Returns
    None if nothing usable. Cached per-domain — re-scans of the same site
    skip the fetch.
    """
    ck = cache_key("onboarding_logo", _ONBOARDING_CACHE_VERSION, domain.removeprefix("www."))
    cached = cached_get(ck)
    if cached is not None:
        return cached or None  # empty string sentinel = "we tried, found nothing"

    url = f"https://{domain}"
    try:
        resp = await safe_fetch(url, headers=_HEADERS, timeout=8)
        html = resp.text
    except Exception as e:
        logger.warning("logo fetch failed for %s: %s", domain, e)
        cached_set(ck, "", ttl=_ONBOARDING_TTL)
        return None

    soup = BeautifulSoup(html, "html.parser")
    candidates: list[str] = []

    for link in soup.find_all("link", rel=True):
        rels = [r.lower() for r in (link.get("rel") or [])]
        href = (link.get("href") or "").strip()
        if not href:
            continue
        if "apple-touch-icon" in rels:
            candidates.append(href)
        elif "icon" in rels and "shortcut" not in rels:
            candidates.append(href)

    for m in soup.find_all("meta"):
        if m.get("property", "").lower() == "og:image" or m.get("name", "").lower() == "og:image":
            content = (m.get("content") or "").strip()
            if content:
                candidates.insert(0, content)  # prefer og:image — usually higher-quality
                break

    for c in candidates:
        if c.startswith("//"):
            absolute = f"https:{c}"
        elif c.startswith("http://") or c.startswith("https://"):
            absolute = c
        elif c.startswith("/"):
            absolute = f"https://{domain}{c}"
        else:
            absolute = f"https://{domain}/{c}"
        cached_set(ck, absolute, ttl=_ONBOARDING_TTL)
        return absolute

    cached_set(ck, "", ttl=_ONBOARDING_TTL)
    return None


async def _fetch_homepage_text(domain: str) -> str:
    """Fetch the homepage and return a condensed title + meta + headings + body snippet.

    Returns an empty string if the fetch fails or is blocked by SSRF guards.
    """
    url = f"https://{domain}"
    try:
        resp = await safe_fetch(url, headers=_HEADERS, timeout=12)
        html = resp.text
    except ValueError as e:
        logger.warning("homepage fetch blocked for %s: %s", domain, e)
        return ""
    except Exception as e:
        logger.warning("homepage fetch failed for %s: %s", domain, e)
        return ""

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "img"]):
        tag.decompose()

    title = (soup.title.string or "").strip() if soup.title else ""
    meta_desc = ""
    for m in soup.find_all("meta"):
        if m.get("name", "").lower() in ("description", "og:description") or m.get("property", "") == "og:description":
            meta_desc = (m.get("content") or "").strip()
            if meta_desc:
                break

    headings = " | ".join(
        h.get_text(" ", strip=True)
        for h in soup.find_all(["h1", "h2", "h3"])[:20]
        if h.get_text(strip=True)
    )

    body_text = re.sub(r"\s{3,}", "\n", soup.get_text(" ", strip=True))[:4000]
    return f"Title: {title}\nMeta: {meta_desc}\nHeadings: {headings}\n\nPage text:\n{body_text}"


async def _homepage_fallback(domain: str) -> dict:
    """Minimal homepage scrape → LLM extraction when smart_crawl returns nothing."""
    snippet = await _fetch_homepage_text(domain)
    if not snippet:
        return {}

    settings = get_settings()
    if not settings.openai_api_key:
        return {}

    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    prompt = (
        "Extract structured company info from this webpage snippet.\n"
        "Return ONLY valid JSON with these keys:\n"
        "  company_summary (string, 1-2 sentences),\n"
        "  products (list of {name, description}) — each description must be 2-3 sentences grounded in the page text, "
        "stating what it does, who it's for, and its key value. Avoid generic marketing fluff.\n"
        "  services (list of {name, description}) — same detail level as products.\n\n"
        "  client_evidence (list of {name, industry, source_phrase}) — EVERY client / brand / customer name "
        "that appears anywhere on the page (logo strips, 'our clients', case studies, testimonials, 'as seen in', "
        "press mentions). For each: map the client to its primary industry using common-knowledge mapping "
        "(e.g. Amazon → Retail E-commerce, HSBC → Financial Services, Nestle → Consumer Packaged Goods, "
        "Unilever → CPG, Neowiz → Gaming, Firstcry → Retail E-commerce). source_phrase is the exact span of "
        "text or context where you saw the name. If no clients are listed, return an empty array.\n\n"
        "  target_industries (list of strings) — the industries / verticals this company SELLS TO or SERVES "
        "AS CUSTOMERS. This is NOT the industry the company itself operates in. For a vendor, agency, SaaS, "
        "or consultancy, this is the customer vertical:\n"
        "    - A digital advertising agency's target_industries are things like 'Retail E-commerce', "
        "'Financial Services', 'CPG', 'Gaming' — NOT 'Digital Advertising' or 'Marketing'.\n"
        "    - A B2B SaaS for warehouses has target_industries like 'Logistics', 'Manufacturing', 'Retail' — "
        "NOT 'Software' or 'SaaS'.\n"
        "    - A market-research firm's target_industries are its clients' sectors, NOT 'Research' or "
        "'Consulting'.\n"
        "  Derivation rules for target_industries:\n"
        "    1. If the page has an explicit 'Industries we serve' / 'Industries' / 'Sectors' / 'Verticals' "
        "list, that list is the primary source — copy the labels verbatim.\n"
        "    2. Otherwise, roll up client_evidence: every unique industry that appears in at least one client "
        "entry becomes a target_industry.\n"
        "    3. If the company is itself a product brand (consumer brand, D2C, publisher) with no B2B clients, "
        "return the consumer segment it sells to (e.g. a snack brand → ['Retail E-commerce', "
        "'Grocery Retail']); do NOT return its own category ('Food & Beverage') unless that truly is the "
        "customer vertical.\n"
        "  Return 3-6 target_industries. If there's genuinely no signal, return [].\n\n"
        "If a field cannot be determined, use an empty value. Do NOT invent client names or industries "
        "that aren't supported by the page text.\n\n"
        f"{snippet}"
    )
    try:
        r = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            max_tokens=1200,
            temperature=0,
        )
        return json.loads(r.choices[0].message.content)
    except Exception as e:
        logger.warning("homepage_fallback LLM failed for %s: %s", domain, e)
        return {}


async def _enhance_profile(
    company_summary: str,
    offerings: list[dict],
    industries: list[str],
    page_text: str,
) -> dict:
    """LLM pass that enriches offering descriptions and suggests DM/EU persona titles.

    Returns { "offerings": {name: description}, "dm": [titles], "eu": [titles] }. On
    any failure returns an empty dict so the caller falls back to the extracted data.
    """
    if not offerings and not industries and not company_summary:
        return {}

    settings = get_settings()
    if not settings.openai_api_key:
        return {}

    offering_lines = "\n".join(
        f"- {o.get('name', '').strip()} ({o.get('item_type', 'product')}): {(o.get('description') or '').strip()}"
        for o in offerings
        if o.get("name")
    ) or "(none extracted)"

    industries_str = ", ".join(industries) if industries else "(unknown)"

    prompt = (
        "You are preparing a B2B sales profile for this company. Produce two things:\n\n"
        "1. OFFERING DESCRIPTIONS — for each offering below, write a 2-3 sentence description that:\n"
        "   - Uses specific language and details from the homepage text when available.\n"
        "   - States WHAT it does, WHO it's for, and the KEY VALUE it delivers.\n"
        "   - Avoids generic marketing fluff ('best-in-class', 'world-class', etc.).\n"
        "   - If the homepage text doesn't mention the offering directly, infer from the company's overall positioning.\n\n"
        "2. BUYER PERSONAS — typical titles who would buy or use these offerings:\n"
        "   - dm (decision-makers): 5-8 titles with budget authority. Mix C-level execs (CEO, CMO, CTO, CFO, etc.) "
        "with function-specific heads/VPs/Directors relevant to THESE offerings and industries "
        "(e.g. 'VP of Marketing', 'Head of Growth', 'Director of Performance Marketing'). "
        "Generic titles only — never specific people's names.\n"
        "   - eu (end-users): 5-8 titles for the teams who would actually operate or evaluate this day-to-day "
        "(e.g. 'Marketing Manager', 'Creative Director', 'Performance Marketing Lead', 'Brand Manager'). "
        "Be specific to what the offerings actually do.\n\n"
        f"Company summary: {company_summary or '(none)'}\n"
        f"Industries: {industries_str}\n"
        f"Offerings:\n{offering_lines}\n\n"
        f"Homepage text (may be partial or empty):\n{page_text[:4000] if page_text else '(not available)'}\n\n"
        "Return ONLY valid JSON in this exact shape:\n"
        "{\n"
        '  "offerings": [{"name": "<same name as input>", "description": "<2-3 sentences>"}],\n'
        '  "dm": ["...", "..."],\n'
        '  "eu": ["...", "..."]\n'
        "}"
    )

    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=settings.openai_api_key)
    try:
        r = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            max_tokens=1600,
            temperature=0.2,
        )
        parsed = json.loads(r.choices[0].message.content)
    except Exception as e:
        logger.warning("profile enhancement LLM failed: %s", e)
        return {}

    desc_map: dict[str, str] = {}
    for item in parsed.get("offerings") or []:
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or "").strip()
        desc = (item.get("description") or "").strip()
        if name and desc:
            desc_map[name.lower()] = desc

    def _clean_titles(raw: Any) -> list[str]:
        if not isinstance(raw, list):
            return []
        out: list[str] = []
        seen: set[str] = set()
        for t in raw:
            if not isinstance(t, str):
                continue
            title = t.strip()
            if not title or len(title) > 80:
                continue
            key = title.lower()
            if key in seen:
                continue
            seen.add(key)
            out.append(title)
        return out[:8]

    return {
        "descriptions": desc_map,
        "dm": _clean_titles(parsed.get("dm")),
        "eu": _clean_titles(parsed.get("eu")),
    }


@router.post("/enrich-domain")
async def enrich_domain(body: dict, _user: dict = Depends(get_current_user)):
    raw = (body.get("website") or "").strip()
    if not raw:
        raise HTTPException(status_code=400, detail="website is required")

    try:
        domain = normalize_domain(raw)
        await asyncio.to_thread(validate_domain, domain)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Cache lookup — shared across users so a re-scan of the same domain
    # within the TTL window is free and instant. Key strips `www.` so
    # `vmgdigital.com` and `www.vmgdigital.com` collapse to one entry.
    cache_domain = domain.removeprefix("www.")
    ck = cache_key("onboarding_enrich", _ONBOARDING_CACHE_VERSION, cache_domain)
    raw_data: dict | None = cached_get(ck)
    cache_hit = raw_data is not None

    if not cache_hit:
        # Primary path: smart_crawl in "company" mode — pulls products, services,
        # industries, leadership from up to ~10 canonical pages (about/products/services).
        # Capped at 10 pages to keep onboarding fast (~10–20s) and cheap.
        raw_data = {}
        try:
            crawl = await smart_crawl(domain, mode="company", max_pages=10)
            raw_data = crawl.get("data") or {}
        except Exception as e:
            logger.warning("smart_crawl failed for %s: %s", domain, e)

        # Fallback: if smart_crawl returned nothing useful, do a direct homepage
        # scrape + GPT-4o-mini extraction so the user still gets suggestions.
        if not raw_data or not (raw_data.get("business") or raw_data.get("company")):
            fb = await _homepage_fallback(domain)
            if fb:
                raw_data = fb

        # Only cache successful scrapes — never cache empties (so a transient
        # network blip doesn't poison the cache for 30 days).
        if raw_data and (raw_data.get("business") or raw_data.get("company") or raw_data.get("products") or raw_data.get("industries")):
            cached_set(ck, raw_data, ttl=_ONBOARDING_TTL)

    suggestions = intel_to_suggestions(raw_data or {})

    if not (suggestions.get("offerings") or suggestions.get("industries") or suggestions.get("company_summary")):
        raise HTTPException(status_code=422, detail=f"Could not extract details from {domain} — check the URL and try again.")

    offerings = suggestions.get("offerings", [])
    industries = suggestions.get("industries", [])
    company_summary = suggestions.get("company_summary", "")

    # Enhancement pass: LLM-generated persona titles + richer offering descriptions.
    # Cached per-domain so we don't re-pay the OpenAI call on repeat onboarding clicks.
    enhance_ck = cache_key("onboarding_enhance", _ONBOARDING_CACHE_VERSION, cache_domain)
    enhancement = cached_get(enhance_ck)
    if enhancement is None:
        page_text = await _fetch_homepage_text(domain)
        enhancement = await _enhance_profile(company_summary, offerings, industries, page_text)
        if enhancement:
            cached_set(enhance_ck, enhancement, ttl=_ONBOARDING_TTL)

    if enhancement:
        desc_map = enhancement.get("descriptions") or {}
        if desc_map:
            offerings = [
                {**o, "description": desc_map.get((o.get("name") or "").lower(), o.get("description", ""))}
                for o in offerings
            ]
        personas = {
            "dm": enhancement.get("dm") or suggestions.get("suggested_personas", {}).get("dm", []),
            "eu": enhancement.get("eu") or suggestions.get("suggested_personas", {}).get("eu", []),
        }
    else:
        personas = suggestions.get("suggested_personas", {"dm": [], "eu": []})

    logo_url = await _extract_logo_url(domain)

    return {
        "domain": domain,
        "company_summary": company_summary,
        "offerings": offerings,
        "industries": industries,
        "suggested_personas": personas,
        "logo_url": logo_url,
    }
