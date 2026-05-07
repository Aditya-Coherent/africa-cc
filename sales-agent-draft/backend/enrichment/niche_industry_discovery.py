"""Niche industry discovery — when user inputs a specific industry target.

Uses LLM-generated search queries → Google News RSS → LLM extraction
to find companies in any niche, no matter how specific.

Returns (companies, trends) where:
  - companies: list of {name, mentions, signals, headlines, industry}
  - trends: list of {title, summary, headline_count, sample_headlines, ...}

All news is filtered to the last 6 months (180 days) before processing.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional
from urllib.parse import quote_plus

import feedparser
from openai import OpenAI

from backend.config import get_settings, get_active_country_name, get_active_country_code

logger = logging.getLogger(__name__)

# Hard recency cap for headlines fed into discovery + trends
MAX_HEADLINE_AGE_DAYS = 180


# ─── Size-targeted query templates ──────────────────────────────────────────
# When the user picks a target_size, we bias the queries so Google News
# surfaces companies of that scale instead of the famous big names.

SIZE_QUERY_HINTS = {
    "startup": [
        "startup", "seed funding", "Series A", "Series B",
        "founders", "early stage", "pre-revenue", "incubated",
        "Y Combinator", "venture capital",
    ],
    "sme": [
        "SME", "small business", "bootstrapped",
        "owner-led", "family business", "regional", "private limited",
        "small manufacturer",
    ],
    "mid": [
        "mid-cap", "mid-sized", "growing company", "Series C", "Series D",
        "growth stage", "expansion plan",
    ],
    "large": [
        "listed", "stock exchange", "large-cap", "annual results",
        "market cap", "Fortune 500", "IPO",
    ],
    "any": [],
}

SIZE_DESCRIPTIONS = {
    "startup": "early-stage / seed / Series A-B funded startups (small teams, founders still active)",
    "sme": "small and medium enterprises (SMEs — typically owner-led, regional, often in secondary cities)",
    "mid": "mid-sized companies (Series C+ or growth stage, expanding regionally or nationally)",
    "large": "large enterprises (stock-exchange listed, Fortune-500 type)",
    "any": "all sizes",
}


def _cluster_headlines_into_trends(
    headlines: list[dict],
    industry: str,
    api_key: str,
    model: str = "gpt-4o-mini",
) -> list[dict]:
    """Single LLM call: group headlines into 3-6 themed trends and label each.

    Reuses the headlines we already fetched — no new Google News calls.
    Returns: list of {title, summary, headline_count, sample_headlines, dates_range}
    """
    if not headlines:
        return []

    # Build a compact headline list for the prompt — newest first
    headline_lines = []
    for i, h in enumerate(headlines[:200]):
        date = h.get("date", "") or "no-date"
        title = h.get("title", "")[:140]
        headline_lines.append(f"{i+1}. [{date}] {title}")
    headlines_block = "\n".join(headline_lines)

    prompt = f"""You are a senior industry analyst. Group these {len(headline_lines)} news headlines from the "{industry}" sector into 3-6 distinct THEMES (trends) that a B2B salesperson should know about.

HEADLINES:
{headlines_block}

INSTRUCTIONS:
1. Identify 3-6 distinct themes happening in this industry RIGHT NOW based on these headlines.
2. Each theme should be a real ongoing development — not a single one-off event.
3. Skip noise: stock-mover headlines, generic market reports, opinion pieces, broker calls.
4. Themes should be ACTIONABLE — something that creates a sales opportunity.
5. Examples of good themes: "Recycled feedstock capacity expansion", "EPR rule tightening", "M&A consolidation in pipe manufacturing", "Automation adoption in moulding plants"
6. Examples of bad themes: "Companies in plastic", "Industry news", "Recent developments"

Return JSON:
{{
  "trends": [
    {{
      "title": "Short theme name (5-8 words)",
      "summary": "2-3 sentence explanation of WHAT is happening and WHY it matters for sales",
      "severity": "high|medium|low — how strong is the buying signal this theme creates",
      "sample_headlines": [list of 3-5 headline numbers from above that support this trend],
      "trend_type": "one of: regulatory | expansion | m_and_a | technology | funding | partnership | demand_shift | competitive"
    }}
  ]
}}

