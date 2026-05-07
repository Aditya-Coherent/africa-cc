"""Product First pipeline step — identify target industries and companies from product description.

Takes a product/service description, uses LLM to identify which industries and company types
would need this product, then passes to CompanyFinderStep for company discovery.
"""
from __future__ import annotations

import json
import logging
from typing import Callable

import re

logger = logging.getLogger(__name__)

# Patterns that indicate the name is NOT an industry
_GARBAGE_PATTERNS = re.compile(
    r"'s\s+(post|article|comment|share)"  # "Poojan Jain's Post"
    r"|linkedin\.com|twitter\.com|facebook"
    r"|\d{4,}"                             # years, IDs
    r"|https?://"                           # URLs
    r"|@\w+"                               # social handles
    r"|^\d+\s+"                            # starts with a number "11 Top..."
    r"|^(best|top|worst|largest|biggest|smallest|most|least)\s"  # list titles
    r"|click|subscribe|follow|login|sign up"
    r"|view\s+(full\s+)?profile"
    r"|trending\s+now"
    , re.IGNORECASE
)


def _is_valid_industry_name(name: str) -> bool:
    """Reject garbage while allowing niche industry names like 'Biopolymer Manufacturers'."""
    if not name or len(name) < 2 or len(name) > 80:
        return False
    if _GARBAGE_PATTERNS.search(name):
        return False
    # Must contain at least one industry-ish word
    industry_signals = {
        # Business entity types
        "industry", "sector", "manufacturing", "manufacturers", "services",
        "producers", "suppliers", "providers", "companies", "firms", "OEM",
        "processors", "distributors", "operators", "developers", "exporters",
        "importers", "retailers", "wholesalers", "traders", "consultants",
        "startups", "enterprises", "conglomerate", "cooperatives", "MSMEs",
        "integrators", "assemblers", "fabricators", "contractors", "dealers",
        # Technology
        "technology", "tech", "software", "hardware", "SaaS", "IoT",
        "electronics", "semiconductor", "digital", "cyber", "cloud",
        "AI", "blockchain", "robotics", "automation", "computing",
        "biotech", "agritech", "fintech", "edtech", "healthtech",
        "cleantech", "proptech", "insuretech", "regtech", "legaltech",
        "wearable", "drone", "3D printing",
        # Materials & Chemicals
        "chemical", "polymer", "biopolymer", "plastic", "rubber",
        "ceramics", "glass", "metals", "steel", "cement", "alloy",
        "composite", "refractory", "adhesive", "coating", "paint",
        "petrochemical", "fertilizer", "pesticide",
        # Energy & Utilities
        "energy", "power", "solar", "wind", "oil", "gas", "refinery",
        "hydrogen", "battery", "storage", "nuclear", "coal", "EV charging",
        "grid", "utility", "discom",
        # Industry verticals
        "pharma", "healthcare", "medical", "diagnostic", "hospital",
        "finance", "banking", "bank", "banks", "insurance", "lending", "payment",
        "logistics", "freight", "shipping", "maritime", "aviation",
        "railway", "warehouse", "cold chain", "supply chain",
        "agriculture", "farming", "dairy", "fishery", "aquaculture",
        "horticulture", "seed", "crop", "plantation", "spice",
        "construction", "real estate", "infrastructure", "infra",
        "telecom", "media", "entertainment", "broadcasting",
        "education", "hospitality", "tourism", "hotel",
        "defence", "aerospace", "shipbuilding", "ammunition",
        "mining", "quarry", "extraction", "exploration",
        "textile", "garment", "apparel", "leather", "footwear",
        "food", "beverage", "sugar", "cotton", "jute",
        "packaging", "paper", "pulp", "printing",
        "recycling", "waste", "water treatment", "sanitation",
        "jewellery", "gems", "diamond",
        # Commerce
        "commerce", "retail", "FMCG", "D2C", "e-commerce",
        "wholesale", "marketplace", "quick commerce",
        # Misc sectors
        "space", "satellite", "nuclear", "carbon credit",
        "ESG", "consulting", "legal", "staffing", "HR",
        "advertising", "marketing", "event", "facility",
        "security", "surveillance", "fire safety",
    }
    name_lower = name.lower()
    if any(word.lower() in name_lower for word in industry_signals):
        return True
    # If none of the signals match, check against INDUSTRY_LIST as fallback
    from backend.config import validate_industry_name, get_active_country_name, get_active_country_code
    return validate_industry_name(name)


