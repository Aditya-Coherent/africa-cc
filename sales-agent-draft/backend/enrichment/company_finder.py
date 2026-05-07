"""Company discovery — finds companies and decision-makers via Tavily search.

All search/extraction logic is self-contained. No legacy imports.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Callable, Optional

import requests

from backend.cache import cached_tavily, TTL_COMPANY, TTL_CONTACT
from backend.config import get_settings, get_active_country_name, get_active_country_code
from backend.enrichment.common import log as _log

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TAVILY_URL = "https://api.tavily.com/search"

COMPANY_DOMAINS = [
    "crunchbase.com", "linkedin.com", "zaubacorp.com",
    "ambitionbox.com", "glassdoor.com",
]

# ---------------------------------------------------------------------------
# Tavily search (canonical implementation — used by backend.cache)
# ---------------------------------------------------------------------------


def tavily_search(
    query: str,
    max_results: int = 10,
    include_domains: list[str] | None = None,
    exclude_domains: list[str] | None = None,
    topic: str = "general",
    include_answer: bool | str = False,
    include_raw_content: bool | str = False,
    search_depth: str = "basic",
    time_range: str | None = None,
    country: str | None = None,
    days: int | None = None,
) -> list[dict]:
    """Execute a Tavily search. Returns list of result dicts.

    Credit costs: basic=1, advanced=2. include_answer adds +1.
    Default to basic to conserve credits (1000/month free plan).

    Key parameters:
      topic: "general" | "news" | "finance" — use "news" for recent articles
      include_raw_content: True or "markdown" — get full page content (not just snippet)
      time_range: "day" | "week" | "month" | "year" — filter by recency
      country: ISO country code for geo-targeting
      exclude_domains: skip these domains at API level (cheaper than post-filtering)
      include_answer: True | "basic" | "advanced" — LLM-generated summary (+1 credit)

    When include_answer is truthy, the answer is injected into the first result
    as '_tavily_answer'.
    """
    settings = get_settings()
    api_key = settings.tavily_api_key
    if not api_key:
        logger.warning("TAVILY_API_KEY not set — skipping search")
        return []

    payload: dict = {
        "query": query,
        "search_depth": search_depth,
        "max_results": max_results,
        "topic": topic,
    }
    if include_answer:
        payload["include_answer"] = include_answer
    if include_raw_content:
        payload["include_raw_content"] = include_raw_content
    if include_domains:
        payload["include_domains"] = include_domains
    if exclude_domains:
        payload["exclude_domains"] = exclude_domains
    if time_range:
        payload["time_range"] = time_range
    if country:
        payload["country"] = country
    if days:
        payload["days"] = days

    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    }
    try:
        import time as _time
        _t0 = _time.time()
        resp = requests.post(TAVILY_URL, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        _elapsed = round(_time.time() - _t0, 2)
        results = data.get("results") or []

        # Inject answer as metadata on the first result
        answer = (data.get("answer") or "").strip()
        if answer and results:
            results[0]["_tavily_answer"] = answer
        elif answer:
            results = [{"_tavily_answer": answer, "title": "", "url": "", "content": answer, "score": 1.0}]

        # Log credit usage if available
        usage = data.get("usage", {})
        if usage:
            logger.debug("Tavily credits used: %s", usage.get("credits_used", "?"))

        # Attach full raw metadata to results for analysis
        _raw_meta = {
            "_tavily_meta": {
                "query": query,
                "payload": payload,
                "answer": answer,
                "response_time_s": _elapsed,
                "num_results": len(results),
                "usage": usage,
                "images": data.get("images", []),
                "query_time": data.get("query_time"),
            }
        }
        # Attach raw scores + content lengths for quality analysis
        for r in results:
            r["_content_len"] = len(r.get("content", ""))
            r["_raw_content_len"] = len(r.get("raw_content", "") or "")
            r["_score"] = r.get("score", 0)

        # Store meta on first result (or create a meta-only result)
        if results:
            results[0].update(_raw_meta)
        else:
            results = [_raw_meta]

        return results
    except Exception as e:
        logger.warning("Tavily search failed for %r: %s", query[:80], e)
        return []


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------


def company_type_phrase(company_type: str) -> str:
    """Convert a company-type tag into a natural-language phrase for queries."""
    t = (company_type or "").strip().lower()
    if t in ("mid-sized", "midsized", "mid sized"):
        return "mid-sized"
    if t in ("startup", "startups"):
        return "startups"
    if t in ("mnc", "multinational", "enterprise", "large"):
        return "MNC and large enterprises"
    return "companies"


_JUNK_PHRASES = {
    "top", "best", "list", "apply", "share", "click", "follow", "subscribe",
    "login", "sign up", "read more", "understanding", "how to", "what is",
    "cover photo", "post with", "today or", "your network",
    "providers", "powering", "software companies", "service providers",
    "you should", "should know", "companies in",
    "annual report", "financial results", "import export", "turnover",
    "our history", "partners with", "reinforces its", "there are no",
    "membership", "associations", "trade association", "industry association",
}

# Matches directory/list page titles like "11 Top Banking Software Companies · March 2026"
_JUNK_TITLE_RE = re.compile(
    r"^\d+\s+"                       # starts with a number ("11 Top...", "18 Banking...")
    r"|·\s*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"  # date suffix "· March 2026"
    r"|powering\s+\w"                # "Powering Online Banking"
    r"|\bproviders?\b.*\bpowering\b" # "Providers Powering..."
    r"|\bin\s+united\s+states\b"     # "...in United States"
    r"|\bsoftware\s+companies\b"     # "Software Companies"
    r"|\bservice\s+providers?\b"     # "Service Providers"
    r"|^over\s+\d+"                  # "Over 10 of the best..."
    r"|\b\d{4}\s*$"                  # ends with a year: "...Johannesburg 2024"
    r"|\bcompanies\s+in\b"           # "Best Printing Companies in Kenya"
    r"|\byou\s+should\b"             # "...You Should Know"
    r"|^enriching:\s+"                 # "Enriching: Print in Africa" — log message artifact
    r"|^print\s+in\s+africa\s*$"      # generic publication name, not a company
    r"|^about\s*$|^about\s+"          # "About" alone or "About X" — webpage About section
    r"|\binformation\s*$"            # "...Expositions Information" — webpage section title
    r"|\bsign\s+expo\b"              # "Print Pack Sign Expo" — trade show name
    r"|\bexpositions?\b"             # "Tashikka Expositions" — trade show org
    r"|\btrade\s+fair"               # "Tashikka Trade Fairs" — trade show
    r"|^\[pdf\]"                     # "[PDF] Annual report..."
    r"|^our\s+history\s*$"           # "Our History" — webpage nav item
    r"|^annual\s+report"             # "Annual Report" — document title
    r"|\bfinancial\s+results\b"      # "Financial Results for..."
    r"|\bimport\s+export\s+turnover" # trade data page
    r"|\bpartners\s+with\b"          # "Epson Partners With..."
    r"|\bthere\s+are\s+no\b",        # "There Are No Projectors Exports..."
    re.IGNORECASE,
)


def _looks_like_company(name: str) -> bool:
    """Filter out article headlines, list titles, and junk that aren't company names."""
    lower = name.lower()
    if len(name) > 60:
        return False
    if _JUNK_TITLE_RE.search(name):
        return False
    if any(p in lower for p in _JUNK_PHRASES):
        return False
    # Reject if it starts with a digit (list titles like "11 Top...")
    if name and name[0].isdigit():
        return False
    # Reject URL slugs: 4+ hyphens = "10-of-the-best-printing-companies-cape-town-2021"
    if name.count("-") >= 4:
        return False
    # Reject if it starts with a verb or looks like a headline
    if lower.split()[0] in {"apply", "understanding", "how", "what", "why", "when", "get", "learn", "discover", "over"}:
        return False
    # Reject if it has too many words (company names rarely exceed 6 words)
    if len(name.split()) > 6:
        return False
    return True


