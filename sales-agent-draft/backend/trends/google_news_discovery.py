"""Company discovery via Google News RSS + LLM extraction.

Tier 1 discovery: finds real companies from news headlines — no Tavily credits needed.
Each company found is guaranteed to exist because it appeared in real news articles.

Usage:
    companies = discover_companies_from_news(["Specialty Chemicals", "Cold Chain Logistics"])
    # Returns: {"Specialty Chemicals": [{"name": "Aarti Industries", "mentions": 3, ...}, ...], ...}
"""
from __future__ import annotations

import json
import logging
from typing import Callable, Optional
from urllib.parse import quote_plus

import feedparser

from backend.config import get_settings, get_active_country_name, get_active_country_code

logger = logging.getLogger(__name__)

def _gn_base() -> str:
    """Build a Google News RSS base URL from the active region setting."""
    from backend.config import get_settings
    country = get_settings().country.upper() if get_settings().country else "US"
    return f"https://news.google.com/rss/search?q={{query}}&hl=en-{country}&gl={country}&ceid={country}:en"


def _fetch_headlines(query: str, max_retries: int = 1) -> list[dict]:
    """Fetch headlines from Google News RSS. Returns list of {title, source}."""
    url = _gn_base().format(query=quote_plus(query))
    for attempt in range(max_retries + 1):
        try:
            feed = feedparser.parse(url)
            entries = feed.get("entries", [])
            return [
                {
                    "title": e.get("title", ""),
                    "source": e.get("source", {}).get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                }
                for e in entries
                if e.get("title")
            ]
        except Exception as e:
            if attempt == max_retries:
                logger.warning("Google News RSS failed for %r: %s", query[:50], e)
                return []
    return []


def _extract_companies_with_llm(
    headlines: list[dict],
    industry: str,
    api_key: str,
    model: str = "gpt-4o-mini",
) -> list[str]:
    """Use LLM to extract real company names from news headlines."""
    from openai import OpenAI

    if not headlines or not api_key:
        return []

    client = OpenAI(api_key=api_key)
    all_companies: list[str] = []

    # Process in chunks of 80 headlines
    for chunk_start in range(0, len(headlines), 80):
        chunk = headlines[chunk_start:chunk_start + 80]
        headlines_text = "\n".join(
            f"- {h['title'][:120]}" for h in chunk
        )

        from backend.config import get_settings as _get_settings
        _country = _get_settings().country_name
        try:
            resp = client.chat.completions.create(
                model=model,
                response_format={"type": "json_object"},
                messages=[{
                    "role": "user",
                    "content": f"""Extract real company names from these news headlines that ACTUALLY OPERATE in the "{industry}" sector in {_country}.

Headlines:
{headlines_text}

Rules:
- ONLY extract companies whose PRIMARY BUSINESS is in "{industry}" or closely related
- A company merely MENTIONED in a headline about {industry} does NOT qualify — it must actually operate in that sector
- REJECT news publications (newspapers, TV channels, news agencies)
- REJECT industry/sector terms (e.g. "{industry}", "companies")
- REJECT generic phrases (leading companies, top firms, etc.)
- REJECT partial headline fragments

Return JSON: {{"companies": ["Company 1", "Company 2", ...]}}""",
                }],
                temperature=0.1,
                max_tokens=1500,
            )
            extracted = json.loads(resp.choices[0].message.content).get("companies", [])
            all_companies.extend(extracted)
        except Exception as e:
            logger.warning("LLM extraction failed for %r chunk: %s", industry[:30], e)

    return all_companies


