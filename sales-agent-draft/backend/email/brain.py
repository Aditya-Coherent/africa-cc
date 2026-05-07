"""Email Brain — generates personalized outreach emails for all stakeholders.

Architecture:
  1. Tag company signals with event_types (LLM, inside the main call)
  2. Score products against each stakeholder (deterministic, in the LLM prompt)
  3. Generate one email per stakeholder where match_score >= threshold (LLM)
  4. Validate every claim against source data (deterministic Python)
  5. Retry once with feedback if validation fails

Cost: ~$0.003-0.005 per company (one batched LLM call for all stakeholders).
Time: 10-20 sec per company.

Designed to be PRODUCT-AGNOSTIC: works for reports, services, software, or bundles.
The product catalog drives the matching — the brain doesn't care what type of
offering each product is, only its (value_prop, target_roles, event_types).
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)


# ─── Default product specs for Coherent Market Insights (CMI) ───────────────
# Used when the user's UserProfile.own_products has empty target_roles /
# relevant_event_types / case_studies. Keyed by product name (lowercased).

CMI_PRODUCT_DEFAULTS: dict[str, dict] = {
    "market intelligence": {
        "target_roles": [
            "CEO", "Managing Director", "MD", "Founder", "President",
            "Chief Strategy Officer", "Head of Strategy", "VP Strategy",
            "Chief Growth Officer", "Director Strategy",
        ],
        "relevant_event_types": [
            "market_entry", "new_segment", "strategic_pivot", "competitive_pressure",
            "demand_shift", "regulatory_change", "capital_raise", "ipo", "m_and_a",
            "restructuring", "expansion", "diversification",
        ],
        "case_studies": [
            "Helped a Tier-2 fintech identify three under-served customer segments before its Series C, driving a 40% revenue mix shift in 18 months",
            "Mapped demand shifts for an FMCG conglomerate post-pandemic, enabling reallocation of ₹200 Cr in marketing spend within one quarter",
        ],
    },
    "technology research": {
        "target_roles": [
            "CTO", "CIO", "Chief Technology Officer", "Chief Innovation Officer",
            "VP Engineering", "Head of R&D", "Director Technology",
            "Production Head", "Plant Head", "Operations Head", "COO",
            "Chief Operating Officer", "Whole Time Director",
        ],
        "relevant_event_types": [
            "digital_transformation", "automation_need", "technology_evaluation",
            "vendor_selection", "ai_adoption", "patent_filing", "rnd_investment",
            "capacity_expansion", "line_setup", "modernization", "iot_deployment",
        ],
        "case_studies": [
            "Shortlisted recycling automation vendors for a mid-cap plastics manufacturer, compressing a 90-day RFP into 21 days",
            "Mapped the AI/ML vendor landscape for a BFSI client, helping them avoid a costly multi-year commitment to a now-deprecated platform",
        ],
    },
    "competitive intelligence": {
        "target_roles": [
            "CEO", "Managing Director", "MD", "Founder", "VP Sales",
            "Chief Commercial Officer", "CCO", "Head of Strategy",
            "Head of Marketing", "Chief Marketing Officer", "CMO",
            "VP Strategy", "Head of Sales", "Director Sales",
        ],
        "relevant_event_types": [
            "m_and_a", "competitor_launch", "pricing_change", "market_share_loss",
            "customer_churn", "partnership", "alliance", "ipo", "fundraise",
            "executive_hire", "product_launch", "rebrand",
        ],
        "case_studies": [
            "Tracked a competitor's stealth M&A activity, giving our client 3 months to defend a key account before the deal closed",
            "Surfaced pricing changes across 12 competitors in real-time, enabling a SaaS client to reposition before a quarterly cycle",
        ],
    },
    "procurement intelligence": {
        "target_roles": [
            "CFO", "Chief Financial Officer", "Chief Procurement Officer", "CPO",
            "VP Procurement", "Head of Procurement", "Director Procurement",
            "COO", "Chief Operating Officer", "Production Head", "Plant Head",
            "Supply Chain Head", "Head of Supply Chain", "Whole Time Director",
        ],
        "relevant_event_types": [
            "capital_raise", "capacity_expansion", "line_setup", "cost_pressure",
            "margin_compression", "supplier_disruption", "raw_material_volatility",
            "audit", "esg_initiative", "recycling_initiative", "execution_risk",
            "new_facility", "vendor_consolidation",
        ],
        "case_studies": [
            "Benchmarked 40+ logistics vendors for a mid-size 3PL post-funding, cutting vendor selection time from 11 weeks to 18 days",
            "Mapped transporter rate volatility across 6 corridors for a B2B SaaS logistics platform, enabling them to renegotiate contracts 3 months ahead of a rate spike",
            "Restructured contract terms for an auto components manufacturer, reducing working capital cycle by 18 days",
        ],
    },
    "cross border expansion": {
        "target_roles": [
            "CEO", "Managing Director", "MD", "Founder", "President",
            "International Business Head", "VP International",
            "Chief Growth Officer", "Director Exports", "Head of New Markets",
            "Head of International",
        ],
        "relevant_event_types": [
            "international_expansion", "new_geography", "export_growth",
            "joint_venture", "distribution_partnership", "regulatory_filing_overseas",
            "fdi", "foreign_acquisition", "global_launch", "subsidiary_setup",
        ],
        "case_studies": [
            "Identified 11 distribution partners across the GCC for an Indian pharma client, accelerating their MENA entry by 9 months",
            "Provided regulatory advisory for a SaaS company entering the EU, helping them navigate GDPR before any contracts were signed",
        ],
    },
    "market monitoring": {
        "target_roles": [
            "CEO", "Managing Director", "MD", "Head of Communications",
            "Chief Communications Officer", "Head of Investor Relations",
            "Investor Relations", "Head of IR", "Compliance Officer",
            "Company Secretary", "Chief Strategy Officer", "VP Strategy",
            "Risk Head", "Chief Risk Officer", "Head of Communication",
        ],
        "relevant_event_types": [
            "stock_volatility", "ipo", "post_ipo", "investor_relations",
            "earnings_cycle", "regulatory_change", "esg_disclosure",
            "crisis_management", "media_attention", "analyst_coverage",
            "stock_split", "rights_issue", "preferential_allotment",
        ],
        "case_studies": [
            "Delivered weekly intelligence briefs to a recently-IPO'd consumer brand, helping their IR team stay ahead of analyst questions for two consecutive quarters",
            "Provided real-time regulatory tracking for a fintech navigating new RBI guidelines, with rule changes flagged 30+ days in advance",
        ],
    },
}


# ─── Product loader: merges user profile products with defaults ─────────────

def load_products(user_products: list[dict]) -> list[dict]:
    """Take user's profile products and fill in missing fields from CMI defaults.

    Each product is normalized to:
      {name, value_prop, target_roles, relevant_event_types, case_studies}
    """
    out: list[dict] = []
    for p in user_products or []:
        name = (p.get("name") or "").strip()
        if not name:
            continue
        defaults = CMI_PRODUCT_DEFAULTS.get(name.lower(), {})
        out.append({
            "name": name,
            "value_prop": p.get("value_prop") or "",
            "target_roles": p.get("target_roles") or defaults.get("target_roles", []),
            "relevant_event_types": p.get("relevant_event_types") or defaults.get("relevant_event_types", []),
            "case_studies": p.get("case_studies") or defaults.get("case_studies", []),
        })
    return out


# ─── Stakeholder extractor: pull officers from yfinance/Tofler/Scrapegraph ──

def extract_stakeholders(deep_research_data: dict, report_markdown: str = "") -> list[dict]:
    """Extract a unified list of (name, role) stakeholders from yfinance, Tofler,
    Tier-4 scrapegraph, and as a final fallback the synthesized markdown report's
    Per-Persona Pitch table.

    The markdown fallback is critical for companies where structured sources
    return empty (private companies, broken Tofler scrape, Indonesian yfinance
    rejection) but the synthesizer LLM still found names from articles or
    Wikipedia. Without it, those companies get 0 stakeholders → 0 emails.
    """
    stakeholders: list[dict] = []
    seen_names: set[str] = set()

    def _add(name: str, role: str, source: str) -> None:
        clean_name = (name or "").strip()
        if not clean_name or len(clean_name) < 3:
            return
        # Skip pure noise placeholders
        if clean_name.lower() in {"n/a", "tbd", "unknown", "—", "-", "...", ""}:
            return
        key = clean_name.lower()
        if key in seen_names:
            return
        seen_names.add(key)
        stakeholders.append({"name": clean_name, "role": (role or "Executive").strip(), "source": source})

    # yfinance officers
    yf = deep_research_data.get("yfinance") or {}
    if isinstance(yf, dict):
        for o in yf.get("officers", []) or []:
            _add(o.get("name", ""), o.get("title", ""), "yfinance")

    # Tofler directors
    tof = deep_research_data.get("tofler") or {}
    if isinstance(tof, dict):
        for d in tof.get("directors", []) or []:
            # Tofler directors come as "Name (Role)" strings
            m = re.match(r"^([^()]+?)(?:\s*\(([^)]+)\))?$", str(d).strip())
            if m:
                _add(m.group(1).strip(), (m.group(2) or "Director").strip(), "tofler")

    # Scrapegraph (Tier 4) — leadership extracted directly from company website
    sg = deep_research_data.get("scrapegraph_website") or {}
    if isinstance(sg, dict):
        for src_key in ("profile", "leadership"):
            section = sg.get(src_key) or {}
            if not isinstance(section, dict):
                continue
            people = section.get("leadership") or []
            if not isinstance(people, list):
                continue
            for p in people:
                if isinstance(p, dict):
                    _add(p.get("name", ""), p.get("role", ""), "scrapegraph")

    # ─── Markdown fallback: parse the Per-Persona Pitch table ────────────
    # If structured sources gave us nothing, try to extract names from the
    # synthesized markdown report. The LLM has already filtered to relevant
    # decision-makers in the Per-Persona Pitch table.
    if len(stakeholders) < 2 and report_markdown:
        # Find the "Per-Persona Pitch" or "Leadership" section
        pp_match = re.search(
            r"###\s+Per-Persona Pitch.*?\n(.*?)(?=\n###\s|\n##\s|\Z)",
            report_markdown,
            re.DOTALL | re.IGNORECASE,
        )
        if pp_match:
            section = pp_match.group(1)
            # Parse markdown table rows: | Name (Role) | Concern | Pitch |
            for line in section.splitlines():
                line = line.strip()
                if not line.startswith("|") or "---" in line:
                    continue
                cells = [c.strip() for c in line.split("|") if c.strip()]
                if not cells or cells[0].lower() in ("buyer", "name", "stakeholder"):
                    continue
                buyer_cell = cells[0]
                # Extract name + role from formats like:
                #   "Mr. Sahil Aggarwal, MD"
                #   "Sahil Aggarwal (MD)"
                #   "**Sahil Aggarwal** — MD"
                #   "CEO Napanda"
                buyer_cell = re.sub(r"\*\*(.+?)\*\*", r"\1", buyer_cell)  # strip bold

                # Generic role-only entries (no proper name) — preserve them as
                # role-based stakeholders so the brain can still pitch to them.
                # Examples: "Operations Manager", "Director of R&D", "HR Manager"
                role_only_pattern = re.match(
                    r"^(CEO|CFO|CTO|COO|CHRO|CMO|CIO|CISO|CDO|"
                    r"Operations Manager|Engineering Manager|Sales Director|Sales Manager|"
                    r"HR Manager|Finance Manager|Plant Manager|Production Manager|"
                    r"Director of [\w\s&/]+|Head of [\w\s&/]+|VP of [\w\s&/]+|"
                    r"Vice President[\w\s&/]*|President[\w\s&/]*)$",
                    buyer_cell,
                    re.IGNORECASE,
                )
                if role_only_pattern:
                    role = buyer_cell.strip()
                    # Use the role as both "name" and "role" so downstream code has something
                    _add(f"{role} (role-based)", role, "markdown_fallback_role")
                    continue

                # Try "Name (Role)" — e.g. "Sahil Aggarwal (MD)"
                m = re.match(r"^(.+?)\s*\(([^)]+)\)\s*$", buyer_cell)
                if m:
                    _add(m.group(1).strip(), m.group(2).strip(), "markdown_fallback")
                    continue

                # Try "Name, Role" or "Name — Role" — e.g. "Sahil Aggarwal, MD"
                m = re.match(r"^(.+?)\s*[,—–-]\s*(.+)$", buyer_cell)
                if m:
                    name_part = m.group(1).strip()
                    role_part = m.group(2).strip()
                    # Sanity: name part should be 2-4 words
                    if 1 <= len(name_part.split()) <= 5:
                        _add(name_part, role_part, "markdown_fallback")
                        continue

                # Try "Role Name" (e.g. "CEO Napanda", "MD Sahil Aggarwal")
                # ONLY match short specific role tokens (not "Director of...")
                role_prefix = re.match(
                    r"^(CEO|CFO|CTO|COO|MD|VP|Mr\.?|Ms\.?|Mrs\.?|Dr\.?)\s+([A-Z][\w.]+(?:\s+[A-Z][\w.]+)*)\s*$",
                    buyer_cell,
                )
                if role_prefix:
                    _add(role_prefix.group(2).strip(), role_prefix.group(1).strip().upper().rstrip("."), "markdown_fallback")
                    continue

                # Last resort: treat the whole cell as a name if it looks like one
                # (2-5 words, starts with capital)
                if 2 <= len(buyer_cell.split()) <= 5 and buyer_cell[0].isupper():
                    _add(buyer_cell, "Executive", "markdown_fallback")

    return stakeholders


# ─── Stakeholder classification + Apollo email enrichment ──────────────────
#
# Every person discovered on a target company is KEPT. We tag each with one or
# both of:
#   - "decision_maker": C-suite, board, directors, VPs, heads of function,
#     founders, owners, partners, principals — the people who sign off on a
#     purchase.
#   - "end_user": people on the team who would actually use the product day-to-
#     day (analysts, managers, specialists, engineers, researchers, ICs, etc.).
#     A decision-maker can also be an end-user — C-suite consuming the weekly
#     brief is a common case, so the tags are not mutually exclusive.

_DECISION_MAKER_TOKENS = (
    "ceo", "cfo", "cto", "coo", "cmo", "cio", "ciso", "cpo", "cdo",
    "chief", "president", "chairman", "chairperson", "vice chairman",
    "founder", "co-founder", "owner",
    "managing director", " md ", " md,", "executive director", "non-executive director",
    "board member", " board,", " board.", "on the board",
    "vp", "vice president", "svp", "evp",
    "head of", "head,", "head-", "head ", "group head",
    "director", "gm", "general manager",
    "partner", "principal",
)

# Roles that *also* use the product day-to-day. Anyone whose title does NOT
# match a decision-maker token defaults to end_user. Anyone who does match a
# decision-maker token gets end_user added ONLY if their title also hints at
# hands-on work (so a CEO is just a decision_maker, but a "Head of Market
# Research" is both decision_maker and end_user).
_END_USER_TOKENS = (
    "analyst", "researcher", "research", "scientist", "engineer",
    "manager", "specialist", "associate", "consultant", "strategist",
    "planner", "architect", "coordinator", "officer",
    "lead", "leader", "team",
    "executive",  # "Senior Executive", "Account Executive"
    "secretary",  # Company Secretary — reads/uses the compliance brief
    "market intelligence", "competitive intelligence", "procurement",
    "business development", "bd ", "operations",
)


def _classify_stakeholder(role: str) -> list[str]:
    """Tag a role as decision_maker, end_user, or both.

    Always returns at least ["end_user"] — we do not drop anyone. If we can't
    tell from the title, we default to end_user because they're on the payroll
    and the sales rep should still see them.
    """
    r = (role or "").lower().strip()
    if not r:
        return ["end_user"]
    tags: list[str] = []
    is_dm = any(tok in r for tok in _DECISION_MAKER_TOKENS)
    is_eu = any(tok in r for tok in _END_USER_TOKENS)
    if is_dm:
        tags.append("decision_maker")
    if is_eu or not is_dm:
        tags.append("end_user")
    return tags or ["end_user"]


def _names_match(a: str, b: str) -> bool:
    """Fuzzy name match: exact match after normalizing whitespace + lowercasing,
    or first+last tokens match."""
    na = re.sub(r"\s+", " ", (a or "").strip().lower())
    nb = re.sub(r"\s+", " ", (b or "").strip().lower())
    if not na or not nb:
        return False
    if na == nb:
        return True
    ta, tb = na.split(), nb.split()
    if len(ta) >= 2 and len(tb) >= 2 and ta[0] == tb[0] and ta[-1] == tb[-1]:
        return True
    return False


# Honorifics to strip from the front of stakeholder names before matching
_HONORIFICS = {"mr", "mr.", "mrs", "mrs.", "ms", "ms.", "miss", "dr", "dr.",
               "prof", "prof.", "shri", "smt", "smt."}

# Degree / suffix tokens to strip from the end (case-insensitive, normalized
# by removing dots first). Conservative list of common ones.
_DEGREE_SUFFIXES = {
    "mba", "phd", "ph.d", "md", "bsc", "msc", "ba", "ma", "be", "btech",
    "mtech", "ca", "cfa", "cpa", "esq", "jr", "sr", "ii", "iii", "iv",
}


def _split_name(full: str) -> tuple[str, str]:
    """Strip honorifics + degree suffixes, then return (first_name, last_name).

    Examples:
        "Mr. Yogesh Mannalal Agrawal M.B.A" -> ("Yogesh", "Agrawal")
        "Dr. Medha Joshi"                   -> ("Medha", "Joshi")
        "Yogesh Agrawal"                    -> ("Yogesh", "Agrawal")
    """
    raw = re.split(r"\s+", (full or "").strip())
    raw = [p for p in raw if p]
    # Drop leading honorifics (one or two of them)
    while raw and raw[0].lower() in _HONORIFICS:
        raw.pop(0)
    # Drop trailing degree suffixes — compare case-insensitive after stripping dots
    while raw:
        tail = raw[-1].lower().replace(".", "")
        if tail in _DEGREE_SUFFIXES:
            raw.pop()
        else:
            break
    if not raw:
        return "", ""
    if len(raw) == 1:
        return raw[0], ""
    return raw[0], raw[-1]


def enrich_stakeholders_with_apollo(
    company_name: str,
    stakeholders: list[dict],
    icp_persona_titles: list[str] | None = None,
) -> tuple[list[dict], list[dict]]:
    """Tag every stakeholder with persona_tags (decision_maker/end_user) and
    attach recipient_email from Apollo where possible. Does NOT drop anyone.

    Two-pass Apollo strategy (search endpoint often returns blank emails even
    on paid plans — emails must be 'revealed' via people/match which consumes
    one credit per call):

      1. Free search: cached_apollo_people(company_name) — returns names +
         titles, plus emails for already-revealed contacts. Apollo-discovered
         contacts not already in the stakeholder list get added too.
      2. For every stakeholder still missing an email, fall back to
         cached_apollo_email_match(first, last, company, domain).

    Returns (kept_stakeholders, skipped_stakeholders).
      - kept items gain: persona_tags, recipient_email, email_confidence,
        apollo_verified
      - skipped items only contain records we literally can't use (no name
        at all). Role-based filtering is no longer applied — everyone found
        gets tagged and everyone gets an email generated for them.
    """
    try:
        from backend.cache import cached_apollo_people, cached_apollo_email_match, apollo_reveal, cached_hunter_domain_search
    except Exception:
        cached_apollo_people = None        # type: ignore
        cached_apollo_email_match = None   # type: ignore
        apollo_reveal = None               # type: ignore
        cached_hunter_domain_search = None  # type: ignore

    # ── Keep everyone with at least a name; tag them ──────────────────
    kept: list[dict] = []
    skipped: list[dict] = []
    for s in stakeholders:
        name = (s.get("name") or "").strip()
        if not name:
            skipped.append({
                "name": "", "role": s.get("role", ""),
                "reason": "missing name",
            })
            continue
        s["persona_tags"] = _classify_stakeholder(s.get("role", ""))
        kept.append(s)

    if not kept:
        return kept, skipped

    # Hard cap: max 20 contacts total, ICP persona titles always take priority.
    MAX_CONTACTS = 20

    # ── Pass 1: free search — ICP titles ALWAYS used when available ───────
    apollo_people: list[dict] = []
    if cached_apollo_people is not None:
        try:
            if icp_persona_titles:
                # Search strictly for the ICP roles the user declared
                apollo_people = cached_apollo_people(
                    company_name, limit=MAX_CONTACTS, person_titles=icp_persona_titles
                ) or []
                print(f"[apollo] ICP-title-search '{company_name}' "
                      f"({len(icp_persona_titles)} titles) -> {len(apollo_people)} contacts", flush=True)
            else:
                # No ICP configured — fall back to seniority-based search
                apollo_people = cached_apollo_people(company_name, limit=MAX_CONTACTS) or []
                print(f"[apollo] seniority-search '{company_name}' -> {len(apollo_people)} contacts", flush=True)
        except Exception as e:
            logger.warning("Apollo search failed for %s: %s", company_name, e)
    print(f"[apollo] search '{company_name}' -> {len(apollo_people)} contacts "
          f"({sum(1 for p in apollo_people if p.get('email'))} with email)",
          flush=True)

    # Pull a domain off the first Apollo result if any — needed for match calls
    org_domain = ""
    for p in apollo_people:
        if p.get("org_domain"):
            org_domain = p["org_domain"]
            break

    # Add Apollo-sourced contacts we didn't already know about (any role —
    # Apollo titles are trustworthy enough to decide decision_maker vs end_user).
    # Carry the apollo_id through so the reveal step below can target them directly.
    known_names = {s.get("name", "").lower().strip() for s in kept}
    for p in apollo_people:
        p_name = p.get("name", "").strip()
        p_role = p.get("title", "").strip()
        if not p_name or p_name.lower() in known_names:
            continue
        kept.append({
            "name":             p_name,
            "role":             p_role,
            "source":           "apollo",
            "first_name":       p.get("first_name", ""),
            "last_name":        p.get("last_name", ""),
            "recipient_email":  p.get("email", "") or "",
            "email_confidence": int(p.get("email_confidence", 0) or 0),
            "apollo_verified":  bool(p.get("verified", False)),
            "apollo_id":        p.get("apollo_id", "") or "",
            "persona_tags":     _classify_stakeholder(p_role),
        })
        known_names.add(p_name.lower())

    # Attach search-supplied metadata to existing stakeholders by fuzzy name match.
    # Capture apollo_id even if the search didn't return an email — the reveal pass
    # below uses the ID, which works regardless of name-splitting.
    for s in kept:
        for p in apollo_people:
            if _names_match(s.get("name", ""), p.get("name", "")):
                if not s.get("recipient_email") and p.get("email"):
                    s["recipient_email"]  = p.get("email", "") or ""
                    s["email_confidence"] = int(p.get("email_confidence", 0) or 0)
                    s["apollo_verified"]  = bool(p.get("verified", False))
                s.setdefault("first_name", p.get("first_name", ""))
                s.setdefault("last_name",  p.get("last_name", ""))
                if not s.get("apollo_id") and p.get("apollo_id"):
                    s["apollo_id"] = p["apollo_id"]
                break

    # ── Pass 2: reveal-by-apollo_id (works for ALL names, including single-token
    # display names like "Abhijit") ─────────────────────────────────────────────
    # The paid Apollo plan lets us reveal a person's verified email by the Apollo
    # ID we already got in Pass 1 — no first/last name split required. This is
    # the path that was missing: before, single-token scraped names were dropped
    # at the name-splitting step even though Apollo already had their IDs.
    if apollo_reveal is not None:
        for s in kept:
            if s.get("recipient_email"):
                continue
            apollo_id = s.get("apollo_id") or ""
            if not apollo_id:
                continue
            try:
                revealed = apollo_reveal(apollo_id) or {}
            except Exception as e:
                print(f"[apollo] reveal error for id={apollo_id} ({s.get('name')!r}): {e}", flush=True)
                revealed = {}
            email = (revealed.get("email") or "").strip()
            if email:
                s["recipient_email"]  = email
                status = (revealed.get("email_status") or "").lower()
                s["email_confidence"] = 95 if status == "verified" else 85 if status == "likely_to_engage" else 70
                s["apollo_verified"]  = status in ("verified", "likely_to_engage")
                # Keep first/last in sync in case the search result was incomplete
                if revealed.get("first_name"): s["first_name"] = revealed["first_name"]
                if revealed.get("last_name"):  s["last_name"]  = revealed["last_name"]
                print(f"[apollo] reveal OK: {s.get('name')!r} -> {email}", flush=True)
            else:
                print(f"[apollo] reveal no-email: {s.get('name')!r} (id={apollo_id})", flush=True)

    # ── Pass 3: name-based match for anyone still without an email ──────
    # Covers both contacts that had no Apollo ID (came from deep research)
    # AND contacts whose reveal returned no email (Apollo ID existed but
    # no verified email was indexed). Name-match uses a different code path
    # that can sometimes surface emails that reveal misses.
    if cached_apollo_email_match is not None:
        for s in kept:
            if s.get("recipient_email"):
                continue
            # No early-exit for apollo_id — reveal may have returned empty,
            # so name-match gets a second shot for those contacts too
            first, last = _split_name(s.get("name", ""))
            if not first or not last:
                print(f"[apollo] skip (no apollo_id, no first+last): {s.get('name')!r}",
                      flush=True)
                continue
            try:
                email = cached_apollo_email_match(first, last, company_name, org_domain) or ""
            except Exception as e:
                print(f"[apollo] match error for {first} {last} @ {company_name}: {e}",
                      flush=True)
                email = ""
            if email:
                s["recipient_email"]  = email
                s["email_confidence"] = 95
                s["apollo_verified"]  = True
                print(f"[apollo] match OK: {first} {last} -> {email}", flush=True)
            else:
                print(f"[apollo] match no-hit: {first} {last} @ {company_name}",
                      flush=True)

    # ── Pass 4: Hunter.io domain search — fallback when Apollo reveal exhausts credits ──
    # Hunter indexes known emails per domain and returns them with first/last names.
    # Match Hunter results to kept stakeholders by name similarity.
    emails_found_so_far = sum(1 for s in kept if s.get("recipient_email"))
    if emails_found_so_far == 0 and cached_hunter_domain_search is not None and org_domain:
        try:
            hunter_contacts = cached_hunter_domain_search(org_domain, limit=20)
            if hunter_contacts:
                print(f"[hunter] domain={org_domain}: {len(hunter_contacts)} emails found", flush=True)
                # Build a name→email map from Hunter results
                hunter_map: dict[str, dict] = {}
                for hc in hunter_contacts:
                    fn = (hc.get("first_name") or "").lower().strip()
                    ln = (hc.get("last_name") or "").lower().strip()
                    if fn:
                        hunter_map[fn] = hc
                    if ln:
                        hunter_map[ln] = hc
                    if fn and ln:
                        hunter_map[f"{fn} {ln}"] = hc

                for s in kept:
                    if s.get("recipient_email"):
                        continue
                    name_lower = (s.get("name") or "").lower().strip()
                    first_lower = (s.get("first_name") or "").lower().strip()
                    # Try exact first name match, then full name
                    match = hunter_map.get(first_lower) or hunter_map.get(name_lower)
                    if not match:
                        # Fuzzy: any Hunter contact whose first name appears in the stakeholder name
                        for hkey, hc in hunter_map.items():
                            if hkey and hkey in name_lower:
                                match = hc
                                break
                    if match:
                        email = match.get("email", "")
                        if email:
                            s["recipient_email"] = email
                            s["email_confidence"] = int(match.get("confidence", 70))
                            s["apollo_verified"] = False
                            s["_email_source"] = "hunter"
                            print(f"[hunter] matched {s.get('name')!r} -> {email}", flush=True)

                # If no name match found but we have Hunter emails, assign the best one
                # (highest confidence, prefer decision-maker titles) to stakeholders still missing
                still_missing = [s for s in kept if not s.get("recipient_email")]
                if still_missing and hunter_contacts:
                    best = sorted(hunter_contacts, key=lambda x: -int(x.get("confidence", 0)))
                    assigned: set[str] = set()
                    for s in still_missing:
                        for hc in best:
                            email = hc.get("email", "")
                            if email and email not in assigned:
                                s["recipient_email"] = email
                                s["email_confidence"] = int(hc.get("confidence", 60))
                                s["apollo_verified"] = False
                                s["_email_source"] = "hunter_fallback"
                                assigned.add(email)
                                print(f"[hunter] fallback assign {s.get('name')!r} -> {email}", flush=True)
                                break
        except Exception as e:
            logger.warning("Hunter domain search failed in brain for %s: %s", company_name, e)

    # Set defaults on anything still empty
    for s in kept:
        s.setdefault("recipient_email", "")
        s.setdefault("email_confidence", 0)
        s.setdefault("apollo_verified", False)

    # ── Hard-cap at MAX_CONTACTS before reveal passes ─────────────────────────
    # ICP titles were already used in the search — do NOT do a seniority fallback
    # when titles are set, as it would add off-target contacts.
    # Seniority fallback only runs when NO ICP titles were configured at all.
    if not icp_persona_titles and cached_apollo_people is not None and len(kept) < MAX_CONTACTS:
        emails_found = sum(1 for s in kept if s.get("recipient_email"))
        if emails_found < 3:
            from backend.cache import _infer_apollo_departments
            inferred_depts = _infer_apollo_departments([])
            print(f"[apollo] no ICP titles, seniority fallback for {company_name}", flush=True)
            try:
                fallback_people = cached_apollo_people(
                    company_name, limit=MAX_CONTACTS, person_departments=inferred_depts or None
                ) or []
            except Exception as e:
                logger.warning("Apollo seniority fallback failed for %s: %s", company_name, e)
                fallback_people = []

            known_names = {s.get("name", "").lower().strip() for s in kept}
            for p in fallback_people:
                if len(kept) >= MAX_CONTACTS:
                    break
                p_name = p.get("name", "").strip()
                if not p_name or p_name.lower() in known_names:
                    continue
                p_role = p.get("title", "").strip()
                kept.append({
                    "name":             p_name,
                    "role":             p_role,
                    "source":           "apollo_fallback",
                    "first_name":       p.get("first_name", ""),
                    "last_name":        p.get("last_name", ""),
                    "last_name_obfuscated": p.get("last_name_obfuscated", ""),
                    "recipient_email":  p.get("email", "") or "",
                    "email_confidence": int(p.get("email_confidence", 0) or 0),
                    "apollo_verified":  bool(p.get("verified", False)),
                    "apollo_id":        p.get("apollo_id", "") or "",
                    "persona_tags":     _classify_stakeholder(p_role),
                })
                known_names.add(p_name.lower())
            print(f"[apollo] after seniority fallback: {len(kept)} total stakeholders", flush=True)

    # ── Role-based fallback when Apollo found fewer than 5 contacts ──────────
    # For Africa SMBs and companies not in Apollo's DB, we synthesise generic
    # role-based stakeholder entries from the user's ICP persona titles so the
    # email brain still produces a full set of personalised drafts. These have
    # no real name/email but the LLM addresses them by role (e.g. "Dear Marketing
    # Director,") which is still useful for manual outreach.
    MIN_CONTACTS = 5
    if len(kept) < MIN_CONTACTS and icp_persona_titles:
        existing_roles = {s.get("role", "").lower().strip() for s in kept}
        # Parse individual role titles from the comma-joined ICP string
        individual_titles: list[str] = []
        for t in icp_persona_titles:
            for part in t.split(","):
                part = part.strip()
                if part and part.lower() not in existing_roles:
                    individual_titles.append(part)
        added = 0
        for role_title in individual_titles:
            if len(kept) >= MIN_CONTACTS:
                break
            kept.append({
                "name":             f"{role_title} (role-based)",
                "role":             role_title,
                "source":           "icp_fallback",
                "first_name":       "",
                "last_name":        "",
                "recipient_email":  "",
                "email_confidence": 0,
                "apollo_verified":  False,
                "apollo_id":        "",
                "persona_tags":     _classify_stakeholder(role_title),
            })
            existing_roles.add(role_title.lower())
            added += 1
        if added:
            print(f"[apollo] added {added} ICP role-based fallback contacts for {company_name} "
                  f"(total now {len(kept)})", flush=True)

    # Enforce final hard cap — no more than MAX_CONTACTS regardless of path
    if len(kept) > MAX_CONTACTS:
        kept = kept[:MAX_CONTACTS]
        print(f"[apollo] trimmed to {MAX_CONTACTS} contacts for {company_name}", flush=True)

    found = sum(1 for s in kept if s.get("recipient_email"))
    print(f"[apollo] enrichment for {company_name}: "
          f"{found}/{len(kept)} decision-makers have emails", flush=True)

    return kept, skipped


# ─── Source-data text builder (for grounding validation) ────────────────────

def build_source_text(deep_research_data: dict) -> str:
    """Flatten all source data into one searchable text blob for validator."""
    parts: list[str] = []
    for key, val in deep_research_data.items():
        if isinstance(val, dict):
            parts.append(json.dumps(val, default=str, ensure_ascii=False))
        elif isinstance(val, list):
            parts.append(json.dumps(val, default=str, ensure_ascii=False))
    return "\n".join(parts).lower()


# ─── Email validator (deterministic, no LLM) ────────────────────────────────

# Patterns that indicate hallucinated source attribution
SOURCE_ATTRIBUTION_PATTERNS = [
    r"\(yfinance\)", r"\(nse[\s\-]?\d", r"\(google news",
    r"\(wikipedia\)", r"\(screener", r"\(tofler\)",
    r"\(source:", r"\[source:", r"according to (yfinance|nse|screener|tofler|wikipedia)",
]

# Patterns that indicate fabricated personal details
HALLUCINATION_PATTERNS = [
    r"in your recent (linkedin|tweet|interview|podcast)",
    r"as you mentioned (in|on|during)",
    r"i saw your (linkedin|tweet|post)",
    r"i noticed you (said|mentioned|posted)",
]


def _canonical_name(n: str) -> str:
    """Normalize a person's name for equality comparison: strip honorifics,
    degree suffixes, collapse whitespace, lowercase. Uses the same logic as
    `_split_name` so 'Mr. Dilip Shantilal Shanghvi' and 'Dilip Shanghvi' and
    'dilip  shanghvi' all collapse to the same key."""
    first, last = _split_name(n or "")
    if first and last:
        return f"{first} {last}".lower()
    # Fall back to collapsed-whitespace lowercase for single-token names
    return re.sub(r"\s+", " ", (n or "").strip()).lower()


def validate_email(
    email: dict,
    source_text_lower: str,
    valid_product_names: set[str],
    valid_stakeholder_names: set[str],
) -> list[str]:
    """Run deterministic checks on a generated email. Returns list of error strings."""
    errors: list[str] = []

    body = (email.get("body") or "").strip()
    subject = (email.get("subject") or "").strip()
    body_lower = body.lower()
    full_text = f"{subject}\n{body}".lower()

    # 1. Stakeholder name must exist (canonical-form comparison — strips
    # honorifics like "Mr." and degree suffixes like "M.B.A" before matching
    # so the LLM rephrasing of "Mr. X Y M.B.A" as "X Y" doesn't fail).
    canonical_valid = {_canonical_name(n) for n in valid_stakeholder_names}
    name_raw = (email.get("stakeholder_name") or "").strip()
    if name_raw and _canonical_name(name_raw) not in canonical_valid:
        errors.append(f"stakeholder '{name_raw}' not in source data officers")

    # 2. Matched products must all be in catalog
    for mp in email.get("matched_products") or []:
        prod = (mp.get("product") if isinstance(mp, dict) else mp) or ""
        if prod and prod.lower() not in valid_product_names:
            errors.append(f"product '{prod}' not in user's catalog")

    # 3. Cited signals: required, min 2, every one must substring-match source
    cited = [c for c in (email.get("cited_signals") or []) if c]
    if len(cited) < 2:
        errors.append(
            f"cited_signals must contain at least 2 verbatim phrases from source "
            f"data (got {len(cited)}); every factual claim in the body needs a "
            f"citation"
        )
    for cs in cited:
        sig_lower = cs.lower()
        if sig_lower not in source_text_lower:
            # Try first 40 chars (allows for minor LLM rephrasing at tail)
            chunk = sig_lower[:40].strip()
            if len(chunk) > 10 and chunk not in source_text_lower:
                errors.append(f"cited signal not found in source data: '{cs[:80]}'")

    # 4. No source attribution markers in body
    for pat in SOURCE_ATTRIBUTION_PATTERNS:
        if re.search(pat, full_text):
            errors.append(f"email contains source attribution marker (pattern: {pat})")
            break  # Only report first

    # 5. No fabricated personal observations
    for pat in HALLUCINATION_PATTERNS:
        if re.search(pat, full_text):
            errors.append(f"email contains fabricated personal observation (pattern: {pat})")
            break

    # 6. Body must mention at least one matched product by name
    matched_names = [
        (mp.get("product") if isinstance(mp, dict) else mp).lower()
        for mp in (email.get("matched_products") or [])
        if mp
    ]
    if matched_names and not any(mn in body_lower for mn in matched_names):
        errors.append("email body does not mention any of the matched products by name")

    return errors


# ─── Main LLM call: generate all emails in one shot ─────────────────────────

def _build_brain_prompt(
    company_name: str,
    target_industry: str,
    deep_research_data: dict,
    stakeholders: list[dict],
    products: list[dict],
    user_company: str,
    previous_failure: str = "",
) -> str:
    """Construct the single-call prompt for the email brain."""

    # Compact company data for the prompt
    data_for_llm: dict = {}
    for key in ["wikipedia", "wikidata", "google_news", "yfinance", "screener",
                "nse", "tofler", "ddg_search", "website_about", "marketplace_data",
                "scrapegraph_website"]:
        v = deep_research_data.get(key)
        if v:
            data_for_llm[key] = v
    company_block = json.dumps(data_for_llm, indent=2, default=str, ensure_ascii=False)
    if len(company_block) > 25000:
        company_block = company_block[:25000] + "\n...(truncated)"

    products_block = json.dumps(products, indent=2, ensure_ascii=False)
    stakeholders_block = json.dumps(stakeholders, indent=2, ensure_ascii=False)

    industry_clause = f' (target sector: {target_industry})' if target_industry else ''

    retry_block = ""
    if previous_failure:
        retry_block = f"\n\nPREVIOUS ATTEMPT FAILED VALIDATION:\n{previous_failure}\n\nFix these specific issues. Do not change anything else.\n"

    return f"""You are a senior B2B sales strategist working at "{user_company}". Your job is to write personalized outreach emails to multiple stakeholders at "{company_name}"{industry_clause}.

