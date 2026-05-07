"""Company Enrichment Step — deep per-company intel using FREE sources.

Sources (in order):
  1. DuckDuckGo categorised search (leadership, financials, growth)
  2. DuckDuckGo news
  3. Newspaper4k + Trafilatura deep article extraction
  4. GPT structured extraction from article text
  5. Tavily (FALLBACK ONLY — costs money, used when DDG returns nothing)

Emits a `company_enriched` SSE event after each company so the frontend
can display results progressively.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Callable, Optional

from backend.enrichment.common import log as _log
from backend.config import get_settings, get_active_country_name, get_active_country_code

logger = logging.getLogger(__name__)

# Domains to skip when extracting articles
SKIP_DOMAINS = frozenset([
    "youtube.com", "linkedin.com", "twitter.com", "x.com",
    "facebook.com", "instagram.com", "pitchbook.com", "pinterest.com",
])


def _slugify_domain(name: str) -> str:
    """Best-effort domain guess from a company name (e.g. 'Acme Pvt Ltd' -> 'acme.com')."""
    slug = name.lower().strip()
    for w in ["limited", "ltd", "pvt", "inc", "india", "private"]:
        slug = slug.replace(w, "")
    slug = re.sub(r"[^a-z0-9]+", "", slug)
    return f"{slug}.com" if slug else ""

# ---------------------------------------------------------------------------
# DDG search (free)
# ---------------------------------------------------------------------------

def _ddg_text(query: str, max_results: int = 8) -> list[dict]:
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
            time.sleep(1.2)
            return results
    except Exception as e:
        logger.warning("DDG text search failed: %s", e)
        return []


def _ddg_news(query: str, max_results: int = 12) -> list[dict]:
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.news(query, max_results=max_results))
            time.sleep(1.2)
            return results
    except Exception as e:
        logger.warning("DDG news search failed: %s", e)
        return []


# ---------------------------------------------------------------------------
# Relevance filter (from company_intel.py)
# ---------------------------------------------------------------------------

def _is_relevant(text: str, company_name: str) -> bool:
    """Word-boundary aware relevance check.

    Critical for ambiguous names like 'Micro Plastics' (the company) vs
    'microplastics' (the material) — substring matching would treat them
    as the same. We require the company name to appear as a coherent
    phrase with word boundaries on both sides.
    """
    if not text:
        return False
    text_lower = text.lower()
    name_lower = company_name.lower().strip()

    # Word-boundary regex match for the full name as a phrase
    # \b ensures the name doesn't appear as part of a longer word
    name_pattern = r"\b" + re.escape(name_lower).replace(r"\ ", r"\s+") + r"\b"
    if re.search(name_pattern, text_lower):
        return True

    # Multi-word fallback: all significant words must appear AS WORDS (not substrings)
    words = name_lower.split()
    if len(words) > 1:
        skip = {"the", "of", "and", "inc", "ltd", "llp", "pvt", "private",
                "limited", "co", "corp", "corporation", "group", "international", "india"}
        significant = [w for w in words if w not in skip and len(w) > 2]
        if significant and all(re.search(r"\b" + re.escape(w) + r"\b", text_lower) for w in significant):
            return True
    return False


def _filter_results(results: list[dict], company_name: str, text_key: str = "snippet") -> list[dict]:
    out = []
    for r in results:
        combined = f"{r.get('title', '')} {r.get(text_key, '')} {r.get('url', '')}"
        if _is_relevant(combined, company_name):
            out.append(r)
    return out


# ---------------------------------------------------------------------------
# Recency filter — drop news older than 1 year
# ---------------------------------------------------------------------------

def _parse_date(date_str: str) -> Optional[datetime]:
    """Parse various date formats DDG returns. Returns None if unparseable."""
    if not date_str:
        return None
    # Common formats DDG news returns
    fmts = ["%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d", "%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S"]
    for fmt in fmts:
        try:
            dt = datetime.strptime(date_str, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except (ValueError, TypeError):
            continue
    return None


def _filter_by_recency(news_items: list[dict], days: int = 365) -> list[dict]:
    """Drop news older than N days. Items without a parseable date are kept (can't filter)."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    out = []
    for n in news_items:
        dt = _parse_date(n.get("date", ""))
        if dt is None:
            out.append(n)  # keep — no date means we can't filter
        elif dt >= cutoff:
            out.append(n)
    # Sort newest-first
    out.sort(key=lambda x: _parse_date(x.get("date", "")) or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    return out


# ---------------------------------------------------------------------------
# Deep article extraction
# ---------------------------------------------------------------------------

def _extract_article(url: str) -> dict | None:
    """Try Newspaper4k first, fallback to Trafilatura."""
    # Newspaper4k
    try:
        from newspaper import Article
        article = Article(url)
        article.download()
        article.parse()
        try:
            article.nlp()
            keywords = article.keywords
            nlp_summary = article.summary
        except Exception:
            keywords = []
            nlp_summary = ""
        if article.text and len(article.text) > 200:
            return {
                "title": article.title or "",
                "authors": article.authors or [],
                "text": article.text[:3000],
                "keywords": keywords[:15],
                "summary": nlp_summary[:500] if nlp_summary else "",
                "source": "newspaper4k",
            }
    except Exception:
        pass

    # Trafilatura fallback
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(
                downloaded, include_comments=False,
                include_tables=True, include_links=False,
            )
            if text and len(text) > 200:
                return {"title": "", "authors": [], "text": text[:3000],
                        "keywords": [], "summary": "", "source": "trafilatura"}
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# Collect URLs from DDG results, skipping social media
# ---------------------------------------------------------------------------

def _collect_urls(results: list[dict], limit: int = 3) -> list[str]:
    urls: list[str] = []
    for r in results:
        url = r.get("url") or r.get("href") or ""
        if not url or not url.startswith("http"):
            continue
        if any(d in url for d in SKIP_DOMAINS):
            continue
        if url not in urls:
            urls.append(url)
        if len(urls) >= limit:
            break
    return urls


# ---------------------------------------------------------------------------
# GPT structured extraction
# ---------------------------------------------------------------------------

def _gpt_extract(company_name: str, article_texts: list[dict], api_key: str,
                 target_industry: str = "", recent_headlines: list[dict] | None = None) -> dict:
    """Use GPT to extract structured company intel from article texts.

    target_industry: if provided, GPT validates the company actually belongs to it.
    recent_headlines: list of {title, date} from last 365 days for recency check.
    """
    if not article_texts:
        return {}

    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    settings = get_settings()

    # Build context from articles
    blocks = []
    for a in article_texts[:8]:
        title = a.get("title", "Untitled")
        text = a.get("text", "")[:2000]
        blocks.append(f"ARTICLE: {title}\n{text}\n")
    context = "\n---\n".join(blocks)

    # Build recent headlines list for the model
    recent_block = ""
    if recent_headlines:
        recent_lines = []
        for h in recent_headlines[:10]:
            date_str = h.get("date", "")[:10] if h.get("date") else "no-date"
            recent_lines.append(f"  [{date_str}] {h.get('title', '')[:140]}")
        recent_block = "RECENT HEADLINES (last 12 months):\n" + "\n".join(recent_lines) + "\n\n"

    industry_check = ""
    if target_industry:
        industry_check = f"""
TARGET INDUSTRY VERIFICATION (CRITICAL):
The user is searching for companies in: "{target_industry}"
You MUST verify "{company_name}" actually operates in this industry based on the article evidence.
Set "is_target_industry" to true ONLY if the articles clearly establish that {company_name} operates in {target_industry}.
If unclear, irrelevant, or contradictory (e.g. it's a different sector entirely), set it to false.
Set "industry_match_confidence" to "high", "medium", or "low".
"""

    target_country = get_active_country_name() or "India"
    geo_focus = f"""
GEOGRAPHIC FOCUS — HARD RULE:
Target country: {target_country}. The salesperson is selling INTO {target_country}.
1. If this company is a global multinational (e.g. Amazon, Google, Microsoft, Unilever), frame EVERY field
   around its {target_country} subsidiary / operations — prefer the {target_country} country head as `ceo_name`,
   {target_country}-specific revenue/employee counts, {target_country}-specific partnerships/expansions/signals.
2. If the articles only provide GLOBAL numbers (revenue, employee_count, market cap) with no {target_country}
   breakout, you MUST append the literal suffix " (global)" to those values so the reader knows they are not
   local. Examples: `"revenue": "$716.9B FY2025 (global)"`, `"employee_count": "1,556,000 (global)"`.
3. For `ceo_name` on multinationals: if a {target_country} country head / MD is named in the articles,
   put THAT person in `ceo_name` and append " (India country head)" or similar. Put the global CEO in
   `key_people` with role "Global CEO". If no {target_country}-specific leader is named, use the global
   CEO and append " (global)" to the role in `key_people`.
4. For Indian-registered/native companies (PhonePe, Reliance, HDFC Bank, etc.), DO NOT add "(global)" —
   their numbers ARE {target_country}-specific. Only add the suffix when there is a clear geographic mismatch.
5. `hot_signals`, `most_recent_event`, `pain_points`, `recent_partnerships`, `expansion_signals`:
   prefer {target_country}-specific events. If the only events available are global and have no clear
   {target_country} implication, include them but prefix with "(global) ".
6. `company_summary`: frame the 3-4 sentences around the company's {target_country} operations when it is
   a multinational; for native {target_country} companies, just describe the company normally.
"""

    try:
        resp = client.chat.completions.create(
            model=settings.model_email,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": f"""You are a strict, evidence-based business analyst. Extract a structured profile for "{company_name}" from the articles below.

{recent_block}ARTICLES:
{context}
{industry_check}{geo_focus}
Return JSON:
{{
  "is_target_industry": true,
  "industry_match_confidence": "high|medium|low",
  "ceo_name": "name or empty string",
  "key_people": [{{"name": "...", "role": "..."}}],
  "revenue": "latest revenue/turnover figure with year (e.g. '$1.2B FY2025') or empty string",
  "employee_count": "number or range or empty string",
  "headquarters": "city, country or empty string",
  "industry": "primary sector this company operates in (be specific)",
  "founded": "year or empty string",
  "key_products": ["product/service 1 (only the company's own)", ...],
  "recent_partnerships": ["partnership detail 1 (last 12 months only)", ...],
  "expansion_signals": ["expansion/acquisition detail 1 (last 12 months only)", ...],
  "funding_info": "latest funding round with amount and date or empty string",
  "company_summary": "3-4 sentence overview using ONLY facts from articles. State what they do, scale, and recent activity.",
  "buying_readiness": "high|medium|low",
  "buying_readiness_reason": "1 sentence explaining why",
  "pain_points": ["specific business challenge backed by article evidence", ...],
  "hot_signals": ["recent notable event with date if available (last 12 months only)", ...],
  "most_recent_event": "MUST be from the last 12 months. Format: 'Event description (YYYY-MM-DD)'. If no event from the last 12 months exists, return empty string '' — do NOT use older events.",
  "most_recent_event_date": "YYYY-MM-DD of the most_recent_event, or empty string. Used by the UI to badge freshness.",
  "data_quality": "high|medium|low — based on article relevance and depth"
}}

STRICT RULES:
1. ONLY state facts explicitly mentioned in the articles. NEVER invent partnerships, numbers, names, or dates.
2. If a fact is not in the articles, use "" (empty string) or [] (empty array). Do NOT guess.
3. Recency: ONLY include events/partnerships/expansions from the last 12 months. Reject older items.
4. Industry verification: If the articles do NOT establish this company is in "{target_industry}", set is_target_industry=false. Do NOT force a match.
5. Numbers: Use actual figures from articles. If revenue is not stated, leave it blank — do NOT estimate.
6. If the articles are about a DIFFERENT company with a similar name, set data_quality="low" and is_target_industry=false.
7. **CRITICAL — most_recent_event MUST be from the last 12 months.** If the most newsworthy event you can find is older than 12 months, return "" (empty string) for most_recent_event AND most_recent_event_date. The UI will show "no recent corporate events" instead of surfacing a stale event as the flagging reason. NEVER include events from 2022, 2021 or earlier in this field — even if they were significant."""}],
            temperature=0.1,
            max_tokens=2000,
        )
        # Cost tracking
        try:
            from backend.cost.meter import record, estimate_llm_cost_inr
            tin = resp.usage.prompt_tokens if resp.usage else 0
            tout = resp.usage.completion_tokens if resp.usage else 0
            record(source="openai", operation="extraction",
                   cost_inr=estimate_llm_cost_inr(settings.model_email, tin, tout),
                   tokens_in=tin, tokens_out=tout, company_name=company_name)
        except Exception:
            pass
        return json.loads(resp.choices[0].message.content)
    except Exception as e:
        logger.warning("GPT extraction failed for %s: %s", company_name, e)
        return {}


# ---------------------------------------------------------------------------
# Tavily fallback (only when DDG returns nothing)
# ---------------------------------------------------------------------------

def _tavily_fallback(company_name: str) -> list[dict]:
    """Use Tavily ONLY as a last resort when DDG is completely blocked."""
    try:
        from backend.cache import cached_tavily, TTL_COMPANY
        results = cached_tavily(
            f"{company_name} company news",
            ttl=TTL_COMPANY,
            max_results=5,
            topic="news",
        )
        articles = []
        for r in results:
            content = r.get("content", "") or r.get("raw_content", "")
            if content and len(content) > 100:
                articles.append({
                    "title": r.get("title", ""),
                    "text": content[:3000],
                    "authors": [],
                    "keywords": [],
                    "summary": "",
                    "source": "tavily",
                })
        return articles
    except Exception as e:
        logger.warning("Tavily fallback failed for %s: %s", company_name, e)
        return []


# ---------------------------------------------------------------------------
# Main per-company enrichment function
# ---------------------------------------------------------------------------

def enrich_single_company(
    company_name: str,
    on_progress: Optional[Callable[[str], None]] = None,
    target_industry: str = "",
    include_brief: bool = False,
) -> dict:
    """Enrich a single company using free sources + GPT structuring.

    target_industry: validates that the company actually belongs to this industry.
                     If validation fails, returns dict with skip=True.
    include_brief:   when True, additionally runs the full free_deep_research pipeline
                     (Wikipedia + Wikidata + yfinance + Tofler + Screener + LLM brief)
                     and stashes `_report_markdown` / `_sources_data` / `_deep_research_meta`
                     on the result so the email modal can reuse the brief without
                     re-running deep research. Costs more — only enable for company_first
                     mode where the user explicitly named the company.
    Returns a dict with structured intel fields, or {"skip": True, "reason": "..."} if invalid.
    """
    settings = get_settings()
    _log(on_progress, f"  Enriching: {company_name}")

    all_articles: list[dict] = []
    all_news: list[dict] = []
    search_results: dict[str, list[dict]] = {}

    # --- 1. Categorised DDG text searches (recency-biased + phrase-quoted) ---
    # Always quote the company name to force exact-phrase matching. This stops
    # name-collisions like "Micro Plastics" (the company) matching "microplastics"
    # (the material) in environmental headlines.
    current_year = datetime.now().year
    quoted = f'"{company_name}"'
    target_country = get_active_country_name() or "India"
    queries = {
        "leadership": f'{quoted} {target_country} CEO country head MD leadership {current_year}',
        "financials": f'{quoted} {target_country} revenue funding valuation {current_year-1} {current_year}',
        "growth": f'{quoted} {target_country} expansion acquisition partnership launch {current_year}',
    }
    total_ddg_results = 0
    for category, query in queries.items():
        raw = _ddg_text(query, max_results=6)
        parsed = [{"title": r.get("title", ""), "snippet": r.get("body", ""),
                    "url": r.get("href", "")} for r in raw]
        filtered = _filter_results(parsed, company_name)
        search_results[category] = filtered
        total_ddg_results += len(filtered)

        # Extract top 2 articles per category
        for url in _collect_urls(filtered, limit=2):
            art = _extract_article(url)
            if art and _is_relevant(f"{art.get('title', '')} {art['text'][:500]}", company_name):
                all_articles.append(art)

    _log(on_progress, f"    DDG search: {total_ddg_results} results, {len(all_articles)} articles extracted")

    # --- 2. DDG news (quoted phrase match + country context) ---
    raw_news = _ddg_news(f'{quoted} {target_country}', max_results=15)
    parsed_news = [{"title": r.get("title", ""), "snippet": r.get("body", ""),
                     "date": r.get("date", ""), "url": r.get("url", "")} for r in raw_news]
    all_news = _filter_results(parsed_news, company_name)
    # Apply 1-year recency filter (drops anything older than 365 days, sorts newest first)
    all_news = _filter_by_recency(all_news, days=365)

    # Extract top 2 news articles (now from most-recent first)
    for url in _collect_urls(all_news, limit=2):
        art = _extract_article(url)
        if art and _is_relevant(f"{art.get('title', '')} {art['text'][:500]}", company_name):
            all_articles.append(art)

    _log(on_progress, f"    DDG news: {len(all_news)} recent (≤1yr) headlines, {len(all_articles)} total articles")

    # --- 2b. Google News RSS (fresher headlines, country-scoped) ---
    google_news_items: list[dict] = []
    try:
        from backend.enrichment.free_deep_research import _fetch_google_news
        anchors_for_news = {"country": get_active_country_name() or "India"}
        if target_industry:
            anchors_for_news["industry"] = target_industry
        google_news_items = _fetch_google_news(company_name, days=365, max_items=20, anchors=anchors_for_news)
        if google_news_items and isinstance(google_news_items, list):
            # Map to the same shape as our existing news items
            mapped = []
            for n in google_news_items:
                if not isinstance(n, dict) or n.get("error"):
                    continue
                title = n.get("title", "")
                if not title:
                    continue
                # Strict word-boundary relevance check
                if not _is_relevant(title, company_name):
                    continue
                mapped.append({
                    "title": title,
                    "snippet": title,
                    "date": n.get("date", ""),
                    "url": n.get("link", ""),
                    "source": n.get("source", "Google News"),
                })
            # Merge with existing news, dedupe by title
            existing_titles = {n.get("title", "").lower() for n in all_news}
            for n in mapped:
                if n["title"].lower() not in existing_titles:
                    all_news.append(n)
                    existing_titles.add(n["title"].lower())
            # Re-sort newest first
            all_news = _filter_by_recency(all_news, days=365)
            _log(on_progress, f"    Google News: +{len(mapped)} recent (≤1yr) headlines (total now: {len(all_news)})")
    except Exception as e:
        logger.warning("Google News fetch failed for %s: %s", company_name, e)

    # --- 2c. Auto-discover ticker → fetch NSE filings (freshest source for listed cos) ---
    nse_filings: list[dict] = []
    discovered_ticker = ""
    try:
        from backend.enrichment.free_deep_research import _discover_ticker, _fetch_nse_announcements
        discovered_ticker = _discover_ticker(company_name, {}, {"country": get_active_country_name() or "India"})
        if discovered_ticker:
            clean_ticker = discovered_ticker.replace(".NS", "").replace(".BO", "")
            _log(on_progress, f"    Discovered ticker: {discovered_ticker} — fetching NSE filings...")
            nse_filings = _fetch_nse_announcements(clean_ticker, days=180)
            if nse_filings and isinstance(nse_filings, list):
                # Filter out errors and convert to news-shaped items
                valid_filings = [f for f in nse_filings if isinstance(f, dict) and not f.get("error") and f.get("subject")]
                _log(on_progress, f"    NSE filings: {len(valid_filings)} from last 180 days")
                # Add NSE filings as high-priority news items
                for f in valid_filings[:10]:
                    subject = f.get("subject", "")
                    date_raw = f.get("date", "") or ""
                    # NSE date format: "06-Apr-2026 14:30:00" → take first 10 chars + parse to YYYY-MM-DD
                    date_iso = ""
                    try:
                        # Try parsing several NSE date formats
                        for fmt in ("%d-%b-%Y %H:%M:%S", "%d-%b-%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                            try:
                                dt = datetime.strptime(date_raw[:19] if len(date_raw) > 19 else date_raw, fmt)
                                date_iso = dt.strftime("%Y-%m-%d")
                                break
                            except ValueError:
                                continue
                    except Exception:
                        pass
                    title = f"NSE filing: {subject}"
                    if title.lower() not in {n.get("title", "").lower() for n in all_news}:
                        all_news.insert(0, {  # NSE filings go to the TOP (freshest, most authoritative)
                            "title": title,
                            "snippet": subject,
                            "date": date_iso,
                            "url": f.get("url", ""),
                            "source": "NSE",
                        })
    except Exception as e:
        logger.warning("NSE filings fetch failed for %s: %s", company_name, e)

    # --- 2.5 Regex email scan — extract any email addresses visible in DDG snippets/articles ---
    # This catches contact emails that appear in search result snippets (e.g. "contact@company.co.za")
    # without needing a full scrape. Results stored for later use in email brain fallback.
    _email_re = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
    _scraped_emails: list[str] = []
    _email_blacklist = {'example.com', 'test.com', 'gmail.com', 'yahoo.com', 'hotmail.com',
                        'outlook.com', 'domain.com', 'email.com', 'mail.com'}
    for article in all_articles:
        text = " ".join(filter(None, [article.get("title",""), article.get("snippet",""),
                                       article.get("content",""), article.get("body","")]))
        for email in _email_re.findall(text):
            domain_part = email.split("@")[-1].lower()
            if domain_part not in _email_blacklist and not domain_part.startswith("sentry."):
                if email not in _scraped_emails:
                    _scraped_emails.append(email)

    # --- 3. Tavily fallback if everything still empty ---
    used_tavily = False
    if total_ddg_results == 0 and len(all_news) == 0:
        _log(on_progress, f"    Everything empty — falling back to Tavily")
        tavily_articles = _tavily_fallback(company_name)
        all_articles.extend(tavily_articles)
        used_tavily = bool(tavily_articles)
        if used_tavily:
            _log(on_progress, f"    Tavily fallback: {len(tavily_articles)} articles")

    # --- 4. GPT structured extraction (with industry validation) ---
    intel: dict = {}
    if all_articles and settings.openai_api_key:
        _log(on_progress, f"    Extracting structured intel via GPT (target: {target_industry or 'any'})...")
        intel = _gpt_extract(company_name, all_articles, settings.openai_api_key,
                             target_industry=target_industry, recent_headlines=all_news)

        # Industry validation gate — skip if company doesn't match target industry
        if target_industry and intel:
            is_match = intel.get("is_target_industry", True)
            confidence = intel.get("industry_match_confidence", "low")
            if not is_match or confidence == "low":
                _log(on_progress, f"    SKIP {company_name}: not in target industry '{target_industry}' (match={is_match}, conf={confidence})")
                return {"skip": True, "reason": f"not in target industry '{target_industry}'",
                        "company_name": company_name}

        # Geography validation gate — skip if company is clearly in a non-target country.
        # Checks HQ field AND summary/news content (catches cases where HQ is blank
        # but the text clearly describes an India/non-Africa company).
        active_country = get_active_country_name()
        if active_country and intel and get_settings().region == "africa":
            hq_raw = (intel.get("headquarters") or "").lower()
            # Build a searchable text blob: HQ + summary + first news headline
            _geo_text = " ".join(filter(None, [
                hq_raw,
                (intel.get("company_summary") or "").lower()[:300],
                (all_news[0].get("title") if all_news else ""),
            ]))
            # Strong India signals — city names, currency, regulatory bodies
            _INDIA_SIGNALS = {
                "india", "indian", "mumbai", "delhi", "bengaluru", "bangalore",
                "hyderabad", "pune", "kolkata", "chennai", "gurgaon", "gurugram",
                "nse", "bse", "sebi", "rbi", "₹", "crore", "lakh",
                "india-based", "india's", "indian market",
            }
            _OTHER_WRONG = {
                "china", "beijing", "shanghai", "japan", "tokyo",
                "usa", "united states", "california", "new york",
                "uk", "united kingdom", "london", "germany", "france",
                "australia", "canada", "brazil", "singapore", "netherlands",
            }
            if any(sig in _geo_text for sig in _INDIA_SIGNALS):
                _log(on_progress, f"    SKIP {company_name}: India signals found in profile text")
                return {"skip": True, "reason": "company appears to be India-based (not Africa)",
                        "company_name": company_name}
            if hq_raw and any(c in hq_raw for c in _OTHER_WRONG):
                _log(on_progress, f"    SKIP {company_name}: HQ '{intel.get('headquarters')}' outside Africa")
                return {"skip": True, "reason": f"headquartered outside Africa (HQ: {intel.get('headquarters')})",
                        "company_name": company_name}

    # --- 4.5. Assessor + scrapegraph fallback ─────────────────────────────
    # The cheap DDG+GPT pipeline ran above. Now ask the LLM if what we have
    # is actually useful. If not (small private company case), fire scrapegraph
    # on the company website and merge the scraped data into `intel`.
    sg_data: dict = {}
    if settings.openai_api_key:
        # Build a fake "sources" dict in the shape the assessor expects
        sources_for_assess = {
            "google_news": all_news,
            "wikipedia": {},
            "wikidata": {},
            "yfinance": {},
            "tofler": {},
            "website_about": [],
            "marketplace_data": [],
            "ddg_search": {},
        }
        # Inject any signal we have so the assessor can judge fairly
        if intel.get("company_summary"):
            sources_for_assess["wikipedia"] = {"title": company_name, "summary": intel["company_summary"]}
        if intel.get("ceo_name") or intel.get("key_people"):
            sources_for_assess["yfinance"] = {
                "longName": company_name,
                "officers": intel.get("key_people", []) or ([{"name": intel.get("ceo_name", ""), "title": "CEO"}] if intel.get("ceo_name") else []),
                "industry": intel.get("industry", ""),
            }
        try:
            from backend.enrichment.free_deep_research import _assess_data_sufficiency
            assessment = _assess_data_sufficiency(company_name, sources_for_assess, settings.openai_api_key)
            _log(on_progress, f"    Assessor: sufficient={assessment.get('sufficient')} — {assessment.get('reason', '')[:120]}")
        except Exception as e:
            logger.warning("Assessor failed for %s: %s", company_name, e)
            assessment = {"sufficient": True}  # conservative default — don't waste a scrapegraph call on assessor errors

        # Only fire scrapegraph if the assessor judged the data insufficient
        if not assessment.get("sufficient"):
            _log(on_progress, f"    Tier 4: firing scrapegraph fallback for {company_name}")
            try:
                from backend.enrichment.free_deep_research import _fetch_scrapegraph_website
                # Pass any known website hint we already have so the wrapper
                # doesn't blindly pick a parked domain (e.g. recove.com vs recove.in)
                _hint = (intel.get("website") or intel.get("official_website") or "")
                # `sources_for_assess` is the only structured source dict in scope here.
                # The legacy code referenced an undefined `sources` variable.
                if not _hint:
                    _wd = (sources_for_assess.get("wikidata") or {}) if isinstance(sources_for_assess, dict) else {}
                    _ddg = (sources_for_assess.get("ddg_search") or {}) if isinstance(sources_for_assess, dict) else {}
                    _hint = _wd.get("website") or (_ddg.get("official_website") if isinstance(_ddg, dict) else "") or ""
                sg_data = _fetch_scrapegraph_website(company_name, settings.openai_api_key, _hint)
                if sg_data and not sg_data.get("error"):
                    _log(on_progress, f"    Scrapegraph: scraped {sg_data.get('website', '?')}")
                    # Merge scraped profile into intel — only fill BLANK fields, never overwrite
                    sg_profile = sg_data.get("profile") or {}
                    if isinstance(sg_profile, dict):
                        if not intel.get("ceo_name"):
                            ld_list = sg_profile.get("leadership") or []
                            if ld_list and isinstance(ld_list, list) and ld_list[0].get("name"):
                                intel["ceo_name"] = ld_list[0]["name"]
                        if not intel.get("key_people") and sg_profile.get("leadership"):
                            intel["key_people"] = sg_profile["leadership"]
                        if not intel.get("headquarters") and sg_profile.get("headquarters"):
                            intel["headquarters"] = sg_profile["headquarters"]
                        if not intel.get("industry") and sg_profile.get("industry"):
                            intel["industry"] = sg_profile["industry"]
                        if not intel.get("founded") and sg_profile.get("founded_year"):
                            intel["founded"] = sg_profile["founded_year"]
                        if not intel.get("key_products") and sg_profile.get("key_products"):
                            intel["key_products"] = sg_profile["key_products"]
                        if not intel.get("company_summary") and sg_profile.get("about_us"):
                            intel["company_summary"] = sg_profile["about_us"]
                else:
                    _log(on_progress, f"    Scrapegraph failed: {sg_data.get('error', 'unknown')}")
                    sg_data = {}
            except Exception as e:
                logger.warning("Scrapegraph fallback failed for %s: %s", company_name, e)
                sg_data = {}

    # --- 5. Build enrichment result ---
    news_headlines = [{"title": n.get("title", ""), "date": n.get("date", ""),
                       "url": n.get("url", "")} for n in all_news[:15]]

    # Pull additional information from scrapegraph (GSTIN, certifications, etc.)
    sg_profile = (sg_data.get("profile") or {}) if isinstance(sg_data, dict) else {}
    additional_info: dict = {}
    for k in ["cin", "gstin", "pan", "authorized_capital", "paid_up_capital", "registered_address",
              "certifications", "awards", "subsidiaries", "parent_company", "stock_ticker",
              "hsn_codes", "countries_served", "patents_filed"]:
        v = sg_profile.get(k)
        if v:
            additional_info[k] = v

    result = {
        "company_name": company_name,
        "domain": _slugify_domain(company_name),
        "enriched_at": datetime.now().isoformat(),
        "sources_used": [],
        "ddg_results_count": total_ddg_results,
        "news_count": len(all_news),
        "articles_extracted": len(all_articles),
        "used_tavily_fallback": used_tavily,
        "target_industry": target_industry,
        # Structured intel from GPT (possibly augmented by scrapegraph)
        "ceo_name": intel.get("ceo_name", ""),
        "key_people": intel.get("key_people", []),
        "revenue": intel.get("revenue", ""),
        "employee_count": intel.get("employee_count", ""),
        "headquarters": intel.get("headquarters", ""),
        "industry": intel.get("industry", ""),
        "founded": intel.get("founded", ""),
        "key_products": intel.get("key_products", []),
        "recent_partnerships": intel.get("recent_partnerships", []),
        "expansion_signals": intel.get("expansion_signals", []),
        "funding_info": intel.get("funding_info", ""),
        "company_summary": intel.get("company_summary", ""),
        "buying_readiness": intel.get("buying_readiness", "medium"),
        "buying_readiness_reason": intel.get("buying_readiness_reason", ""),
        "pain_points": intel.get("pain_points", []),
        "hot_signals": intel.get("hot_signals", []),
        "most_recent_event": intel.get("most_recent_event", ""),
        "most_recent_event_date": intel.get("most_recent_event_date", ""),
        "industry_match_confidence": intel.get("industry_match_confidence", ""),
        "data_quality": intel.get("data_quality", ""),
        # Dynamic Additional Information section (only populated when sg fired)
        "additional_info": additional_info,
        # Raw data for context
        "news_headlines": news_headlines,
        "search_results": {k: [{"title": r["title"], "snippet": r.get("snippet", "")}
                                for r in v[:5]] for k, v in search_results.items()},
    }

    if total_ddg_results > 0:
        result["sources_used"].append("DuckDuckGo")
    if google_news_items:
        result["sources_used"].append("Google News")
    if discovered_ticker and nse_filings and not (isinstance(nse_filings[0], dict) and nse_filings[0].get("error")):
        result["sources_used"].append(f"NSE ({discovered_ticker})")
    if all_articles:
        result["sources_used"].append("Newspaper4k/Trafilatura")
    if intel:
        result["sources_used"].append("AI Synthesis")
    if used_tavily:
        result["sources_used"].append("Web Search (fallback)")
    if sg_data and sg_data.get("website"):
        result["sources_used"].append("Deep Site Extract")
        # Capture the discovered website URL + derive real domain from it
        _sg_website = sg_data.get("website", "").strip()
        if _sg_website:
            result["website"] = _sg_website
            try:
                from urllib.parse import urlparse as _up
                _h = _up(_sg_website).netloc.replace("www.", "").strip()
                if _h and "." in _h:
                    result["domain"] = _h
            except Exception:
                pass
    # Surface ticker if discovered
    if discovered_ticker:
        result["ticker"] = discovered_ticker
    # Carry scraped emails through so email brain can use them as fallback
    if _scraped_emails:
        result["scraped_contact_emails"] = _scraped_emails

    # --- 6. Optional: full deep-research brief (company_first mode only) -----
    # Runs the wider free_deep_research pipeline (Wikipedia + Wikidata + yfinance +
    # Tofler + Screener) and stashes the markdown brief + raw sources_data so the
    # email modal / email_brain can reuse them without re-running deep research.
    # Only fires when explicitly requested — industry/product modes skip this.
    if include_brief:
        try:
            import asyncio
            from backend.enrichment.free_deep_research import run_free_deep_research

            _log(on_progress, f"    Brief: running deep research pipeline for modal reuse...")
            try:
                dr = asyncio.run(run_free_deep_research(
                    company_name=company_name,
                    target_industry=target_industry,
                    anchors={"country": get_active_country_name() or "India"},
                ))
            except RuntimeError as e:
                # Already inside an event loop — fall back to a fresh loop
                if "running event loop" in str(e).lower() or "asyncio.run()" in str(e):
                    loop = asyncio.new_event_loop()
                    try:
                        dr = loop.run_until_complete(run_free_deep_research(
                            company_name=company_name,
                            target_industry=target_industry,
                            anchors={"country": get_active_country_name() or "India"},
                        ))
                    finally:
                        loop.close()
                else:
                    raise

            sources_data = dr.get("sources_data") or {}
            result["_report_markdown"] = dr.get("report_markdown", "")
            result["_sources_data"] = sources_data
            result["_deep_research_meta"] = {
                "gather_time_sec": dr.get("gather_time_sec"),
                "total_time_sec": dr.get("total_time_sec"),
                "sources_gathered": dr.get("sources_gathered", []),
                "ticker": dr.get("ticker", ""),
            }

            # Backfill blank structured fields from the wider source pool
            yf = sources_data.get("yfinance") or {}
            wiki = sources_data.get("wikipedia") or {}
            # If yfinance flagged the company as HQ'd outside the target country, mark the
            # back-filled numbers as "(global)" so the UI/reader doesn't treat them as local.
            yf_global_suffix = " (global)" if yf.get("_country_mismatch") else ""
            if not result.get("revenue") and yf.get("totalRevenue_formatted"):
                bits = [f"Revenue {yf['totalRevenue_formatted']}"]
                if yf.get("marketCap_formatted"):
                    bits.append(f"Market cap {yf['marketCap_formatted']}")
                if yf.get("fullTimeEmployees"):
                    bits.append(f"{yf['fullTimeEmployees']} employees")
                result["revenue"] = ", ".join(bits) + yf_global_suffix
            if not result.get("employee_count") and yf.get("fullTimeEmployees"):
                result["employee_count"] = f"{yf['fullTimeEmployees']}{yf_global_suffix}"
            if not result.get("headquarters") and yf.get("city"):
                result["headquarters"] = yf["city"]
            if not result.get("industry") and (yf.get("industry") or yf.get("sector")):
                result["industry"] = yf.get("industry") or yf.get("sector")
            if not result.get("company_summary"):
                result["company_summary"] = yf.get("businessSummary") or (wiki.get("summary", "")[:400] if wiki else "")

            result["sources_used"].append("DeepResearch (brief)")
            _log(on_progress, f"    Brief: captured ({len(result['_report_markdown'])} chars markdown, {len(sources_data)} source keys)")
        except Exception as e:
            logger.warning("Deep-research brief failed for %s: %s", company_name, e)

    _log(on_progress, f"    Done: {intel.get('ceo_name', '?')} | {intel.get('revenue', '?')} | readiness={intel.get('buying_readiness', '?')} | sources={'+'.join(result['sources_used'])}")
    return result


# ---------------------------------------------------------------------------
# Pipeline Step class
# ---------------------------------------------------------------------------

class CompanyEnrichmentStep:
    """Enriches discovered companies one-by-one with deep intel.

    Emits `company_enriched` SSE events so the frontend can show
    results progressively as each company completes.
    """
    name = "enriching_companies"
    progress_start = 90
    progress_end = 94

    def run(self, context: dict, on_progress) -> dict:
        from backend.enrichment.common import log

        companies_data = context.get("companies_data")
        if not companies_data:
            log(on_progress, "No companies to enrich")
            return context

        # Flatten all companies from all industries
        # companies_data format: {"industries": [{"industry": "name", "companies": [...]}]}
        industries_list = companies_data.get("industries", [])
        all_companies: list[dict] = []
        seen_names: set[str] = set()
        for ind_block in industries_list:
            industry_name = ind_block.get("industry") or ind_block.get("name", "")
            for comp in ind_block.get("companies", []):
                name = comp.get("company_name") or comp.get("name", "")
                if name and name.lower() not in seen_names:
                    seen_names.add(name.lower())
                    all_companies.append({**comp, "company_name": name, "_industry": industry_name, "_ind_block": ind_block})

        # Sort by mentions/confidence descending so the highest-relevance
        # companies enrich first (matters for streaming UX — user sees the
        # most relevant cards populate first). No hard cap on count: the
        # downstream concurrency semaphore in autochain + the per-LLM-call
        # retry/throttle keep vendor RPS in check.
        all_companies.sort(key=lambda c: -(c.get("mentions", 1)))
        log(on_progress, f"Found {len(all_companies)} companies — enriching all by relevance order")

        total = len(all_companies)
        if total == 0:
            log(on_progress, "No companies found to enrich")
            return context

        log(on_progress, f"Enriching {total} companies one-by-one (DDG + article extraction + GPT)...")

        # Access run object for direct SSE events
        run_obj = context.get("_run_obj")
        # Lead dicts may already exist (niche mode builds them in CompanyFinder)
        lead_dicts = context.get("lead_dicts", [])
        enriched_count = 0

        # Pre-filter: drop garbage names and wrong-region companies before
        # spending any credits on them.
        from backend.enrichment.company_finder import _looks_like_company
        import re as _re
        _active_region = get_settings().region or ""
        _WRONG_NAME_RE = _re.compile(
            r'\bindia\b'          # "Komori India", "Fujifilm India"
            r'|\bchina\b'
            r'|\bjapan\b'
            r'|\busa\b',
            _re.IGNORECASE,
        ) if _active_region == "africa" else None

        # Known India companies that have no geographic word in their name
        # but are definitively India-origin. Checked case-insensitively.
        _KNOWN_INDIA_NAMES = {
            "freshworks", "razorpay", "gramcover", "zoho", "meesho", "myntra",
            "flipkart", "zomato", "swiggy", "ola", "paytm", "phonepe", "cred",
            "groww", "zerodha", "upstox", "smallcase", "lenskart", "mamaearth",
            "boat", "mivi", "noise", "boult", "crossbeats", "nothing",
            "rocketlane", "wingify", "moengage", "clevertap", "webengage",
            "shiprocket", "delhivery", "ecom express", "bluedart",
            "infra.market", "zetwerk", "moglix", "udaan", "ofbusiness",
            "powerplay", "brick & bolt", "ninjacart", "dehaat", "gramophone",
            "haldiram's", "haldirams", "bikaji", "prataap snacks",
            "snowman logistics", "mahindra logistics", "celcius logistics",
            "sical logistics", "iThink logistics", "skydo", "pine labs",
            "ssb", "ssp", "rozana", "khetika",
        } if _active_region == "africa" else set()

        # Generic/descriptive names that are not real companies regardless of region
        _GENERIC_NAMES = {
            "print in africa", "monitor", "listings", "associations & partners",
            "who owns whom", "membership", "our history", "about us",
            "membership – ftasa", "membership - ftasa", "ftasa membership",
            "associations & partners", "industry association", "trade association",
            # Companies confirmed off-topic for Africa printing runs
            "aeroswift", "aeroswift technologies",
            "thegappcontacts directory", "tuko.co.ke", "sidel", "tetra pak",
        }

        def _name_ok(name: str) -> bool:
            if not _looks_like_company(name):
                return False
            if _WRONG_NAME_RE and _WRONG_NAME_RE.search(name):
                return False
            nl = name.lower().strip()
            if nl in _KNOWN_INDIA_NAMES:
                return False
            if nl in _GENERIC_NAMES:
                return False
            return True

        pre_len = len(all_companies)
        all_companies = [c for c in all_companies if _name_ok(c.get("company_name", ""))]
        if len(all_companies) < pre_len:
            log(on_progress, f"  Pre-filter: dropped {pre_len - len(all_companies)} garbage/wrong-region names")
            total = len(all_companies)

        skipped_count = 0
        for i, comp in enumerate(all_companies):
            name = comp["company_name"]
            industry_name = comp.get("_industry", "")
            # Skeleton-card event — the frontend adds a "loading" card immediately so
            # the user sees progress during the 10–15s enrichment window, instead of
            # waiting for `company_enriched` to fire at the end.
            if run_obj:
                try:
                    from backend.pipeline.runner import _sync_push_event
                    _sync_push_event(run_obj, {
                        "event": "company_enriching",
                        "company": {
                            "company_name": name,
                            "target_industry": industry_name,
                            "industry": industry_name,
                        },
                        "index": i + 1,
                        "total": total,
                    })
                except Exception:
                    pass
            try:
                enrichment = enrich_single_company(name, on_progress, target_industry=industry_name)

                # Skip companies that failed industry validation
                if enrichment.get("skip"):
                    skipped_count += 1
                    log(on_progress, f"  [{i+1}/{total}] {name} SKIPPED ({enrichment.get('reason', 'invalid')})")
                    # Remove from lead_dicts so it doesn't appear in final results
                    lead_dicts[:] = [ld for ld in lead_dicts if ld.get("company_name", "").lower() != name.lower()]
                    continue

                # 1. Merge enrichment into the company record in place
                ind_block = comp.get("_ind_block")
                if ind_block:
                    for c in ind_block.get("companies", []):
                        c_name = c.get("company_name") or c.get("name", "")
                        if c_name == name:
                            c["_enrichment"] = enrichment
                            c["company_description"] = enrichment.get("company_summary", c.get("company_description", ""))
                            break

                # 2. Merge enrichment into matching lead_dicts (so lead detail shows deep data)
                summary = enrichment.get("company_summary", "")
                pain_points = enrichment.get("pain_points", [])
                hot_signals = enrichment.get("hot_signals", [])
                ceo = enrichment.get("ceo_name", "")
                revenue = enrichment.get("revenue", "")
                hq = enrichment.get("headquarters", "")
                products = enrichment.get("key_products", [])
                partnerships = enrichment.get("recent_partnerships", [])
                expansions = enrichment.get("expansion_signals", [])

                # Build a rich reason_relevant from enrichment
                rich_reason_parts = []
                if summary:
                    rich_reason_parts.append(summary)
                if hot_signals:
                    rich_reason_parts.append("Recent activity: " + "; ".join(hot_signals[:3]))
                if partnerships:
                    rich_reason_parts.append("Partnerships: " + "; ".join(partnerships[:2]))
                if expansions:
                    rich_reason_parts.append("Growth signals: " + "; ".join(expansions[:2]))
                rich_reason = " ".join(rich_reason_parts)

                rich_pain = "; ".join(pain_points[:3]) if pain_points else ""

                for ld in lead_dicts:
                    if ld.get("company_name", "").lower() == name.lower():
                        if summary:
                            ld["company_description"] = summary
                        if rich_reason:
                            ld["reason_relevant"] = rich_reason
                        if rich_pain:
                            ld["pain_point"] = rich_pain
                        if ceo and not ld.get("contact_name"):
                            ld["contact_name"] = ceo
                            ld["contact_role"] = "CEO"
                        if revenue:
                            ld["company_size_band"] = ld.get("company_size_band") or "enterprise"
                        if hq:
                            parts = [p.strip() for p in hq.split(",")]
                            if parts and not ld.get("company_city"):
                                ld["company_city"] = parts[0]
                            if len(parts) > 1 and not ld.get("company_state"):
                                ld["company_state"] = parts[-1]
                        # Stash full enrichment as JSON for downstream / UI
                        try:
                            ld["_enrichment_json"] = json.dumps({
                                "ceo_name": ceo,
                                "revenue": revenue,
                                "employee_count": enrichment.get("employee_count", ""),
                                "headquarters": hq,
                                "founded": enrichment.get("founded", ""),
                                "key_products": products,
                                "recent_partnerships": partnerships,
                                "expansion_signals": expansions,
                                "funding_info": enrichment.get("funding_info", ""),
                                "buying_readiness": enrichment.get("buying_readiness", ""),
                                "pain_points": pain_points,
                                "hot_signals": hot_signals,
                                "key_people": enrichment.get("key_people", []),
                                "industry": enrichment.get("industry", ""),
                                "news_headlines": enrichment.get("news_headlines", []),
                                "most_recent_event": enrichment.get("most_recent_event", ""),
                                "most_recent_event_date": enrichment.get("most_recent_event_date", ""),
                                "additional_info": enrichment.get("additional_info", {}),
                                "sources_used": enrichment.get("sources_used", []),
                            })
                        except Exception:
                            pass
                        # Boost confidence — we have real intel now
                        ld["confidence"] = min(0.95, max(ld.get("confidence", 0.5), 0.75))

                enriched_count += 1

                # 3. Write to saved_companies worklist so the user sees this
                # company immediately in their worklist tab after enrichment.
                try:
                    import hashlib as _hl
                    from backend.database import get_session as _gs, SavedCompany as _SC
                    from datetime import datetime as _dt, timezone as _tz
                    _comp_id = _hl.md5(name.lower().encode()).hexdigest()[:16]
                    _uid = context.get("_user_id", "")
                    _sess = _gs()
                    try:
                        _existing = _sess.get(_SC, _comp_id)
                        _now = _dt.now(_tz.utc)
                        # Extract domain from enrichment website field
                        # Skip noisy aggregator/social domains — only keep real company sites
                        _NOISE_DOMAINS = {
                            "wikipedia.org", "linkedin.com", "youtube.com", "facebook.com",
                            "twitter.com", "instagram.com", "craft.co", "crunchbase.com",
                            "zoominfo.com", "bloomberg.com", "reuters.com", "indiamart.com",
                            "prfree.org", "infoqik.com", "company-listing.org",
                            "africa-business.com", "africaoutlookmag.com", "investing.com",
                        }
                        # Website is now populated from scrapegraph in the enrichment dict
                        _website = enrichment.get("website") or ""
                        _domain = ""
                        if _website:
                            try:
                                from urllib.parse import urlparse as _urlparse
                                _parsed = _urlparse(_website)
                                _candidate = _parsed.netloc.replace("www.", "").strip()
                                if _candidate and "." in _candidate and not any(n in _candidate for n in _NOISE_DOMAINS):
                                    _domain = _candidate
                            except Exception:
                                pass
                        # Only fall back to slug if we have no real domain
                        if not _domain:
                            _slugged = _slugify_domain(name)
                            # Only use slug if it looks plausible (no spaces, reasonable length)
                            if _slugged and len(_slugged) < 50:
                                _domain = _slugged

                        if _existing:
                            _existing.last_searched_at = _now
                            if _uid and not _existing.auth_user_id:
                                _existing.auth_user_id = _uid
                            if summary and not _existing.description:
                                _existing.description = summary
                            if hq and not _existing.headquarters:
                                _existing.headquarters = hq
                            if ceo and not _existing.ceo:
                                _existing.ceo = ceo
                            # Always overwrite domain/website if we discovered a real one
                            if _website and not _existing.website:
                                _existing.website = _website
                            if _domain and (not _existing.domain or _existing.domain == _slugify_domain(name)):
                                _existing.domain = _domain
                        else:
                            _sess.add(_SC(
                                id=_comp_id,
                                company_name=name,
                                industry=enrichment.get("industry", industry_name),
                                description=summary or "",
                                headquarters=hq or "",
                                ceo=ceo or "",
                                revenue=revenue or "",
                                employee_count=enrichment.get("employee_count", "") or "",
                                domain=_domain or "",
                                website=_website or "",
                                search_type="pipeline",
                                last_searched_at=_now,
                                auth_user_id=_uid or None,
                            ))
                        _sess.commit()
                    except Exception:
                        _sess.rollback()
                    finally:
                        _sess.close()
                except Exception:
                    pass  # never block enrichment for worklist writes

                # 5. Emit SSE event for this company (frontend live feed)
                if run_obj:
                    try:
                        from backend.pipeline.runner import _sync_push_event
                        _sync_push_event(run_obj, {
                            "event": "company_enriched",
                            "company": {
                                "company_name": name,
                                "industry": enrichment.get("industry", industry_name),
                                "target_industry": industry_name,
                                "domain": enrichment.get("domain", "") or _slugify_domain(name),
                                "website": enrichment.get("website", ""),
                                "ceo_name": ceo,
                                "revenue": revenue,
                                "employee_count": enrichment.get("employee_count", ""),
                                "headquarters": hq,
                                "company_summary": summary,
                                "buying_readiness": enrichment.get("buying_readiness", ""),
                                "buying_readiness_reason": enrichment.get("buying_readiness_reason", ""),
                                "key_products": products,
                                "key_people": enrichment.get("key_people", []),
                                "hot_signals": hot_signals,
                                "pain_points": pain_points,
                                "funding_info": enrichment.get("funding_info", ""),
                                "founded": enrichment.get("founded", ""),
                                "recent_partnerships": partnerships,
                                "expansion_signals": expansions,
                                "most_recent_event": enrichment.get("most_recent_event", ""),
                                "most_recent_event_date": enrichment.get("most_recent_event_date", ""),
                                "news_headlines": enrichment.get("news_headlines", [])[:5],
                                "news_count": enrichment.get("news_count", 0),
                                "articles_extracted": enrichment.get("articles_extracted", 0),
                                "sources_used": enrichment.get("sources_used", []),
                                "data_quality": enrichment.get("data_quality", ""),
                                "additional_info": enrichment.get("additional_info", {}),
                            },
                            "enriched_count": enriched_count,
                            "total_companies": total,
                        })
                    except Exception:
                        pass  # Non-critical

                    # Per-company progress: smoothly interpolate from 90 -> 94
                    # over `total` companies so the bar moves continuously
                    # instead of parking at 90% for the full enrichment window.
                    try:
                        pct = 90 + int(4 * (i + 1) / max(total, 1))
                        if pct > 94:
                            pct = 94
                        run_obj.event_queue.put_nowait({
                            "event": "progress",
                            "step": "enriching_companies",
                            "progress_pct": pct,
                            "companies": enriched_count,
                            "total_companies": total,
                            "message": f"Enriched {enriched_count}/{total}: {name}",
                        })
                    except Exception:
                        pass

                log(on_progress, f"  [{enriched_count}/{total}] {name} enriched")

                # Streaming autochain: the moment basic enrichment finishes for
                # this company, fire its deep-research → emails → desktop-queue
                # chain on the runner's event loop. Returns immediately; the
                # chain runs in the background while we move on to company N+1.
                _run = context.get("_run_obj")
                if _run is not None:
                    try:
                        from backend.pipeline.autochain import submit_company
                        submit_company(
                            _run.run_id, name, industry_name,
                            scraped_contact_emails=enrichment.get("scraped_contact_emails"),
                        )
                    except Exception:
                        logger.exception("Failed to submit autochain chain for %s", name)

            except Exception as e:
                logger.warning("Enrichment failed for %s: %s", name, e)
                log(on_progress, f"  [{i+1}/{total}] {name} — enrichment failed: {e}")

        log(on_progress, f"Company enrichment complete: {enriched_count}/{total} enriched, {skipped_count} skipped (failed industry validation)")

        return {
            **context,
            "companies_data": companies_data,
            "lead_dicts": lead_dicts,
            "_step_summary": f"Enriched {enriched_count}/{total} ({skipped_count} skipped)",
        }
