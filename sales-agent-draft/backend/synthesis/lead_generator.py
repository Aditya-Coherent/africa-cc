"""Bridge: Pipeline output → LeadRecord objects for the frontend.

Transforms trends + industry_impacts + companies into leads.
Also converts trends_tree.json → TrendData dicts for the frontend.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Callable

logger = logging.getLogger(__name__)


# ── Trend transformation (merged from trend_transformer.py) ──

def transform_trends_for_frontend(
    tree: dict | None,
    impacts: list[dict],
) -> list[dict]:
    """Convert trends_tree.json nodes into frontend TrendResponse dicts."""
    if not tree:
        return []

    impact_lookup: dict[str, dict] = {}
    for imp in (impacts or []):
        label = imp.get("trend_label", imp.get("label", ""))
        if label:
            impact_lookup[label] = imp

    trends: list[dict] = []
    for child in tree.get("children", []):
        _walk_tree(child, impacts=impact_lookup, out=trends, depth=1)
    return trends


def _walk_tree(
    node: dict,
    impacts: dict[str, dict],
    out: list[dict],
    depth: int,
):
    """Recursively walk the tree, converting each node to a TrendResponse dict."""
    label = node.get("label", "")
    if not label or label.lower() in ("root", "all articles"):
        for child in node.get("children", []):
            _walk_tree(child, impacts, out, depth)
        return

    if depth <= 1:
        trend_level = "major"
    elif depth == 2:
        trend_level = "sub"
    else:
        trend_level = "minor"

    silhouette = node.get("silhouette")  # None if not from clustering
    article_count = node.get("size", node.get("article_count", 0))
    has_clustering = silhouette is not None
    severity = _compute_severity(silhouette, article_count, has_clustering)

    imp = impacts.get(label, {})
    direct = _extract_industry_names(imp.get("direct_industries", imp.get("verified_direct", [])))
    indirect = _extract_industry_names(imp.get("indirect_industries", imp.get("verified_indirect", [])))

    sample_titles = node.get("sample_titles", [])
    top_terms = node.get("top_terms", [])
    description = node.get("description", node.get("summary", ""))

    trend_id = hashlib.md5(label.encode()).hexdigest()[:12]

    trend = {
        "id": trend_id,
        "title": label,
        "summary": description or f"Trend with {article_count} related articles",
        "severity": severity,
        "severity_source": "clustering" if has_clustering else "heuristic",
        "trend_type": node.get("trend_type", node.get("type", "")),
        "industries": direct + indirect,
        "keywords": top_terms[:10] if top_terms else [],
        "trend_score": silhouette if has_clustering else None,
        "article_count": article_count,
        "trend_level": trend_level,
        "event_5w1h": node.get("event_5w1h", {}),
        "causal_chain": node.get("causal_chain", []),
        "buying_intent": node.get("buying_intent", {}),
        "affected_companies": node.get("affected_companies", []),
        "actionable_insight": node.get("actionable_insight", description),
        "article_snippets": sample_titles[:5],
        "source_links": node.get("source_links", []),
        "direct_impact": direct,
        "indirect_impact": indirect,
        "midsize_pain_points": node.get("midsize_pain_points", []),
        "target_roles": node.get("target_roles", []),
        "pitch_angle": node.get("pitch_angle", ""),
        "evidence_citations": node.get("evidence_citations", []),
        "who_needs_help": node.get("who_needs_help", ""),
    }

    out.append(trend)

    for child in node.get("children", []):
        _walk_tree(child, impacts, out, depth + 1)


def _compute_severity(silhouette: float | None, article_count: int, has_clustering: bool) -> str:
    """Compute severity from real signals only. No fabricated scores."""
    if has_clustering and silhouette is not None:
        # Clustering-based: silhouette is the primary signal, article count secondary
        if silhouette >= 0.3 and article_count >= 10:
            return "high"
        if silhouette >= 0.2 and article_count >= 5:
            return "medium"
        if silhouette >= 0.1:
            return "low"
        return "negligible"
    else:
        # Non-clustering modes (company_first, product_first): use article count only
        if article_count >= 30:
            return "high"
        if article_count >= 15:
            return "medium"
        if article_count >= 5:
            return "low"
        return "unscored"


def compute_lead_confidence(
    hop: int,
    silhouette: float | None,
    has_email: bool,
    email_verified: bool,
    email_confidence_raw: int,
    description_len: int,
    news_count: int,
    has_causal_chain: bool,
) -> float:
    """Dynamic lead confidence from real pipeline signals.

    Returns a score between 0.05 and 0.95.
    Each factor contributes based on what data actually exists.
    """
    # Base: hop distance (the only structural signal)
    hop_base = {1: 0.35, 2: 0.22, 3: 0.12}.get(hop, 0.08)

    # Clustering quality: silhouette score from actual KMeans (0 to 0.20)
    sil_factor = 0.0
    if silhouette is not None and silhouette > 0:
        sil_factor = min(0.20, silhouette * 0.5)  # sil=0.4 → 0.20 max

    # Contact reachability (0 to 0.15)
    contact_factor = 0.0
    if has_email:
        contact_factor = 0.08
        if email_verified:
            contact_factor = 0.15
        elif email_confidence_raw >= 80:
            contact_factor = 0.12

    # Intel depth (0 to 0.10)
    intel_factor = 0.0
    if description_len > 200:
        intel_factor += 0.04
    elif description_len > 50:
        intel_factor += 0.02
    if news_count >= 3:
        intel_factor += 0.04
    elif news_count >= 1:
        intel_factor += 0.02

    # Causal chain presence (0 to 0.05)
    chain_factor = 0.05 if has_causal_chain else 0.0

    total = hop_base + sil_factor + contact_factor + intel_factor + chain_factor
    return round(min(0.95, max(0.05, total)), 2)


def _extract_industry_names(industries: list) -> list[str]:
    names = []
    for ind in industries:
        if isinstance(ind, dict):
            names.append(ind.get("name", ""))
        elif isinstance(ind, str):
            names.append(ind)
    return [n for n in names if n]


# ── Lead generation ──


def generate_leads_from_pipeline(
    trends_tree: dict | None,
    impacts: list[dict],
    companies_data: dict | None,
    run_id: str,
    enrichments: dict[str, dict] | None = None,
    user_profile: dict | None = None,
) -> list[dict]:
    """Transform pipeline outputs into frontend-compatible lead dicts.

    Args:
        trends_tree: The trends_tree.json root node
        impacts: The industry_impacts.json list
        companies_data: The companies.json output from find_companies
        run_id: Pipeline run identifier
        user_profile: User profile for min_lead_score filtering and contact_hierarchy

    Returns:
        List of lead dicts matching the LeadRecord schema
    """
    leads: list[dict] = []

    if not impacts:
        logger.warning("No industry impacts to generate leads from")
        return leads

    enrichments = enrichments or {}
    user_profile = user_profile or {}

    # Build a lookup: industry_name -> list of {company_name, decision_makers}
    # Uses fuzzy matching: "Pharmaceutical Companies" matches "Pharma & Healthcare"
    company_lookup: dict[str, list[dict]] = {}
    _raw_industry_keys: list[str] = []
    if companies_data and "industries" in companies_data:
        for ind_block in companies_data["industries"]:
            industry = ind_block.get("industry", "")
            companies_list = ind_block.get("companies", [])
            company_lookup[industry.lower()] = companies_list
            _raw_industry_keys.append(industry.lower())
    else:
        logger.warning("No companies_data or missing 'industries' key: %s",
                       type(companies_data).__name__ if companies_data else "None")

    # Single tree walk → label → (description, silhouette)
    trend_descriptions: dict[str, str] = {}
    trend_silhouettes: dict[str, float | None] = {}
    if trends_tree:
        _collect_trend_descriptions(trends_tree, trend_descriptions, trend_silhouettes)

    for impact in impacts:
        trend_label = impact.get("trend_label", impact.get("label", ""))
        trend_desc = impact.get("trend_description", impact.get("description", ""))
        if not trend_desc:
            trend_desc = trend_descriptions.get(trend_label, "")

        # Get enrichment for this trend (from impact_mapper or inline)
        enrichment = enrichments.get(trend_label, impact.get("enrichment", {}))
        trend_sil = trend_silhouettes.get(trend_label)

        # (key, fallback_key, hop, lead_type)
        _IND_BUCKETS = (
            ("direct_industries",   "verified_direct",   1, "opportunity"),
            ("indirect_industries", "verified_indirect", 2, "risk"),
        )
        for key, fallback, hop, lead_type in _IND_BUCKETS:
            for ind in impact.get(key, impact.get(fallback, [])):
                ind_name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
                ind_reasoning = ind.get("reasoning", "") if isinstance(ind, dict) else ""
                _create_leads_for_industry(
                    leads=leads,
                    run_id=run_id,
                    trend_title=trend_label,
                    trend_desc=trend_desc,
                    industry_name=ind_name,
                    industry_reasoning=ind_reasoning,
                    company_lookup=company_lookup,
                    hop=hop,
                    lead_type=lead_type,
                    trend_silhouette=trend_sil,
                    enrichment=enrichment,
                )

    # Filter by min_lead_score from profile
    min_score = user_profile.get("min_lead_score", 0.0)
    if min_score and min_score > 0:
        before = len(leads)
        leads = [l for l in leads if l.get("confidence", 0) >= min_score]
        if before != len(leads):
            logger.info(f"min_lead_score filter ({min_score}): {before} → {len(leads)} leads")

    # Sort contacts by contact_hierarchy preference
    contact_hierarchy = user_profile.get("contact_hierarchy", [])
    if contact_hierarchy:
        _apply_contact_hierarchy(leads, contact_hierarchy)

    logger.info(f"Generated {len(leads)} leads from {len(impacts)} impact sets")
    return leads


def _create_leads_for_industry(
    leads: list[dict],
    run_id: str,
    trend_title: str,
    trend_desc: str,
    industry_name: str,
    industry_reasoning: str,
    company_lookup: dict[str, list[dict]],
    hop: int,
    lead_type: str,
    trend_silhouette: float | None = None,
    enrichment: dict | None = None,
):
    """Create lead records for each company found in the industry."""
    enrichment = enrichment or {}

    # Derive enriched pain point — exact match only, then case-insensitive exact
    pain_points_map = enrichment.get("pain_points", {})
    industry_pains = pain_points_map.get(industry_name, [])
    if not industry_pains and pain_points_map:
        lower_name = industry_name.lower()
        for key, pains in pain_points_map.items():
            if key.lower() == lower_name:
                industry_pains = pains
                break
        # No fallback to random industry — if no match, leave empty
        if not industry_pains:
            logger.debug("No exact pain point match for industry %r, leaving empty", industry_name)
    enriched_pain = "; ".join(industry_pains[:2]) if industry_pains else ""

    # Derive service pitch — use all matching products, not just first
    service_match = enrichment.get("service_match", {})
    enriched_pitch = ""
    if service_match:
        pitches = [f"{product}: {how}" for product, how in service_match.items()]
        enriched_pitch = " | ".join(pitches[:3])  # up to 3 product matches

    # Find companies for this industry — fuzzy match if exact fails
    industry_companies = company_lookup.get(industry_name.lower(), [])

    if not industry_companies:
        # Fuzzy: check if any company_lookup key contains or is contained by industry_name
        ind_lower = industry_name.lower()
        # Strip common suffixes for broader matching
        ind_core = ind_lower
        for suffix in [" companies", " firms", " providers", " platforms",
                       " manufacturers", " startups", " organizations", " services"]:
            if ind_core.endswith(suffix):
                ind_core = ind_core[:-len(suffix)].strip()
                break

        for key in company_lookup:
            # Match if core is contained in key or key is contained in core
            if (ind_core in key or key in ind_core
                    or ind_core.split()[0] in key  # "pharmaceutical" in "pharma & healthcare"
                    or key.split()[0] in ind_core   # "pharma" in "pharmaceutical"
                    or (len(ind_core) > 4 and key.startswith(ind_core[:4]))):  # "phar" prefix
                industry_companies = company_lookup[key]
                break

    if not industry_companies:
        # Still no match — skip. Don't create leads with industry names as company names.
        return

    for comp in industry_companies:
        company_name = comp.get("company_name", "")
        decision_makers = comp.get("decision_makers", [])

        # Primary contact from first decision maker
        contact_name = ""
        contact_role = ""
        if decision_makers:
            dm = decision_makers[0]
            contact_name = dm.get("name", "")
            contact_role = dm.get("title", dm.get("role", ""))

        first_dm = decision_makers[0] if decision_makers else {}

        # Dynamic confidence from real signals
        # Use mentions count from Google News discovery as proxy for news_count
        mentions = comp.get("mentions", 0)
        confidence = compute_lead_confidence(
            hop=hop,
            silhouette=trend_silhouette,
            has_email=bool(first_dm.get("email")),
            email_verified=first_dm.get("verified", False),
            email_confidence_raw=first_dm.get("email_confidence", 0),
            description_len=len(comp.get("description", "")),
            news_count=mentions if mentions else len(comp.get("company_news", [])),
            has_causal_chain=bool(enrichment.get("causal_chain")),
        )

        lead = _build_lead(
            run_id=run_id,
            company_name=company_name,
            company_domain=comp.get("domain", ""),
            company_website=comp.get("website", ""),
            company_city=comp.get("company_city", ""),
            company_state=comp.get("company_state", ""),
            company_size_band=comp.get("employee_count", ""),
            company_description=comp.get("description", ""),
            company_news=comp.get("company_news", []),
            trend_title=trend_title,
            trigger_event=trend_desc,
            reason_relevant=industry_reasoning,
            pain_point=enriched_pain or _derive_pain_point(industry_name, trend_title, industry_reasoning, lead_type),
            hop=hop,
            lead_type=lead_type,
            confidence=confidence,
            contact_name=contact_name,
            contact_role=contact_role,
            contact_email=first_dm.get("email", ""),
            contact_linkedin=first_dm.get("linkedin_url", first_dm.get("source_url", "")),
            email_confidence=first_dm.get("email_confidence", 0),
            email_subject=first_dm.get("outreach_subject", ""),
            email_body=first_dm.get("outreach_body", ""),
            service_pitch=enriched_pitch or comp.get("service_pitch", ""),
            opening_line=first_dm.get("opening_line", ""),
            enrichment=enrichment,
        )

        # Add all contacts as people array; surface the top contact's tone for the email engine
        if decision_makers:
            lead["_people"] = _build_people(decision_makers)
            lead["_outreach_tone"] = lead["_people"][0].get("outreach_tone", "consultative")

        leads.append(lead)


def _infer_seniority(hunter_seniority: str, title: str, index: int) -> str:
    """Derive seniority tier from Hunter seniority field + title keywords."""
    hs = hunter_seniority.lower()
    tl = title.lower()
    if hs in ("executive", "senior") or any(k in tl for k in ("chief", "ceo", "cto", "cfo", "coo", "vp", "president", "director", "head")):
        return "decision_maker"
    if hs == "management" or any(k in tl for k in ("manager", "lead", "sr.", "senior", "principal")):
        return "influencer"
    if index == 0:
        return "decision_maker"
    return "gatekeeper" if index > 2 else "influencer"


def _infer_outreach_tone(hunter_seniority: str, title: str) -> str:
    """Derive outreach tone from seniority — executives get strategic, mid-level consultative, others professional."""
    tier = _infer_seniority(hunter_seniority, title, 1)
    if tier == "decision_maker":
        return "executive"
    if tier == "influencer":
        return "consultative"
    return "professional"


def _compute_reach_score(dm: dict, index: int) -> int:
    """Reach score based on actual contact data quality, not list position.

    Components: email availability (40), email verification status (30),
    seniority relevance (30). Position in list is NOT a signal.
    """
    score = 0
    # Email availability: binary — you either have it or you don't
    email = dm.get("email", "")
    if email:
        score += 40
        # Verification: use the actual API verification flag
        if dm.get("verified", False):
            score += 30
        else:
            # Scale by actual email_confidence from the API (not hardcoded)
            raw_conf = min(dm.get("email_confidence", 0), 100)
            score += int(raw_conf * 0.3)  # 0-30 range
    # Seniority: based on actual title, not list position
    tier = _infer_seniority(dm.get("seniority", ""), dm.get("title", dm.get("role", "")), index)
    if tier == "decision_maker":
        score += 30
    elif tier == "influencer":
        score += 20
    else:
        score += 10
    return min(100, score)


def _apply_contact_hierarchy(leads: list[dict], hierarchy: list[dict]) -> None:
    """Re-sort each lead's _people by matching roles against contact_hierarchy preference.

    hierarchy format: [{"event_type": "opportunity", "role_priority": ["CTO", "VP Engineering", ...]}, ...]
    """
    # Build event_type → priority list lookup
    priority_map: dict[str, list[str]] = {}
    for h in hierarchy:
        et = h.get("event_type", "")
        roles = h.get("role_priority", [])
        if et and roles:
            priority_map[et] = [r.lower() for r in roles]

    for lead in leads:
        people = lead.get("_people", [])
        if not people or len(people) < 2:
            continue
        lead_type = lead.get("lead_type", "opportunity")
        prio = priority_map.get(lead_type, priority_map.get("default", []))
        if not prio:
            continue

        def sort_key(p: dict) -> int:
            role = (p.get("role") or "").lower()
            for i, pref in enumerate(prio):
                if pref in role or role in pref:
                    return i
            return 999

        lead["_people"] = sorted(people, key=sort_key)
        # Update primary contact from re-sorted list
        best = lead["_people"][0]
        lead["contact_name"] = best.get("person_name", lead.get("contact_name", ""))
        lead["contact_role"] = best.get("role", lead.get("contact_role", ""))
        lead["contact_email"] = best.get("email", lead.get("contact_email", ""))


def _derive_pain_point(
    industry_name: str,
    trend_title: str,
    reasoning: str,
    lead_type: str,
) -> str:
    """Generate a meaningful pain point from available context instead of a template string."""
    # If we have reasoning from the impact analysis, use it directly
    if reasoning and len(reasoning) > 20:
        return reasoning[:300]

    # Build type-specific pain points
    type_frames = {
        "opportunity": f"{industry_name} companies face new competitive pressure from {trend_title}",
        "risk": f"{industry_name} faces disruption risk as {trend_title} reshapes market dynamics",
        "intelligence": f"{industry_name} may see second-order effects from {trend_title}",
        "pain": f"{industry_name} is directly impacted by {trend_title}",
    }
    return type_frames.get(lead_type, f"{industry_name} is affected by {trend_title}")


# String fields on a lead with empty-string defaults — flow straight from kwargs.
_LEAD_STR_DEFAULTS = (
    "company_name", "company_state", "company_city", "company_size_band",
    "company_website", "company_domain", "company_description", "trend_title",
    "reason_relevant", "contact_name", "contact_role", "contact_email",
    "contact_linkedin", "email_subject", "email_body", "trigger_event",
    "pain_point", "service_pitch", "opening_line",
)


def _build_lead(run_id: str, enrichment: dict | None = None, **kw) -> dict:
    """Construct a lead dict. Callers pass any subset of `_LEAD_STR_DEFAULTS`
    plus the typed fields below as keyword args; everything else defaults sensibly.
    """
    enrichment = enrichment or {}
    lead = {f: kw.get(f, "") for f in _LEAD_STR_DEFAULTS}
    lead.update(
        run_id=run_id,
        company_cin="",
        hop=kw.get("hop", 1),
        lead_type=kw.get("lead_type", "opportunity"),
        confidence=kw.get("confidence", 0.5),
        email_confidence=kw.get("email_confidence", 0),
        company_news=kw.get("company_news") or [],
        event_type=enrichment.get("trigger_type", ""),
        target_roles=enrichment.get("target_roles", []),
        causal_chain=enrichment.get("causal_chain", []),
        trigger_type=enrichment.get("trigger_type", ""),
        buying_signals=enrichment.get("buying_signals", ""),
        _enrichment_json=json.dumps(enrichment)[:5000] if enrichment else None,
        _people=[],  # Will be saved to lead_contacts table
    )
    return lead


def _build_people(decision_makers: list[dict]) -> list[dict]:
    """Convert raw decision_maker dicts into the `_people` shape persisted by the API."""
    return [
        {
            "person_name": dm.get("name", ""),
            "role": dm.get("title", dm.get("role", "")),
            "seniority_tier": _infer_seniority(dm.get("seniority", ""), dm.get("title", dm.get("role", "")), i),
            "linkedin_url": dm.get("linkedin_url", dm.get("source_url", "")),
            "twitter": dm.get("twitter", ""),
            "phone_number": dm.get("phone_number", ""),
            "email": dm.get("email", ""),
            "email_confidence": dm.get("email_confidence", 0),
            "verified": dm.get("verified", False),
            "reach_score": _compute_reach_score(dm, i),
            "outreach_tone": _infer_outreach_tone(dm.get("seniority", ""), dm.get("title", dm.get("role", ""))),
            "outreach_subject": dm.get("outreach_subject", ""),
            "outreach_body": dm.get("outreach_body", ""),
        }
        for i, dm in enumerate(decision_makers)
    ]


def _collect_trend_descriptions(
    node: dict,
    descriptions: dict[str, str],
    silhouettes: dict[str, float | None] | None = None,
):
    """Walk the trend tree once, collecting label → description (and optionally → silhouette)."""
    label = node.get("label", "")
    if label:
        descriptions[label] = node.get("description", node.get("summary", ""))
        if silhouettes is not None:
            silhouettes[label] = node.get("silhouette")  # None if not from clustering
    for child in node.get("children", []):
        _collect_trend_descriptions(child, descriptions, silhouettes)


# ── Company-first lead builder (consumes enrich_single_company output) ──

def _norm_signal(s) -> dict:
    """Normalize a hot_signal entry (string or dict) into a {event, category} dict."""
    if isinstance(s, str):
        return {"event": s, "category": "", "headline": s}
    if isinstance(s, dict):
        return {
            "event": s.get("event") or s.get("headline") or s.get("title") or "",
            "category": s.get("category", ""),
            "headline": s.get("headline") or s.get("title") or s.get("event") or "",
        }
    return {"event": "", "category": "", "headline": ""}


def _person_role(p: dict) -> str:
    """key_people entries can use 'role' or 'title' depending on source."""
    return p.get("role") or p.get("title") or ""


def build_leads_from_enrichments(
    enrichments: list[dict],
    companies: list[str],
    focus_areas: list[str] | None = None,
    user_profile: dict | None = None,
    run_id: str = "",
    profile_id: str = "",
    on_progress: Callable[[str], None] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Convert enrich_single_company() outputs into (lead_dicts, trend_dicts).

    Replaces the legacy run_company_first lead-builder. Works with whatever
    enrichment shape enrich_single_company produces — with or without
    include_brief=True stashed report_markdown / sources_data.

    Skipped enrichments (target-industry mismatch) are filtered out.
    Companies with zero signal (no news, no people, no summary) are dropped
    with a progress warning.
    """
    focus_areas = focus_areas or []
    user_profile = user_profile or {}
    product_catalog = {"products": user_profile.get("own_products", [])}

    lead_dicts: list[dict] = []
    kept_enrichments: list[dict] = []

    for e in enrichments:
        if not e or e.get("skip"):
            continue
        company = e.get("company_name", "")
        if not company:
            continue

        # Normalise signals + headlines
        signals = [_norm_signal(s) for s in (e.get("hot_signals") or [])]
        news_headlines = e.get("news_headlines") or []
        headlines_str = [h.get("title", "") if isinstance(h, dict) else str(h)
                          for h in news_headlines]

        # Sufficient-data gate: keep if ANY of news, signals, or company_summary exist
        if not signals and not news_headlines and not e.get("company_summary"):
            if on_progress:
                on_progress(f"  ! {company}: no signal found - skipping")
            continue

        kept_enrichments.append(e)

        # Focus-area bias for signal ordering
        focus_signals = [s for s in signals
                         if any(fa.lower() in (s["event"] + s["category"]).lower() for fa in focus_areas)]
        top_signals = focus_signals if focus_signals else signals

        # most_recent_event is the freshest trigger — prefer it over hot_signals
        trigger_event = e.get("most_recent_event") or "; ".join(s["event"][:80] for s in top_signals[:5])
        pain_points = e.get("pain_points") or []
        pain_text = "; ".join(pain_points)

        # ── Product matching via the pitch synthesizer ──
        # Calls one LLM that ranks every product in the user's catalog against
        # this company. Returns the primary pick + alternative ranking + a
        # tightness confidence (high/medium/low) for the UI badge.
        # Falls back gracefully if profile has no products or LLM fails.
        matched_product = None
        service_pitch = ""
        match_reason_text = ""
        match_confidence = ""
        alternative_matches: list[dict] = []
        if profile_id:
            try:
                from backend.synthesis.pitch_synthesizer import synthesize_pitch
                from backend.cost.meter import cost_context
                people_list_for_match = e.get("key_people") or []
                first_role_for_match = _person_role(people_list_for_match[0]) if people_list_for_match else ""
                synth_lead = {
                    "company_name": company,
                    "industry": e.get("industry", ""),
                    "company_description": e.get("company_summary", ""),
                    "company_summary": e.get("company_summary", ""),
                    "revenue": e.get("revenue", ""),
                    "headquarters": e.get("headquarters", ""),
                    "trigger_event": trigger_event,
                    "most_recent_event": e.get("most_recent_event", ""),
                    "hot_signals": [s["event"] for s in signals],
                    "pain_point": pain_text,
                    "contact_role": first_role_for_match,
                }
                # Tag the synthesizer's LLM cost with this run + company so it
                # lands in cost_log alongside the enrichment costs.
                with cost_context(run_id=run_id, company_name=company):
                    pitch = synthesize_pitch(synth_lead, profile_id=profile_id)
                if pitch.primary:
                    matched_product = {
                        "id": pitch.primary.product_id,
                        "name": pitch.primary.product_name,
                    }
                    service_pitch = pitch.primary.pitch_angle
                    match_reason_text = pitch.primary.match_reason
                    match_confidence = pitch.primary.confidence
                    alternative_matches = [m.to_dict() for m in pitch.matches[1:]]
                    if on_progress:
                        on_progress(
                            f"  pitch: [{match_confidence}] {pitch.primary.product_name} "
                            f"({pitch.source}, Rs {pitch.cost_inr:.3f})"
                        )
            except Exception as ex:
                logger.warning("synthesize_pitch failed for %s: %s", company, ex)

        # Confidence — data-richness heuristic (parity with legacy builder)
        conf = 0.40
        news_count = e.get("news_count", len(news_headlines))
        if news_count > 100:
            conf += 0.15
        elif news_count > 20:
            conf += 0.10
        arts = e.get("articles_extracted", 0)
        if arts > 5:
            conf += 0.10
        elif arts > 0:
            conf += 0.05
        if len(signals) > 10:
            conf += 0.10
        readiness = (e.get("buying_readiness") or "").lower()
        if readiness == "high":
            conf += 0.15
        elif readiness == "medium":
            conf += 0.08

        # Multiply by the synthesizer's tightness signal so weak product fits
        # get downranked even if the company has rich enrichment data.
        match_multiplier = {"high": 1.00, "medium": 0.85, "low": 0.65}.get(match_confidence, 1.0)
        conf *= match_multiplier

        # Rich description
        description_parts = []
        if e.get("company_summary"):
            description_parts.append(e["company_summary"])
        if e.get("revenue"):
            description_parts.append(f"Scale: {e['revenue']}")
        if e.get("headquarters"):
            description_parts.append(f"HQ: {e['headquarters']}")
        rich_description = e.get("company_summary", "") or " | ".join(description_parts)

        # _enrichment_json — used by the email modal / email_brain to reuse
        # deep-research data without re-running anything
        people_list = e.get("key_people") or []
        enrichment_payload = {
            "ceo_name": e.get("ceo_name", ""),
            "revenue": e.get("revenue", ""),
            "employee_count": e.get("employee_count", ""),
            "headquarters": e.get("headquarters", ""),
            "founded": e.get("founded", ""),
            "industry": e.get("industry", ""),
            "key_products": e.get("key_products", []),
            "company_summary": e.get("company_summary", ""),
            "buying_readiness": e.get("buying_readiness", ""),
            "buying_readiness_reason": e.get("buying_readiness_reason", ""),
            "pain_points": pain_points,
            "hot_signals": [s["event"] for s in signals],
            "most_recent_event": e.get("most_recent_event", ""),
            "most_recent_event_date": e.get("most_recent_event_date", ""),
            "key_people": [{"name": p.get("name", ""), "role": _person_role(p)} for p in people_list],
            "news_headlines": news_headlines[:10],
            "additional_info": e.get("additional_info", {}),
            # Pitch synthesizer output (primary + alternatives + tightness signal)
            "matched_product": matched_product,
            "match_reason": match_reason_text,
            "match_confidence": match_confidence,
            "alternative_matches": alternative_matches,
            # Optional (only present when include_brief=True was used)
            "report_markdown": e.get("_report_markdown", ""),
            "ticker": e.get("ticker", ""),
        }

        first_person = people_list[0] if people_list else {}
        lead_dicts.append({
            "run_id": run_id,
            "company_name": company,
            "company_domain": e.get("domain", ""),
            "company_description": rich_description,
            "company_news": [{"title": t} for t in headlines_str],
            "hop": 1,
            "lead_type": "opportunity",
            "trend_title": f"Company Intelligence: {company}",
            "trigger_event": trigger_event,
            "reason_relevant": e.get("company_summary", ""),
            "pain_point": pain_text,
            "service_pitch": service_pitch,
            "_matched_product": matched_product,
            "match_reason": match_reason_text,
            "match_confidence": match_confidence,  # high|medium|low for UI badge
            "alternative_matches": alternative_matches,
            "opening_line": "",
            "confidence": min(0.95, conf),
            "contact_name": first_person.get("name", ""),
            "contact_role": _person_role(first_person),
            "contact_email": "",
            "contact_linkedin": "",
            "email_confidence": 0,
            "email_subject": "",
            "email_body": "",
            "event_type": top_signals[0]["category"] if top_signals else "",
            "buying_signals": e.get("buying_readiness", ""),
            "target_roles": [f"{p.get('name', '')} - {_person_role(p)}" for p in people_list[:5]],
            "causal_chain": [s["event"] for s in signals],
            "_enrichment_json": json.dumps(enrichment_payload, ensure_ascii=False, default=str),
            "_people": [
                {
                    "person_name": p.get("name", ""),
                    "role": _person_role(p),
                    "seniority_tier": "decision_maker" if any(
                        t in _person_role(p).lower()
                        for t in ["ceo", "cfo", "cto", "coo", "md", "director", "vp", "head", "president", "founder"]
                    ) else "influencer",
                    "linkedin_url": "",
                    "email": "",
                    "email_confidence": 0,
                    "verified": False,
                    "has_email": False,
                    "apollo_id": "",
                    "reach_score": 0,
                    "outreach_tone": "executive" if any(
                        t in _person_role(p).lower() for t in ["chief", "director", "president", "founder"]
                    ) else "consultative",
                    "outreach_subject": "",
                    "outreach_body": "",
                    "_context": "",
                    "_signal_type": "",
                }
                for p in people_list
            ],
            "_signals": signals,
        })

    # trend_dicts — one entry per kept enrichment (legacy parity)
    trend_dicts = [{
        "id": f"company_{i}",
        "title": f"Company Intelligence: {e['company_name']}",
        "summary": e.get("company_summary", ""),
        "severity": "high" if (e.get("buying_readiness") or "").lower() == "high" else "medium",
        "trend_type": "company_intelligence",
        "industries": [e["industry"]] if e.get("industry") else [],
        "keywords": e["company_name"].lower().split()[:3],
        "trend_score": None,
        "trend_level": "major",
        "article_count": e.get("news_count", 0),
        "direct_impact": [],
        "indirect_impact": [],
    } for i, e in enumerate(kept_enrichments)]

    if on_progress:
        on_progress(f"Company intelligence complete: {len(lead_dicts)} leads from {len(companies)} companies")

    return lead_dicts, trend_dicts


class LeadGeneratorStep:
    name = "generating_leads"
    progress_start = 94
    progress_end = 100

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        impacts_data = context.get("impacts_data", [])
        trends_tree = context.get("trends_tree")
        _enr = context.get("impacts_enrichment")
        logger.info("LeadGeneratorStep: %d impacts, companies_data=%s",
                    len(impacts_data),
                    f"{len(context.get('companies_data',{}).get('industries',[]))} industries"
                    if context.get("companies_data") else "None")

        lead_dicts = generate_leads_from_pipeline(
            trends_tree=trends_tree,
            impacts=impacts_data,
            companies_data=context.get("companies_data"),
            run_id=context["run_id"],
            enrichments=context.get("impacts_enrichment"),
            user_profile=context.get("user_profile"),
        )
        trend_dicts = transform_trends_for_frontend(
            tree=trends_tree,
            impacts=impacts_data,
        )

        return {
            **context,
            "lead_dicts": lead_dicts,
            "trend_dicts": trend_dicts,
            "leads_count": len(lead_dicts),
            "_step_summary": f"Generated {len(lead_dicts)} leads",
        }