def extract_company_names(
    results: list[dict], industry: str, max_n: int
) -> list[str]:
    """Pull company names from Tavily results via title/content heuristics."""
    seen: set[str] = set()
    names: list[str] = []

    # Sort by relevance score (highest first) to prioritize quality
    sorted_results = sorted(results, key=lambda r: r.get("score", 0), reverse=True)

    for r in sorted_results:
        title = (r.get("title") or "").strip()
        # Strip common separators
        for sep in [" | ", " - ", " \u2013 "]:
            if sep in title:
                title = title.split(sep)[0].strip()
        # Strip common suffixes
        for suffix in [
            " - Wikipedia", " | Wikipedia", " - LinkedIn", " | LinkedIn",
            " in India", " India", " in Africa", " Africa", " List", " Top 10", " Top 5",
            " Best", " Companies",
        ]:
            if title.endswith(suffix):
                title = title[: -len(suffix)].strip()

        if title and len(title) > 2 and title.lower() not in seen and _looks_like_company(title):
            seen.add(title.lower())
            names.append(title)
            if len(names) >= max_n:
                break

        # Try extracting from content fragments
        content = (r.get("content") or "").strip()
        if len(names) < max_n and content:
            for part in re.split(r"[.,;\n]", content)[:3]:
                part = part.strip()
                if (
                    3 <= len(part) <= 60
                    and part[0].isupper()
                    and part.lower() not in seen
                    and _looks_like_company(part)
                ):
                    seen.add(part.lower())
                    names.append(part)
                    if len(names) >= max_n:
                        break

    return names[:max_n]


