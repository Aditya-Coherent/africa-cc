"""Persistent disk cache for API responses -- avoids redundant Tavily/Hunter/LLM calls."""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

import diskcache
import requests

from backend.config import get_settings

logger = logging.getLogger(__name__)

# TTLs in seconds
TTL_COMPANY = 72 * 3600    # 72 hours for company profiles
TTL_CONTACT = 24 * 3600    # 24 hours for contact lookups
TTL_NEWS = 6 * 3600        # 6 hours for news queries
TTL_LLM = 7 * 24 * 3600   # 7 days for LLM responses

_cache: diskcache.Cache | None = None


def get_cache() -> diskcache.Cache:
    global _cache
    if _cache is None:
        settings = get_settings()
        cache_dir = Path(settings.data_dir) / ".cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        _cache = diskcache.Cache(str(cache_dir), size_limit=500 * 1024 * 1024)  # 500MB
    return _cache


def cache_key(prefix: str, *args: Any) -> str:
    raw = json.dumps([prefix, *args], sort_keys=True, default=str)
    return f"{prefix}:{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


def cached_get(key: str) -> Any | None:
    cache = get_cache()
    return cache.get(key)


def cached_set(key: str, value: Any, ttl: int = TTL_COMPANY) -> None:
    cache = get_cache()
    cache.set(key, value, expire=ttl)


def cached_tavily(query: str, ttl: int = TTL_COMPANY, **search_kwargs: Any) -> list[dict]:
    """Tavily search with caching. Returns cached results if available.

    All raw responses (scores, content lengths, answer, metadata) are preserved
    on each result dict for downstream analysis.
    """
    key = cache_key("tavily", query, search_kwargs)
    cached = cached_get(key)
    if cached is not None:
        logger.debug(f"Cache hit: {query[:60]}...")
        return cached

    from backend.enrichment.company_finder import tavily_search
    results = tavily_search(query, **search_kwargs)
    if results:
        cached_set(key, results, ttl)
    # Cost tracking — only billed on cache miss
    try:
        from backend.cost.meter import record, estimate_flat_cost_inr
        record(source="tavily", operation="search",
               cost_inr=estimate_flat_cost_inr("tavily_search"))
    except Exception:
        pass
    return results


# ---------------------------------------------------------------------------
# Raw Tavily response log — append every call for analysis
# ---------------------------------------------------------------------------
_tavily_log: list[dict] = []


def tavily_log_append(entry: dict) -> None:
    """Append a raw Tavily call record to the in-memory log."""
    _tavily_log.append(entry)


def tavily_log_get() -> list[dict]:
    """Return all logged Tavily calls."""
    return list(_tavily_log)


def tavily_log_clear() -> None:
    """Clear the Tavily log."""
    _tavily_log.clear()


# ---------------------------------------------------------------------------
# OpenAI Responses API + web_search_preview — cached wrapper
# ---------------------------------------------------------------------------


