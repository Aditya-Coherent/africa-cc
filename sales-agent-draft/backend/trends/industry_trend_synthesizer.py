"""Lightweight industry trend synthesis for company-specific search.

Fetches Google News headlines for an industry, synthesises 3-6 macro trends via
LLM, and caches results in ``industry_trend_cache`` with a 2-day TTL.

Public API:
    get_industry_trends(industry, sub_industry) → list[dict]
    cleanup_expired_trends() → int
"""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from backend.config import get_settings

logger = logging.getLogger(__name__)

_TTL_DAYS = 2


# ── DB helpers ──────────────────────────────────────────────────────────────

def _get_cached(industry_key: str):
    """Return cached trends list if a fresh row exists, else None."""
    from backend.database import IndustryTrendCache, get_session
    session = get_session()
    try:
        row = (
            session.query(IndustryTrendCache)
            .filter(
                IndustryTrendCache.industry_key == industry_key,
                IndustryTrendCache.expires_at > datetime.now(timezone.utc),
            )
            .first()
        )
        if row:
            return json.loads(row.trends_json or "[]")
        return None
    finally:
        session.close()


def _save_to_cache(
    industry_key: str,
    parent_industry: str,
    sub_industry: str,
    trends: list[dict],
    headline_count: int,
    queries: list[str],
    classified_from: str = "",
) -> None:
    from backend.database import IndustryTrendCache, get_session
    session = get_session()
    now = datetime.now(timezone.utc)
    try:
        existing = session.get(IndustryTrendCache, industry_key)
        if existing:
            existing.parent_industry = parent_industry
            existing.sub_industry = sub_industry
            existing.trends_json = json.dumps(trends, ensure_ascii=False)
            existing.headline_count = headline_count
            existing.source_queries = json.dumps(queries, ensure_ascii=False)
            existing.classified_from = classified_from
            existing.created_at = now
            existing.expires_at = now + timedelta(days=_TTL_DAYS)
        else:
            session.add(IndustryTrendCache(
                industry_key=industry_key,
                parent_industry=parent_industry,
                sub_industry=sub_industry,
                trends_json=json.dumps(trends, ensure_ascii=False),
                headline_count=headline_count,
                source_queries=json.dumps(queries, ensure_ascii=False),
                classified_from=classified_from,
                created_at=now,
                expires_at=now + timedelta(days=_TTL_DAYS),
            ))
        session.commit()
    except Exception:
        session.rollback()
        logger.exception("Failed to save industry trend cache for %s", industry_key)
    finally:
        session.close()


def cleanup_expired_trends() -> int:
    """Delete all IndustryTrendCache rows whose TTL has expired. Returns count deleted."""
    from backend.database import IndustryTrendCache, get_session
    session = get_session()
    try:
        count = (
            session.query(IndustryTrendCache)
            .filter(IndustryTrendCache.expires_at < datetime.now(timezone.utc))
            .delete(synchronize_session="fetch")
        )
        session.commit()
        return count
    except Exception:
        session.rollback()
        logger.exception("cleanup_expired_trends failed")
        return 0
    finally:
        session.close()


# ── Headline fetching ───────────────────────────────────────────────────────

def _fetch_industry_headlines(industry: str, sub_industry: str = "") -> tuple[list[dict], list[str]]:
    """Fetch Google News headlines for an industry. Returns (headlines, queries_used)."""
    from backend.trends.google_news_discovery import _fetch_headlines

    queries = [
        f"{industry} India trends 2026",
        f"{industry} India market news",
        f"{industry} India regulatory policy",
        f"{industry} India companies growth expansion",
    ]
    if sub_industry and sub_industry.lower() != industry.lower():
        queries.append(f"{sub_industry} India growth challenges")

    all_headlines: list[dict] = []
    seen_titles: set[str] = set()

    def _fetch_one(q: str) -> list[dict]:
        return _fetch_headlines(q)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_fetch_one, queries))

    for batch in results:
        for h in batch:
            title_key = h.get("title", "").strip().lower()
            if title_key and title_key not in seen_titles:
                seen_titles.add(title_key)
                all_headlines.append(h)

    # Cap to avoid bloating the LLM prompt
    return all_headlines[:80], queries