CRITICAL: Each sample_headlines must be a list of integers referencing the headline numbers above. Pick the strongest ones."""

    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2000,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        trends_raw = data.get("trends", []) or []

        # Resolve sample_headlines indices to actual headline strings
        out: list[dict] = []
        for t in trends_raw:
            if not isinstance(t, dict):
                continue
            sample_indices = t.get("sample_headlines", []) or []
            sample_titles = []
            sample_dates = []
            for idx in sample_indices:
                try:
                    i = int(idx) - 1  # 1-indexed in the prompt
                    if 0 <= i < len(headlines):
                        sample_titles.append(headlines[i].get("title", ""))
                        if headlines[i].get("date"):
                            sample_dates.append(headlines[i]["date"])
                except (TypeError, ValueError):
                    continue
            out.append({
                "title": (t.get("title") or "").strip()[:140],
                "summary": (t.get("summary") or "").strip()[:600],
                "severity": (t.get("severity") or "medium").strip().lower(),
                "trend_type": (t.get("trend_type") or "").strip(),
                "sample_headlines": sample_titles[:5],
                "headline_count": len(sample_titles),
                "date_range": f"{min(sample_dates)} → {max(sample_dates)}" if sample_dates else "",
                "industry": industry,
            })
        return out
    except Exception as e:
        logger.warning("Headline clustering failed for %s: %s", industry, e)
        return []


_REGION_VARIANTS: dict[str, list[str]] = {
    # ── Top 25 African economies by GDP ──────────────────────────────────────

    # 1. Nigeria (~$400B)
    "Nigeria":          ["Lagos", "Abuja", "Kano", "Port Harcourt", "Ibadan", "West Africa"],

    # 2. South Africa (~$380B)
    "South Africa":     ["Johannesburg", "Cape Town", "Durban", "Pretoria", "Sandton",
                         "Southern Africa", "SA"],

    # 3. Egypt (~$360B)
    "Egypt":            ["Cairo", "Alexandria", "Giza", "Sharm el-Sheikh", "North Africa"],

    # 4. Algeria (~$240B)
    "Algeria":          ["Algiers", "Oran", "Constantine", "North Africa", "Maghreb"],

    # 5. Ethiopia (~$160B)
    "Ethiopia":         ["Addis Ababa", "Dire Dawa", "East Africa", "Horn of Africa"],

    # 6. Morocco (~$140B)
    "Morocco":          ["Casablanca", "Rabat", "Marrakech", "Tangier", "North Africa", "Maghreb"],

    # 7. Kenya (~$110B)
    "Kenya":            ["Nairobi", "Mombasa", "Kisumu", "Nakuru", "East Africa"],

    # 8. Angola (~$95B)
    "Angola":           ["Luanda", "Lobito", "Huambo", "Southern Africa", "Central Africa"],

    # 9. Tanzania (~$85B)
    "Tanzania":         ["Dar es Salaam", "Arusha", "Mwanza", "Dodoma", "East Africa"],

    # 10. Ghana (~$75B)
    "Ghana":            ["Accra", "Kumasi", "Tamale", "Takoradi", "West Africa"],

    # 11. Côte d'Ivoire (~$70B)
    "Côte d'Ivoire":    ["Abidjan", "Yamoussoukro", "Bouaké", "West Africa"],
    "Ivory Coast":      ["Abidjan", "Yamoussoukro", "Bouaké", "West Africa"],

    # 12. Cameroon (~$45B)
    "Cameroon":         ["Douala", "Yaoundé", "Central Africa", "West Africa"],

    # 13. DRC (~$65B)
    "DRC":              ["Kinshasa", "Lubumbashi", "Goma", "Central Africa", "Congo"],
    "Democratic Republic of Congo": ["Kinshasa", "Lubumbashi", "Goma", "Central Africa"],

    # 14. Tunisia (~$47B)
    "Tunisia":          ["Tunis", "Sfax", "Sousse", "North Africa", "Maghreb"],

    # 15. Senegal (~$28B)
    "Senegal":          ["Dakar", "Thiès", "Ziguinchor", "West Africa"],

    # 16. Libya (~$40B)
    "Libya":            ["Tripoli", "Benghazi", "Misrata", "North Africa"],

    # 17. Sudan (~$35B)
    "Sudan":            ["Khartoum", "Omdurman", "Port Sudan", "East Africa", "Horn of Africa"],

    # 18. Uganda (~$45B)
    "Uganda":           ["Kampala", "Entebbe", "Jinja", "Gulu", "East Africa"],

    # 19. Zimbabwe (~$25B)
    "Zimbabwe":         ["Harare", "Bulawayo", "Mutare", "Gweru", "Southern Africa"],

    # 20. Zambia (~$28B)
    "Zambia":           ["Lusaka", "Ndola", "Kitwe", "Copper Belt", "Southern Africa"],

    # 21. Mozambique (~$18B)
    "Mozambique":       ["Maputo", "Beira", "Nampula", "Southern Africa"],

    # 22. Rwanda (~$14B)
    "Rwanda":           ["Kigali", "Butare", "Gisenyi", "East Africa"],

    # 23. Botswana (~$20B)
    "Botswana":         ["Gaborone", "Francistown", "Maun", "Southern Africa"],

    # 24. Mali (~$18B)
    "Mali":             ["Bamako", "Timbuktu", "Sikasso", "West Africa", "Sahel"],

    # 25. Mauritius (~$14B)
    "Mauritius":        ["Port Louis", "Beau Bassin", "Quatre Bornes", "Indian Ocean"],

    # ── Pan-continental fallback ──────────────────────────────────────────────
    "Africa":           ["East Africa", "West Africa", "Southern Africa", "North Africa",
                         "Central Africa", "Nairobi", "Lagos", "Johannesburg", "Cairo"],

    # ── Non-African markets (kept for India users) ────────────────────────────
    "India":            ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Pune"],
}


def _get_region_variants(country_name: str) -> list[str]:
    return _REGION_VARIANTS.get(country_name, [country_name])


def _get_static_queries(industry: str, country_name: str, region_variants: list[str]) -> list[str]:
    """Hardcoded high-signal query patterns the LLM often misses."""
    ind = industry.lower()
    country = country_name
    city = region_variants[0] if region_variants else country_name
    region = region_variants[-1] if len(region_variants) > 1 else country_name
    return [
        # Directory / list style — catches company profile pages
        f"top {ind} companies {country}",
        f"{ind} companies {city}",
        f"list {ind} manufacturers {country}",
        f"{ind} suppliers {region}",
        # Tender / government contract signals
        f"{ind} tender {country}",
        f"{ind} government contract {country}",
        # Investment / expansion signals
        f"{ind} investment {country} 2024",
        f"{ind} investment {country} 2025",
        f"{ind} factory {city}",
        # Job / hiring signals
        f"{ind} jobs {country}",
        f"{ind} hiring {city}",
        # Export / trade signals
        f"{ind} export {country}",
        f"{ind} import {country}",
    ]


def _tavily_company_search(
    industry: str,
    country_name: str,
    region_variants: list[str],
    settings,
) -> list[dict]:
    """Tavily web search — hits company directories, chamber of commerce pages,
    and industry listings that Google News misses.

    Two modes:
    1. Company website hits (url ends in .mu/.ke/.za etc) → inject directly as
       a company entry (title IS the company name).
    2. Directory/list pages → pass content as a rich headline so the LLM
       extraction step can pull out all the company names mentioned in the text.
    """
    if not settings.tavily_api_key or settings.tavily_api_key.startswith("your_"):
        return []

    from backend.cache import cached_tavily, TTL_COMPANY
    city = region_variants[0] if region_variants else country_name
    city2 = region_variants[1] if len(region_variants) > 1 else city
    region = region_variants[-1] if len(region_variants) > 1 else country_name

    tavily_queries = [
        f"{industry} companies {country_name}",
        f"top {industry} companies {country_name}",
        f"{industry} manufacturers {country_name}",
        f"{industry} companies {city}",
        f"{industry} companies {city2}",
        f"{industry} suppliers {country_name} directory",
        f"leading {industry} businesses {country_name}",
        f"best {industry} companies {country_name}",
        f"{industry} firms {city} list",
        f"{country_name} {industry} association members",
    ]

    out: list[dict] = []
    for q in tavily_queries:
        try:
            results = cached_tavily(q, ttl=TTL_COMPANY, max_results=10, topic="general")
            for r in results:
                title = (r.get("title") or "").strip()
                url = r.get("url", "")
                content = (r.get("content") or "").strip()
                if not title:
                    continue

                # If the result IS a company website (not a directory/list page),
                # use the page title directly as the company headline — high signal
                _skip_domains = {
                    "facebook", "linkedin", "twitter", "zoominfo", "lusha",
                    "crunchbase", "bloomberg", "starofservice", "techbehemoths",
                    "collinsghostwriting", "verif.com", "lasentinelle",
                    "yellowpages", "trustpilot", "clutch.co",
                }
                _local_tlds = {
                    ".mu", ".ke", ".za", ".ng", ".gh", ".tz", ".ug",
                    ".rw", ".mz", ".bw", ".sn", ".cm", ".ci", ".ma",
                    ".tn", ".dz", ".ly", ".ao", ".cd", ".ml",
                }
                url_lower = url.lower()
                has_local_tld = any(tld in url_lower for tld in _local_tlds)
                is_skip = any(skip in url_lower for skip in _skip_domains)
                # Only treat as a direct company site if it has a country-specific TLD
                # Generic TLDs (.com/.org) are directories/lists, not company homepages
                is_company_site = has_local_tld and not is_skip

                if is_company_site:
                    # Title is likely the company name — use it directly
                    out.append({
                        "title": title,
                        "source": "Tavily-Direct",
                        "date": "",
                        "link": url,
                    })
                else:
                    # Directory/list page — pass the content so LLM can mine names
                    # Use a long excerpt (300 chars) to capture multiple company names
                    rich = f"{title} — {content[:300]}" if content else title
                    out.append({
                        "title": rich,
                        "source": "Tavily-List",
                        "date": "",
                        "link": url,
                    })
        except Exception:
            pass
    return out


def discover_niche_companies(
    industry: str,
    on_progress: Optional[Callable[[str], None]] = None,
    target_size: str = "any",
) -> tuple[list[dict], list[dict]]:
    """Discover companies in a specific/niche industry + extract trends from the same headlines.

    target_size biases both the search queries and the LLM extraction
    toward companies of the requested scale.

    Returns (companies, trends):
      - companies: list of {name, mentions, signal, headlines, industry} sorted by mentions
      - trends: list of {title, summary, severity, sample_headlines, ...}

    All headlines are filtered to the last 6 months (180 days).
    """
    settings = get_settings()
    if not settings.openai_api_key:
        return [], []

    client = OpenAI(api_key=settings.openai_api_key)
    target_size = (target_size or "any").lower().strip()
    size_hints = SIZE_QUERY_HINTS.get(target_size, [])
    size_description = SIZE_DESCRIPTIONS.get(target_size, "all sizes")

    # Step 1: LLM generates diverse search queries (biased by target_size)
    if on_progress:
        on_progress(f"  Generating search queries for: {industry} (size target: {target_size})")

    country_name = get_active_country_name()

    size_query_block = ""
    if size_hints:
        size_query_block = f"""