def cached_openai_websearch(
    query: str,
    ttl: int = TTL_COMPANY,
    search_context_size: str = "low",
    country: str | None = None,
) -> dict:
    """OpenAI Responses API with web_search_preview, cached.

    Returns dict with keys: text, urls, search_calls, tokens, error.
    Uses search_context_size="low" by default (45% cheaper than medium, similar quality).
    """
    settings = get_settings()
    resolved_country = country or (settings.country.upper() if settings.country else None)
    key = cache_key("oai_websearch", query, search_context_size, resolved_country)
    cached = cached_get(key)
    if cached is not None:
        logger.debug("OpenAI websearch cache hit: %s", query[:60])
        return cached

    if not settings.openai_api_key:
        return {"text": "", "urls": [], "search_calls": 0, "tokens": 0, "error": "no_api_key"}

    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)

        tools = [{
            "type": "web_search_preview",
            "user_location": {"type": "approximate", "country": resolved_country},
            "search_context_size": search_context_size,
        }]

        resp = client.responses.create(
            model=settings.model_email,
            input=query,
            tools=tools,
            temperature=0.2,
        )

        text = ""
        urls: list[str] = []
        search_calls = 0
        for item in resp.output:
            if hasattr(item, "type"):
                if item.type == "web_search_call":
                    search_calls += 1
                elif item.type == "message":
                    for c in item.content:
                        if hasattr(c, "text"):
                            text = c.text
                        if hasattr(c, "annotations"):
                            for a in c.annotations:
                                url = getattr(a, "url", None)
                                if url:
                                    urls.append(url)
                                elif hasattr(a, "url_citation"):
                                    cit = a.url_citation
                                    u = getattr(cit, "url", None) or str(cit)
                                    urls.append(u)

        result = {
            "text": text,
            "urls": urls,
            "search_calls": search_calls,
            "tokens": resp.usage.total_tokens if resp.usage else 0,
            "error": None,
        }
        if text:
            cached_set(key, result, ttl)
        # Cost tracking — only billed on cache miss
        try:
            from backend.cost.meter import record, estimate_llm_cost_inr, estimate_flat_cost_inr
            tokens_in = resp.usage.input_tokens if (resp.usage and hasattr(resp.usage, "input_tokens")) else 0
            tokens_out = resp.usage.output_tokens if (resp.usage and hasattr(resp.usage, "output_tokens")) else 0
            llm_cost = estimate_llm_cost_inr(settings.model_email, tokens_in, tokens_out)
            search_cost = estimate_flat_cost_inr("tavily_search") * search_calls  # rough proxy
            record(source="openai", operation="websearch",
                   cost_inr=llm_cost + search_cost,
                   tokens_in=tokens_in, tokens_out=tokens_out)
        except Exception:
            pass
        return result

    except Exception as e:
        logger.warning("OpenAI websearch failed for %r: %s", query[:80], e)
        return {"text": "", "urls": [], "search_calls": 0, "tokens": 0, "error": str(e)}


# ---------------------------------------------------------------------------
# Apollo.io — people search (free, no credits) + email match (credits)
# ---------------------------------------------------------------------------
# Note: Hunter.io was removed (zero callers in pipeline or API). Contacts are
# fetched via Apollo on-demand from api/leads.py and api/companies.py only.

APOLLO_SEARCH_URL = "https://api.apollo.io/api/v1/mixed_people/api_search"
APOLLO_MATCH_URL  = "https://api.apollo.io/api/v1/people/match"

# Credit-consuming Apollo calls (reveal + match) are gated by this flag.
# Set to True when Apollo returns 422 "insufficient credits" to stop burning
# credits across the entire session. Resets on process restart.
_apollo_credits_exhausted: bool = False

_APOLLO_EXEC_TITLES = [
    "CEO", "CFO", "CTO", "COO", "CMO", "Managing Director", "MD",
    "VP", "Vice President", "Director", "Head of", "President",
    "Chief", "General Manager", "GM", "Partner",
]


# Keyword → Apollo person_departments mapping (Apollo-accepted values only)
_TITLE_DEPT_MAP: list[tuple[list[str], str]] = [
    (["supply chain", "supply-chain", "procurement", "sourcing", "purchasing"],   "operations"),
    (["logistics", "freight", "shipping", "warehouse", "distribution"],           "operations"),
    (["export", "import", "trade", "customs", "cross-border"],                    "operations"),
    (["sales", "revenue", "account manager", "business development", "bd "],      "sales"),
    (["marketing", "brand", "growth", "demand gen", "content"],                   "marketing"),
    (["finance", "cfo", "treasury", "accounting", "financial"],                   "finance"),
    (["engineering", "technology", "cto", "software", "it ", "infrastructure"],   "engineering"),
    (["hr", "human resources", "talent", "people ops", "recruiting"],             "human_resources"),
    (["legal", "compliance", "regulatory", "general counsel"],                    "legal"),
    (["operations", "coo", "general manager", "gm "],                             "operations"),
    (["research", "analyst", "market research", "insights"],                      "marketing"),
]