You have:
1. Deep intelligence on {company_name} (gathered from multiple sources)
2. {user_company}'s product/service catalog (each product has a value_prop, target_roles, relevant_event_types, case_studies)
3. A list of stakeholders to write to

COMPANY INTELLIGENCE on {company_name}:
{company_block}

{user_company}'s OFFERINGS:
{products_block}

STAKEHOLDERS to write to:
{stakeholders_block}
{retry_block}

YOUR TASK — produce a JSON object with this exact structure:

{{
  "company_understanding": "3-4 sentence summary of {company_name}'s current situation, what's driving change, and the biggest opportunity for {user_company} to add value",
  "tagged_signals": [
    {{
      "signal_summary": "Short description of an observed event/trigger",
      "verbatim_phrase": "EXACT phrase from the company intelligence above (will be validated by substring match)",
      "event_types": ["event_type1", "event_type2"]
    }}
  ],
  "emails": [
    {{
      "stakeholder_name": "EXACT name from stakeholders list",
      "stakeholder_role": "EXACT role from stakeholders list",
      "matched_products": [
        {{"product": "EXACT product name from catalog", "score": 85, "reason": "1-sentence match rationale"}}
      ],
      "subject": "5-10 word subject line (no source attribution)",
      "body": "250-350 word consultative email body (NO source citations, NO 'according to', NO parenthetical attributions)",
      "cited_signals": ["short verbatim phrases from the company intelligence that this email references — must match substring in source data"]
    }}
  ],
  "skipped_stakeholders": []
}}