def llm_extract_company_names(
    results: list[dict], industry: str, max_n: int
) -> list[str]:
    """Use GPT-4o-mini to extract real company names from Tavily search results.

    More reliable than heuristics for directory pages where titles contain
    'top/list/best' (rejected by _looks_like_company) and content is article text.
    Falls back to heuristic extraction on any failure.
    """
    from backend.config import get_settings
    settings = get_settings()
    if not settings.openai_api_key:
        return extract_company_names(results, industry, max_n)

    # Build compact context: title + first 400 chars of content per result
    snippets: list[str] = []
    for r in results[:8]:
        title = (r.get("title") or "").strip()
        content = (r.get("content") or "").strip()[:400]
        if title or content:
            snippets.append(f"Title: {title}\nContent snippet: {content}")

    if not snippets:
        return []

    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.model_email,  # gpt-4o-mini
            response_format={"type": "json_object"},
            messages=[{
                "role": "user",
                "content": (
                    f"Extract real company names from these search results about the '{industry}' industry.\n"
                    f"Return ONLY proper company names — the actual name of a business entity.\n\n"
                    f"REJECT (do not include):\n"
                    f"- Directory/list page titles (e.g. '11 Top Banking Software Companies in United States · March 2026')\n"
                    f"- Article headlines (e.g. '18 Banking Software Providers Powering Online Banking')\n"
                    f"- Anything starting with a number\n"
                    f"- Article fragments (e.g. 'As demand surges', 'To help with that')\n"
                    f"- Generic terms (e.g. 'GMP', 'Ltd', 'Collagen Peptide')\n"
                    f"- Numbered list artifacts (e.g. 'Dabur India 3', 'Amway · 2')\n\n"
                    f"ACCEPT examples: 'Himalaya Drug Company', 'Dabur India', 'Sun Pharma', 'HDFC Bank'\n\n"
                    f"Search results:\n{'---'.join(snippets[:5])}\n\n"
                    f"Return JSON: {{\"companies\": [\"Company Name 1\", \"Company Name 2\", ...]}}\n"
                    f"Return up to {max_n} real company names. Return [] if no clear names found."
                ),
            }],
            temperature=0.1,
            max_tokens=300,
        )
        data = json.loads(resp.choices[0].message.content)
        companies = data.get("companies", [])
        return [
            c for c in companies
            if isinstance(c, str) and 3 <= len(c) <= 80 and not c[0].isdigit()
        ][:max_n]
    except Exception as e:
        logger.warning("LLM company extraction failed for %r: %s", industry[:60], e)
        return extract_company_names(results, industry, max_n)


_CONTACT_JUNK = re.compile(
    r"profiles?\s*\|?\s*linkedin|org chart|crunchbase|zoominfo|apollo\.io"
    r"|evaluates|acquisition|raises funding|quick commerce|government inter"
    r"|\d{2,}\+\s+[\"'\u2018\u2019]|chief jobs in|new\)"
    r"|posts? starting|articles? starting|companies? starting"
    r"|[\u2018\u2019']s\s+(post|article|share|comment)|'s\s+(post|article)"
    r"|\|\s*\d+\s+comments?|linkedin\.com/posts|activity-\d",
    re.IGNORECASE,
)
# Full-match pattern: "First [M.] Last" only — no trailing words like "'s Post"
_NAME_PATTERN = re.compile(r"^[A-Z][a-z]+ (?:[A-Z]\. )?[A-Z][a-z]+$")


_NOISE_TOKENS = re.compile(r'^(linkedin|twitter|facebook|instagram|youtube|github)$', re.IGNORECASE)
_ALPHANUM = re.compile(r"[^a-z0-9\s]")


def _normalize_str(s: str) -> str:
    return _ALPHANUM.sub("", s.lower())


def _clean_role(role: str, company_name: str) -> str:
    """Strip company name tokens and platform noise from a role string."""
    # Remove trailing "| LinkedIn" style suffixes
    for sep in [" | ", " - ", " – "]:
        if sep in role:
            role = role.split(sep)[0].strip()
    if _NOISE_TOKENS.match(role.strip()):
        return ""
    # Reject if the role IS the company name — compare normalized (strips apostrophes)
    company_words = {w for w in _normalize_str(company_name).split() if len(w) > 3}
    role_words = set(_normalize_str(role).split())
    if company_words and company_words.issubset(role_words):
        return ""
    return role


def extract_decision_makers_from_tavily(
    results: list[dict], company_name: str, max_n: int
) -> list[dict]:
    """Legacy fallback: pull decision-maker names/roles from Tavily results.

    Only used when Hunter.io returns no results for a domain.
    Handles both "Name - Role" and "Name | Role | Company | LinkedIn" formats.
    """
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for r in results:
        raw_title = (r.get("title") or "").strip()
        url = (r.get("url") or "").strip()

        # Skip garbage: LinkedIn search pages, news articles, org charts
        if _CONTACT_JUNK.search(raw_title):
            continue

        name = ""
        role = ""

        if " | " in raw_title:
            # LinkedIn format: "Name | Job Title | Company | LinkedIn" or "Name | Company | LinkedIn"
            parts = [p.strip() for p in raw_title.split(" | ") if p.strip()]
            if not parts:
                continue
            name = parts[0]
            # Walk through remaining parts to find a job title (not a company name, not "LinkedIn")
            for part in parts[1:]:
                if _NOISE_TOKENS.match(part):
                    continue
                candidate = _clean_role(part, company_name)
                if candidate:
                    role = candidate
                    break
        elif " - " in raw_title:
            parts = [p.strip() for p in raw_title.split(" - ") if p.strip()]
            if len(parts) >= 2:
                name, role = parts[0], _clean_role(parts[1], company_name)
        else:
            # Plain name only
            name = raw_title

        if not name or len(name.split()) > 6 or not name[0].isupper():
            continue
        if not _NAME_PATTERN.match(name) and len(name.split()) > 4:
            continue

        key = (name.lower(), role.lower())
        if key not in seen and 2 <= len(name) <= 80:
            seen.add(key)
            out.append({"name": name, "title": role, "source_url": url})
            if len(out) >= max_n:
                return out

    return out