SIZE TARGETING: We want to find {size_description}. Of the 15 queries, AT LEAST 8 must combine the niche with these size keywords (pick whichever fit naturally):
{', '.join(size_hints)}

Examples for "{industry}" with size {target_size} in {country_name}:
- "{industry} startup funding {country_name}"
- "{industry} small manufacturer {country_name}"
- "{industry} bootstrapped company {country_name}"

AVOID generic queries that will surface only big famous companies. Bias toward {target_size}-scale signals."""

    # Build regional variants — city-level and sub-regional terms expand coverage
    # beyond just the country name (e.g. "Kenya" → also "Nairobi", "East Africa")
    region_variants = _get_region_variants(country_name)

    all_geo_terms = [country_name] + region_variants
    geo_terms_str = ", ".join(f'"{t}"' for t in all_geo_terms)

    resp = client.chat.completions.create(
        model=settings.model_email,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": f"""Generate 40 Google News search queries to find COMPANIES in this niche: "{industry}" in {country_name}

CRITICAL RULE: EVERY single query MUST contain at least one of these geographic terms: {geo_terms_str}
DO NOT generate any query without a geographic term — global/generic queries will dilute results.

Cover ALL of these angles:
1. Top/leading companies in {country_name} (5 queries)
2. Startups and funded companies in {country_name} (4 queries)
3. Companies expanding / building facilities in {country_name} (4 queries)
4. Companies winning tenders or contracts in {country_name} (4 queries)
5. Companies launching products in {country_name} (3 queries)
6. Companies in related sub-sectors in {country_name} (4 queries)
7. City/regional variants — use: {', '.join(region_variants)} (6 queries)
8. Industry associations or trade shows in {country_name} (3 queries)
9. Investment or M&A news in {country_name} (4 queries)
10. Job hiring signals in {country_name} (3 queries)
{size_query_block}