PRODUCT MATCHING RULES:
- For each stakeholder, score EVERY product in the catalog 0-100 based on:
  * Role match: does the stakeholder's role appear in (or align with) the product's target_roles?
  * Event match: do the company's tagged_signals overlap with the product's relevant_event_types?
  * Value-prop fit: does the product's value_prop solve a problem implied by the company data?
- You MUST generate an email for EVERY stakeholder in the list — do not skip anyone.
- `matched_products` MUST contain the top 1-3 products by score for that stakeholder, even if the top score is below 50. Include the real score (do not inflate).
- If the best match is weak (top score < 50), still write the email but frame it as a softer, exploratory outreach that anchors on the product most relevant to that role/function (e.g. for a CFO, lead with the finance-adjacent product; for HR, the workforce-adjacent one). Never fabricate a fit.
- `skipped_stakeholders` should stay empty unless a stakeholder record is literally unusable (missing name AND role).

EMAIL WRITING RULES:
1. **No source citations.** Do NOT write "(yfinance)", "(NSE)", "(Google News)", "according to bitget", etc. Speak in plain English.
2. **No fabricated personal touches.** Do NOT invent quotes, LinkedIn posts, interviews, or things "you said". Only use facts present in the company intelligence.
3. **Open with the observed signal** in plain narrative form, not a citation. Example: "The board's approval of the ₹21 Cr corporate guarantee at the recent EGM is one of the cleanest signals..." NOT "According to NSE filings on March 31..."
4. **Connect signal → need → offering.** Show why the offering matters NOW based on what's happening at the company.
5. **Pitch multiple products** if they fit — but tied together as a coherent engagement, not a feature list.
6. **Tone matched to role**:
   - CEO/MD/Founder: strategic, board-level language
   - CFO: numbers, ROI, margin focus
   - CTO/Production Head: technical, vendor/automation focus
   - Compliance/Co. Secretary: regulatory, risk, audit framing
   - Communications/IR: narrative, stakeholder messaging
7. **Every specific number, date, or named event in the body** must come from a phrase in cited_signals.
8. **Soft CTA** — propose a specific 15-minute window or a 2-page snapshot, not "let me know if you're interested".
9. **~250-350 words** per email body.
10. **Sign off** with "[Your name]" and the line "*{user_company}*" — the actual sender's name will be filled in by the frontend.

VALIDATION YOU MUST PRE-CHECK:
- Every cited_signal must be a verbatim phrase that exists in the company intelligence above. If you can't find a verbatim phrase to support a claim, do NOT make that claim.
- Every named stakeholder must come from the stakeholders list.
- Every matched_product must come from the catalog.