class ProductDiscoveryStep:
    """Analyze product description → identify target industries → build impacts_data for CompanyFinderStep."""

    name = "discovering_targets"
    progress_start = 0
    progress_end = 40

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        mock = context.get("_mock")
        report_text: str = context.get("report_text", "")

        if mock:
            on_progress("[MOCK] Loading pre-analyzed product targets...")
            impacts_data = mock.load("impacts") if mock.exists("impacts") else []
            trends_tree = mock.load("trends") if mock.exists("trends") else {"label": "Root", "children": []}

            num_industries = sum(
                len(imp.get("direct_industries", []))
                + len(imp.get("indirect_industries", []))
                for imp in impacts_data
            )
            on_progress(f"[MOCK] Identified {num_industries} target industries")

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
                "impacts_data": impacts_data,
                "impacts_enrichment": enrichments,
                "trends_tree": trends_tree,
                "num_trends": len(impacts_data),
                "articles_collected": 0,
                "_step_summary": f"[MOCK] Found {num_industries} target industries",
            }

        # ── Live mode: LLM identifies target industries ──
        settings = context.get("settings")
        if not settings or not settings.openai_api_key:
            on_progress("Warning: AI inference unavailable — using fallback industry targeting")
            return {
                **context,
                "impacts_data": _fallback_impacts(report_text),
                "trends_tree": {"label": "Product Analysis", "children": []},
                "num_trends": 1,
                "articles_collected": 0,
                "_step_summary": "Fallback: basic industry targeting (no API key)",
            }

        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)

        on_progress("Analyzing product description to identify target industries...")

        try:
            from backend.config import INDUSTRY_LIST
            resp = client.chat.completions.create(
                model=settings.model_product,
                messages=[{
                    "role": "user",
                    "content": f"""Analyze this product/service description and identify industries and company types that would need it.

Product/Service:
{report_text[:3000]}

Here are common industry categories for reference (you may use these OR more specific/niche names):
{json.dumps(INDUSTRY_LIST)}

Return JSON with this exact structure:
{{
  "product_summary": "1-sentence summary of the product",
  "target_industries": [
    {{
      "name": "industry or sector name (be specific, e.g. 'Biopolymer Manufacturers' not just 'Chemicals')",
      "reasoning": "why this industry needs the product (1 sentence)",
      "priority": "high|medium|low"
    }}
  ]
}}

List 5-20 target industries. Each name must be a real industry, sector, or company type — not a person, article title, or social media post.""",
                }],
                response_format={"type": "json_object"},
                temperature=0.3,
                max_tokens=1000,
            )
            data = json.loads(resp.choices[0].message.content)

            # Validate: reject garbage (not real industry names)
            raw_industries = data.get("target_industries", [])
            validated = []
            rejected = []
            for t in raw_industries:
                name = (t.get("name") or "").strip()
                if _is_valid_industry_name(name):
                    validated.append(t)
                else:
                    rejected.append(name)
            if rejected:
                logger.warning("product_first: rejected %d invalid industry names: %s",
                               len(rejected), rejected[:5])
            data["target_industries"] = validated
        except Exception as e:
            logger.warning(f"Product analysis failed: {e}")
            return {
                **context,
                "impacts_data": _fallback_impacts(report_text),
                "trends_tree": {"label": "Product Analysis", "children": []},
                "num_trends": 1,
                "articles_collected": 0,
                "_step_summary": "Fallback: basic industry targeting (LLM error)",
            }

        product_summary = data.get("product_summary", "Product intelligence")
        target_industries = data.get("target_industries", [])

        on_progress(f"Identified {len(target_industries)} target industries for product")

        # Pain-signal search: find companies discussing problems this product solves
        pain_companies: list[dict] = []
        try:
            pain_resp = client.chat.completions.create(
                model=settings.model_product,
                response_format={"type": "json_object"},
                messages=[{
                    "role": "user",
                    "content": f"""From this product description, extract 3-5 specific problem terms that companies would discuss when they need this product.
Return specific problem terms, NOT generic business buzzwords like efficiency/optimization.

Product: {report_text[:1500]}

Return JSON: {{"pain_keywords": ["keyword1", "keyword2", ...]}}""",
                }],
                temperature=0.3,
                max_tokens=200,
            )
            pain_keywords = json.loads(pain_resp.choices[0].message.content).get("pain_keywords", [])

            if pain_keywords:
                from backend.cache import cached_tavily, TTL_COMPANY
                on_progress(f"Searching for companies with pain signals: {pain_keywords[:3]}")
                for kw in pain_keywords[:5]:
                    from backend.config import get_settings as _gs
                    _cn = get_active_country_name()
                    results = cached_tavily(
                        f'{_cn} companies "{kw}" nutraceutical industry',
                        ttl=TTL_COMPANY,
                        max_results=5,
                        topic="general",
                    )
                    for r in results:
                        score = r.get("score", r.get("_score", 0))
                        if score < 0.5:
                            continue
                        title = (r.get("title") or "").strip()
                        # Strip separators to get clean company name
                        for sep in [" | ", " - ", " – "]:
                            if sep in title:
                                title = title.split(sep)[0].strip()
                        words = title.split()
                        # Skip generic headlines — company names are short, don't start with articles/verbs
                        junk_starts = {"top", "best", "list", "how", "what", "why", "the", "a",
                                       "these", "this", "here", "new", "india", "indian"}
                        if (not title or len(title) > 55 or len(words) > 7
                                or (words and words[0].lower() in junk_starts)):
                            continue
                        pain_companies.append({
                            "name": title,
                            "reasoning": f"Pain signal: {kw}",
                            "priority": "high",
                        })
        except Exception as e:
            logger.warning(f"Pain-signal search failed: {e}")

        # Build impacts_data in the format CompanyFinderStep + LeadGeneratorStep expect
        direct = [{"name": t["name"], "reasoning": t["reasoning"]}
                  for t in target_industries if t.get("priority") == "high"]
        # Merge pain-signal companies into direct (highest priority)
        seen_names = {d["name"].lower() for d in direct}
        for pc in pain_companies:
            if pc["name"].lower() not in seen_names:
                direct.append({"name": pc["name"], "reasoning": pc["reasoning"]})
                seen_names.add(pc["name"].lower())
        indirect = [{"name": t["name"], "reasoning": t["reasoning"]}
                    for t in target_industries if t.get("priority") == "medium"]

        impacts_data = [{
            "trend_label": f"Product Fit: {product_summary[:80]}",
            "trend_description": product_summary,
            "direct_industries": direct or [{"name": t["name"], "reasoning": t["reasoning"]} for t in target_industries[:8]],
            "indirect_industries": indirect or [{"name": t["name"], "reasoning": t["reasoning"]} for t in target_industries[8:]],
        }]

        # Build trends_tree for trend_transformer
        # No fake silhouette — this mode did not run clustering
        trends_tree = {
            "label": "Product Analysis",
            "description": product_summary,
            "children": [{
                "label": f"Product Fit: {product_summary[:80]}",
                "description": product_summary,
                "summary": report_text[:300],
                "size": len(target_industries),
                # silhouette intentionally omitted — no clustering was performed
                "trend_type": "product_intelligence",
                "children": [],
            }],
        }

        # Enrich for sales intelligence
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
            "impacts_data": impacts_data,
            "impacts_enrichment": enrichments,
            "trends_tree": trends_tree,
            "num_trends": 1,
            "articles_collected": 0,
            "_step_summary": f"Identified {len(target_industries)} target industries",
        }


def _fallback_impacts(report_text: str) -> list[dict]:
    """Minimal fallback when no LLM is available."""
    return [{
        "trend_label": "Product Intelligence",
        "trend_description": report_text[:300] if report_text else "Product analysis",
        "direct_industries": [
            {"name": "IT Services", "reasoning": "Broad technology buyers"},
            {"name": "Financial Services", "reasoning": "High-value enterprise buyers"},
            {"name": "Manufacturing", "reasoning": "Process optimization buyers"},
        ],
        "indirect_industries": [],
        "indirect_second_order": [],
    }]