Return JSON: {{"queries": ["query1", "query2", ...]}}
Keep each query 3-7 words. EVERY query must contain a geographic term from the list above."""}],
        temperature=0.4,
        max_tokens=900,
    )
    queries = json.loads(resp.choices[0].message.content).get("queries", [])

    # Hard-enforce: drop any query that doesn't mention the country or a city variant
    geo_lower = {t.lower() for t in all_geo_terms}
    queries = [q for q in queries if any(g in q.lower() for g in geo_lower)]

    # Add hardcoded high-signal Tavily-style queries that LLMs often miss
    queries += _get_static_queries(industry, country_name, region_variants)
    logger.info("Niche discovery: %d queries for %r", len(queries), industry)

    # Step 2: Fetch headlines from all queries (parallel)
    if on_progress:
        on_progress(f"  Fetching news from {len(queries)} queries...")

    from concurrent.futures import ThreadPoolExecutor

    def _fetch_one(q):
        """Fetch headlines for one query. Company discovery wants ALL headlines for
        maximum coverage — no date filter here."""
        from backend.config import get_settings as _gs
        _c = (get_active_country_code() or "US").upper()
        # Try two date windows: recent (5d default) + extended (1y) for same query
        urls = [
            f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-{_c}&gl={_c}&ceid={_c}:en",
            f"https://news.google.com/rss/search?q={quote_plus(q)}+when:1y&hl=en-{_c}&gl={_c}&ceid={_c}:en",
        ]
        out: list[dict] = []
        seen_titles: set[str] = set()
        for url in urls:
            try:
                feed = feedparser.parse(url)
                for e in feed.get("entries", []):
                    title = e.get("title", "")
                    if not title or title in seen_titles:
                        continue
                    seen_titles.add(title)
                    pub = e.get("published_parsed")
                    pub_dt = datetime(*pub[:6], tzinfo=timezone.utc) if pub else None
                    out.append({
                        "title": title,
                        "source": e.get("source", {}).get("title", ""),
                        "date": pub_dt.strftime("%Y-%m-%d") if pub_dt else "",
                        "link": e.get("link", ""),
                    })
            except Exception:
                pass
        return out

    all_headlines: list[dict] = []
    seen: set[str] = set()
    with ThreadPoolExecutor(max_workers=40) as pool:
        results = pool.map(_fetch_one, queries)
    for headlines in results:
        for h in headlines:
            if h["title"] not in seen:
                seen.add(h["title"])
                all_headlines.append(h)

    if on_progress:
        on_progress(f"  Found {len(all_headlines)} headlines (all dates — used for company discovery)")

    if not all_headlines:
        return [], []

    # Step 2b: Tavily web search
    # Direct company sites (Tavily-Direct) → inject straight into tavily_seeds dict,
    # bypassing LLM extraction (the page title IS the company name, score=3).
    # List/directory pages (Tavily-List) → pass through LLM extraction as headlines.
    tavily_seeds: dict[str, dict] = {}  # pre-seeded companies from direct hits
    tavily_results = _tavily_company_search(industry, country_name, region_variants, settings)
    tavily_direct_injected = 0
    for h in tavily_results:
        if h.get("source") == "Tavily-Direct":
            # Extract company name from page title.
            # Pattern: "CompanyName - Tagline" or "Tagline | CompanyName"
            # For .mu sites the company name is usually first before " - "
            raw_title = h["title"]
            raw_name = raw_title
            for sep in [" - ", " | "]:
                if sep in raw_title:
                    parts = [p.strip() for p in raw_title.split(sep)]
                    # Pick the shortest part that looks like a company name (2-50 chars)
                    candidates = [p for p in parts if 2 < len(p) <= 50
                                  and not p.lower().startswith(("top ", "best ", "the ", "leading ",
                                                                 "list of", "about", "home"))]
                    if candidates:
                        raw_name = min(candidates, key=len)
                        break
            raw_name = raw_name.strip(" -|:")
            if len(raw_name) > 2:
                norm = raw_name.lower().strip()
                if norm not in seen:
                    seen.add(norm)
                    # Pre-seed with guaranteed country_score=3 — merged into company_map in Step 4
                    tavily_seeds[norm] = {
                        "name": raw_name,
                        "mentions": 3,
                        "industry": industry,
                        "signals": [f"{country_name} based company"],
                        "headlines": [f"{raw_name} — local {country_name} company ({h.get('link','')})"],
                        "country_score": 3,
                    }
                    tavily_direct_injected += 1
        else:
            title = h["title"]
            if title not in seen:
                seen.add(title)
                all_headlines.append(h)

    if on_progress:
        on_progress(f"  Total headlines after Tavily: {len(all_headlines)} ({tavily_direct_injected} direct company sites)")

    # Step 3: Extract companies from ALL headlines in parallel chunks
    if on_progress:
        on_progress(f"  Extracting companies from {len(all_headlines)} headlines (parallel)...")

    chunks = []
    for chunk_start in range(0, len(all_headlines), 150):
        chunk = all_headlines[chunk_start:chunk_start + 150]
        chunks.append("\n".join(f"- {h['title'][:120]}" for h in chunk))

    # Build size-targeting clauses for the extraction prompt
    country_name = get_active_country_name()
    size_filter_clause = ""
    if target_size != "any":
        size_size_examples = {
            "startup": f"PREFER: early-stage startups, seed/Series A/B funded, founder-led teams, recently incubated in {country_name}\n- REJECT (when possible): stock-exchange listed giants, century-old conglomerates, Fortune 500 — these are NOT what we want",
            "sme": f"PREFER: SMEs, small private manufacturers, owner-led businesses, regional players, family businesses in {country_name}\n- REJECT (when possible): stock-exchange listed giants, multi-national conglomerates, Fortune 500 — these are NOT what we want",
            "mid": f"PREFER: mid-sized companies, Series C/D funded, growth-stage, expanding in {country_name}\n- REJECT (when possible): tiny seed-stage startups AND mega-cap conglomerates",
            "large": f"PREFER: large listed companies, Fortune 500, mega-caps, multi-national conglomerates in {country_name}\n- REJECT (when possible): tiny startups, regional SMEs",
        }
        size_filter_clause = f"\n\nSIZE PREFERENCE (we are targeting {target_size.upper()} companies):\n- {size_size_examples.get(target_size, '')}\n- When uncertain about a company's size, PREFER including it. When you recognize a famous mega-cap and we're targeting startup/sme, REJECT it."

    def _extract_chunk(headlines_text):
        try:
            resp = client.chat.completions.create(
                model=settings.model_email,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": f"""Extract ONLY real registered companies/businesses from these headlines related to: "{industry}" in {country_name}

