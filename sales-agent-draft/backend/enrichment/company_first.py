"""Company First pipeline step — enrich named companies, find contacts, build lead data.

Skips the article/embed/cluster/trend pipeline entirely. Uses Tavily for enrichment
and contact discovery.
"""
from __future__ import annotations

import json
import logging
from typing import Callable

from backend.cache import cached_tavily, cached_openai_websearch, TTL_COMPANY

logger = logging.getLogger(__name__)


class CompanyEnrichStep:
    """Take user-provided company names → enrich → find contacts → output companies_data + impacts_data."""

    name = "enriching_companies"
    progress_start = 0
    progress_end = 60

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        mock = context.get("_mock")
        run_id = context["run_id"]
        input_companies: list[str] = context.get("input_companies", [])

        if mock:
            on_progress("[MOCK] Loading pre-enriched company data...")
            all_companies_data = mock.load("companies")
            impacts_data = mock.load("impacts") if mock.exists("impacts") else []

            if input_companies:
                # Filter mock data to only include requested companies + generate synthetic for missing
                companies_data, impacts_data = _filter_mock_for_input(
                    all_companies_data, impacts_data, input_companies,
                )
                trends_tree = _synthetic_trends_tree(input_companies)
            else:
                companies_data = all_companies_data
                trends_tree = mock.load("trends") if mock.exists("trends") else _synthetic_trends_tree([])

            num_companies = sum(
                len(ind.get("companies", []))
                for ind in companies_data.get("industries", [])
            )
            on_progress(f"[MOCK] Loaded {num_companies} companies")

            # Enrich mock data for sales intelligence
            from backend.trends.impact_mapper import enrich_for_sales
            user_profile = context.get("user_profile", {})
            user_products = user_profile.get("own_products", [])
            enrichments: dict[str, dict] = {}
            for impact in impacts_data:
                trend_label = impact.get("trend_label", "")
                industries = [ind.get("name", "") for ind in impact.get("direct_industries", [])]
                enrichment = enrich_for_sales(
                    trend_label=trend_label,
                    trend_desc=impact.get("trend_description", ""),
                    sample_titles=[],
                    industries=industries,
                    user_products=user_products,
                )
                if enrichment:
                    enrichments[trend_label] = enrichment
                    impact["enrichment"] = enrichment

            return {
                **context,
                "companies_data": companies_data,
                "companies_count": num_companies,
                "impacts_data": impacts_data,
                "impacts_enrichment": enrichments,
                "trends_tree": trends_tree,
                "num_trends": len(impacts_data),
                "articles_collected": 0,
                "_step_summary": f"[MOCK] Enriched {num_companies} companies",
            }

        # ── Live mode: enrich each company via Tavily + Hunter ──
        from backend.enrichment.company_finder import find_people_for_company
        from urllib.parse import urlparse

        # Domains to exclude at API level (saves post-filtering, better results)
        _SKIP_DOMAINS = [
            "linkedin.com", "facebook.com", "glassdoor.com",
            "ambitionbox.com", "zaubacorp.com", "twitter.com",
        ]

        industries_output: list[dict] = []
        impacts_output: list[dict] = []
        total_companies = 0
        _all_raw_tavily: list[dict] = []  # Full raw Tavily data for analysis

        for i, company_name in enumerate(input_companies):
            on_progress(f"Enriching company {i+1}/{len(input_companies)}: {company_name}")

            # Step 1: Resolve domain early (needed for Hunter)
            domain = _guess_domain(company_name)

            # Step 2: News-first — find what this company did THIS WEEK
            description = ""
            company_news: list[dict] = []
            trigger_event = ""
            _raw_tavily: dict = {"company": company_name, "searches": []}

            # Recent financial news (120h window) — topic="finance" scores 3.6x better than "news"
            news_results = cached_tavily(
                f'"{company_name}" financial results revenue recent developments',
                ttl=TTL_COMPANY,
                max_results=8,
                exclude_domains=_SKIP_DOMAINS,
                topic="finance",
                time_range="month",
                include_raw_content=True,
                include_answer="basic",
            )
            # Fallback: if finance+month returns 0, retry without time window
            if not news_results or (len(news_results) == 1 and not news_results[0].get("url")):
                news_results = cached_tavily(
                    f'"{company_name}" company overview business strategy',
                    ttl=TTL_COMPANY,
                    max_results=8,
                    exclude_domains=_SKIP_DOMAINS,
                    topic="finance",
                    include_raw_content=True,
                    include_answer="basic",
                )
            # Filter low-quality results (score < 0.3)
            news_results = [r for r in news_results if r.get("_score", r.get("score", 0)) >= 0.3 or r.get("_tavily_answer")]
            _raw_tavily["searches"].append({
                "type": "finance",
                "query": f'"{company_name}" financial results revenue recent developments',
                "params": {"topic": "finance", "days": 5, "include_raw_content": True, "include_answer": "basic"},
                "credits_estimate": 2,
                "num_results": len(news_results),
                "results": [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "score": r.get("_score", r.get("score", 0)),
                        "content_len": r.get("_content_len", len(r.get("content", ""))),
                        "raw_content_len": r.get("_raw_content_len", len(r.get("raw_content", "") or "")),
                        "content_preview": (r.get("content") or "")[:200],
                        "raw_content_preview": (r.get("raw_content") or "")[:200],
                        "published_date": r.get("published_date", ""),
                    }
                    for r in news_results if r.get("url")
                ],
                "answer": (news_results[0].get("_tavily_answer", "") if news_results else ""),
                "meta": (news_results[0].get("_tavily_meta", {}) if news_results else {}),
            })

            # Step 2b: OpenAI web_search_preview — deeper intelligence with cited sources
            # Uses search_context_size="low" ($0.01/call vs $0.03 for high)
            oai_intel = cached_openai_websearch(
                f"Latest business news and strategic developments at {company_name}. "
                f"Include financial results, market position, recent deals, and competitive landscape.",
                ttl=TTL_COMPANY,
                search_context_size="low",
            )
            oai_text = oai_intel.get("text", "")
            oai_urls = oai_intel.get("urls", [])
            _raw_tavily["openai_websearch"] = {
                "text_len": len(oai_text),
                "urls": oai_urls[:10],
                "search_calls": oai_intel.get("search_calls", 0),
                "tokens": oai_intel.get("tokens", 0),
                "error": oai_intel.get("error"),
                "text_preview": oai_text[:500],
            }

            # Overview for context — include_raw_content for full page text
            overview_results = cached_tavily(
                f"{company_name} company overview products services",
                ttl=TTL_COMPANY,
                max_results=3,
                exclude_domains=_SKIP_DOMAINS,
                include_raw_content=True,
                include_answer="basic",
            )
            _raw_tavily["searches"].append({
                "type": "overview",
                "query": f"{company_name} company overview products services",
                "params": {"include_raw_content": True, "include_answer": "basic"},
                "credits_estimate": 2,
                "num_results": len(overview_results),
                "results": [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "score": r.get("_score", r.get("score", 0)),
                        "content_len": r.get("_content_len", len(r.get("content", ""))),
                        "raw_content_len": r.get("_raw_content_len", len(r.get("raw_content", "") or "")),
                        "content_preview": (r.get("content") or "")[:200],
                        "raw_content_preview": (r.get("raw_content") or "")[:200],
                    }
                    for r in overview_results if r.get("url")
                ],
                "answer": (overview_results[0].get("_tavily_answer", "") if overview_results else ""),
                "meta": (overview_results[0].get("_tavily_meta", {}) if overview_results else {}),
            })

            # Build trigger_event from actual news
            if news_results:
                trigger_event = news_results[0].get("title", f"Recent activity at {company_name}")

            # Process all Tavily results for description + domain + news
            for r in news_results + overview_results:
                content = r.get("raw_content") or r.get("content", "")
                url = r.get("url", "")

                # Extract domain from results
                if url and not domain:
                    try:
                        netloc = urlparse(url).netloc.replace("www.", "")
                        domain = netloc
                    except Exception:
                        pass

                # Best description = longest relevant content
                if content and len(content) > len(description):
                    description = content[:800]

                # Collect as news
                title = r.get("title", "")
                if title and len(company_news) < 5:
                    company_news.append({
                        "title": title,
                        "url": url,
                        "content": (r.get("content") or content)[:300],
                    })

            # Merge OpenAI web_search intelligence — richer context for enrichment
            if oai_text and len(oai_text) > len(description):
                description = oai_text[:1200]  # OpenAI gives structured, cited text
            elif oai_text and not description:
                description = oai_text[:1200]

            _raw_tavily["total_credits_estimate"] = sum(s["credits_estimate"] for s in _raw_tavily["searches"])
            _raw_tavily["domain_resolved"] = domain
            _raw_tavily["trigger_event"] = trigger_event
            _raw_tavily["description_len"] = len(description)
            _raw_tavily["news_count"] = len(company_news)

            # Store full raw content dump per company (for deep analysis)
            _raw_dump = {
                "company": company_name,
                "news_full": [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "score": r.get("score", 0),
                        "published_date": r.get("published_date", ""),
                        "content": r.get("content", ""),
                        "raw_content": r.get("raw_content", ""),
                    }
                    for r in news_results if r.get("url")
                ],
                "overview_full": [
                    {
                        "title": r.get("title", ""),
                        "url": r.get("url", ""),
                        "score": r.get("score", 0),
                        "content": r.get("content", ""),
                        "raw_content": r.get("raw_content", ""),
                    }
                    for r in overview_results if r.get("url")
                ],
                "news_answer": (news_results[0].get("_tavily_answer", "") if news_results else ""),
                "overview_answer": (overview_results[0].get("_tavily_answer", "") if overview_results else ""),
                "openai_websearch": {
                    "text": oai_text,
                    "urls": oai_urls,
                    "tokens": oai_intel.get("tokens", 0),
                    "search_calls": oai_intel.get("search_calls", 0),
                },
            }
            from pathlib import Path as _P
            _dump_dir = _P(context["run_dir"]) / "raw_tavily"
            _dump_dir.mkdir(parents=True, exist_ok=True)
            _slug = company_name.lower().replace(" ", "_")[:30]
            (_dump_dir / f"{_slug}.json").write_text(
                json.dumps(_raw_dump, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
            )

            _all_raw_tavily.append(_raw_tavily)

            if not trigger_event:
                trigger_event = f"Account Intelligence: {company_name}"

            # Step 3: Identify industry from what we know
            industry = _guess_industry(company_name, description) if description else _guess_industry(company_name, company_name)

            # Step 4: Find decision makers via Hunter.io (structured, with emails)
            if not domain:
                domain = _guess_domain(company_name)
            on_progress(f"  Finding contacts for {company_name} (domain: {domain or 'unknown'})...")
            decision_makers = find_people_for_company(company_name, domain, 5)

            # If Tavily was down (no description), use Hunter metadata as fallback
            if not description and decision_makers:
                org = decision_makers[0].get("organization", "")
                roles = [dm.get("title", "") for dm in decision_makers if dm.get("title")]
                if org or roles:
                    description = f"{org or company_name}. Key roles: {', '.join(roles[:3])}"

            # Extract company_size_band from Hunter contacts if available
            size_band = ""
            if decision_makers:
                size_band = decision_makers[0].get("company_size_band", "")

            # Build company block
            company_block = {
                "company_name": company_name,
                "domain": domain,
                "website": f"https://{domain}" if domain else "",
                "description": description,
                "decision_makers": decision_makers,
                "company_news": company_news,
                "company_city": "",
                "company_state": "",
                "employee_count": size_band,
            }

            total_companies += 1

            # Each company gets a unique industry label so lead_generator produces 1 lead per company
            unique_label = f"{industry or 'Target'}: {company_name}"
            industries_output.append({"industry": unique_label, "companies": [company_block]})

            # Build synthetic impact — use real trigger event + description
            reasoning = description[:300] if description else f"Target account: {company_name}"
            trend_label = trigger_event if trigger_event != f"Account Intelligence: {company_name}" else f"Account Intelligence: {company_name}"
            impacts_output.append({
                "trend_label": trend_label,
                "trend_description": reasoning,
                "direct_industries": [{"name": unique_label, "reasoning": reasoning}],
                "indirect_industries": [],
                "indirect_second_order": [],
            })

        companies_data = {"industries": industries_output}
        trends_tree = _synthetic_trends_tree(input_companies)

        # Enrich each company for sales intelligence — use company-specific prompt
        user_profile = context.get("user_profile", {})
        user_products = user_profile.get("own_products", [])
        enrichments: dict[str, dict] = {}

        for impact, ind_block, raw_tav in zip(impacts_output, industries_output, _all_raw_tavily):
            trend_label = impact.get("trend_label", "")
            comp = ind_block.get("companies", [{}])[0]
            on_progress(f"  Sales enrichment: {comp.get('company_name', '')}")
            # Pass OpenAI websearch text as extra context for richer enrichment
            oai_context = (raw_tav.get("openai_websearch", {}) or {}).get("text_preview", "")
            enrichment = _enrich_company_for_sales(
                company_name=comp.get("company_name", ""),
                domain=comp.get("domain", ""),
                description=comp.get("description", ""),
                industry=ind_block.get("industry", ""),
                contact_roles=[dm.get("title", "") for dm in comp.get("decision_makers", []) if dm.get("title")],
                news_titles=[n.get("title", "") for n in comp.get("company_news", [])],
                user_products=user_products,
                trigger_event=impact.get("trend_label", ""),
                web_intelligence=oai_context,
            )
            if enrichment:
                enrichments[trend_label] = enrichment
                impact["enrichment"] = enrichment

        # ── Post-enrichment: backfill thin data with enrichment results ──
        # When Tavily was down, trigger_event and description are garbage (Hunter metadata).
        # The enrichment has real content — use it to fix the leads.
        for impact in impacts_output:
            trend_label = impact.get("trend_label", "")
            enrichment = enrichments.get(trend_label, {})
            if not enrichment:
                continue

            # Fix thin descriptions with enrichment content
            current_desc = impact.get("trend_description", "")
            is_thin = not current_desc or "Key roles:" in current_desc or len(current_desc) < 50

            if is_thin:
                # Build a proper description from enrichment
                parts: list[str] = []
                causal = enrichment.get("causal_chain", [])
                if causal:
                    # First step IS the trigger event — use it as the headline
                    parts.append(causal[0])
                if enrichment.get("buying_signals"):
                    parts.append(enrichment["buying_signals"])
                pain_points = enrichment.get("pain_points", {})
                if pain_points:
                    first_pains = next(iter(pain_points.values()), [])
                    if first_pains:
                        parts.append(f"Key challenges: {'; '.join(first_pains[:2])}")
                new_desc = " ".join(parts)[:500] if parts else current_desc
                impact["trend_description"] = new_desc

                # Also fix the trend_label if it's a generic "Account Intelligence: X"
                if trend_label.startswith("Account Intelligence:") and causal:
                    new_label = causal[0][:120]
                    impact["trend_label"] = new_label
                    # Update enrichments dict key so lead_generator can find it
                    enrichments[new_label] = enrichments.pop(trend_label, enrichment)
                # Update reasoning in direct_industries too
                for ind in impact.get("direct_industries", []):
                    if ind.get("reasoning") == current_desc[:300] or "Key roles:" in ind.get("reasoning", ""):
                        ind["reasoning"] = new_desc[:300]

            # Also fix the company block description — match by industry label
            target_industries = [ind.get("name", "") for ind in impact.get("direct_industries", [])]
            for ind_block in industries_output:
                if ind_block.get("industry") not in target_industries:
                    continue
                for comp in ind_block.get("companies", []):
                    comp_desc = comp.get("description", "")
                    if comp_desc and ("Key roles:" in comp_desc or len(comp_desc) < 50):
                        parts = []
                        if enrichment.get("buying_signals"):
                            parts.append(enrichment["buying_signals"])
                        service = enrichment.get("service_match", {})
                        if service:
                            product, how = next(iter(service.items()))
                            parts.append(f"{product}: {how}")
                        comp["description"] = " | ".join(parts)[:800] if parts else comp_desc

        on_progress(f"Enriched {total_companies} companies across {len(industries_output)} industries")

        # Dump comprehensive Tavily analysis file
        from pathlib import Path as _Path
        _analysis = {
            "run_id": run_id,
            "mode": "company_first",
            "total_companies": total_companies,
            "total_tavily_credits_estimate": sum(r["total_credits_estimate"] for r in _all_raw_tavily),
            "per_company": _all_raw_tavily,
            "quality_summary": {
                "avg_finance_results": round(sum(
                    s["num_results"] for r in _all_raw_tavily for s in r["searches"] if s["type"] == "finance"
                ) / max(total_companies, 1), 1),
                "avg_overview_results": round(sum(
                    s["num_results"] for r in _all_raw_tavily for s in r["searches"] if s["type"] == "overview"
                ) / max(total_companies, 1), 1),
                "companies_with_news": sum(1 for r in _all_raw_tavily if r["news_count"] > 0),
                "companies_with_domain": sum(1 for r in _all_raw_tavily if r["domain_resolved"]),
                "avg_description_len": round(sum(r["description_len"] for r in _all_raw_tavily) / max(total_companies, 1)),
                "openai_websearch": {
                    "total_tokens": sum(
                        (r.get("openai_websearch", {}) or {}).get("tokens", 0) for r in _all_raw_tavily
                    ),
                    "avg_urls_per_company": round(sum(
                        len((r.get("openai_websearch", {}) or {}).get("urls", [])) for r in _all_raw_tavily
                    ) / max(total_companies, 1), 1),
                    "companies_with_intel": sum(
                        1 for r in _all_raw_tavily
                        if (r.get("openai_websearch", {}) or {}).get("text_len", 0) > 100
                    ),
                },
            },
        }
        _out = _Path(context["run_dir"]) / "tavily_analysis.json"
        _out.parent.mkdir(parents=True, exist_ok=True)
        _out.write_text(json.dumps(_analysis, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
        on_progress(f"Signal analysis saved ({_analysis['total_tavily_credits_estimate']} credits estimated)")

        return {
            **context,
            "companies_data": companies_data,
            "companies_count": total_companies,
            "impacts_data": impacts_output,
            "impacts_enrichment": enrichments,
            "trends_tree": trends_tree,
            "num_trends": len(impacts_output),
            "articles_collected": 0,
            "_step_summary": f"Enriched {total_companies} companies",
        }


def _enrich_company_for_sales(
    company_name: str,
    domain: str,
    description: str,
    industry: str,
    contact_roles: list[str],
    news_titles: list[str],
    user_products: list[dict],
    trigger_event: str,
    web_intelligence: str = "",
) -> dict:
    """Company-specific enrichment via gpt-4o-mini. Returns {} on failure.

    Unlike the generic enrich_for_sales (trend-focused), this prompt gives the
    LLM the company name, domain, industry, known contacts, and recent news so
    it can draw on training-data knowledge to produce specific intelligence —
    revenue figures, market position, strategic moves, concrete pain points.
    """
    from backend.cache import cache_key, cached_get, cached_set, TTL_LLM
    from backend.config import get_settings

    key = cache_key("enrich_company", company_name, domain, industry)
    cached = cached_get(key)
    if cached is not None:
        return cached

    settings = get_settings()
    if not settings.openai_api_key:
        return {}

    # Build context blocks
    news_block = ""
    if news_titles:
        news_block = f"\nRecent headlines about {company_name}:\n" + "\n".join(f"- {t}" for t in news_titles[:8])

    roles_block = ""
    if contact_roles:
        roles_block = f"\nKnown roles at {company_name}: {', '.join(contact_roles[:6])}"

    products_block = ""
    if user_products:
        products_block = f"\nSeller's products/services: {json.dumps(user_products[:5], default=str)}"

    desc_block = ""
    if description and len(description) > 30:
        desc_block = f"\nContext about {company_name}: {description[:600]}"

    intel_block = ""
    if web_intelligence and len(web_intelligence) > 50:
        intel_block = f"\nWeb intelligence (cited sources): {web_intelligence[:800]}"

    prompt = f"""You are a B2B sales intelligence analyst writing a COMPREHENSIVE account briefing for {company_name}.

Company: {company_name}
Domain: {domain}
Industry: {industry}
Trigger event: {trigger_event}{desc_block}{intel_block}{news_block}{roles_block}{products_block}

Using EVERYTHING you know about {company_name}, write a thorough intelligence brief. This must read like a paid analyst report — not a one-liner summary.

QUALITY BAR — each field must be DETAILED:
- causal_chain: 3 FULL sentences each (25-40 words each), with specific numbers, names, dates
- pain_points: 2 per entry, each 15-30 words, citing real business context
- buying_signals: 2-3 sentences with specific reasons
- service_match: 1-2 sentences per product explaining the EXACT connection

BAD (too generic): "Hiring spree indicates readiness to invest in tools"
GOOD (specific): "HDFC Bank's Rs 1.2 lakh crore digital push (FY2024-26) requires real-time market intelligence to evaluate 15+ competing fintech partnerships — CTO Ramesh Laxman's team is actively benchmarking"

Return JSON:
{{
  "trigger_type": "funding|hiring|ma|product_launch|regulatory|expansion|partnership|disruption",
  "causal_chain": [
    "What specifically happened — cite the event, deal value, date, or announcement that created urgency for {company_name}. Include revenue/capacity/market share numbers you know.",
    "What strategic pressure this creates — name the competitive dynamics, regulatory deadlines, or market shifts forcing {company_name} to act. Be specific about competitors and timelines.",
    "What {company_name} needs to solve — connect their situation to specific capability gaps where external intelligence, tools, or services would directly help them execute."
  ],
  "pain_points": {{
    "{industry}": [
      "Specific pain with real numbers — e.g. 'Competitive blind spots: 50+ bidders per SECI tender with opaque pricing dynamics'",
      "Specific pain with real context — e.g. 'IPO timing uncertainty: need market sizing and growth forecasts for investor roadshows'"
    ]
  }},
  "target_roles": ["CxO or VP title 1", "CxO or VP title 2", "Director-level title 3", "Manager-level title 4"],
  "service_match": {{"ProductName": "2-sentence explanation of exactly how this product helps {company_name} with the specific pain identified above — reference real company context"}},
  "buying_signals": "2-3 sentences: What concrete event signals that {company_name} is in-market RIGHT NOW. Cite the deal, announcement, competitive move, or regulatory deadline that creates purchasing urgency. Include timeline if known."
}}

RULES:
- NEVER use generic phrases: "streamline operations", "drive growth", "enhance efficiency", "cutting-edge solutions"
- ALWAYS include specific numbers: revenue, market cap, employee count, capacity, deal sizes, market share
- ALWAYS name real people (CEO, CTO names), real competitors, real dates where you know them
- If you know {company_name}'s recent M&A, IPO plans, fundraising, or strategic shifts — LEAD with those
- Each causal_chain step must be a FULL sentence (25-40 words), not a fragment"""

    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.model_email,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You are a senior B2B sales intelligence analyst writing paid account briefings. Every field must contain specific facts: company revenue, market position, competitor names, deal values, strategic context. Never use generic business jargon. Write as if billing $500/hour for this analysis."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.4,
            max_tokens=1500,
        )
        result = json.loads(resp.choices[0].message.content)
        cached_set(key, result, TTL_LLM)
        return result
    except Exception as e:
        logger.warning("_enrich_company_for_sales failed for %r: %s", company_name, e)
        return {}


def _filter_mock_for_input(
    all_companies_data: dict,
    all_impacts: list[dict],
    input_companies: list[str],
) -> tuple[dict, list[dict]]:
    """Filter mock company data to match input_companies. Generate synthetic entries for missing ones."""
    input_lower = {name.lower().strip() for name in input_companies}
    matched_companies: list[dict] = []
    matched_industries: set[str] = set()

    # Scan all mock industries for matching company names
    for ind_block in all_companies_data.get("industries", []):
        industry = ind_block.get("industry", "")
        for comp in ind_block.get("companies", []):
            comp_name = comp.get("company_name", "")
            if comp_name.lower().strip() in input_lower:
                matched_companies.append((industry, comp))
                matched_industries.add(industry)
                input_lower.discard(comp_name.lower().strip())

    # Generate synthetic entries for companies not found in mock data
    for missing_name in input_lower:
        # Find the original casing
        original = next((n for n in input_companies if n.lower().strip() == missing_name), missing_name)
        industry = _guess_industry(original, original)
        domain = _guess_domain(original)
        matched_companies.append((industry, {
            "company_name": original,
            "domain": domain,
            "website": f"https://{domain}" if domain else "",
            "description": f"[MOCK] {original} — synthetic entry (not in mock dataset)",
            "decision_makers": [
                {"name": "Contact Person", "title": "Senior Executive", "email": f"info@{domain}", "email_confidence": 50}
            ],
            "company_news": [],
            "company_city": "",
            "company_state": "",
            "employee_count": "",
        }))
        matched_industries.add(industry)

    # Rebuild industries structure
    industries_output: dict[str, list[dict]] = {}
    for industry, comp in matched_companies:
        industries_output.setdefault(industry, []).append(comp)

    companies_data = {
        "industries": [{"industry": ind, "companies": comps} for ind, comps in industries_output.items()]
    }

    # Build impacts per company (not per industry trend)
    impacts_data = []
    for industry, comp in matched_companies:
        company_name = comp.get("company_name", "")
        desc = comp.get("description", "")
        impacts_data.append({
            "trend_label": f"Account Intelligence: {company_name}",
            "trend_description": desc[:300] or f"Strategic monitoring of {company_name}",
            "direct_industries": [{"name": industry, "reasoning": f"Direct target: {company_name}"}],
            "indirect_industries": [],
            "indirect_second_order": [],
        })

    return companies_data, impacts_data


def _synthetic_trends_tree(company_names: list[str]) -> dict:
    """Build a minimal trends_tree for LeadGeneratorStep compatibility.

    No fake silhouette — this mode did not run clustering, so silhouette is omitted.
    Severity is left for dynamic computation based on available signals.
    """
    children = []
    for name in company_names:
        children.append({
            "label": f"Account Intelligence: {name}",
            "description": f"Strategic monitoring of {name}",
            "summary": f"Account intelligence for {name}",
            "size": 1,
            # silhouette intentionally omitted — no clustering was performed
            "trend_type": "account_intelligence",
            "children": [],
        })
    return {
        "label": "Company First Analysis",
        "description": "Account-level intelligence",
        "children": children,
    }


_KNOWN_DOMAINS: dict[str, str] = {
    "tata steel": "tatasteel.com",
    "reliance industries": "ril.com",
    "infosys": "infosys.com",
    "tcs": "tcs.com",
    "tata consultancy services": "tcs.com",
    "wipro": "wipro.com",
    "hcl technologies": "hcltech.com",
    "hdfc bank": "hdfcbank.com",
    "icici bank": "icicibank.com",
    "sbi": "sbi.co.in",
    "larsen & toubro": "larsentoubro.com",
    "bajaj finance": "bajajfinserv.in",
    "adani group": "adani.com",
    "mahindra": "mahindra.com",
    "bharti airtel": "airtel.in",
    "sun pharma": "sunpharma.com",
    "asian paints": "asianpaints.com",
    "itc": "itcportal.com",
    "hindustan unilever": "hul.co.in",
    "maruti suzuki": "marutisuzuki.com",
}


def _guess_domain(company_name: str) -> str:
    """Try to guess a company's domain from its name."""
    lower = company_name.lower().strip()
    # Check known mappings first
    if lower in _KNOWN_DOMAINS:
        return _KNOWN_DOMAINS[lower]
    # Simple heuristic: "Acme Corp" -> "acmecorp.com"
    slug = lower.replace(" ", "").replace(".", "").replace(",", "")
    slug = slug.replace("limited", "").replace("ltd", "").replace("pvt", "").replace("inc", "")
    slug = slug.strip()
    if slug:
        return f"{slug}.com"
    return ""


def _guess_industry(company_name: str, description: str) -> str:
    """Simple keyword-based industry classification."""
    text = f"{company_name} {description}".lower()
    industry_keywords = {
        "Energy": ["energy", "power", "solar", "wind", "renewable", "oil", "gas", "electricity"],
        "Technology": ["software", "saas", "cloud", "ai", "technology", "digital", "data"],
        "Financial Services": ["bank", "finance", "insurance", "capital", "investment", "lending"],
        "Healthcare": ["pharma", "health", "medical", "hospital", "biotech", "drug"],
        "Manufacturing": ["manufacturing", "steel", "cement", "chemical", "industrial"],
        "Real Estate": ["real estate", "property", "construction", "housing"],
        "Consumer": ["fmcg", "consumer", "retail", "e-commerce", "food"],
        "Logistics": ["logistics", "shipping", "transport", "supply chain", "warehouse"],
        "Telecom": ["telecom", "5g", "broadband", "mobile", "spectrum"],
        "Agriculture": ["agri", "farm", "crop", "dairy", "food processing"],
    }
    for industry, keywords in industry_keywords.items():
        if any(kw in text for kw in keywords):
            return industry
    return "General"