Return ONLY the JSON object. No prose before or after.
"""


def _llm_generate_emails(
    company_name: str,
    target_industry: str,
    deep_research_data: dict,
    stakeholders: list[dict],
    products: list[dict],
    user_company: str,
    api_key: str,
    previous_failure: str = "",
    model: str = "gpt-4o-mini",
) -> dict:
    """Legacy single-shot call — kept for fallback. Prefer the per-stakeholder
    parallel path in run_email_brain."""
    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    prompt = _build_brain_prompt(
        company_name, target_industry, deep_research_data,
        stakeholders, products, user_company, previous_failure,
    )

    try:
        resp = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=12000,
        )
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception as e:
        logger.exception("Email brain LLM call failed")
        return {"error": f"{type(e).__name__}: {e}"}


# ─── Parallel per-stakeholder path ──────────────────────────────────────────

def _compact_company_block(
    deep_research_data: dict,
    report_markdown: str = "",
    max_chars: int = 18000,
) -> str:
    """Build the LLM-facing intel block.

    The synthesized ``report_markdown`` (which carries the curated "Trigger
    Signals" table, "Why this company is on your radar" narrative, and "Key
    Reasons" sections) is the highest-signal text we have — these are
    LLM-distilled, dated, source-attributed company events. We surface it
    FIRST so signal extraction anchors on it rather than raw RSS noise.

    Raw source scrapes follow as a secondary corpus for breadth.
    """
    parts: list[str] = []

    md = (report_markdown or "").strip()
    if md:
        parts.append(
            "═══ SYNTHESIZED COMPANY INTEL (curated, dated, source-attributed) ═══\n"
            "Use this section as the PRIMARY source for tagged_signals. The 'Trigger "
            "Signals' table here lists the company's most relevant recent events with "
            "dates and sources — every fresh signal you extract should come from this "
            "section when possible.\n\n"
            f"{md}"
        )

    data_for_llm: dict = {}
    for key in ["wikipedia", "wikidata", "google_news", "yfinance", "screener",
                "nse", "tofler", "ddg_search", "website_about", "marketplace_data",
                "scrapegraph_website"]:
        v = deep_research_data.get(key)
        if v:
            data_for_llm[key] = v
    if data_for_llm:
        parts.append(
            "═══ RAW SOURCE SCRAPES (use for additional context) ═══\n"
            + json.dumps(data_for_llm, indent=2, default=str, ensure_ascii=False)
        )

    # Product catalog scraped from company website — injected separately so it
    # doesn't get buried in the raw scrape blob and the LLM can use it for bridging.
    products_detail = deep_research_data.get("products_detail") or []
    key_products = deep_research_data.get("key_products") or []
    if products_detail:
        parts.append(
            "═══ TARGET COMPANY'S OWN PRODUCTS (scraped from their website) ═══\n"
            "Use these to make the pitch concrete — reference a specific product "
            "category when connecting the trigger signal to your offering.\n\n"
            + json.dumps(products_detail, indent=2, ensure_ascii=False)
        )
    elif key_products:
        parts.append(
            "═══ TARGET COMPANY'S OWN PRODUCTS (scraped from their website) ═══\n"
            "Use these product names to ground the pitch in their actual business.\n\n"
            + json.dumps(key_products, indent=2, ensure_ascii=False)
        )

    block = "\n\n".join(parts)
    if len(block) > max_chars:
        block = block[:max_chars] + "\n...(truncated)"
    return block


def _llm_generate_context(
    company_name: str,
    target_industry: str,
    company_block: str,
    user_company: str,
    api_key: str,
    model: str = "gpt-4o-mini",
    trend_context: dict | None = None,
) -> dict:
    """One small LLM call producing company_understanding + tagged_signals.
    Used once per run; results are shared across all per-stakeholder calls.
    Typical output: ~400 tokens, <3 seconds."""
    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    industry_clause = f' (target sector: {target_industry})' if target_industry else ''

    # Inject macro trend awareness when available
    trend_block = ""
    if trend_context and trend_context.get("macro_trends"):
        classified = trend_context.get("classified_industry", target_industry)
        trends_text = json.dumps(trend_context["macro_trends"], indent=2, ensure_ascii=False)
        trend_block = (
            f"\n\nMACRO INDUSTRY TRENDS for {classified}:\n{trends_text}\n\n"
            f"When generating tagged_signals, also consider which of these macro trends "
            f"are directly relevant to {company_name}'s current situation. If a macro "
            f"trend intersects with a company-specific signal, note it in the event_types."
        )

    prompt = f"""You are a B2B sales strategist at "{user_company}". Read the intelligence on "{company_name}"{industry_clause} and produce a compact JSON context object.

COMPANY INTELLIGENCE:
{company_block}
{trend_block}

SIGNAL EXTRACTION RULES — read carefully:
1. The intelligence above is split into two sections: SYNTHESIZED COMPANY INTEL
   (curated, dated events for THIS company) and RAW SOURCE SCRAPES (background
   noise for context). PRIORITIZE the synthesized section — its "Trigger
   Signals" table is the highest-quality source of company-specific events
   with dates and source attribution.
2. Every tagged_signal MUST be a {company_name}-specific event (a real thing
   that happened TO or AT {company_name}: funding round, acquisition, exec
   hire, product launch, regulatory action, partnership). Generic sector
   commentary or industry trends do NOT count as signals.
3. Prefer signals with explicit dates within the last 12 months.
4. The verbatim_phrase MUST appear literally in the intelligence above
   (substring match is enforced — wrong phrases will be dropped).

Return ONLY this JSON:
{{
  "company_understanding": "3-4 sentence summary of {company_name}'s current situation, what's driving change, and the biggest opportunity for {user_company}. Reference at least one concrete event from the Trigger Signals table.",
  "tagged_signals": [
    {{
      "signal_summary": "Short description of the company-specific event/trigger",
      "verbatim_phrase": "EXACT phrase copied from the intelligence (preferably from the Trigger Signals table)",
      "event_types": ["funding_round" | "acquisition" | "exec_hire" | "product_launch" | "partnership" | "expansion" | "regulatory" | ...]
    }}
  ]
}}

Extract 3-6 tagged_signals. If the synthesized section's Trigger Signals
table contains 3+ dated events, every tagged_signal you emit should come
from that table. Fall back to raw scrapes only if synthesized intel is empty."""
    try:
        resp = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1200,
        )
        return json.loads(resp.choices[0].message.content or "{}")
    except Exception as e:
        logger.exception("Email brain context call failed")
        return {"company_understanding": "", "tagged_signals": [], "error": f"{type(e).__name__}: {e}"}


def _llm_infer_strategy(
    company_name: str,
    target_industry: str,
    user_company: str,
    tagged_signals: list[dict],
    industry_trends: list[dict],
    products: list[dict],
    stakeholders: list[dict],
    company_understanding: str,
    api_key: str,
    model: str = "gpt-4o-mini",
) -> dict:
    """ONE LLM call that cross-analyses signals + industry trends + products + personas
    and returns a strategy map: the company's inferred multi-month initiatives, what
    downstream needs each creates, which products fit those needs (direct + indirect),
    and which stakeholder roles own each initiative.

    This is the "connect the dots" layer — it converts isolated signals like
    'biometric auth launched' and 'UPI record highs' into an initiative like
    'scale merchant adoption of new authenticated features' that can anchor the
    per-stakeholder email pitches with genuine strategic reasoning.

    Returns {"inferred_initiatives": [...]}.  Empty on failure so callers can
    gracefully fall back to the old signal-only routing.
    """
    if not tagged_signals and not industry_trends:
        return {"inferred_initiatives": []}
    if not products:
        return {"inferred_initiatives": []}

    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    signals_block = json.dumps(tagged_signals, ensure_ascii=False, indent=2)
    trends_block = json.dumps(industry_trends[:6], ensure_ascii=False, indent=2) if industry_trends else "(none provided)"
    products_block = json.dumps(
        [{"name": p.get("name", ""), "description": (p.get("description") or "")[:300]} for p in products],
        ensure_ascii=False, indent=2,
    )
    stakeholder_roles = sorted({(s.get("role") or "").strip() for s in stakeholders if s.get("role")})
    roles_block = "\n".join(f"  - {r}" for r in stakeholder_roles) or "  (none)"

    prompt = f"""You are a senior B2B strategy analyst at "{user_company}". Your job is to CROSS-ANALYSE the isolated signals and industry trends below and infer the BUSINESS INITIATIVES driving {company_name} right now. An initiative is a multi-month goal or program that multiple signals collectively point to — NOT a restatement of a single signal.

Example of good inference:
  Signals: "biometric UPI auth launched", "UPI transactions hit record highs", "targeting expansion in merchants"
  → Initiative: "Scale merchant adoption of next-gen secure payment features"
  → Downstream needs: adoption campaigns for new features; merchant-facing creative at scale
  → Product fit (indirect): Interactive Ads (playable explainers drive feature adoption by letting merchants try the feature inside the ad)

COMPANY: {company_name}
TARGET SECTOR: {target_industry or '(unknown)'}

PRE-COMPUTED COMPANY UNDERSTANDING:
{company_understanding or '(none)'}

COMPANY-SPECIFIC SIGNALS (tagged):
{signals_block}

MACRO INDUSTRY TRENDS (from the sector):
{trends_block}

{user_company}'S PRODUCT CATALOG:
{products_block}

STAKEHOLDER ROLES being emailed at {company_name}:
{roles_block}

TASK — return 1-4 initiatives, ranked most-likely first. For each:
  - `initiative`: 6-10 word title describing the multi-month program.
  - `narrative`: 2-3 sentences doing the CROSS-ANALYSIS — which 2+ signals/trends together imply this initiative, and why. This is the connective reasoning, not a restatement.
  - `supporting_signals`: list of ≥2 exact verbatim phrases, each copied literally from either the SIGNALS or INDUSTRY TRENDS blocks above. ≥2 is REQUIRED — initiatives with < 2 supporting signals are speculation and must be DROPPED.
  - `downstream_needs`: 2-4 concrete operational needs this initiative creates (e.g. "merchant-facing creative at scale", "feature-adoption campaigns for new users", NOT "better marketing").
  - `product_fits`: which products from the catalog could address the downstream needs. For each: {{"product": "EXACT catalog name", "fit_reason": "concrete MECHANISM (how the product does the work) — NOT a value-prop slogan", "directness": "direct" | "indirect"}}. "direct" = the product obviously solves the need; "indirect" = the product solves a related need that compounds into the initiative. Include 1-3 product_fits per initiative.
  - `owning_personas`: list of stakeholder roles from the list above that would own/champion this initiative. Use the EXACT role strings from that list.

STRICT RULES:
1. Every supporting_signal MUST appear verbatim in the input blocks. No paraphrase, no invention.
2. Every initiative must have ≥2 supporting_signals. If you can't cite 2, DROP the initiative — do not pad.
3. Every fit_reason must name a concrete mechanism (what the product actually DOES). Slogans like "drives engagement", "boosts awareness", "enhances ROI" are REJECTED.
4. owning_personas must be EXACT roles from the stakeholder list above. If no listed role owns the initiative, leave owning_personas as an empty array rather than invent roles.
5. 1-4 initiatives total. Prefer fewer high-quality initiatives over many shallow ones.

Return ONLY this JSON object:
{{
  "inferred_initiatives": [
    {{
      "initiative": "...",
      "narrative": "...",
      "supporting_signals": ["...", "..."],
      "downstream_needs": ["...", "..."],
      "product_fits": [
        {{"product": "...", "fit_reason": "...", "directness": "direct"}}
      ],
      "owning_personas": ["..."]
    }}
  ]
}}"""

    try:
        resp = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=1800,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        # Validate & prune: drop any initiative with < 2 supporting_signals
        inits = [
            i for i in (data.get("inferred_initiatives") or [])
            if isinstance(i, dict) and isinstance(i.get("supporting_signals"), list)
            and len(i["supporting_signals"]) >= 2
        ]
        return {"inferred_initiatives": inits}
    except Exception as e:
        logger.warning("Strategy inference failed for %s: %s", company_name, e)
        return {"inferred_initiatives": []}


def _assign_strategy_to_stakeholders(
    stakeholders: list[dict],
    inferred_initiatives: list[dict],
) -> list[dict | None]:
    """Route each stakeholder to the most role-appropriate initiative.

    Returns a parallel list where out[i] is the initiative dict assigned to
    stakeholders[i], or None if no usable assignment. When multiple stakeholders
    match the same initiative, we try to spread them across initiatives too so
    the final emails stay diverse.
    """
    if not inferred_initiatives:
        return [None] * len(stakeholders)

    def _role_match(role: str, owners: list[str]) -> int:
        """Simple case-insensitive substring match score. Higher = better."""
        role_l = (role or "").lower()
        if not role_l:
            return 0
        score = 0
        for o in owners or []:
            ol = (o or "").lower().strip()
            if not ol:
                continue
            if ol == role_l:
                score = max(score, 100)
            elif ol in role_l or role_l in ol:
                score = max(score, 70)
            elif any(tok in role_l for tok in ol.split() if len(tok) > 3):
                score = max(score, 40)
        return score

    # Build a (stakeholder_idx, initiative_idx, score) preference matrix
    assignments: list[dict | None] = [None] * len(stakeholders)
    init_use_count = [0] * len(inferred_initiatives)

    order = list(range(len(stakeholders)))
    for idx in order:
        role = stakeholders[idx].get("role", "")
        scored = []
        for j, init in enumerate(inferred_initiatives):
            base = _role_match(role, init.get("owning_personas") or [])
            # Spread: penalize initiatives already heavily used so diversity wins ties
            spread_penalty = init_use_count[j] * 15
            scored.append((base - spread_penalty, j))
        # Always take the highest-scored initiative — when no role matches (base=0 for
        # every initiative), the spread penalty alone picks the least-used initiative,
        # which guarantees every stakeholder gets a strategy hook. The prompt tells the
        # LLM to acknowledge an indirect/weak fit rather than force-fit, so low-score
        # assignments degrade to "here's the strategic context, but it's not a perfect
        # fit for this role" rather than silently falling back to signal-only routing.
        scored.sort(reverse=True)
        _, best_j = scored[0]
        assignments[idx] = inferred_initiatives[best_j]
        init_use_count[best_j] += 1

    return assignments


def _build_trend_section(trend_context: dict | None, company_name: str) -> str:
    """Build the macro-trends prompt section for email generation (empty string if none)."""
    if not trend_context or not trend_context.get("macro_trends"):
        return ""
    classified = trend_context.get("classified_industry", "")
    top_trends = trend_context["macro_trends"][:4]
    trends_text = json.dumps(top_trends, indent=2, ensure_ascii=False)
    return (
        f"═══ MACRO INDUSTRY TRENDS ({classified}) ═══\n"
        f"These are current macro trends affecting {company_name}'s industry, freshly "
        f"synthesised from the last 48h of sector news.\n\n"
        f"HOW TO USE THESE TRENDS:\n"
        f"1. If TAGGED_SIGNALS above has one or more FRESH (≤12 months old) company-specific "
        f"events, LEAD the email with that event and use ONE industry trend as reinforcement — "
        f"'this comes alongside the broader sector shift toward X, which puts extra pressure on "
        f"companies like {company_name}'.\n"
        f"2. If TAGGED_SIGNALS is empty, or every signal is older than 12 months (stale), then "
        f"the industry trend IS the pitch — open with the most relevant trend from the list below, "
        f"explain why {company_name} will feel its impact given what you know about them, and "
        f"position the product as the response. Do NOT open with a stale company event.\n"
        f"3. Pick trends that naturally connect to this stakeholder's role — a CFO cares about "
        f"cost_pressure / funding_climate / m_and_a trends; a CTO cares about technology_disruption "
        f"/ regulatory_change on tech; a CMO cares about demand_shift / competitive_pressure.\n"
        f"4. NEVER force-fit a trend that is irrelevant to {company_name}'s specific situation.\n\n"
        f"{trends_text}\n\n"
    )


def _llm_generate_single_email(
    company_name: str,
    target_industry: str,
    company_block: str,
    company_understanding: str,
    tagged_signals: list[dict],
    stakeholder: dict,
    products: list[dict],
    user_company: str,
    api_key: str,
    previous_failure: str = "",
    model: str = "gpt-4o-mini",
    user_sender_name: str = "",
    trend_context: dict | None = None,
    siblings: list[dict] | None = None,
    assigned_signal_idx: int | None = None,
    strategy_hook: dict | None = None,
    icp_persona_titles: list[str] | None = None,
) -> dict:
    """ONE LLM call for ONE stakeholder. Returns the email dict directly."""
    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    industry_clause = f' (target sector: {target_industry})' if target_industry else ''
    products_block = json.dumps(products, indent=2, ensure_ascii=False)
    signals_block = json.dumps(tagged_signals, indent=2, ensure_ascii=False)
    stakeholder_block = json.dumps(stakeholder, indent=2, ensure_ascii=False)

    # Persona tone guidance derived from the tagger. Controls the angle of the
    # email: decision-makers care about ROI/risk/competitive position;
    # end-users care about daily workflow and concrete output; leader-users
    # (both) want strategic value with a hands-on hook.
    tags = stakeholder.get("persona_tags") or ["end_user"]
    if "decision_maker" in tags and "end_user" in tags:
        persona_hint = (
            "PERSONA = LEADER-USER (both buyer and hands-on user). Open with "
            "strategic value tied to the event, then show the concrete workflow "
            "gain they will personally experience. Tone: confident, executive, "
            "but specific about what they would actually DO with the product."
        )
    elif "decision_maker" in tags:
        persona_hint = (
            "PERSONA = DECISION-MAKER (signs the cheque, may not touch the tool "
            "daily). Frame ROI, risk, competitive position, margin/capex — "
            "board-level language. No tutorial-level detail."
        )
    else:
        persona_hint = (
            "PERSONA = END-USER (uses the product in daily work, doesn't own "
            "the budget). Frame workflow gain, time saved, concrete outputs "
            "they'd generate. Ground-level tone. Avoid board-level abstractions."
        )

    # Salutation — pre-compute so the LLM doesn't leave `[First name]` placeholder
    # in the final body when stakeholder.name is empty (e.g. when only a role like
    # "Country Head" was discovered). Use first token of name if name is a person,
    # else fall back to the role itself, else a generic "Hello,".
    _sh_name = (stakeholder.get("name") or "").strip()
    _sh_role = (stakeholder.get("role") or "").strip()
    _is_role_based = stakeholder.get("source") == "icp_fallback" or "(role-based)" in _sh_name
    _first_name, _ = _split_name(_sh_name)
    if _is_role_based:
        # Role-based synthetic contact — address by role title, not fake name
        salutation = f"Dear {_sh_role}," if _sh_role else "Hello,"
    elif _first_name and not _first_name.lower().startswith(("the ", "chief ", "head ", "director", "vp ", "country ")):
        salutation = f"Dear {_first_name},"
    elif _sh_role:
        salutation = f"Dear {_sh_role},"
    elif _sh_name:
        salutation = f"Dear {_sh_name},"
    else:
        salutation = "Hello,"

    # Freshness anchors — gives the LLM an absolute date axis so it can distinguish
    # company events ≤6 months (fresh) from stale events, and enforce the "BOTH
    # news + trend" rule when fresh news exists.
    _today = datetime.now(timezone.utc).date()
    _six_months_ago = (_today - timedelta(days=183)).isoformat()
    _today_str = _today.isoformat()

    retry_block = ""
    if previous_failure:
        retry_block = f"\n\nPREVIOUS ATTEMPT FOR THIS STAKEHOLDER FAILED VALIDATION:\n{previous_failure}\n\nFix these issues. Do not change anything else.\n"

    # Sibling awareness — emails are generated in parallel, so without this hint every
    # LLM call independently picks the strongest signal/product and the emails end up
    # looking like copies of each other. Tell the LLM who else is being emailed so it
    # intentionally diversifies the angle.
    siblings_block = ""
    if siblings:
        sibling_lines = "\n".join(
            f'  - {s.get("name", "?")} ({s.get("role", "?")})'
            for s in siblings if s.get("name") or s.get("role")
        )
        if sibling_lines:
            siblings_block = (
                "\n\n═══ DIVERSIFICATION CONSTRAINT — CRITICAL ═══\n"
                f"The following sibling stakeholders at {company_name} are being emailed IN PARALLEL "
                "(one email each, by the same sender, on the same day):\n"
                f"{sibling_lines}\n\n"
                "Your email MUST feel obviously distinct from what the siblings would receive. Rules:\n"
                f"1. **Different opening hook**: pick a signal/event/trend that a {stakeholder.get('role', 'this role')} "
                "would naturally latch onto — NOT the most generic company news that every role would open with. "
                "A CFO should open on capital/margin, a CTO on tech/vendor, a CMO on demand/competitor, "
                "a COO on supply/operations. If another role would pick the same signal, pick a DIFFERENT angle of it.\n"
                "2. **Different subject line pattern**: do NOT start the subject with the same word or phrase "
                "you'd use for a sibling role. Vary the syntax (question vs. statement vs. role-specific "
                "observation vs. event-led phrase).\n"
                "3. **Different product emphasis when possible**: if multiple products score well, pick the one "
                "that best fits THIS role's decision domain — don't default to the company's single 'best' match.\n"
                "4. **Different sentence rhythm**: do not reuse your own signature opening template "
                "('I noticed that...', 'With X happening...', 'Given the recent...') across siblings. Read as if "
                "a different human wrote each email.\n"
                "5. NEVER name the sibling stakeholders in the body. The diversification is for how the email "
                "reads, not for referencing the siblings explicitly.\n"
            )

    # ICP persona priority — the user has declared which titles they specifically
    # want to reach. If this stakeholder's role is in that list (or a close synonym),
    # treat it as a strong priority signal so the email leans more aggressive on the
    # pitch. If not, the email still goes out but the tone can be more exploratory.
    icp_priority_block = ""
    if icp_persona_titles:
        sh_role = (stakeholder.get("role") or "").lower()
        icp_lower = [t.lower() for t in icp_persona_titles]
        is_icp_match = any(
            t == sh_role or t in sh_role or sh_role in t
            for t in icp_lower
        )
        icp_priority_block = (
            "\n\n═══ ICP PERSONA PRIORITY ═══\n"
            f"The user's onboarding declared these titles as their target ICP at {company_name} "
            f"(in priority order): {json.dumps(icp_persona_titles, ensure_ascii=False)}.\n"
            + (
                f"THIS STAKEHOLDER'S ROLE MATCHES the ICP list — they are a primary target. "
                "Be direct and confident: pitch the top product with a sharp call to action.\n"
                if is_icp_match else
                f"THIS STAKEHOLDER'S ROLE IS NOT ON the ICP list. Keep the pitch lighter and more "
                "exploratory — position the product as relevant to their domain without assuming "
                "they are the budget-owner. Do not exaggerate urgency.\n"
            )
        )

    # Primary-signal pin — the orchestrator optionally assigns each stakeholder a
    # different primary signal so roles don't all open with the same headline event.
    primary_signal_hint = ""
    if (
        assigned_signal_idx is not None
        and tagged_signals
        and 0 <= assigned_signal_idx < len(tagged_signals)
    ):
        pinned = tagged_signals[assigned_signal_idx]
        primary_signal_hint = (
            "\n\nPRIMARY SIGNAL ASSIGNMENT (orchestrator-pinned for role diversity):\n"
            f"Build block (A) of the body around THIS specific tagged signal: "
            f"{json.dumps(pinned, ensure_ascii=False)}\n"
            "You may still reference other signals in block (B)/(C), but the OPENING must anchor on this one. "
            "If the pinned signal is genuinely irrelevant to this role, fall back to the next-best match and "
            "note why in the linkage sentence — but do NOT default to the same signal your siblings would pick.\n"
        )

    # Strategy hook — output from the cross-analysis agent (_llm_infer_strategy).
    # When present, this is the strategic "why" behind the pitch. It's more powerful
    # than the primary_signal_hint because it comes from multi-signal reasoning, not
    # from a single headline. Block (B) must anchor on the narrative; block (C) must
    # pitch the matched product using the fit_reason as the mechanism.
    strategy_hook_block = ""
    if strategy_hook and isinstance(strategy_hook, dict) and strategy_hook.get("initiative"):
        init_title = strategy_hook.get("initiative", "")
        narrative = strategy_hook.get("narrative", "")
        supporting = strategy_hook.get("supporting_signals") or []
        needs = strategy_hook.get("downstream_needs") or []
        fits = strategy_hook.get("product_fits") or []
        owners = strategy_hook.get("owning_personas") or []
        # Pick the best product_fit for this stakeholder — direct first, else indirect,
        # else first item. The LLM is told to pitch this product specifically.
        top_fit = next((f for f in fits if (f.get("directness") or "").lower() == "direct"), None)
        if top_fit is None and fits:
            top_fit = fits[0]

        # Is the stakeholder's role one of the initiative's primary owners? If not, the
        # LLM needs to frame the pitch as "adjacent relevance" rather than pretending the
        # stakeholder owns this initiative directly.
        _sh_role_lower = (stakeholder.get("role") or "").lower()
        is_primary_owner = any(
            _sh_role_lower and (
                (o or "").lower() == _sh_role_lower
                or (o or "").lower() in _sh_role_lower
                or _sh_role_lower in (o or "").lower()
            )
            for o in owners
        )
        ownership_note = (
            "This stakeholder's role IS in owning_personas — frame the pitch as them owning or championing the initiative directly."
            if is_primary_owner else
            "This stakeholder's role is NOT in owning_personas (primary owners: "
            + (", ".join(owners) if owners else "unspecified")
            + "). Do NOT pretend they own this initiative. Frame it as adjacent relevance: "
            "'your counterpart in [function] is driving this initiative; the reason I'm reaching out to you "
            "specifically is [how their role intersects — e.g. budget approval, technical sign-off, cross-functional "
            "visibility]'. Keep the strategic context but be honest that the initiative is owned elsewhere."
        )

        strategy_hook_block = (
            "\n\n═══ STRATEGY HOOK — CROSS-ANALYSIS RESULT ═══\n"
            f"Another agent has cross-analysed the signals + industry trends + product catalog for "
            f"{company_name} and inferred this specific INITIATIVE as the strategic backbone for this outreach:\n\n"
            f"INITIATIVE: {init_title}\n"
            f"CROSS-ANALYSIS NARRATIVE (the 'connect-the-dots' reasoning): {narrative}\n"
            f"SUPPORTING SIGNALS (≥2, each appears verbatim in the intelligence above): "
            f"{json.dumps(supporting, ensure_ascii=False)}\n"
            f"DOWNSTREAM NEEDS this initiative creates: {json.dumps(needs, ensure_ascii=False)}\n"
            + (
                f"RECOMMENDED PRODUCT (with fit mechanism): "
                f"{json.dumps(top_fit, ensure_ascii=False)}\n"
                if top_fit else ""
            )
            + f"OWNERSHIP CHECK: {ownership_note}\n"
            + "HOW TO USE THIS:\n"
            "1. Block (B) MUST anchor on the CROSS-ANALYSIS NARRATIVE above — your linkage sentence should "
            "read like you figured out the initiative yourself by connecting the signals. Do NOT just "
            "restate one signal; show the cross-analysis reasoning in plain language.\n"
            "2. Block (C) MUST pitch the RECOMMENDED PRODUCT using its `fit_reason` as the mechanism. Say "
            "what the product actually DOES, not what outcome it delivers.\n"
            "3. If `directness` is 'indirect', explicitly acknowledge the indirect path — e.g. 'this isn't "
            "obvious at first, but because you're scaling X, Y falls out of that'. Don't pretend an "
            "indirect fit is a direct fit.\n"
            "4. Honour the OWNERSHIP CHECK above. Honesty about who owns what builds credibility; "
            "pretending everyone owns everything destroys it.\n"
            "5. Do NOT override this initiative with a different one even if another signal looks shinier. "
            "The orchestrator has already assigned initiatives across stakeholders for diversity.\n"
        )

    sign_off_name = user_sender_name or "[Your Name]"

    prompt = f"""You are a senior B2B sales strategist at "{user_company}". Write ONE personalized outreach email to the stakeholder below at "{company_name}"{industry_clause}.

{persona_hint}

Follow the EMAIL ENGINE BRAIN workflow:
  INPUTS   →   Company Profile + Product Portfolio
  ANALYSIS →   (1) Persona (name + designation)  (2) Product-to-Persona suitability scoring  (3) Relevance: recent events/news
  LINKING  →   Designation ↔ Event ↔ Product  (this is THE core of the email)
  OUTPUT   →   Email body with 4 distinct blocks:
               (A) Actual relevant information (recent/up-to-date)
               (B) Designation-Event-Product linkage
               (C) What the product does and how it helps them (concretely)
               (D) Target signal: 15-minute call CTA

═══ COMPANY PROFILE BLOCK ═══
{company_block}

Pre-computed company understanding:
{company_understanding}

Pre-tagged recent signals (use verbatim_phrase values for cited_signals; these are the "events"):
{signals_block}

═══ PRODUCT PORTFOLIO BLOCK — {user_company}'s offerings ═══
{products_block}

═══ HOW TO USE {company_name}'s OWN PRODUCTS ═══
The COMPANY PROFILE BLOCK above contains a "TARGET COMPANY'S OWN PRODUCTS" section (if scrapegraph found their catalog).
REQUIRED when that section is present: name one of {company_name}'s specific products or categories in block (B).
This is the bridge: their product → the trigger signal → your offering's mechanism.

Examples of good bridges:
  - "With FT TMS managing 360° freight operations from procurement to billing, the ₹120Cr investment puts pressure on the analytics layer underneath it — that's exactly where [your product] maps vendor performance data against live rate benchmarks."
  - "Given your RTE meals are distributed across Gulf and European modern trade, the raw material cost pressure from your Surat expansion maps directly to what Procurement Intelligence tracks across 40+ commodity categories."
  - "Your FT Procurement platform connects 4000+ pre-vetted LSPs — Competitive Intelligence can tell you which of those LSPs your rivals are quietly consolidating with before you see the rate impact."

HARD: If the "TARGET COMPANY'S OWN PRODUCTS" section is present and non-empty, at least ONE bullet in block (B) must reference a specific product or category from that section by name. If the section is absent, skip this rule.

{_build_trend_section(trend_context, company_name)}═══ TARGET STAKEHOLDER (Persona) ═══
{stakeholder_block}
{icp_priority_block}
{siblings_block}
{primary_signal_hint}
{strategy_hook_block}
{retry_block}

STEP 1 — PERSONA ANALYSIS
Identify what this designation cares about day-to-day. Map the role to its decision domain:
  • CEO/MD/Founder     → strategy, growth, competitive position, M&A
  • CFO/Finance Head   → margins, cost, capital, risk, compliance cost
  • CTO/CIO/Tech Head  → tech stack, scale, vendor landscape, build-vs-buy
  • CMO/Marketing Head → category trends, competitor moves, demand signals
  • COO/Operations     → supply chain, efficiency, procurement
  • CHRO/HR Head       → workforce, talent, org design
  • Compliance/Legal   → regulatory change, risk exposure
  • Procurement/Sourcing → supplier intel, category pricing, alternatives

STEP 2 — PRODUCT-TO-PERSONA SUITABILITY
Score EVERY product 0-100 on: (role_fit × 0.5) + (event_fit × 0.3) + (value_prop_fit × 0.2).
  • role_fit = does this product's target_roles include this designation's domain?
  • event_fit = does any tagged signal match the product's relevant_event_types?
  • value_prop_fit = does the product's value prop solve a problem this role owns?
The TOP product (highest score) is what you'll pitch. Never fabricate a fit — if the top score is <50, the email becomes a softer exploratory pitch around the role-nearest product.

STEP 3 — DESIGNATION-EVENT-PRODUCT LINKAGE (most important)
Build the core reasoning: how does this stakeholder's role connect to the specific event, and what does the top product concretely DO about it?
Express this as a natural sentence — NOT as a fill-in-the-blank template. Avoid the phrase "directly helps by".
This reasoning becomes the spine of block (B).

STEP 3.5 — SIGNAL FRESHNESS AUDIT (determines block-A source)
Today's date is {_today_str}. A company-specific signal is **FRESH** only if its verbatim_phrase mentions, implies, or is supported by a date ≥ {_six_months_ago} (i.e. last 6 months). A signal older than that is **STALE** and must not be used as a block-A hook.

Based on this cutoff, classify block-A source:
- **MODE_BOTH** (preferred when available) — at least one FRESH company-specific signal exists in tagged_signals. Block (A) MUST open with that fresh company event. Block (B) MUST weave in the most relevant macro industry trend as reinforcement (e.g. "this comes alongside the broader sector shift toward X, which is putting additional pressure on companies like {company_name}"). Both the company event AND the industry trend must appear in the email body — failure to mention BOTH when both are available is a validation error.
- **MODE_TREND_ONLY** — no fresh company signals exist (empty tagged_signals OR every signal is older than {_six_months_ago}). Block (A) opens with the strongest relevant macro industry trend from the MACRO INDUSTRY TRENDS section; state it as a sector reality, NOT as if {company_name} is causing it. Explicitly note that {company_name} operates in this sector so the shift is reaching them. Do NOT invent fresh company events.
- **MODE_NEWS_ONLY** — fresh company signals exist but no macro industry trends were provided in the prompt. Block (A) opens with the fresh company event, block (B) is the role-product linkage without trend reinforcement.

Emit `"block_a_mode": "MODE_BOTH" | "MODE_TREND_ONLY" | "MODE_NEWS_ONLY"` in your JSON response so downstream validators can check alignment.

STEP 4 — WRITE THE EMAIL body as exactly 3 unlabeled paragraphs. Do NOT include any section labels, letters, or markers like "(A)", "(B)", "(C)" in the output — the final email body must contain only the salutation, three plain paragraphs, and the sign-off.

{salutation}

PARAGRAPH 1 — RELEVANT INFORMATION — 2-3 sentences. Source depends on block_a_mode (see STEP 3.5). Pull factual content verbatim from tagged_signals or MACRO INDUSTRY TRENDS as appropriate. No source citations, no "I read that...". NEVER describe a macro sector trend as if the specific company is "experiencing a shift" in it — companies operate WITHIN trends, they don't "experience" sector-wide shifts. Phrase sector trends as "The {target_industry} sector is seeing X" or "Across {target_industry}, Y is becoming standard".

PARAGRAPH 2 — LINKAGE + MECHANISM — structured as 3-4 tight bullet points (≤18 words each). No label or prefix before this paragraph:

  Bullet 1 — PRODUCT BRIDGE:
    If "TARGET COMPANY'S OWN PRODUCTS" is present: start with one of their specific product/category names and state what CHANGES IN THEIR WORKFLOW as a result of the trigger signal. Do not say "your role is critical" or "this is important" — say what actually shifts operationally.
    Good: "With FT TMS managing 360° freight ops, the Tata investment puts pressure on the rate-benchmarking layer underneath it."
    Bad: "With FT Visibility providing tracking, your role in optimizing this investment is critical."
    If the section is absent: start with bullet 2 instead.

  Bullet 2 — ROLE-SPECIFIC IMPLICATION:
    One specific consequence of the trigger signal for THIS stakeholder's decision domain — not for "the company" generically.
    Good (CEO): "A ₹120Cr infusion at this stage typically accelerates vendor lock-in decisions — the window to benchmark alternatives narrows fast."
    Bad: "This funding emphasizes the need for data-driven insights." (generic filler — FORBIDDEN)

  Bullet 3 — YOUR PRODUCT'S MECHANISM:
    Name your top matched product ONCE and state the concrete mechanism — what it actually DOES, not the outcome it delivers.
    Good: "Procurement Intelligence maps transporter rate volatility across corridors and flags contract renegotiation windows before rate spikes hit."
    Bad: "Procurement Intelligence empowers you to make informed supply chain decisions." (outcome slogan — FORBIDDEN)

  Bullet 4 — PROOF POINT (optional):
    Only include if a real case study exists in the product catalog. Quote the stat or outcome verbatim. If none fits, omit this bullet entirely — do NOT invent numbers.

  **RULES for paragraph 2**:
  - MUST be bullet points. No flowing paragraph.
  - Every bullet must contain NEW information — do NOT restate paragraph 1's signal in different words.
  - Name YOUR top matched product ONCE across all bullets. Do not repeat it.
  - Do NOT use the phrase "directly helps by" anywhere.
  - Do NOT write generic filler bullets like "this emphasizes the need for insights" or "your role is critical in navigating this."

PARAGRAPH 3 — 15-MIN CALL CTA + FOLLOW-UP ASK — 2-3 sentences in a single closing paragraph. No label or prefix:
  - FIRST, request a specific 15-minute call (propose framing, not date). Optionally offer a 2-page snapshot as alternative. Low-pressure.
  - THEN, end with an explicit invitation for a reply even if a call isn't the right format — use a warm, casual line like "Either way, would love to hear your thoughts." or "Would really appreciate your response, even a quick yes/no helps." or "Either way, happy to hear where you stand on this." Vary the exact wording per email — do NOT reuse the same phrase across siblings.
  - The follow-up ask is MANDATORY. It must appear in block (C) of every email. Its purpose is to give the recipient a low-friction exit (reply vs. book a call) so even non-call-ready prospects engage.

Best regards,
{sign_off_name}
{user_company}

Return ONLY this JSON object:
{{
  "stakeholder_name": "EXACT name",
  "stakeholder_role": "EXACT role",
  "persona_domain": "1-line summary of what this designation cares about",
  "matched_products": [
    {{"product": "EXACT catalog name", "score": 85, "role_fit": 90, "event_fit": 80, "value_prop_fit": 85, "reason": "1-sentence rationale"}}
  ],
  "linkage": "The designation-event-product sentence from STEP 3",
  "block_a_mode": "MODE_BOTH|MODE_TREND_ONLY|MODE_NEWS_ONLY",
  "subject": "5-10 word subject line referencing the event or the role's pain point (no source citations, no product name dump)",
  "body": "full 4-block email body following the format above",
  "cited_signals": ["AT LEAST 2 short verbatim phrases from the COMPANY PROFILE BLOCK — each must appear literally in the intelligence above; empty array will be REJECTED"]
}}

HARD RULES:
1. Body is EXACTLY 3 unlabeled paragraphs between salutation and sign-off. Do NOT prefix any paragraph with "(A)", "(B)", "(C)", or any letter/number label.
2. Paragraph 2 MUST be bullet points (•). No flowing paragraph for paragraph 2.
3. Paragraph 2 MUST mention the top matched_product by its EXACT catalog name exactly ONCE across all bullets. Subsequent references use pronouns or descriptive phrases ("it", "the format", "this approach"), never the catalog name again.
4. NEVER use the phrase "directly helps by" anywhere in the email body.
5. Paragraph 3 MUST explicitly request a 15-minute call.
6. No source citations in the body ("(yfinance)", "according to Reuters", etc.).
7. No fabricated personal touches (no "I saw your LinkedIn post", no fake quotes).
8. Every factual claim in the body (numbers, dates, named events, financial figures, strategic moves, people) MUST trace back to a verbatim phrase in the COMPANY PROFILE BLOCK. If you cannot find a supporting phrase, DO NOT make the claim.
9. NEVER invent statistics, percentages, or improvement figures about your own products or outcomes (e.g. "our clients see 30% improvement"). If a case_study in the PRODUCT PORTFOLIO block contains a real stat, you may quote it verbatim. If no real stat exists, describe the mechanism instead — no invented numbers.
10. cited_signals MUST contain AT LEAST 2 non-empty verbatim phrases from the COMPANY PROFILE BLOCK.
11. Subject line must NOT be generic ("Exploring a partnership") — it must reference the event or role's concern.
12. Tone calibrated to PERSONA hint above (decision-maker vs end-user vs leader-user) AND to role domain (strategic for C-suite, numerical for finance, technical for tech, workflow for ICs).
13. Sign off EXACTLY: "Best regards,\\n{sign_off_name}\\n{user_company}"
14. **Salutation**: use the pre-computed salutation line above ("{salutation}") VERBATIM. Never emit `[First name]`, `[Name]`, or any other placeholder — the salutation has already been resolved for you.
15. **Mode alignment — HARD RULE**: The `block_a_mode` you emit MUST match the body. If MODE_BOTH, both a fresh company-specific signal AND a macro industry trend must appear in the body (paragraph 1 anchors on the company signal, paragraph 2 weaves the trend). If MODE_TREND_ONLY, no fabricated company events. If MODE_NEWS_ONLY, no trend references.
16. **No sector-shift attribution to company**: phrases like "{company_name} is experiencing a shift where..." are FORBIDDEN when the shift is actually sector-wide. Use "the {target_industry} sector is seeing X" or "{company_name} operates in a market where Y is becoming standard" instead.

Return ONLY the JSON object."""
    # Retry on rate limits with bounded backoff. The TPM ceiling on gpt-4o-mini
    # (200k) is easy to saturate when we fan out 6+ stakeholder emails in parallel
    # with long prompts. Without retry, one 429 mid-batch leaves that stakeholder
    # with no draft at all — the visible "email getting skipped" symptom.
    try:
        from openai import RateLimitError, APIError
    except Exception:
        RateLimitError = APIError = Exception  # type: ignore

    max_retries = 5
    for attempt in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=1400,
            )
            result = json.loads(resp.choices[0].message.content or "{}")
            return result
        except RateLimitError as e:
            if attempt >= max_retries - 1:
                logger.warning(
                    "Email brain rate-limited after %d retries for %s",
                    max_retries, stakeholder.get("name"),
                )
                return {"error": f"RateLimitError: {e}", "stakeholder_name": stakeholder.get("name", ""), "stakeholder_role": stakeholder.get("role", "")}
            # Exponential backoff: 2s, 4s, 8s, 16s between attempts. Long enough
            # to clear a TPM-window refill without being user-visible.
            wait = 2 ** (attempt + 1)
            logger.info("Rate limit on %s, retry %d/%d in %ds",
                        stakeholder.get("name"), attempt + 1, max_retries, wait)
            time.sleep(wait)
        except APIError as e:
            # Transient server-side errors — retry once, otherwise give up.
            if attempt >= 2:
                logger.exception("Email brain API error for %s", stakeholder.get("name"))
                return {"error": f"{type(e).__name__}: {e}", "stakeholder_name": stakeholder.get("name", ""), "stakeholder_role": stakeholder.get("role", "")}
            time.sleep(1 + attempt)
        except Exception as e:
            logger.exception("Email brain single-email call failed for %s", stakeholder.get("name"))
            return {"error": f"{type(e).__name__}: {e}", "stakeholder_name": stakeholder.get("name", ""), "stakeholder_role": stakeholder.get("role", "")}
    # Unreachable but keeps the type checker happy.
    return {"error": "retry loop exhausted", "stakeholder_name": stakeholder.get("name", ""), "stakeholder_role": stakeholder.get("role", "")}


# ─── Follow-up script generation ────────────────────────────────────────────
#
# Two modes, same LLM + same retry loop as _llm_generate_single_email:
#
#   same_signal  — contact didn't reply; write a SHORT follow-up thread reply
#                  that acknowledges the previous email once, adds ONE new angle
#                  on the same trigger, then closes with a low-friction CTA.
#
#   new_signal   — a different trigger has appeared for this company; write a
#                  FRESH outreach using the new trigger (same 3-block structure
#                  as original emails).  The previous outreach is acknowledged
#                  only in the subject so the recipient can connect the dots.
#
# Output JSON shape is identical to _llm_generate_single_email so the desktop
# batch infrastructure can handle follow-ups without any changes.

_FOLLOWUP_OPENERS = [
    "Circling back on my previous note —",
    "Wanted to resurface my earlier message —",
    "Following up on what I sent across last week —",
    "Checking back in on my earlier note —",
    "Quick nudge on my previous email —",
    "Dropping a line again on my earlier outreach —",
]


def generate_followup_script(
    *,
    company_name: str,
    target_industry: str,
    contact_name: str,
    contact_role: str,
    original_subject: str,
    original_body: str,
    trigger_title: str,           # trigger that prompted the original email
    trigger_signal: str,          # event_type of the original trigger
    tagged_signals: list[dict],   # signals from the cached brain output (may be empty)
    company_understanding: str,
    user_company: str,
    user_sender_name: str,
    products: list[dict],
    api_key: str,
    new_trigger_title: str = "",  # non-empty → new_signal mode
    new_trigger_signal: str = "",
    model: str = "gpt-4o-mini",
    attempt: int = 1,             # 1-based sequence position — drives opener rotation
) -> dict:
    """Generate a follow-up email using the same EMAIL ENGINE BRAIN prompt structure.

    Returns a dict with the same shape as _llm_generate_single_email:
      subject, body, matched_products, cited_signals, stakeholder_name,
      stakeholder_role, followup_mode ("same_signal" | "new_signal")
    """
    from openai import OpenAI
    client = OpenAI(api_key=api_key)

    is_new_signal = bool(new_trigger_title and new_trigger_signal != trigger_signal)
    followup_mode = "new_signal" if is_new_signal else "same_signal"

    # Merge CMI defaults into products so case_studies are always populated
    _loaded_products = load_products(products)

    # ── Build salutation (same logic as the main brain) ──────────────────────
    _name = (contact_name or "").strip()
    _role = (contact_role or "").strip()
    _first_name, _ = _split_name(_name)
    if _first_name and not _first_name.lower().startswith(
        ("the ", "chief ", "head ", "director", "vp ", "country ")
    ):
        salutation = f"Dear {_first_name},"
    elif _role:
        salutation = f"Dear {_role},"
    elif _name:
        salutation = f"Dear {_name},"
    else:
        salutation = "Hello,"

    sign_off = user_sender_name or "[Your Name]"
    signals_block = json.dumps(tagged_signals, indent=2, ensure_ascii=False)
    industry_clause = f" (sector: {target_industry})" if target_industry else ""

    # ── Opener rotation (same-signal only) ───────────────────────────────────
    _opener = _FOLLOWUP_OPENERS[(attempt - 1) % len(_FOLLOWUP_OPENERS)]

    # ── Role-aware product filtering ──────────────────────────────────────────
    # Skip products whose target_roles have zero overlap with contact_role so we
    # never pitch procurement intelligence to an iOS developer, etc.
    _role_lower = (contact_role or "").lower()
    _relevant_products = [
        p for p in _loaded_products
        if not p.get("target_roles") or any(
            (tr or "").lower() in _role_lower or _role_lower in (tr or "").lower()
            for tr in (p.get("target_roles") or [])
        )
    ] or _loaded_products  # fallback to full list if nothing matches

    _filtered_products_block = json.dumps(
        [{"name": p.get("name", ""),
          "value_prop": (p.get("value_prop") or "")[:200],
          "target_roles": p.get("target_roles") or [],
          "case_studies": p.get("case_studies") or []}
         for p in _relevant_products],
        indent=2, ensure_ascii=False,
    )

    # ── SAME-SIGNAL prompt ────────────────────────────────────────────────────
    if not is_new_signal:
        prompt = f"""You are a senior B2B sales strategist at "{user_company}". You previously sent the outreach email below to {contact_name or contact_role or "a stakeholder"} ({contact_role}) at "{company_name}"{industry_clause} and have not received a reply.

Your task: write a SHORT FOLLOW-UP email (90-130 words total body) structured as 3 parts:

PART A — Acknowledgement (1 sentence):
Start with this exact opener verbatim: "{_opener}" then complete it by referencing the subject of your previous email naturally. Do NOT use any other opening phrase.

PART B — New angle (3-4 bullet points, each ≤15 words):
Pick ONE angle from TAGGED_SIGNALS or COMPANY_UNDERSTANDING that was NOT in the original email.
Format as tight bullets, e.g.:
  • [specific insight about {company_name} tied to the trigger]
  • [what {user_company} specifically does about it — name the mechanism, not the outcome]
  • [one concrete proof point or case study if available]
Do NOT restate the original email. Do NOT use the phrase "directly helps by".

PART C — CTA (1-2 sentences):
Low-friction close — offer a 10-minute call OR ask for a quick reply. Vary the wording; do not use "even a quick reply helps" if attempt > 1.

PREVIOUS EMAIL (context only — do not copy):
Subject: {original_subject}
Body excerpt: {original_body[:400]}

ORIGINAL TRIGGER: {trigger_title} (event_type: {trigger_signal})

COMPANY UNDERSTANDING:
{company_understanding or "(not available)"}

TAGGED SIGNALS:
{signals_block}

RELEVANT PRODUCTS FOR THIS ROLE ({contact_role or "this persona"}):
{_filtered_products_block}

Best regards,
{sign_off}
{user_company}

Return ONLY this JSON:
{{
  "stakeholder_name": "{contact_name or ""}",
  "stakeholder_role": "{contact_role or ""}",
  "subject": "Re: {original_subject}",
  "body": "full follow-up body — Part A (1 sentence), Part B (3-4 bullets), Part C (1-2 sentences). 90-130 words total.",
  "matched_products": [{{"product": "EXACT catalog name from RELEVANT PRODUCTS", "score": 80, "reason": "1-sentence rationale"}}],
  "cited_signals": ["verbatim phrase used as the new angle (at least 1)"],
  "followup_mode": "same_signal"
}}

HARD RULES:
1. Body is 90-130 words total. Part B bullets are tight — ≤15 words each.
2. Part A MUST start with "{_opener}" — no substitutions.
3. Do NOT use the phrase "directly helps by" anywhere.
4. Do NOT repeat the same opening hook or product line from the original email verbatim.
5. cited_signals must contain at least one phrase from TAGGED SIGNALS or COMPANY UNDERSTANDING.
6. matched_products must come from RELEVANT PRODUCTS list above only.
7. Subject must start with "Re: " and use the original subject line exactly.
8. Sign off exactly: "Best regards,\\n{sign_off}\\n{user_company}"
9. Salutation: use "{salutation}" verbatim.
10. NEVER invent statistics, percentages, or improvement figures (e.g. "20% reduction", "30% faster"). If a case_study in the RELEVANT PRODUCTS block contains a real stat, you may quote it verbatim. If no real stat exists, omit numbers entirely — describe the mechanism instead.
Return ONLY the JSON object."""

    # ── NEW-SIGNAL prompt ─────────────────────────────────────────────────────
    else:
        prompt = f"""You are a senior B2B sales strategist at "{user_company}". You previously contacted {contact_name or contact_role or "a stakeholder"} ({contact_role}) at "{company_name}"{industry_clause} about "{trigger_title}". There is now a NEW trigger event at this company: "{new_trigger_title}" (event_type: {new_trigger_signal}).

Your task: write a FRESH outreach email. This is NOT a follow-up thread — it is a new email about a new event.

COMPANY UNDERSTANDING:
{company_understanding or "(not available)"}

TAGGED SIGNALS (NEW trigger + current situation):
{signals_block}

RELEVANT PRODUCTS FOR THIS ROLE ({contact_role or "this persona"}):
{_filtered_products_block}

PERSONA: {contact_role or "decision maker"} at {company_name}

EMAIL FORMAT:

{salutation}

(A) RELEVANT INFORMATION — 2-3 sentences on the NEW trigger ({new_trigger_title}). Pull from TAGGED SIGNALS. No source citations.

(B) LINKAGE + VALUE — structured as 3-4 tight bullets (≤15 words each):
  • [How this trigger directly affects {contact_role}'s decision domain]
  • [What {user_company}'s top matched product specifically DOES — the mechanism, not the outcome]
  • [One concrete proof point or downstream benefit for this role]
  • [Optional: one differentiator or timing reason]
Do NOT use the phrase "directly helps by". Name the product once in the bullets.

(C) CTA — 2 sentences: request a 15-minute call, then a warm reply ask.

Best regards,
{sign_off}
{user_company}

Return ONLY this JSON:
{{
  "stakeholder_name": "{contact_name or ""}",
  "stakeholder_role": "{contact_role or ""}",
  "subject": "compelling 5-10 word subject referencing the new trigger or role pain point",
  "body": "full email body — (A) 2-3 sentences, (B) 3-4 bullets, (C) 2 sentences. 200-260 words total.",
  "matched_products": [{{"product": "EXACT catalog name from RELEVANT PRODUCTS", "score": 85, "reason": "1-sentence rationale"}}],
  "cited_signals": ["at least 2 verbatim phrases from TAGGED SIGNALS above"],
  "followup_mode": "new_signal"
}}

HARD RULES:
1. Block (B) MUST be bullet points — no flowing paragraph.
2. Do NOT use the phrase "directly helps by".
3. matched_products must come from RELEVANT PRODUCTS list only.
4. Block (C) MUST request a 15-minute call and include a warm reply ask.
5. cited_signals MUST contain at least 2 verbatim phrases from TAGGED SIGNALS.
6. No fabricated facts — every claim must trace to TAGGED SIGNALS or COMPANY UNDERSTANDING.
7. NEVER invent statistics, percentages, or improvement figures. If a case_study in RELEVANT PRODUCTS contains a real stat, you may quote it verbatim. If no real stat exists, describe the mechanism instead — no numbers.
8. Sign off exactly: "Best regards,\\n{sign_off}\\n{user_company}"
9. Salutation: use "{salutation}" verbatim.
Return ONLY the JSON object."""

    # ── Retry loop (same as _llm_generate_single_email) ─────────────────────
    try:
        from openai import RateLimitError, APIError
    except Exception:
        RateLimitError = APIError = Exception  # type: ignore

    max_retries = 5
    for _retry in range(max_retries):
        try:
            resp = client.chat.completions.create(
                model=model,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3,
                max_tokens=1400,
            )
            result = json.loads(resp.choices[0].message.content or "{}")
            result["followup_mode"] = followup_mode
            return result
        except RateLimitError as e:
            if _retry >= max_retries - 1:
                logger.warning("Followup brain rate-limited after %d retries", max_retries)
                return {"error": f"RateLimitError: {e}", "followup_mode": followup_mode,
                        "stakeholder_name": contact_name, "stakeholder_role": contact_role}
            wait = 2 ** (_retry + 1)
            logger.info("Rate limit on followup, retry %d/%d in %ds", _retry + 1, max_retries, wait)
            time.sleep(wait)
        except APIError as e:
            if _retry >= 2:
                logger.exception("Followup brain API error")
                return {"error": f"{type(e).__name__}: {e}", "followup_mode": followup_mode,
                        "stakeholder_name": contact_name, "stakeholder_role": contact_role}
            time.sleep(1 + _retry)
        except Exception as e:
            logger.exception("Followup brain call failed")
            return {"error": f"{type(e).__name__}: {e}", "followup_mode": followup_mode,
                    "stakeholder_name": contact_name, "stakeholder_role": contact_role}
    return {"error": "retry loop exhausted", "followup_mode": followup_mode,
            "stakeholder_name": contact_name, "stakeholder_role": contact_role}


# ─── Top-level entry ────────────────────────────────────────────────────────

async def run_email_brain(
    company_name: str,
    target_industry: str,
    user_products: list[dict],
    user_company: str,
    user_sender_name: str = "",
    deep_research_data: Optional[dict] = None,
    report_markdown: str = "",
    trend_context: Optional[dict] = None,
    icp_persona_titles: Optional[list[str]] = None,
    scraped_contact_emails: Optional[list[str]] = None,
) -> dict:
    """Top-level: gather data (or use cached) → tag signals → score products →
    generate emails → validate → optional retry. Returns full result dict.

    report_markdown: optional synthesized markdown report. Used as a fallback
    source for stakeholder names when structured sources (yfinance/Tofler/scrapegraph)
    return empty.
    """
    from backend.config import get_settings
    settings = get_settings()
    if not settings.openai_api_key:
        return {"error": "Email generation is temporarily unavailable. Please contact support.", "emails": []}

    start = time.time()

    def _empty_response(error_msg: str, **extras) -> dict:
        return {
            "error": error_msg,
            "company_name": company_name,
            "target_industry": target_industry,
            "user_company": user_company,
            "company_understanding": "",
            "tagged_signals": [],
            "emails": [],
            "skipped_stakeholders": [],
            "validation_summary": {
                "total_emails": 0, "passed": 0, "failed": 0, "retry_attempted": False,
            },
            "stakeholders_found": 0,
            "products_used": 0,
            "total_time_sec": round(time.time() - start, 1),
            "generated_at": datetime.now(timezone.utc).isoformat(),
            **extras,
        }

    # Step 1: ensure we have deep research data
    if deep_research_data is None:
        from backend.enrichment.free_deep_research import gather_all_sources
        deep_research_data, _ = await gather_all_sources(company_name, target_industry)

    # Step 2: extract stakeholders (with markdown fallback for sparse cases)
    raw_stakeholders = extract_stakeholders(deep_research_data, report_markdown=report_markdown)
    if not raw_stakeholders:
        # Last resort: synthesise role-based stakeholders from ICP persona titles
        # so emails are always generated even when no named contacts are found
        if icp_persona_titles:
            seen: set[str] = set()
            for title in icp_persona_titles[:10]:
                for part in title.split(","):
                    part = part.strip()
                    if part and part.lower() not in seen:
                        seen.add(part.lower())
                        raw_stakeholders.append({
                            "name": f"{part} (role-based)",
                            "role": part,
                            "source": "icp_fallback",
                        })
                        if len(raw_stakeholders) >= 5:
                            break
                if len(raw_stakeholders) >= 5:
                    break
        if not raw_stakeholders:
            return _empty_response("No stakeholders found in source data")

    # Step 2b: tag every stakeholder as decision_maker / end_user (or both),
    # and enrich with Apollo emails. No role-based filtering — everyone is
    # kept and gets an email tailored to their tag.
    stakeholders, apollo_skipped = enrich_stakeholders_with_apollo(
        company_name, raw_stakeholders, icp_persona_titles=icp_persona_titles
    )
    if not stakeholders:
        return _empty_response(
            "No usable stakeholders found for this company",
            skipped_stakeholders=apollo_skipped,
        )

    # Step 2c: fallback — use any scraped contact email for stakeholders Apollo
    # couldn't find. Tries three sources in priority order:
    #   1. Regex-scraped emails from DDG article text (passed from enricher)
    #   2. LLM-extracted contact_email from scrapegraph profile
    #   3. LLM-extracted contact_email from smart_crawl profile
    _scraped_fallback = ""
    # Source 1: regex emails from enricher (most reliable — actual text scan)
    if scraped_contact_emails:
        # Prefer info@/contact@/sales@ over personal-looking addresses
        for _em in scraped_contact_emails:
            local = _em.split("@")[0].lower()
            if any(local.startswith(p) for p in ("info", "contact", "sales", "hello", "enquir", "mail")):
                _scraped_fallback = _em
                break
        if not _scraped_fallback:
            _scraped_fallback = scraped_contact_emails[0]
    # Source 2: scrapegraph LLM extraction
    if not _scraped_fallback:
        _sg = (deep_research_data or {}).get("scrapegraph") or {}
        _scraped_fallback = (_sg.get("profile") or {}).get("contact_email", "").strip()
    # Source 3: smart_crawl LLM extraction
    if not _scraped_fallback:
        _sc = (deep_research_data or {}).get("smart_crawl") or {}
        _scraped_fallback = (_sc.get("profile") or {}).get("contact_email", "").strip()

    if _scraped_fallback and "@" in _scraped_fallback:
        for s in stakeholders:
            if not s.get("recipient_email"):
                s["recipient_email"] = _scraped_fallback
                s["email_confidence"] = 20
                s["apollo_verified"] = False
                s["_email_source"] = "scraped"
        logger.info(
            "Email brain: used scraped email %s as fallback for %s",
            _scraped_fallback, company_name,
        )

    # Step 3: load + normalize products
    products = load_products(user_products)
    if not products:
        return _empty_response(f"No products in user catalog for {user_company}")

    # Step 4: build validation context
    source_text = build_source_text(deep_research_data)
    valid_product_names = {p["name"].lower() for p in products}
    valid_stakeholder_names = {s["name"].lower() for s in stakeholders}

    # Step 5: one small LLM call for company_understanding + tagged_signals.
    # We pass `report_markdown` into the company block so the LLM anchors
    # signal extraction on the curated Trigger Signals table (dated, source-
    # attributed events) rather than raw RSS noise.
    company_block = _compact_company_block(deep_research_data, report_markdown)
    context = await asyncio.to_thread(
        _llm_generate_context,
        company_name, target_industry, company_block,
        user_company, settings.openai_api_key,
        trend_context=trend_context,
    )
    company_understanding = context.get("company_understanding", "")
    tagged_signals = context.get("tagged_signals", []) or []

    # Step 5b: STRATEGY INFERENCE AGENT — cross-analyses signals + trends + products +
    # personas into a map of inferred multi-month initiatives. Each initiative cites
    # ≥2 supporting signals so the downstream emails can reason about *why* a product
    # fits a persona's current situation instead of just matching signal → product.
    industry_trends = (trend_context or {}).get("macro_trends") or []
    strategy = await asyncio.to_thread(
        _llm_infer_strategy,
        company_name, target_industry, user_company,
        tagged_signals, industry_trends, products, stakeholders,
        company_understanding, settings.openai_api_key,
    )
    inferred_initiatives = strategy.get("inferred_initiatives") or []
    stakeholder_initiatives = _assign_strategy_to_stakeholders(stakeholders, inferred_initiatives)
    logger.info(
        "Email brain strategy for %s: %d initiatives inferred, %d/%d stakeholders routed",
        company_name, len(inferred_initiatives),
        sum(1 for x in stakeholder_initiatives if x is not None), len(stakeholders),
    )

    # Step 6: fan out one LLM call PER stakeholder in parallel
    # Cap concurrency so we don't hammer the OpenAI rate limit on big companies.
    # Env-driven (EMAIL_BRAIN_CONCURRENCY) so the autochain can tune it without
    # redeploying; default 6 preserves previous behavior exactly.
    sem = asyncio.Semaphore(settings.email_brain_concurrency)

    # Diversity routing — prefer the strategy-inferred initiative assignment (Step 5b)
    # over the older round-robin signal pin. The strategy map already spreads
    # stakeholders across distinct initiatives; the signal pin remains a fallback
    # for stakeholders the strategy agent didn't assign.
    num_signals = len(tagged_signals)
    def _siblings_for(idx: int) -> list[dict]:
        return [
            {"name": s.get("name", ""), "role": s.get("role", "")}
            for j, s in enumerate(stakeholders) if j != idx
        ]
    def _assigned_signal_idx(idx: int) -> int | None:
        # If the strategy map already assigned an initiative to this stakeholder,
        # the initiative carries its own supporting signals — skip the round-robin pin
        # to avoid conflicting the LLM with two "open on X" hints.
        if stakeholder_initiatives[idx] is not None:
            return None
        if num_signals == 0:
            return None
        return idx % num_signals

    async def _one(idx: int, stakeholder: dict) -> dict:
        async with sem:
            return await asyncio.to_thread(
                _llm_generate_single_email,
                company_name, target_industry, company_block,
                company_understanding, tagged_signals,
                stakeholder, products, user_company, settings.openai_api_key,
                user_sender_name=user_sender_name,
                trend_context=trend_context,
                siblings=_siblings_for(idx),
                assigned_signal_idx=_assigned_signal_idx(idx),
                strategy_hook=stakeholder_initiatives[idx],
                icp_persona_titles=icp_persona_titles,
            )

    email_results = await asyncio.gather(*[_one(i, s) for i, s in enumerate(stakeholders)])

    # Strip structural block labels (A)/(B)/(C) that LLM sometimes leaks into body
    _block_label_re = __import__("re").compile(r'^\s*\([A-C]\)\s*', __import__("re").MULTILINE)
    for email in email_results:
        if email.get("body"):
            email["body"] = _block_label_re.sub("", email["body"]).strip()

    # Step 7: validate each email; collect the ones that need a retry
    emails: list[dict] = []
    to_retry: list[tuple[int, dict, str]] = []  # (index, stakeholder, feedback)
    for i, email in enumerate(email_results):
        # Attach Apollo-sourced recipient info and persona tags so downstream
        # (UI + desktop) can show decision_maker vs end_user vs leader-user.
        s = stakeholders[i]
        email["recipient_email"]  = s.get("recipient_email", "") or ""
        email["email_confidence"] = int(s.get("email_confidence", 0) or 0)
        email["apollo_verified"]  = bool(s.get("apollo_verified", False))
        email["persona_tags"]     = list(s.get("persona_tags") or ["end_user"])
        if "error" in email and not email.get("subject"):
            # Hard failure for this stakeholder — still emit a stub so the UI shows it
            email["validation"] = {"passed": False, "errors": [email["error"]]}
            emails.append(email)
            continue
        errors = validate_email(email, source_text, valid_product_names, valid_stakeholder_names)
        email["validation"] = {"passed": len(errors) == 0, "errors": errors}
        emails.append(email)
        if errors:
            feedback = "; ".join(errors[:5])
            to_retry.append((i, stakeholders[i], feedback))

    # Step 8: retry only the failed emails, in parallel
    retry_attempted = bool(to_retry)
    if to_retry:
        async def _retry_one(idx: int, stakeholder: dict, feedback: str) -> dict:
            async with sem:
                return await asyncio.to_thread(
                    _llm_generate_single_email,
                    company_name, target_industry, company_block,
                    company_understanding, tagged_signals,
                    stakeholder, products, user_company, settings.openai_api_key,
                    previous_failure=feedback,
                    user_sender_name=user_sender_name,
                    trend_context=trend_context,
                    siblings=_siblings_for(idx),
                    assigned_signal_idx=_assigned_signal_idx(idx),
                    strategy_hook=stakeholder_initiatives[idx],
                )

        retry_results = await asyncio.gather(*[_retry_one(i, s, f) for i, s, f in to_retry])
        for (orig_idx, s_retry, _), new_email in zip(to_retry, retry_results):
            if "error" in new_email and not new_email.get("subject"):
                continue
            # Carry Apollo + persona info onto the retry result
            new_email["recipient_email"]  = s_retry.get("recipient_email", "") or ""
            new_email["email_confidence"] = int(s_retry.get("email_confidence", 0) or 0)
            new_email["apollo_verified"]  = bool(s_retry.get("apollo_verified", False))
            new_email["persona_tags"]     = list(s_retry.get("persona_tags") or ["end_user"])
            new_errors = validate_email(new_email, source_text, valid_product_names, valid_stakeholder_names)
            new_email["validation"] = {"passed": len(new_errors) == 0, "errors": new_errors}
            # Only swap if the retry has strictly fewer errors
            if len(new_errors) < len(emails[orig_idx].get("validation", {}).get("errors", [])):
                emails[orig_idx] = new_email

    # Step 9: build summary
    passed = sum(1 for e in emails if e.get("validation", {}).get("passed"))
    failed = len(emails) - passed

    return {
        "company_name": company_name,
        "target_industry": target_industry,
        "user_company": user_company,
        "company_understanding": company_understanding,
        "tagged_signals": tagged_signals,
        "inferred_initiatives": inferred_initiatives,
        "emails": emails,
        "skipped_stakeholders": apollo_skipped,
        "validation_summary": {
            "total_emails": len(emails),
            "passed": passed,
            "failed": failed,
            "retry_attempted": retry_attempted,
        },
        "stakeholders_found": len(stakeholders),
        "products_used": len(products),
        "total_time_sec": round(time.time() - start, 1),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ─── Streaming variant — yields SSE-ready events as each email completes ────

async def run_email_brain_stream(
    company_name: str,
    target_industry: str,
    user_products: list[dict],
    user_company: str,
    user_sender_name: str = "",
    deep_research_data: Optional[dict] = None,
    report_markdown: str = "",
    trend_context: Optional[dict] = None,
    icp_persona_titles: Optional[list[str]] = None,
    scraped_contact_emails: Optional[list[str]] = None,
):
    """Async generator mirroring `run_email_brain` but yielding progress + per-email
    events as they finish. The caller streams these over SSE so the UI renders
    stakeholder emails the moment each one is drafted — no 5-minute waiting tab.

    Event schema (each yield is a dict):
      {"event": "phase",    "phase": "preparing|enriching|drafting|...", "message": str}
      {"event": "progress", "phase": str, "done": int, "total": int}
      {"event": "strategy", "initiatives": [...]}
      {"event": "email",    "data": {...full email dict including validation...}}
      {"event": "complete", "result": {...final OutreachEmailsResponse shape...}}
      {"event": "error",    "message": str}
    """
    from backend.config import get_settings
    settings = get_settings()
    start = time.time()

    if not settings.openai_api_key:
        yield {"event": "error", "message": "Email generation is temporarily unavailable. Please contact support."}
        return

    try:
        # Step 1: deep research (reuse cached payload if passed in)
        yield {"event": "phase", "phase": "preparing", "message": "Loading company intelligence…"}
        if deep_research_data is None:
            from backend.enrichment.free_deep_research import gather_all_sources
            deep_research_data, _ = await gather_all_sources(company_name, target_industry)

        # Step 2: extract stakeholders
        yield {"event": "phase", "phase": "stakeholders", "message": "Identifying stakeholders…"}
        raw_stakeholders = extract_stakeholders(deep_research_data, report_markdown=report_markdown)
        if not raw_stakeholders:
            yield {"event": "error", "message": "No stakeholders found in source data"}
            return

        # Step 2b: Apollo enrichment
        yield {"event": "phase", "phase": "apollo", "message": f"Resolving emails for {len(raw_stakeholders)} stakeholders via Apollo…"}
        stakeholders, apollo_skipped = await asyncio.to_thread(
            enrich_stakeholders_with_apollo, company_name, raw_stakeholders,
            icp_persona_titles,
        )
        if not stakeholders:
            yield {"event": "error", "message": "No usable stakeholders for this company"}
            return

        # Step 2c: scraped email fallback (mirrors run_email_brain step 2c)
        _scraped_fallback = ""
        if scraped_contact_emails:
            for _em in scraped_contact_emails:
                local = _em.split("@")[0].lower()
                if any(local.startswith(p) for p in ("info", "contact", "sales", "hello", "enquir", "mail")):
                    _scraped_fallback = _em
                    break
            if not _scraped_fallback:
                _scraped_fallback = scraped_contact_emails[0]
        if not _scraped_fallback:
            _sg = (deep_research_data or {}).get("scrapegraph") or {}
            _scraped_fallback = (_sg.get("profile") or {}).get("contact_email", "").strip()
        if not _scraped_fallback:
            _sc = (deep_research_data or {}).get("smart_crawl") or {}
            _scraped_fallback = (_sc.get("profile") or {}).get("contact_email", "").strip()
        if _scraped_fallback and "@" in _scraped_fallback:
            for s in stakeholders:
                if not s.get("recipient_email"):
                    s["recipient_email"] = _scraped_fallback
                    s["email_confidence"] = 20
                    s["apollo_verified"] = False
                    s["_email_source"] = "scraped"

        # Step 3: products
        products = load_products(user_products)
        if not products:
            yield {"event": "error", "message": f"No products in user catalog for {user_company}"}
            return

        source_text = build_source_text(deep_research_data)
        valid_product_names = {p["name"].lower() for p in products}
        valid_stakeholder_names = {s["name"].lower() for s in stakeholders}

        # Step 5: signals + understanding (anchor on report_markdown's curated
        # Trigger Signals table, raw scrapes as secondary)
        yield {"event": "phase", "phase": "signals", "message": "Tagging buying signals…"}
        company_block = _compact_company_block(deep_research_data, report_markdown)
        context = await asyncio.to_thread(
            _llm_generate_context,
            company_name, target_industry, company_block,
            user_company, settings.openai_api_key,
            trend_context=trend_context,
        )
        company_understanding = context.get("company_understanding", "")
        tagged_signals = context.get("tagged_signals", []) or []

        # Step 5b: strategy inference
        yield {"event": "phase", "phase": "strategy", "message": "Cross-analysing signals → initiatives…"}
        industry_trends = (trend_context or {}).get("macro_trends") or []
        strategy = await asyncio.to_thread(
            _llm_infer_strategy,
            company_name, target_industry, user_company,
            tagged_signals, industry_trends, products, stakeholders,
            company_understanding, settings.openai_api_key,
        )
        inferred_initiatives = strategy.get("inferred_initiatives") or []
        yield {"event": "strategy", "initiatives": inferred_initiatives}
        stakeholder_initiatives = _assign_strategy_to_stakeholders(stakeholders, inferred_initiatives)

        # Step 6: fan out — this is where streaming pays off. Use as_completed
        # so each finished email is yielded immediately without waiting on the
        # slowest sibling.
        yield {"event": "phase", "phase": "drafting", "message": f"Drafting {len(stakeholders)} tailored emails…"}

        sem = asyncio.Semaphore(settings.email_brain_concurrency)
        num_signals = len(tagged_signals)

        def _siblings_for(idx: int) -> list[dict]:
            return [
                {"name": s.get("name", ""), "role": s.get("role", "")}
                for j, s in enumerate(stakeholders) if j != idx
            ]
        def _assigned_signal_idx(idx: int) -> Optional[int]:
            if stakeholder_initiatives[idx] is not None:
                return None
            if num_signals == 0:
                return None
            return idx % num_signals

        async def _one(idx: int, stakeholder: dict) -> tuple[int, dict]:
            async with sem:
                email = await asyncio.to_thread(
                    _llm_generate_single_email,
                    company_name, target_industry, company_block,
                    company_understanding, tagged_signals,
                    stakeholder, products, user_company, settings.openai_api_key,
                    user_sender_name=user_sender_name,
                    trend_context=trend_context,
                    siblings=_siblings_for(idx),
                    assigned_signal_idx=_assigned_signal_idx(idx),
                    strategy_hook=stakeholder_initiatives[idx],
                    icp_persona_titles=icp_persona_titles,
                )
            return idx, email

        pending = {
            asyncio.create_task(_one(i, s)): i
            for i, s in enumerate(stakeholders)
        }
        emails_by_idx: dict[int, dict] = {}
        done_count = 0
        total = len(pending)

        import re as _re_stream
        _block_re_stream = _re_stream.compile(r'^\s*\([A-C]\)\s*', _re_stream.MULTILINE)

        for coro in asyncio.as_completed(list(pending.keys())):
            idx, email = await coro
            s = stakeholders[idx]
            # Strip (A)/(B)/(C) block labels LLM sometimes leaks
            if email.get("body"):
                email["body"] = _block_re_stream.sub("", email["body"]).strip()
            # Attach Apollo/persona metadata + run validation
            email["recipient_email"]  = s.get("recipient_email", "") or ""
            email["email_confidence"] = int(s.get("email_confidence", 0) or 0)
            email["apollo_verified"]  = bool(s.get("apollo_verified", False))
            email["persona_tags"]     = list(s.get("persona_tags") or ["end_user"])
            if "error" in email and not email.get("subject"):
                email["validation"] = {"passed": False, "errors": [email["error"]]}
            else:
                errors = validate_email(email, source_text, valid_product_names, valid_stakeholder_names)
                email["validation"] = {"passed": len(errors) == 0, "errors": errors}
            emails_by_idx[idx] = email
            done_count += 1
            yield {"event": "email", "data": email}
            yield {"event": "progress", "phase": "drafting", "done": done_count, "total": total}

        # Assemble final ordered list (stakeholder order, not completion order).
        emails = [emails_by_idx[i] for i in range(total) if i in emails_by_idx]
        passed = sum(1 for e in emails if e.get("validation", {}).get("passed"))
        failed = len(emails) - passed

        result = {
            "company_name": company_name,
            "target_industry": target_industry,
            "user_company": user_company,
            "company_understanding": company_understanding,
            "tagged_signals": tagged_signals,
            "inferred_initiatives": inferred_initiatives,
            "emails": emails,
            "skipped_stakeholders": apollo_skipped,
            "validation_summary": {
                "total_emails": len(emails),
                "passed": passed,
                "failed": failed,
                "retry_attempted": False,
            },
            "stakeholders_found": len(stakeholders),
            "products_used": len(products),
            "total_time_sec": round(time.time() - start, 1),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        yield {"event": "complete", "result": result}

    except Exception as e:
        logger.exception("run_email_brain_stream failed for %s", company_name)
        yield {"event": "error", "message": f"{type(e).__name__}: {e}"}