# ── LLM trend synthesis ────────────────────────────────────────────────────

def _synthesise_trends(industry: str, headlines: list[dict], api_key: str) -> list[dict]:
    """Call gpt-4o-mini to identify 3-6 macro trends from headlines."""
    from openai import OpenAI

    if not headlines:
        return []

    headlines_block = "\n".join(
        f"- {h['title']}" + (f"  ({h.get('source', '')})" if h.get("source") else "")
        for h in headlines
    )

    prompt = (
        f"You are a macro-economic trends analyst covering **{industry}** in India.\n\n"
        f"Below are {len(headlines)} recent news headlines about {industry}:\n"
        f"{headlines_block}\n\n"
        f"Identify 3-6 MACRO TRENDS affecting {industry} companies right now.\n"
        f"For each trend:\n"
        f"- Give a specific, actionable title (not generic like \"growth\")\n"
        f"- Summarise the trend in 2-3 sentences\n"
        f"- Classify type: regulatory_change | market_shift | technology_disruption | "
        f"competitive_pressure | demand_shift | supply_chain | m_and_a | funding_climate | "
        f"policy_initiative | cost_pressure\n"
        f"- Rate severity: high | medium | low\n"
        f"- Explain why this matters to companies in {industry} (1 sentence)\n"
        f"- Include 2-3 sample headlines that support this trend\n\n"
        f"Return ONLY this JSON:\n"
        f'{{"trends": [{{"trend_title": "...", "trend_summary": "...", '
        f'"trend_type": "...", "severity": "high|medium|low", '
        f'"relevance_to_industry": "...", '
        f'"sample_headlines": ["...", "..."], '
        f'"date_range": "YYYY-MM-DD to YYYY-MM-DD"}}]}}'
    )

    client = OpenAI(api_key=api_key)
    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.3,
            max_tokens=2000,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.choices[0].message.content or "{}"
        data = json.loads(raw)
        trends = data.get("trends", [])
        if isinstance(trends, list):
            return trends[:6]
        return []
    except Exception as exc:
        logger.warning("Trend synthesis LLM failed for %s: %s", industry, exc)
        return []


# ── Public API ──────────────────────────────────────────────────────────────

def get_industry_trends(
    industry: str,
    sub_industry: str = "",
    classified_from: str = "",
) -> list[dict]:
    """Get macro trends for an industry.

    Checks DB cache first (2-day TTL). On cache miss, fetches Google News
    headlines and synthesises trends via LLM, then saves to cache.
    """
    industry_key = industry.lower().strip()
    if not industry_key:
        return []

    # ── Cache check ──
    cached = _get_cached(industry_key)
    if cached is not None:
        logger.info("Industry trends cache HIT for %s (%d trends)", industry, len(cached))
        return cached

    logger.info("Industry trends cache MISS for %s — fetching headlines", industry)

    # ── Fetch headlines ──
    headlines, queries = _fetch_industry_headlines(industry, sub_industry)
    if not headlines:
        logger.warning("No headlines found for industry %s", industry)
        # Cache empty result to avoid re-fetching on every call
        _save_to_cache(industry_key, industry, sub_industry, [], 0, queries, classified_from)
        return []

    # ── Synthesise ──
    settings = get_settings()
    api_key = settings.openai_api_key
    if not api_key:
        logger.warning("No OpenAI API key — skipping trend synthesis")
        return []

    trends = _synthesise_trends(industry, headlines, api_key)

    # ── Save to cache ──
    _save_to_cache(
        industry_key, industry, sub_industry,
        trends, len(headlines), queries, classified_from,
    )
    logger.info("Industry trends synthesised and cached for %s: %d trends from %d headlines",
                industry, len(trends), len(headlines))
    return trends
