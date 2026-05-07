import re
from typing import Any

_DM_PATTERNS = re.compile(
    r"\b(ceo|cto|cfo|coo|cio|cmo|cro|cxo|cso|cdo|chro|chief|"
    r"president|founder|co[-\s]?founder|"
    r"vp|vice[-\s]president|svp|evp|avp|"
    r"head of|director|md|managing director|"
    r"partner|owner|proprietor)\b",
    re.IGNORECASE,
)


def _classify_title(title: str) -> str:
    """Return 'dm' if title suggests decision-maker seniority, else 'eu'."""
    t = title.strip()
    if not t:
        return "eu"
    return "dm" if _DM_PATTERNS.search(t) else "eu"


def _extract_persona_titles(data: dict[str, Any]) -> dict[str, list[str]]:
    """Pull leadership titles from INTEL_SCHEMA and bucket into DM/EU lists.

    Returns { "dm": [...], "eu": [...] } with deduped, display-ready titles.
    """
    dm: list[str] = []
    eu: list[str] = []
    seen_lower: set[str] = set()

    people = data.get("people") or {}
    pools = []
    for k in ("leadership", "board", "advisors"):
        pool = people.get(k) if isinstance(people, dict) else None
        if isinstance(pool, list):
            pools.append(pool)
    # Some crawlers put "key_people" at the root
    if isinstance(data.get("key_people"), list):
        pools.append(data["key_people"])

    for pool in pools:
        for row in pool:
            if not isinstance(row, dict):
                continue
            title = (row.get("title") or row.get("role") or "").strip()
            if not title or len(title) > 80:
                continue
            lower = title.lower()
            if lower in seen_lower:
                continue
            seen_lower.add(lower)
            (dm if _classify_title(title) == "dm" else eu).append(title)

    return {"dm": dm[:6], "eu": eu[:6]}


def intel_to_suggestions(data: dict[str, Any]) -> dict[str, Any]:
    """Map INTEL_SCHEMA output → profile suggestion shape consumed by the onboarding frontend.

    Accepts BOTH shapes:
      - Nested INTEL_SCHEMA from smart_crawl: { business: { products, services, industries, key_markets },
                                                 company: { description, tagline }, people: { leadership } }
      - Flat shape from homepage fallback: { products, services, industries, company_summary }
    """
    suggestions: dict[str, Any] = {}

    business = data.get("business") if isinstance(data.get("business"), dict) else {}
    company = data.get("company") if isinstance(data.get("company"), dict) else {}

    products = data.get("products") or business.get("products") or []
    services = data.get("services") or business.get("services") or []

    offerings = []
    seen_offerings: set[str] = set()
    def _add_offering(name: str, desc: str, kind: str) -> None:
        key = name.lower()
        if not name or key in seen_offerings:
            return
        seen_offerings.add(key)
        offerings.append({"name": name, "description": desc or "", "item_type": kind})
    for p in products:
        if isinstance(p, dict):
            _add_offering((p.get("name") or "").strip(), p.get("description") or "", "product")
    for s in services:
        if isinstance(s, dict):
            _add_offering((s.get("name") or "").strip(), s.get("description") or "", "service")
    if offerings:
        suggestions["offerings"] = offerings

    # Target-industry precedence — prefer the explicit "who does this company SELL TO" fields
    # (target_industries, key_markets) over the generic `industries` field, since `industries`
    # has historically been ambiguous between "what the company does" and "who they serve".
    # Also roll up any industries mentioned in client_evidence so the logo strip actually feeds
    # the target list.
    client_evidence = data.get("client_evidence") or business.get("client_evidence") or []
    evidence_industries: list[str] = []
    if isinstance(client_evidence, list):
        for ev in client_evidence:
            if isinstance(ev, dict):
                ind = (ev.get("industry") or "").strip()
                if ind:
                    evidence_industries.append(ind)

    industries_src = (
        (data.get("target_industries") or business.get("target_industries") or [])
        + (data.get("key_markets") or business.get("key_markets") or [])
        + evidence_industries
        + (data.get("industries") or business.get("industries") or [])  # last resort — ambiguous field
    )
    industries: list[str] = []
    seen: set[str] = set()
    for raw in industries_src:
        name = (raw if isinstance(raw, str) else (raw.get("name") if isinstance(raw, dict) else "") or "").strip()
        if name and name.lower() not in seen:
            seen.add(name.lower())
            industries.append(name)
    if industries:
        suggestions["industries"] = industries[:5]

    summary = (
        data.get("company_summary")
        or data.get("summary")
        or company.get("description")
        or company.get("tagline")
        or ""
    ).strip()
    if summary:
        suggestions["company_summary"] = summary

    personas = _extract_persona_titles(data)
    if personas["dm"] or personas["eu"]:
        suggestions["suggested_personas"] = personas

    return suggestions