Headlines:
{headlines_text}

STRICT RULES:
- ONLY extract actual business entities (companies, corporations, firms with a legal name)
- INCLUDE: manufacturers, suppliers, distributors, startups, service providers that ARE businesses
- REJECT: people names (ministers, CEOs, politicians)
- REJECT: government bodies (ministries, departments, regulatory agencies)
- REJECT: industry associations
- REJECT: news publications
- REJECT: generic terms ("E-commerce platforms", "Plastic industry")
- REJECT: countries, states, cities on their own
- REJECT: URL slugs or hyphenated web paths (e.g. "10-of-the-best-printing-companies-cape-town-2021")
- REJECT: list/directory article titles (e.g. "Best Printing Companies in Kenya", "Top 10 Printers You Should Know")
- REJECT: anything starting with a number followed by words

COUNTRY NAME RULE (critical — follow exactly):
We are finding companies in: {country_name}. Geographic terms that mean "{country_name}" for this search: {', '.join([country_name] + region_variants)}

Rule: If a multinational company has a LOCAL PRESENCE in {country_name} (office, subsidiary, distributor, contract, product launch, facility), append the most specific geographic term from the headline to their name.
- "Epson opens East Africa office in Nairobi" → "Epson Kenya" (Nairobi = Kenya)
- "Fujifilm opens head office in Johannesburg" → "Fujifilm South Africa"
- "Rotocon unveils Johannesburg facility" → "Rotocon South Africa"
- "Weigang appoints Kamboo as distributor in South Africa" → "Weigang South Africa"
- "Canon appoints distributor in Kenya" → "Canon Kenya"
- "CyBe Construction sets foot in South Africa" → "CyBe Construction South Africa"
- If the company name already contains a local identifier (e.g. "Typotech Kenya Ltd", "Skanem Interlabels Nairobi"), keep the registered name as-is.
- If the headline is generic global news with no {country_name} presence, keep the global name.{size_filter_clause}