def _infer_apollo_departments(titles: list[str]) -> list[str]:
    """Map a list of persona titles to Apollo department strings (deduplicated)."""
    combined = " ".join(titles).lower()
    seen: set[str] = set()
    departments: list[str] = []
    for keywords, dept in _TITLE_DEPT_MAP:
        if dept in seen:
            continue
        if any(kw in combined for kw in keywords):
            departments.append(dept)
            seen.add(dept)
    return departments


def _apollo_search_raw(
    api_key: str,
    company_name: str,
    limit: int,
    person_titles: list[str] | None = None,
    person_departments: list[str] | None = None,
) -> list[dict]:
    """Single Apollo people search call. Returns raw people list from API."""
    payload: dict = {
        "q_organization_name": company_name,
        "per_page": limit,
        "page": 1,
    }
    if person_titles:
        payload["person_titles"] = person_titles
    else:
        payload["person_seniorities"] = ["c_suite", "vp", "director", "manager"]
        if person_departments:
            payload["person_departments"] = person_departments
    try:
        resp = requests.post(
            APOLLO_SEARCH_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=payload,
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json().get("people", [])
    except Exception as e:
        logger.warning("Apollo people search failed for %s (titles=%s): %s", company_name, bool(person_titles), e)
        return []


def cached_apollo_people(
    company_name: str,
    limit: int = 8,
    person_titles: list[str] | None = None,
    person_departments: list[str] | None = None,
) -> list[dict]:
    """Apollo.io people search by company name. FREE — does not consume credits.

    If person_titles is given, searches by those titles (fuzzy match, Apollo-side).
    Falls back to seniority-based search when person_titles is None.

    Returns list of {name, title, linkedin_url, apollo_id, email, email_status}.
    Emails are included when Apollo already has them indexed (email_status=verified/likely).
    """
    titles_key = ",".join(sorted(person_titles)) if person_titles else ""
    depts_key  = ",".join(sorted(person_departments)) if person_departments else ""
    key = cache_key("apollo_people", company_name.lower(), limit, titles_key, depts_key)
    cached = cached_get(key)
    if cached is not None:
        logger.debug("Apollo people cache hit: %s", company_name)
        return cached

    settings = get_settings()
    api_key = settings.apollo_api_key
    if not api_key:
        return []

    raw_people = _apollo_search_raw(api_key, company_name, limit, person_titles, person_departments)
    data = {"people": raw_people}

    contacts: list[dict] = []
    for p in data.get("people", []):
        first = (p.get("first_name") or "").strip()
        last = (p.get("last_name") or "").strip()
        # On paid plans, last_name may be obfuscated — check for that
        last_obf = (p.get("last_name_obfuscated") or "").strip()
        name = p.get("name") or f"{first} {last}".strip()
        if not name and not first:
            continue
        email = p.get("email") or ""
        has_email = p.get("has_email", False)
        # Derive confidence from Apollo's actual email_status field
        email_status = (p.get("email_status") or "").lower()
        if not email:
            email_conf = 0
        elif email_status == "verified":
            email_conf = 95
        elif email_status == "likely_to_engage":
            email_conf = 85
        elif email_status in ("probably_valid", "guessed"):
            email_conf = 60
        else:
            email_conf = 50
        # Extract org domain if available
        org = p.get("organization") or {}
        org_domain = ""
        if isinstance(org, dict):
            org_domain = org.get("primary_domain", "") or ""
        contacts.append({
            "name":              name or first,
            "first_name":        first,
            "last_name":         last,
            "last_name_obfuscated": last_obf,
            "title":             (p.get("title") or "").strip(),
            "email":             email,
            "email_confidence":  email_conf,
            "has_email":         has_email,
            "seniority":         p.get("seniority") or "",
            "linkedin_url":      p.get("linkedin_url") or "",
            "verified":          email_status in ("verified", "likely_to_engage"),
            "source_url":        p.get("linkedin_url") or "",
            "apollo_id":         p.get("id") or "",
            "organization":      org.get("name", "") if isinstance(org, dict) else company_name,
            "org_domain":        org_domain,
        })

    # Cache only when we have results — an empty list is NOT cached so the next
    # request will retry the Apollo search instead of serving a permanent miss.
    if contacts:
        cached_set(key, contacts, TTL_CONTACT)
        logger.info("Apollo found %d contacts for %s", len(contacts), company_name)
    else:
        logger.warning("Apollo returned 0 contacts for %s — NOT caching empty result", company_name)

    # Cost tracking — Apollo people search is free, but log the call for visibility
    try:
        from backend.cost.meter import record, estimate_flat_cost_inr
        record(source="apollo", operation="people_search",
               cost_inr=estimate_flat_cost_inr("apollo_people"),
               company_name=company_name)
    except Exception:
        pass

    return contacts


def cached_hunter_domain_search(domain: str, limit: int = 10) -> list[dict]:
    """Search Hunter.io for all known emails at a domain.

    Returns list of {email, first_name, last_name, position, confidence} dicts.
    Used as fallback when Apollo reveal credits are exhausted.
    """
    if not domain or "." not in domain:
        return []
    key = cache_key("hunter_domain", domain, str(limit))
    cached = cached_get(key)
    if cached is not None:
        return cached

    settings = get_settings()
    api_key = settings.hunter_api_key
    if not api_key or api_key.startswith("your_"):
        return []

    _NOISE_DOMAINS = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com"}
    if domain.lower() in _NOISE_DOMAINS:
        return []

    try:
        resp = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={"domain": domain, "api_key": api_key, "limit": limit, "type": "personal"},
            timeout=10,
        )
        if resp.status_code == 429:
            logger.warning("Hunter.io rate limited for domain %s", domain)
            return []
        resp.raise_for_status()
        data = resp.json().get("data", {})
        contacts = []
        for entry in (data.get("emails") or []):
            email = (entry.get("value") or "").strip().lower()
            if not email:
                continue
            contacts.append({
                "email":      email,
                "first_name": entry.get("first_name") or "",
                "last_name":  entry.get("last_name") or "",
                "position":   entry.get("position") or "",
                "confidence": int(entry.get("confidence") or 50),
            })
        if contacts:
            cached_set(key, contacts, TTL_CONTACT)
            logger.info("Hunter found %d emails for domain %s", len(contacts), domain)
        return contacts
    except Exception as e:
        logger.warning("Hunter domain search failed for %s: %s", domain, e)
        return []