def find_people_for_company(
    company_name: str,
    domain: str,
    max_n: int | None = None,
    allow_reveal: bool = False,
) -> list[dict]:
    """Find decision makers for a company.

    On-demand waterfall (called when user clicks "Get Contacts"):
      1. Apollo free search → names + titles + has_email flag
      2. Apollo reveal (1 credit) → verified email (only if allow_reveal=True)

    Returns list of dicts: {name, title, email, email_confidence, linkedin_url, verified, has_email, apollo_id}.
    """
    from backend.cache import cached_apollo_people, apollo_reveal
    if max_n is None:
        max_n = get_settings().max_contacts_per_company

    # Apollo free search — gets names, titles, has_email flag (0 credits)
    apollo_contacts = cached_apollo_people(company_name, limit=max_n + 3)
    if apollo_contacts:
        logger.info("Apollo found %d people for %s", len(apollo_contacts), company_name)

    # If allow_reveal and no emails found, reveal the best candidate
    if allow_reveal and apollo_contacts:
        has_any_email = any(c.get("email") for c in apollo_contacts)
        if not has_any_email:
            best = next((c for c in apollo_contacts if c.get("has_email") and c.get("apollo_id")), None)
            if best:
                revealed = apollo_reveal(best["apollo_id"])
                if revealed and revealed.get("email"):
                    best["name"] = revealed.get("name", best["name"])
                    best["email"] = revealed["email"]
                    best["email_confidence"] = 95 if revealed.get("email_status") == "verified" else 75
                    best["verified"] = revealed.get("email_status") == "verified"
                    best["linkedin_url"] = revealed.get("linkedin_url", best.get("linkedin_url", ""))
                    logger.info("Apollo revealed %s (%s) for %s", best["name"], best["email"], company_name)

    return (apollo_contacts or [])[:max_n]


def _extract_domain_from_results(results: list[dict], company_name: str) -> str:
    """Try to extract a company domain from Tavily search results."""
    from urllib.parse import urlparse
    company_lower = company_name.lower().replace(" ", "")
    for r in results:
        url = r.get("url", "")
        if not url:
            continue
        try:
            netloc = urlparse(url).netloc.replace("www.", "")
        except Exception:
            continue
        # Skip known aggregator domains
        if any(agg in netloc for agg in ("linkedin.com", "crunchbase.com", "zaubacorp.com",
                                          "glassdoor.com", "ambitionbox.com", "wikipedia.org",
                                          "google.com", "facebook.com")):
            continue
        # Simple heuristic: if the domain contains part of the company name
        domain_base = netloc.split(".")[0].lower().replace("-", "")
        if domain_base and (domain_base in company_lower or company_lower[:6] in domain_base):
            return netloc
    return ""


# ---------------------------------------------------------------------------
# High-level find_companies
# ---------------------------------------------------------------------------


def _guess_company_domain(company_name: str) -> str:
    """Guess a company website domain from its name."""
    slug = company_name.lower().strip()
    for w in ["limited", "ltd", "pvt", "inc", "private", "india",
              "technologies", "tech", "solutions", "services", "group"]:
        slug = slug.replace(w, "")
    slug = slug.replace(" ", "").replace(".", "").replace(",", "").replace("&", "").replace("-", "").strip()
    return f"{slug}.com" if slug else ""