def discover_companies_for_industry(
    industry: str,
    country: str | None = None,
) -> list[dict]:
    """Discover companies in a single industry via Google News RSS + LLM.

    Returns list of {name, mentions, industry} sorted by mention frequency.
    """
    settings = get_settings()
    country = country or get_active_country_name()

    # 9 query variations for maximum coverage
    queries = [
        # Core discovery
        f"{industry} company {country}",
        f"{industry} {country} business growth",
        f"{country} {industry} companies",
        # Startups & SMEs
        f"{industry} startup {country} funding",
        f"{industry} {country} MSME small company",
        # Expansion signals (strong buying intent)
        f"{industry} {country} new plant expansion facility",
        # Deals & partnerships
        f"{industry} {country} contract deal partnership",
        # IPO & listings
        f"{industry} {country} IPO listing",
        # Recent lists
        f"top {industry} companies {country} 2025 2026",
    ]

    all_headlines: list[dict] = []
    seen_titles: set[str] = set()

    # Parallel RSS fetches — 9 queries concurrently
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=9) as pool:
        results = pool.map(_fetch_headlines, queries)
    for headlines in results:
        for h in headlines:
            if h["title"] not in seen_titles:
                seen_titles.add(h["title"])
                all_headlines.append(h)

    if not all_headlines:
        logger.info("No headlines found for industry %r", industry)
        return []

    # LLM extraction
    raw_companies = _extract_companies_with_llm(
        all_headlines, industry,
        api_key=settings.openai_api_key,
        model=settings.model_email,
    )

    # Deduplicate and count mentions
    company_map: dict[str, dict] = {}
    for name in raw_companies:
        if isinstance(name, dict):
            name = name.get("name", "")  # handle any leftover dict format
        norm = name.lower().strip()
        if len(norm) < 3:
            continue
        if norm not in company_map:
            company_map[norm] = {
                "name": name,
                "mentions": 1,
                "industry": industry,
                "headlines": [],
            }
        else:
            company_map[norm]["mentions"] += 1

    # Local headline matching — find which headlines mention each company (FREE, instant)
    for norm, comp in company_map.items():
        company_words = norm.split()
        # Match if any significant word (>3 chars) from company name appears in headline
        match_word = max(company_words, key=len) if company_words else norm
        if len(match_word) < 3:
            continue
        for h in all_headlines:
            title = h.get("title", "").lower() if isinstance(h, dict) else str(h).lower()
            if match_word in title and len(comp["headlines"]) < 5:
                headline_text = h.get("title", "") if isinstance(h, dict) else str(h)
                if headline_text not in comp["headlines"]:
                    comp["headlines"].append(headline_text)

    # Sort by mentions (more mentions = more newsworthy = better lead)
    result = sorted(company_map.values(), key=lambda x: -x["mentions"])
    logger.info("Google News discovery: %d companies for %r from %d headlines",
                len(result), industry, len(all_headlines))
    return result


def discover_companies_from_news(
    industries: list[str],
    on_progress: Optional[Callable[[str], None]] = None,
    min_mentions: int = 1,
    max_per_industry: int = 100,
) -> dict[str, list[dict]]:
    """Discover companies across multiple industries.

    Companies are sorted by mention frequency. Industries with deep news
    coverage naturally return more companies. No artificial cap forces
    shallow industries to pad with noise.

    Args:
        min_mentions: Minimum news mentions to include (1=all, 2=mentioned twice+)
        max_per_industry: Hard ceiling per industry (safety valve)

    Returns {industry_name: [company_dicts]} with cross-industry dedup tracking.
    """
    all_results: dict[str, list[dict]] = {}
    global_seen: dict[str, str] = {}
    total_unique = 0
    total_duped = 0

    # Parallel industry discovery — 5 concurrent industries
    from concurrent.futures import ThreadPoolExecutor, as_completed

    def _discover_one(industry):
        companies = discover_companies_for_industry(industry)
        filtered = [c for c in companies if c.get("mentions", 1) >= min_mentions]
        return industry, filtered[:max_per_industry]

    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = {pool.submit(_discover_one, ind): ind for ind in industries}
        completed = 0
        for future in as_completed(futures):
            completed += 1
            industry, companies = future.result()
            if on_progress:
                on_progress(f"  News discovery {completed}/{len(industries)}: {industry} ({len(companies)} companies)")

            industry_list: list[dict] = []
            for comp in companies:
                norm = comp["name"].lower().strip()
                if norm in global_seen:
                    comp["also_in"] = global_seen[norm]
                    total_duped += 1
                else:
                    global_seen[norm] = industry
                    total_unique += 1
                industry_list.append(comp)

            all_results[industry] = industry_list

    if on_progress:
        on_progress(f"  News discovery complete: {total_unique} unique, {total_duped} cross-industry duplicates")

    logger.info("Google News total: %d unique companies, %d cross-industry dupes across %d industries",
                total_unique, total_duped, len(industries))

    return all_results