def cached_apollo_email_match(
    first_name: str,
    last_name: str,
    company_name: str,
    domain: str = "",
) -> str:
    """Apollo people/match to retrieve a verified email. CONSUMES CREDITS — use sparingly."""
    global _apollo_credits_exhausted
    if _apollo_credits_exhausted:
        return ""  # Don't burn credits — exhausted this session

    key = cache_key("apollo_match", first_name.lower(), last_name.lower(), domain or company_name.lower())
    cached = cached_get(key)
    if cached is not None:
        return cached

    settings = get_settings()
    api_key = settings.apollo_api_key
    if not api_key:
        return ""

    body: dict = {
        "first_name": first_name,
        "last_name":  last_name,
        "reveal_personal_emails": True,   # surface personal emails too when no work email exists
    }
    if domain:
        body["domain"] = domain
    else:
        body["organization_name"] = company_name

    try:
        resp = requests.post(
            APOLLO_MATCH_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=15,
        )
        # Apollo returns 422 for "insufficient credits" as well as malformed requests —
        # surface the real reason so log readers know whether to top up or fix the payload.
        if resp.status_code == 422:
            try:
                err_msg = (resp.json().get("error") or "").strip()
            except Exception:
                err_msg = resp.text[:200]
            if "insufficient credits" in err_msg.lower() or "upgrade your plan" in err_msg.lower():
                _apollo_credits_exhausted = True  # Stop all future credit calls this session
                logger.warning(
                    "Apollo match credits exhausted — disabling all credit calls for this session. "
                    "Refill at https://app.apollo.io/#/settings/credits"
                )
            else:
                logger.warning("Apollo match 422 for %s %s: %s", first_name, last_name, err_msg)
            return ""
        resp.raise_for_status()
        person = resp.json().get("person") or {}
        email = person.get("email") or ""
    except Exception as e:
        logger.warning("Apollo match failed for %s %s: %s", first_name, last_name, e)
        return ""

    if email:
        cached_set(key, email, TTL_CONTACT)
    # Cost tracking — email match consumes credits
    try:
        from backend.cost.meter import record, estimate_flat_cost_inr
        record(source="apollo", operation="email_match",
               cost_inr=estimate_flat_cost_inr("apollo_email"),
               company_name=company_name)
    except Exception:
        pass
    return email


