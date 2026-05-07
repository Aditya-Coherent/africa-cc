"""Lead enrichment — generates specific company-trend connections.

Takes raw leads (company + trend + company news) and generates:
  - connection: WHY this trend affects THIS company specifically
  - pain_point: specific business problem (not generic)
  - relevance_score: 1-10 how directly relevant
  - why_now: urgency based on recent news

1 LLM call per lead for maximum quality, 10 concurrent for speed.
"""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)


async def enrich_leads_with_connections(
    leads: list[dict],
    trends: list[dict],
    api_key: str,
    model: str = "gpt-4o-mini",
    max_parallel: int = 10,
    on_progress: Optional[Callable[[str], None]] = None,
) -> list[dict]:
    """Enrich each lead with a specific company-trend connection.

    One dedicated LLM call per lead for deep, specific output.
    Modifies leads in-place and returns them.
    """
    if not api_key or not leads:
        return leads

    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key)
    sem = asyncio.Semaphore(max_parallel)

    # Build trend lookup
    trend_lookup = {}
    for t in (trends or []):
        trend_lookup[t.get("title", "")] = t

    enriched_count = 0
    skipped_count = 0
    done_count = 0

    async def _enrich_one(lead: dict) -> None:
        nonlocal enriched_count, skipped_count, done_count

        # Skip leads already enriched by CompanyEnrichmentStep (deep DDG+GPT intel)
        if lead.get("_enrichment_json"):
            skipped_count += 1
            done_count += 1
            return

        company = lead.get("company_name", "")
        trend_title = lead.get("trend_title", "")
        trend = trend_lookup.get(trend_title, {})
        trend_desc = lead.get("trigger_event", "") or trend.get("summary", "")

        # Get company news headlines
        news = lead.get("company_news", [])
        if isinstance(news, str):
            try:
                news = json.loads(news)
            except Exception:
                news = []
        headlines = []
        for n in news[:5]:
            if isinstance(n, dict):
                headlines.append(n.get("title", ""))
            elif isinstance(n, str):
                headlines.append(n)
        headlines = [h for h in headlines if h]

        # Skip if no news — can't generate a specific connection
        if not headlines:
            lead["relevance_score"] = 3
            lead["reason_relevant"] = lead.get("reason_relevant", "") or "Industry affected by trend"
            skipped_count += 1
            done_count += 1
            return

        async with sem:
            try:
                resp = await client.chat.completions.create(
                    model=model,
                    response_format={"type": "json_object"},
                    messages=[{
                        "role": "user",
                        "content": f"""You are a B2B sales intelligence analyst. Given the market trend and company below, produce a DEEP, SPECIFIC analysis.

TREND: {trend_title}
TREND CONTEXT: {trend_desc[:300]}
TREND KEYWORDS: {json.dumps(trend.get('keywords', [])[:8])}

COMPANY: {company}
COMPANY INDUSTRY: {lead.get('event_type', '')}
COMPANY NEWS HEADLINES:
{chr(10).join(f'- {h}' for h in headlines[:5])}

Analyze the SPECIFIC connection between this trend and this company. Your output must:
1. Reference at least one specific headline above
2. Name the company explicitly (not "this company" or "the firm")
3. Identify a concrete business problem, not a generic industry challenge

Return JSON:
{{
  "connection": "2-3 sentences explaining SPECIFICALLY how {company} is affected. Cite their news.",
  "pain_point": "The specific operational/strategic problem this creates for {company}",
  "relevance_score": <1-10, where 10 = headline is directly about them and this trend>,
  "why_now": "One sentence: why {company} must act in the next 30 days"
}}""",
                    }],
                    temperature=0.3,
                    max_tokens=350,
                )
                result = json.loads(resp.choices[0].message.content)

                lead["reason_relevant"] = result.get("connection", lead.get("reason_relevant", ""))
                lead["pain_point"] = result.get("pain_point", lead.get("pain_point", ""))
                lead["relevance_score"] = result.get("relevance_score", 5)
                lead["trigger_event"] = result.get("why_now", lead.get("trigger_event", ""))

                enriched_count += 1

            except Exception as e:
                logger.warning("Lead enrichment failed for %s: %s", company[:30], e)
                lead["relevance_score"] = 5
                skipped_count += 1

            done_count += 1
            if on_progress and done_count % 25 == 0:
                on_progress(f"Enriched {done_count}/{len(leads)} leads...")

    # Process all leads concurrently (semaphore limits to max_parallel)
    if on_progress:
        on_progress(f"Enriching {len(leads)} leads ({max_parallel} concurrent)...")

    tasks = [_enrich_one(lead) for lead in leads]
    await asyncio.gather(*tasks, return_exceptions=True)

    if on_progress:
        on_progress(f"Enriched {enriched_count} leads, skipped {skipped_count}")

    logger.info("Lead enrichment: %d enriched, %d skipped out of %d",
                enriched_count, skipped_count, len(leads))

    return leads