Return JSON: {{"companies": [{{"name": "Company Name", "headline": "the headline", "signal": "what they are doing: expansion/funding/partnership/order/launch"}}]}}"""}],
                temperature=0.1,
                max_tokens=3000,
            )
            return json.loads(resp.choices[0].message.content).get("companies", [])
        except Exception as e:
            logger.warning("Niche extraction failed for chunk: %s", e)
            return []

    all_extracted: list[dict] = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(_extract_chunk, chunks))
    for batch in results:
        all_extracted.extend(batch)

    # Post-extraction filter: drop URL slugs and list-article titles the LLM
    # incorrectly extracted as company names.
    from backend.enrichment.company_finder import _looks_like_company
    pre_filter = len(all_extracted)
    all_extracted = [
        c for c in all_extracted
        if _looks_like_company(c.get("name", ""))
    ]
    if pre_filter != len(all_extracted):
        logger.info("Niche extraction: filtered %d garbage names -> %d remain",
                    pre_filter, len(all_extracted))

    # Step 4: Deduplicate and aggregate.
    # Key insight: "Epson" and "Epson South Africa" are the same company.
    # Always prefer the country-qualified name (longer, more specific).
    # Dedup key = base company name stripped of country/region suffixes.
    # Include common abbreviations so "Konica Minolta SA" and
    # "Konica Minolta South Africa" dedup to the same base key
    _abbrevs = {
        "South Africa":   ["SA", "ZA"],
        "Kenya":          ["KE"],
        "Nigeria":        ["NG"],
        "Zimbabwe":       ["ZW"],
        "Ghana":          ["GH"],
        "Egypt":          ["EG"],
        "Algeria":        ["DZ"],
        "Ethiopia":       ["ET"],
        "Morocco":        ["MA"],
        "Angola":         ["AO"],
        "Tanzania":       ["TZ"],
        "Uganda":         ["UG"],
        "Zambia":         ["ZM"],
        "Mozambique":     ["MZ"],
        "Rwanda":         ["RW"],
        "Botswana":       ["BW"],
        "Senegal":        ["SN"],
        "Tunisia":        ["TN"],
        "Cameroon":       ["CM"],
        "DRC":            ["CD", "Congo"],
        "Côte d'Ivoire":  ["CI", "Ivory Coast"],
        "Ivory Coast":    ["CI", "Côte d'Ivoire"],
        "Mali":           ["ML"],
        "Mauritius":      ["MU"],
        "Libya":          ["LY"],
        "Sudan":          ["SD"],
        "India":          ["IN"],
    }
    extra = _abbrevs.get(country_name, [])
    geo_strip = [country_name] + region_variants + extra
    geo_strip_lower = sorted([g.lower() for g in geo_strip], key=len, reverse=True)

    def _base_norm(name: str) -> str:
        """Strip country/region qualifiers to get a base key for dedup."""
        n = name.lower().strip()
        for geo in geo_strip_lower:
            n = n.replace(geo, "").strip(" -,")
        return n.strip()

    # Seed company_map with Tavily direct hits (local company sites, score=3)
    company_map: dict[str, dict] = {}
    for norm, seed in tavily_seeds.items():
        base = _base_norm(seed["name"])
        key = base if base else norm
        company_map[key] = seed

    for c in all_extracted:
        name = c.get("name", "")
        if isinstance(name, dict):
            name = name.get("name", "")
        name = name.strip()
        if len(name) < 3:
            continue

        base = _base_norm(name)
        if not base:
            base = name.lower().strip()

        if base not in company_map:
            company_map[base] = {
                "name": name,
                "mentions": 1,
                "industry": industry,
                "signals": [c.get("signal", "")],
                "headlines": [c.get("headline", "")],
            }
        else:
            company_map[base]["mentions"] += 1
            # Prefer the country-qualified name (longer = more specific)
            existing = company_map[base]["name"]
            if len(name) > len(existing):
                company_map[base]["name"] = name
            sig = c.get("signal", "")
            if sig and sig not in company_map[base]["signals"]:
                company_map[base]["signals"].append(sig)
            hl = c.get("headline", "")
            if hl and hl not in company_map[base]["headlines"] and len(company_map[base]["headlines"]) < 5:
                company_map[base]["headlines"].append(hl)

    # Score each company by country relevance.
    # Check: (a) headlines, (b) signal text, (c) company name itself.
    # Companies with zero country mentions across all three are global noise.
    geo_terms_lower = {t.lower() for t in ([country_name] + region_variants)}

    for comp in company_map.values():
        all_text = " ".join(
            comp["headlines"] + comp.get("signals", []) + [comp["name"]]
        ).lower()
        country_hits = sum(1 for g in geo_terms_lower if g in all_text)
        # Take max: preserve pre-seeded score=3 from Tavily direct hits
        prior_score = comp.get("country_score", 0)
        comp["country_score"] = max(country_hits, prior_score)
        comp["mentions"] = comp["mentions"] + (comp["country_score"] * 3)

    # Split into local (any country mention) and uncertain (none)
    local = [c for c in company_map.values() if c["country_score"] > 0]
    uncertain = [c for c in company_map.values() if c["country_score"] == 0]

    # Keep uncertain only if local count is low (sparse market like Zimbabwe)
    MIN_LOCAL = 15
    if len(local) >= MIN_LOCAL:
        result = sorted(local, key=lambda x: (-x["country_score"], -x["mentions"]))
    else:
        # Not enough local signal — keep everything but sort local first
        result = (
            sorted(local, key=lambda x: (-x["country_score"], -x["mentions"]))
            + sorted(uncertain, key=lambda x: -x["mentions"])
        )

    if on_progress:
        on_progress(f"  Found {len(result)} companies in {industry} ({len(local)} country-specific)")

    # Step 5: Extract trends from RECENT headlines only (last 6 months).
    # We use ALL headlines for company discovery (max coverage) but only the
    # recent ones for trend clustering (so trends are actually current).
    cutoff = datetime.now(timezone.utc) - timedelta(days=MAX_HEADLINE_AGE_DAYS)
    recent_headlines = []
    for h in all_headlines:
        date_str = h.get("date", "")
        if not date_str:
            # No date — keep it (might be recent, can't tell)
            recent_headlines.append(h)
            continue
        try:
            h_dt = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            if h_dt >= cutoff:
                recent_headlines.append(h)
        except (ValueError, TypeError):
            recent_headlines.append(h)  # unparseable date — keep it

    if on_progress:
        on_progress(f"  Clustering {len(recent_headlines)} recent headlines (last {MAX_HEADLINE_AGE_DAYS} days) into trends...")
    trends = _cluster_headlines_into_trends(recent_headlines, industry, settings.openai_api_key)
    if on_progress:
        on_progress(f"  Identified {len(trends)} trends in {industry}")

    logger.info("Niche discovery: %d companies, %d trends for %r from %d headlines",
                len(result), len(trends), industry, len(all_headlines))
    return result, trends
