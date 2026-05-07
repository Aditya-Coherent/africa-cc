"""Classify a company's primary industry from already-gathered deep-research data.

Uses structured signals first (yfinance, wikidata, tofler) — only falls back to
an LLM call when structured sources disagree or are absent.
"""
from __future__ import annotations

import json
import logging
from collections import Counter

from backend.config import INDUSTRY_LIST, get_settings

logger = logging.getLogger(__name__)

# Pre-computed lowercase lookup for fast matching
_INDUSTRY_LOWER = {il.lower(): il for il in INDUSTRY_LIST}


def _normalise(text: str) -> str:
    return text.lower().replace("&", "and").strip()


def _best_match(raw: str) -> str | None:
    """Return the INDUSTRY_LIST entry that best matches *raw*, or None."""
    norm = _normalise(raw)
    if not norm:
        return None
    # Exact match
    for il in INDUSTRY_LIST:
        if _normalise(il) == norm:
            return il
    # Substring containment (prefer shortest list entry that contains the raw)
    candidates = [il for il in INDUSTRY_LIST if _normalise(il) in norm or norm in _normalise(il)]
    if candidates:
        return min(candidates, key=len)
    return None


def _extract_signals(deep_research_data: dict, target_industry: str) -> list[dict]:
    """Pull industry-related signals from the deep-research dict."""
    signals: list[dict] = []

    # yfinance
    yf = deep_research_data.get("yfinance") or {}
    if yf.get("sector"):
        signals.append({"source": "yfinance_sector", "value": yf["sector"]})
    if yf.get("industry"):
        signals.append({"source": "yfinance_industry", "value": yf["industry"]})

    # wikidata
    wd = deep_research_data.get("wikidata") or {}
    if wd.get("industryLabel"):
        signals.append({"source": "wikidata", "value": wd["industryLabel"]})

    # tofler
    tof = deep_research_data.get("tofler") or {}
    if tof.get("industry"):
        signals.append({"source": "tofler", "value": tof["industry"]})

    # scrapegraph
    sg = deep_research_data.get("scrapegraph_website") or {}
    profile = sg.get("profile") or {}
    for ind in (profile.get("industries_served") or [])[:3]:
        signals.append({"source": "scrapegraph", "value": ind})

    # wikipedia summary (first 500 chars — used for LLM path only)
    wiki = deep_research_data.get("wikipedia") or {}
    if wiki.get("summary"):
        signals.append({"source": "wikipedia_summary", "value": wiki["summary"][:500]})

    # user-supplied hint
    if target_industry:
        signals.append({"source": "user_hint", "value": target_industry})

    return signals


def _try_fast_path(signals: list[dict]) -> dict | None:
    """If 2+ structured sources agree on an INDUSTRY_LIST entry, return immediately."""
    matches: Counter[str] = Counter()
    evidence: dict[str, list[str]] = {}

    for sig in signals:
        if sig["source"] == "wikipedia_summary":
            continue  # too noisy for fast path
        matched = _best_match(sig["value"])
        if matched:
            matches[matched] += 1
            evidence.setdefault(matched, []).append(f"{sig['source']}: {sig['value']}")

    if not matches:
        return None

    top_industry, top_count = matches.most_common(1)[0]
    if top_count >= 2:
        return {
            "parent_industry": top_industry,
            "sub_industry": "",
            "confidence": min(0.95, 0.7 + top_count * 0.1),
            "evidence": evidence[top_industry],
        }
    return None


async def classify_company_industry(
    company_name: str,
    deep_research_data: dict,
    target_industry: str = "",
    api_key: str = "",
) -> dict:
    """Classify a company's primary industry from gathered source data.

    Returns ``{"parent_industry", "sub_industry", "confidence", "evidence"}``.
    Fast path when structured sources agree; LLM fallback otherwise.
    """
    signals = _extract_signals(deep_research_data, target_industry)

    # ── Fast path ──
    fast = _try_fast_path(signals)
    if fast:
        logger.info("Industry classification (fast): %s → %s (%.0f%%)",
                     company_name, fast["parent_industry"], fast["confidence"] * 100)
        return fast

    # ── LLM path ──
    settings = get_settings()
    key = api_key or settings.openai_api_key
    if not key:
        # No API key — best-effort fallback
        return {
            "parent_industry": target_industry or "Unknown",
            "sub_industry": "",
            "confidence": 0.1,
            "evidence": [],
        }

    from openai import OpenAI
    client = OpenAI(api_key=key)

    signals_text = "\n".join(
        f"- {s['source']}: {s['value']}" for s in signals
    )
    industry_list_text = "\n".join(INDUSTRY_LIST)

    prompt = (
        f"You are an industry classification expert.\n"
        f"Given the following data signals about \"{company_name}\", determine its "
        f"PRIMARY industry.\n\n"
        f"DATA SIGNALS:\n{signals_text}\n\n"
        f"VALID PARENT INDUSTRIES (pick EXACTLY one):\n{industry_list_text}\n\n"
        f"Return ONLY this JSON:\n"
        f'{{"parent_industry": "exact match from list above", '
        f'"sub_industry": "more specific sub-sector (2-5 words)", '
        f'"confidence": 0.85, '
        f'"evidence": ["signal1 that supports this", "signal2"]}}'
    )

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            temperature=0.2,
            max_tokens=300,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
        )
        raw = resp.choices[0].message.content or "{}"
        result = json.loads(raw)

        # Validate the parent_industry is in our list
        matched = _best_match(result.get("parent_industry", ""))
        if matched:
            result["parent_industry"] = matched
        elif target_industry:
            result["parent_industry"] = target_industry
            result["confidence"] = min(result.get("confidence", 0), 0.3)

        logger.info("Industry classification (LLM): %s → %s / %s (%.0f%%)",
                     company_name, result.get("parent_industry"),
                     result.get("sub_industry"), result.get("confidence", 0) * 100)
        return result

    except Exception as exc:
        logger.warning("Industry classification LLM failed for %s: %s", company_name, exc)
        return {
            "parent_industry": target_industry or "Unknown",
            "sub_industry": "",
            "confidence": 0.1,
            "evidence": [],
        }