def apollo_reveal(apollo_id: str) -> dict:
    """Reveal full contact details for a person by Apollo ID. COSTS 1 CREDIT.

    Returns full person dict: {name, email, email_status, linkedin_url, phone, city, etc.}
    Returns {} on failure.
    """
    global _apollo_credits_exhausted
    if _apollo_credits_exhausted:
        return {}  # Don't burn credits — exhausted this session

    key = cache_key("apollo_reveal", apollo_id)
    cached = cached_get(key)
    if cached is not None:
        return cached

    settings = get_settings()
    api_key = settings.apollo_api_key
    if not api_key:
        return {}

    try:
        # reveal_personal_emails=True: also surfaces Gmail/Yahoo addresses when
        # no work email is indexed. In B2B outreach any confirmed email beats none.
        resp = requests.post(
            APOLLO_MATCH_URL,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json={"id": apollo_id, "reveal_personal_emails": True},
            timeout=15,
        )
        # Apollo returns 422 for BOTH malformed requests AND "insufficient credits" —
        # inspect the body before raising so the real reason shows up in logs.
        if resp.status_code == 422:
            try:
                err_msg = (resp.json().get("error") or "").strip()
            except Exception:
                err_msg = resp.text[:200]
            if "insufficient credits" in err_msg.lower() or "upgrade your plan" in err_msg.lower():
                _apollo_credits_exhausted = True  # Stop all future credit calls this session
                logger.warning(
                    "Apollo reveal credits exhausted — disabling all credit calls for this session. "
                    "Refill at https://app.apollo.io/#/settings/credits",
                )
            else:
                logger.warning("Apollo reveal 422 for %s: %s", apollo_id, err_msg)
            return {}
        resp.raise_for_status()
        person = resp.json().get("person") or {}
    except Exception as e:
        logger.warning("Apollo reveal failed for %s: %s", apollo_id, e)
        return {}

    if not person:
        # Do NOT cache the empty result — a different reveal attempt (or an Apollo
        # index update) might succeed later, and a cached {} would permanently block it.
        return {}

    result = {
        "name": person.get("name", ""),
        "first_name": person.get("first_name", ""),
        "last_name": person.get("last_name", ""),
        "title": person.get("title", ""),
        "email": person.get("email", ""),
        "email_status": person.get("email_status", ""),
        "linkedin_url": person.get("linkedin_url", ""),
        "phone": "",
        "city": person.get("city", ""),
        "state": person.get("state", ""),
        "country": person.get("country", ""),
        "apollo_id": apollo_id,
    }
    # Extract phone if available
    phones = person.get("phone_numbers") or []
    if phones and isinstance(phones, list):
        result["phone"] = phones[0].get("sanitized_number", "") if isinstance(phones[0], dict) else str(phones[0])

    cached_set(key, result, TTL_CONTACT)
    logger.info("Apollo revealed: %s (%s) at %s", result["name"], result["email"], result.get("title", ""))
    # Cost tracking — reveal consumes 1 credit
    try:
        from backend.cost.meter import record, estimate_flat_cost_inr
        record(source="apollo", operation="reveal",
               cost_inr=estimate_flat_cost_inr("apollo_email"))
    except Exception:
        pass
    return result