def find_companies(
    industries: list[str],
    output_path: str,
    company_type: str = "all",
    on_progress: Optional[Callable[[str], None]] = None,
    news_companies: dict[str, list[dict]] | None = None,
    tavily_industries: list[str] | None = None,
    run_obj=None,
    industry_caps: dict[str, int] | None = None,
) -> tuple[int, dict | None]:
    """Find companies. No contact lookups during pipeline — contacts are on-demand.

    Uses tiered discovery:
      Tier 1: news_companies (from Google News RSS + LLM, pre-computed)
      Tier 2: Tavily search (only for industries in tavily_industries)
    """
    try:
        phrase = company_type_phrase(company_type)
        output_data: dict = {"company_type": company_type, "industries": []}
        settings = get_settings()
        country = get_active_country_name()
        news_companies = news_companies or {}
        tavily_industries = set(tavily_industries or [])

        _log(on_progress, f"Finding companies in {len(industries)} industries: {', '.join(industries)}")

        seen_companies: dict[str, dict] = {}
        dedup_count = 0

        total_companies = 0
        for idx, industry in enumerate(industries):
            _log(on_progress, f"  Industry {idx+1}/{len(industries)}: {industry}")
            if run_obj:
                try:
                    from backend.pipeline.runner import _sync_push_event
                    _sync_push_event(run_obj, {
                        "event": "industry_scan_start",
                        "industry": industry,
                        "index": idx + 1,
                        "total": len(industries),
                    })
                except Exception:
                    pass

            company_entries: list[dict] = []
            seen_in_industry: set[str] = set()

            # Tier 1: Google News companies (pre-discovered)
            news_cos = news_companies.get(industry, [])
            for nc in news_cos:
                name = nc.get("name", "")
                if name and name.lower().strip() not in seen_in_industry:
                    seen_in_industry.add(name.lower().strip())
                    company_entries.append(nc)

            # Tier 2: Tavily (only if news gave < 5)
            if industry in tavily_industries:
                query = f"top {country} {phrase} in {industry} company names list"
                results = cached_tavily(query, ttl=TTL_COMPANY, max_results=15, topic="general")
                # Ask the extractor for as many names as it can find — autochain
                # downstream now processes every company without a per-industry cap.
                _extract_n = settings.max_companies_per_industry if settings.max_companies_per_industry > 0 else 50
                tavily_names = llm_extract_company_names(results, industry, _extract_n)
                for tn in tavily_names:
                    if tn.lower().strip() not in seen_in_industry:
                        company_entries.append({"name": tn, "mentions": 1})

            # Per-industry cap: profile setting wins, falls back to global config.
            cap = (industry_caps or {}).get(industry)
            if cap is None and settings.max_companies_per_industry > 0:
                cap = settings.max_companies_per_industry
            if cap:
                company_entries = company_entries[:cap]

            industry_block: dict = {"industry": industry, "companies": []}
            for entry in company_entries:
                company = entry.get("name", "")
                norm_name = company.lower().strip()

                if norm_name in seen_companies:
                    industry_block["companies"].append(seen_companies[norm_name])
                    dedup_count += 1
                    continue

                # Use headlines from Google News discovery as company news (FREE — already fetched)
                headlines = entry.get("headlines", [])
                company_news = [{"title": h} for h in headlines if h]
                company_block = {
                    "company_name": company,
                    "domain": _guess_company_domain(company),
                    "decision_makers": [],  # on-demand via Apollo
                    "employee_count": "",
                    "company_news": company_news,
                    "description": headlines[0] if headlines else "",
                    "mentions": entry.get("mentions", 1),
                }
                seen_companies[norm_name] = company_block
                industry_block["companies"].append(company_block)
                total_companies += 1

            output_data["industries"].append(industry_block)
            n_found = len(industry_block["companies"])
            _log(on_progress, f"  Found {n_found} companies in {industry}")
            if run_obj:
                try:
                    from backend.pipeline.runner import _sync_push_event
                    _sync_push_event(run_obj, {
                        "event": "industry_scan_found",
                        "industry": industry,
                        "companies": n_found,
                        "index": idx + 1,
                        "total": len(industries),
                    })
                except Exception:
                    pass

        if dedup_count:
            logger.info("Dedup: reused %d company lookups across industries", dedup_count)

        # Save
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(str(out), "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        _log(on_progress, f"Company discovery complete: {total_companies} companies found")
        return total_companies, output_data

    except Exception as e:
        logger.exception("Company discovery failed")
        _log(on_progress, f"Company discovery error: {e}")
        return 0, None


# ---------------------------------------------------------------------------
# Pipeline step
# ---------------------------------------------------------------------------


class CompanyFinderStep:
    name = "finding_companies"
    progress_start = 85
    progress_end = 90

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        if mock := context.get("_mock"):
            companies_data = mock.load("companies")
            num_companies = sum(
                len(ind.get("companies", []))
                for ind in companies_data.get("industries", [])
            )
            mode = context.get("mode", "unknown")
            mock_dir = getattr(mock, "_dir", "unknown")
            _log(on_progress, f"[MOCK] Mode={mode}, Loading from: {mock_dir}, {num_companies} companies")
            return {
                **context,
                "companies_count": num_companies,
                "companies_data": companies_data,
                "_step_summary": f"[MOCK] {num_companies} companies loaded",
            }

        # Check if user specified a niche industry — if so, use niche discovery
        user_profile = context.get("user_profile", {})
        target_industries = user_profile.get("target_industries", [])
        # target_industries can be list of strings or list of dicts with "name"/"display_name"
        niche_names = []
        # Build per-industry company caps from profile (e.g. user set 5 companies for Logistics)
        industry_caps: dict[str, int] = {}
        for t in target_industries:
            if isinstance(t, str):
                niche_names.append(t)
            elif isinstance(t, dict):
                name = t.get("display_name", t.get("name", ""))
                if name:
                    niche_names.append(name)
                    cap = t.get("max_companies")
                    if cap and int(cap) > 0:
                        industry_caps[name] = int(cap)
        niche_names = [n for n in niche_names if n]

        if niche_names:
            # Pass per-industry caps into context so _run_niche can apply them
            if industry_caps:
                context = {**context, "_industry_caps": industry_caps}
            return self._run_niche(context, niche_names, on_progress)

        impacts_data = context.get("impacts_data", [])

        # Filter industries — remove generics, dedup near-duplicates
        from backend.enrichment.industry_match import deduplicate_industries
        impacts_data = deduplicate_industries(impacts_data)

        # Collect industries — direct first (higher relevance), then indirect
        direct_industries: list[str] = []
        indirect_industries: list[str] = []
        for imp in impacts_data:
            for ind in imp.get("direct_industries", []):
                name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
                if name and name not in direct_industries:
                    direct_industries.append(name)
            for ind in imp.get("indirect_industries", []):
                name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
                if name and name not in indirect_industries and name not in direct_industries:
                    indirect_industries.append(name)

        all_industries = direct_industries + indirect_industries
        _log(on_progress, f"  {len(direct_industries)} direct + {len(indirect_industries)} indirect industries")

        companies_data = None
        num_companies = 0
        if all_industries:
            max_industries = 30
            if len(all_industries) > max_industries:
                _log(on_progress, f"  {len(all_industries)} industries found, searching top {max_industries}")
            search_industries = all_industries[:max_industries]

            # Tier 1: Google News RSS + LLM extraction (free, fast)
            _log(on_progress, "Tier 1: Discovering companies from news...")
            try:
                from backend.trends.google_news_discovery import discover_companies_from_news
                news_companies = discover_companies_from_news(
                    search_industries, on_progress=on_progress,
                    min_mentions=1, max_per_industry=100,
                )
            except Exception as e:
                logger.warning("Google News discovery failed: %s", e)
                news_companies = {}

            # Tier 2: Tavily for industries where news gave < 5
            tavily_industries = [
                ind for ind in search_industries
                if len(news_companies.get(ind, [])) < 5
            ]
            if tavily_industries:
                _log(on_progress, f"Tier 2: Tavily supplement for {len(tavily_industries)} industries")

            num_companies, companies_data = find_companies(
                industries=search_industries,
                output_path=str(Path(context["run_dir"]) / "companies.json"),
                on_progress=on_progress,
                news_companies=news_companies,
                tavily_industries=tavily_industries,
                run_obj=context.get("_run_obj"),
                industry_caps=industry_caps or None,
            )

            # Total-cap ceiling: if the user's profile defined per-industry
            # caps, the SUM of those caps is the maximum companies we should
            # ever enrich for this run. This is defense-in-depth — per-industry
            # caps inside find_companies already truncate, but if discovery
            # falls into a path that doesn't honor them (or returns extras),
            # we still cut to the user's intent here. Emit a structured event
            # so the UI can show "5 of N (filtered to your profile cap)".
            if industry_caps and companies_data:
                total_cap = sum(industry_caps.values())
                if total_cap > 0 and num_companies > total_cap:
                    pre_cap = num_companies
                    truncated: list[dict] = []
                    remaining = total_cap
                    for ind in companies_data.get("industries", []):
                        keep = ind.get("companies", [])[:remaining]
                        ind["companies"] = keep
                        remaining -= len(keep)
                        truncated.append(ind)
                        if remaining <= 0:
                            break
                    companies_data["industries"] = [t for t in truncated if t["companies"]]
                    num_companies = total_cap
                    logger.info("total cap applied: %d -> %d", pre_cap, total_cap)
                    run_obj = context.get("_run_obj")
                    if run_obj:
                        try:
                            from backend.pipeline.runner import _sync_push_event
                            _sync_push_event(run_obj, {
                                "event": "cap_applied",
                                "discovered": pre_cap,
                                "cap": total_cap,
                                "message": f"Filtered {pre_cap} discovered companies down to your profile cap of {total_cap}",
                            })
                        except Exception:
                            pass

            # If profile has a specific account_list, inject those companies
            # into the discovered set so they are always enriched.
            account_list: list[str] = user_profile.get("account_list") or []
            if account_list and companies_data:
                seen_names = {
                    c.get("company_name", "").lower().strip()
                    for ind in companies_data.get("industries", [])
                    for c in ind.get("companies", [])
                }
                injected = 0
                # Add account_list companies to the first industry block (or a new "Named Accounts" block)
                target_block = companies_data["industries"][0] if companies_data["industries"] else None
                if target_block is None:
                    target_block = {"industry": "Named Accounts", "companies": []}
                    companies_data["industries"].append(target_block)
                for acct in account_list:
                    if acct and acct.lower().strip() not in seen_names:
                        target_block["companies"].append({
                            "company_name": acct,
                            "domain": _guess_company_domain(acct),
                            "decision_makers": [],
                            "employee_count": "",
                            "company_news": [],
                            "description": "",
                            "mentions": 1,
                        })
                        injected += 1
                if injected:
                    num_companies += injected
                    _log(on_progress, f"account_list: injected {injected} named accounts into discovery")

        return {
            **context,
            "impacts_data": impacts_data,  # pass deduplicated version so lead_generator keys match
            "companies_count": num_companies,
            "companies_data": companies_data,
            "_step_summary": f"Found {num_companies} companies",
        }

    def _run_niche(self, context: dict, niche_names: list[str], on_progress) -> dict:
        """Run niche industry discovery for user-specified industries."""
        from backend.enrichment.niche_industry_discovery import discover_niche_companies

        target_size = (context.get("target_size") or "any").lower()
        size_label = f" [size={target_size}]" if target_size != "any" else ""
        _log(on_progress, f"Niche discovery for {len(niche_names)} industries{size_label}: {', '.join(niche_names[:3])}")

        output_data: dict = {"company_type": "niche", "industries": []}
        total_companies = 0
        seen_companies: dict[str, dict] = {}
        # Collect real trends per niche (LLM-clustered from the same headlines we pulled for discovery)
        niche_trends_by_industry: dict[str, list[dict]] = {}

        run_obj = context.get("_run_obj")
        niche_caps: dict[str, int] = context.get("_industry_caps") or {}
        for niche_idx, niche in enumerate(niche_names):
            _log(on_progress, f"  Discovering: {niche}")
            if run_obj:
                try:
                    from backend.pipeline.runner import _sync_push_event
                    _sync_push_event(run_obj, {
                        "event": "industry_scan_start",
                        "industry": niche,
                        "index": niche_idx + 1,
                        "total": len(niche_names),
                    })
                except Exception:
                    pass
            companies, trends = discover_niche_companies(niche, on_progress=on_progress, target_size=target_size)
            niche_trends_by_industry[niche] = trends

            # Apply per-industry cap from profile if set
            niche_cap = niche_caps.get(niche)
            if niche_cap and niche_cap > 0:
                pre_cap = len(companies)
                companies = companies[:niche_cap]
                logger.info("niche cap applied: %s -> %d (was %d)", niche, niche_cap, pre_cap)

            industry_block: dict = {"industry": niche, "companies": []}
            for c in companies:
                norm = c["name"].lower().strip()
                if norm in seen_companies:
                    industry_block["companies"].append(seen_companies[norm])
                    continue

                company_block = {
                    "company_name": c["name"],
                    "domain": _guess_company_domain(c["name"]),
                    "decision_makers": [],
                    "employee_count": "",
                    "company_news": [{"title": h} for h in c.get("headlines", [])[:5]],
                    "description": c.get("headlines", [""])[0] if c.get("headlines") else "",
                    "mentions": c.get("mentions", 1),
                    "signal": c.get("signals", [""])[0] if c.get("signals") else "",
                    "country_score": c.get("country_score", 0),
                }
                seen_companies[norm] = company_block
                industry_block["companies"].append(company_block)
                total_companies += 1

            output_data["industries"].append(industry_block)
            n_found = len(industry_block["companies"])
            if run_obj:
                try:
                    from backend.pipeline.runner import _sync_push_event
                    _sync_push_event(run_obj, {
                        "event": "industry_scan_found",
                        "industry": niche,
                        "companies": n_found,
                        "index": niche_idx + 1,
                        "total": len(niche_names),
                    })
                except Exception:
                    pass

        # Save
        out = Path(context["run_dir"]) / "companies.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(str(out), "w", encoding="utf-8") as f:
            json.dump(output_data, f, indent=2, ensure_ascii=False)

        _log(on_progress, f"Niche discovery complete: {total_companies} companies")

        # If profile has a specific account_list, inject those companies into the set
        account_list: list[str] = (context.get("user_profile") or {}).get("account_list") or []
        if account_list:
            seen_names = {c.get("company_name", "").lower().strip()
                          for ind in output_data["industries"] for c in ind.get("companies", [])}
            target_block = output_data["industries"][0] if output_data["industries"] else None
            if target_block is None:
                target_block = {"industry": "Named Accounts", "companies": []}
                output_data["industries"].append(target_block)
            injected = 0
            for acct in account_list:
                if acct and acct.lower().strip() not in seen_names:
                    target_block["companies"].append({
                        "company_name": acct,
                        "domain": _guess_company_domain(acct),
                        "decision_makers": [], "employee_count": "",
                        "company_news": [], "description": "", "mentions": 1, "signal": "",
                    })
                    injected += 1
            if injected:
                total_companies += injected
                _log(on_progress, f"account_list: injected {injected} named accounts")

        # Categorize companies by size using LLM (parallel batch)
        _log(on_progress, f"  Categorizing {total_companies} companies by size...")
        all_company_names = [c["company_name"] for ind in output_data["industries"] for c in ind.get("companies", [])]
        size_map = _categorize_companies_by_size(all_company_names)

        # Apply size categories and sort: country-specific first, then by mentions
        for ind_block in output_data["industries"]:
            for c in ind_block.get("companies", []):
                c["company_size"] = size_map.get(c["company_name"].lower().strip(), "unknown")
            ind_block["companies"].sort(key=lambda x: (-x.get("country_score", 0), -x.get("mentions", 1)))

        # Build lead_dicts directly — each company becomes a lead
        lead_dicts = []
        for ind_block in output_data["industries"]:
            niche = ind_block.get("industry", "")
            for c in ind_block.get("companies", []):
                headlines = c.get("company_news", [])
                headline_titles = [h.get("title", "") if isinstance(h, dict) else str(h) for h in headlines[:3]]

                # If user picked a target_size, use it as the lead's size_band so the
                # downstream UI can filter by it without re-running the categorizer.
                lead_size = target_size if target_size != "any" else c.get("company_size", "unknown")
                lead_dicts.append({
                    "run_id": context["run_id"],
                    "company_name": c["company_name"],
                    "company_domain": c.get("domain", ""),
                    "company_description": c.get("description", ""),
                    "company_news": headlines,
                    "company_size_band": lead_size,
                    "hop": 1,
                    "lead_type": "opportunity",
                    "trend_title": f"Industry Focus: {niche}",
                    "trigger_event": c.get("signal", ""),
                    "reason_relevant": "; ".join(headline_titles) if headline_titles else "",
                    "pain_point": "",
                    "service_pitch": "",
                    "opening_line": "",
                    "confidence": min(0.95, 0.40 + (c.get("mentions", 1) * 0.05)),
                    "contact_name": "",
                    "contact_role": "",
                    "contact_email": "",
                    "contact_linkedin": "",
                    "email_confidence": 0,
                    "email_subject": "",
                    "email_body": "",
                    "event_type": (c.get("signal", "").split("/")[0] if c.get("signal") else "")[:200],
                    "target_roles": [],
                    "causal_chain": [],
                    "buying_signals": c.get("signal", ""),
                    "_people": [],
                })

        _log(on_progress, f"  Created {len(lead_dicts)} leads from {total_companies} companies")

        # Build trend_dicts from REAL clustered trends (not just placeholders).
        # Each niche industry contributes its own LLM-extracted trends.
        trend_dicts: list[dict] = []
        trend_id_counter = 0
        for niche in niche_names:
            real_trends = niche_trends_by_industry.get(niche, [])
            if real_trends:
                for t in real_trends:
                    trend_dicts.append({
                        "id": f"niche_trend_{trend_id_counter}",
                        "title": t.get("title", "")[:200],
                        "summary": t.get("summary", "")[:600],
                        "severity": t.get("severity", "medium"),
                        "trend_type": t.get("trend_type", "niche_discovery"),
                        "industries": [niche],
                        "keywords": niche.lower().split()[:5],
                        "trend_score": None,
                        "trend_level": "major",
                        "article_count": t.get("headline_count", 0),
                        "article_snippets": t.get("sample_headlines", []),
                        "direct_impact": [niche],
                        "indirect_impact": [],
                    })
                    trend_id_counter += 1
            else:
                # Fallback: niche had no trends — add placeholder so the niche still appears in UI
                trend_dicts.append({
                    "id": f"niche_trend_{trend_id_counter}",
                    "title": f"Industry Focus: {niche}",
                    "summary": f"Companies discovered in {niche} (no clustered trends available)",
                    "severity": "medium",
                    "trend_type": "niche_discovery",
                    "industries": [niche],
                    "keywords": niche.lower().split()[:5],
                    "trend_score": None,
                    "trend_level": "major",
                    "article_count": 0,
                    "direct_impact": [niche],
                    "indirect_impact": [],
                })
                trend_id_counter += 1

        _log(on_progress, f"  Built {len(trend_dicts)} trends across {len(niche_names)} industries")

        return {
            **context,
            "companies_count": total_companies,
            "companies_data": output_data,
            "lead_dicts": lead_dicts,
            "trend_dicts": trend_dicts,
            "leads_count": len(lead_dicts),
            "num_trends": len(niche_names),
            # Skip LeadGeneratorStep — we already built leads (but still run enrichment)
            "_skip_lead_generator": True,
            "_step_summary": f"Found {total_companies} companies in {len(niche_names)} niche industries",
        }


def _categorize_companies_by_size(names: list[str]) -> dict[str, str]:
    """Categorize companies by size using LLM. Returns {lowercase_name: size}."""
    settings = get_settings()
    if not settings.openai_api_key or not names:
        return {}

    from openai import OpenAI
    from concurrent.futures import ThreadPoolExecutor
    client = OpenAI(api_key=settings.openai_api_key)

    size_map: dict[str, str] = {}
    batches = [names[i:i+30] for i in range(0, len(names), 30)]

    def _categorize_batch(batch):
        try:
            import json
            resp = client.chat.completions.create(
                model=settings.model_email,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": f"""Categorize these companies by size:
{', '.join(batch)}

Return JSON: {{"large": ["name1"], "mid": ["name2"], "sme": ["name3"], "startup": ["name4"], "unknown": ["name5"]}}
Large = stock-exchange listed or Fortune 500. Mid = established growth-stage. SME = small/regional. Startup = early-stage funded."""}],
                temperature=0.1, max_tokens=1000,
            )
            data = json.loads(resp.choices[0].message.content)
            result = {}
            for size in ["large", "mid", "sme", "startup", "unknown"]:
                for name in data.get(size, []):
                    result[name.lower().strip()] = size
            return result
        except Exception:
            return {}

    with ThreadPoolExecutor(max_workers=5) as pool:
        batch_results = list(pool.map(_categorize_batch, batches))

    for br in batch_results:
        size_map.update(br)

    return size_map
