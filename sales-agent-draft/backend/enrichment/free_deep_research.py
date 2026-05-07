"""Free deep research pipeline — replaces paid OpenAI web search.

Gathers structured data from 10 free sources in parallel, then uses
gpt-4o-mini to synthesise an OpenAI-deep-research-style markdown report.

Cost: ~$0.002 per company (just the LLM synthesis call).
Time: ~8-15 sec per company (parallel fetch + LLM call).

Sources:
  Tier 1 (always run, parallel):
    1. Wikipedia API           — overview, history
    2. Wikidata SPARQL         — structured facts (CEO, HQ, employees, ticker)
    3. Google News RSS         — last 90 days, dated headlines
    4. DDG text search         — official website, marketplace listings
    5. Tofler.in               — MCA data: directors, CIN, capital, address (Indian)

  Tier 2 (if ticker available, parallel):
    6. yfinance                — global financials (revenue, profit, EPS, market cap)
    7. Screener.in             — Indian listed financials + ratios
    8. NSE corporate filings   — real-time announcements

  Tier 3 (if Tier 1 thin, sequential — depends on Tier 1 output):
    9. Website /about scrape   — Newspaper4k/Trafilatura
   10. Marketplace scrape      — Tracxn / IndiaMart / TradeIndia / LinkedIn
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from urllib.parse import quote_plus, urljoin, urlparse

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


# ─── 1. Wikipedia ───────────────────────────────────────────────────────────

def _fetch_wikipedia(company_name: str) -> dict:
    try:
        import wikipediaapi
        wiki = wikipediaapi.Wikipedia(
            user_agent="CoherentConnect/1.0 (research@example.com)",
            language="en",
        )
        for variant in [company_name, f"{company_name} Limited", f"{company_name} (company)"]:
            page = wiki.page(variant)
            if page.exists():
                return {
                    "title": page.title,
                    "url": page.fullurl,
                    "summary": page.summary[:1500],
                    "section_titles": [s.title for s in page.sections][:15],
                }
    except Exception as e:
        return {"error": str(e)}
    return {}


# ─── 2. Wikidata SPARQL ─────────────────────────────────────────────────────

# Wikidata QIDs for common countries — used to disambiguate "Mitra" (Indian) vs "Mitra" (Dutch)
COUNTRY_QIDS = {
    "india": "Q668", "in": "Q668",
    "united states": "Q30", "usa": "Q30", "us": "Q30",
    "united kingdom": "Q145", "uk": "Q145",
    "germany": "Q183", "france": "Q142", "japan": "Q17", "china": "Q148",
    "indonesia": "Q252", "netherlands": "Q55",
}


def _fetch_wikidata(company_name: str, anchors: dict | None = None) -> dict:
    """Fetch structured Wikidata facts. Optionally filters by country anchor
    so 'Mitra' looking for an Indian company doesn't return the Dutch retailer.
    """
    anchors = anchors or {}
    country_hint = (anchors.get("country") or "").lower().strip()
    country_qid = COUNTRY_QIDS.get(country_hint, "")

    country_filter = f"?company wdt:P17 wd:{country_qid} ." if country_qid else ""

    sparql = f"""
    SELECT DISTINCT ?company ?companyLabel
                    ?inception ?hq ?hqLabel ?employees
                    ?ceo ?ceoLabel ?founder ?founderLabel
                    ?industry ?industryLabel ?ticker ?parent ?parentLabel
                    ?website ?revenue ?countryLabel
    WHERE {{
      ?company rdfs:label "{company_name}"@en.
      ?company wdt:P31/wdt:P279* wd:Q4830453 .
      {country_filter}
      OPTIONAL {{ ?company wdt:P571 ?inception. }}
      OPTIONAL {{ ?company wdt:P159 ?hq. }}
      OPTIONAL {{ ?company wdt:P1128 ?employees. }}
      OPTIONAL {{ ?company wdt:P169 ?ceo. }}
      OPTIONAL {{ ?company wdt:P112 ?founder. }}
      OPTIONAL {{ ?company wdt:P452 ?industry. }}
      OPTIONAL {{ ?company wdt:P249 ?ticker. }}
      OPTIONAL {{ ?company wdt:P749 ?parent. }}
      OPTIONAL {{ ?company wdt:P856 ?website. }}
      OPTIONAL {{ ?company wdt:P2139 ?revenue. }}
      OPTIONAL {{ ?company wdt:P17 ?country. }}
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}
    LIMIT 5
    """
    try:
        import requests
        r = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": sparql, "format": "json"},
            headers={"User-Agent": "CoherentConnect/1.0", "Accept": "application/sparql-results+json"},
            timeout=15,
        )
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}"}
        bindings = r.json().get("results", {}).get("bindings", [])
        if not bindings:
            return {}
        out: dict = {}
        for b in bindings:
            for k, v in b.items():
                val = v.get("value", "")
                if k.endswith("Label") or k in ("inception", "employees", "ticker", "website", "revenue"):
                    if k not in out:
                        out[k] = val
                    elif val and val != out[k]:
                        if isinstance(out[k], list):
                            if val not in out[k]:
                                out[k].append(val)
                        else:
                            out[k] = [out[k], val]
        return out
    except Exception as e:
        return {"error": str(e)}


# ─── 3. Google News RSS (last 90 days) ──────────────────────────────────────

def _fetch_google_news(company_name: str, days: int = 90, max_items: int = 20,
                       anchors: dict | None = None) -> list[dict]:
    """Fetch recent news. If anchors provide industry/country, append them to
    each query so 'Mitra' doesn't pull headlines about PM Mitra govt schemes.
    """
    try:
        import feedparser
        anchors = anchors or {}
        # Build a disambiguation suffix from anchor industry / HQ city / country
        industry_hint = (anchors.get("industry") or "").strip()
        country_hint = (anchors.get("country") or "").strip()
        hq_hint = (anchors.get("headquarters_hint") or "").strip().split(",")[0].strip()

        # Pick the most distinctive disambiguator (industry > HQ city > country)
        suffix_parts = [p for p in [industry_hint, hq_hint] if p]
        suffix = " " + " ".join(suffix_parts) if suffix_parts else ""
        # ALWAYS quote the company name to force exact-phrase matching in
        # Google News. This stops collisions like "Micro Plastics" matching
        # "microplastics" or "Mitra" matching "PM Mitra govt schemes".
        quoted_name = f'"{company_name}"'

        from backend.config import get_active_country_name, get_active_country_code
        _c = (get_active_country_code() or "US").upper()
        _country = get_active_country_name() or ""

        # Append country to suffix so "Canon Kenya" surfaces instead of "Canon India"
        if _country and _country.lower() not in suffix.lower():
            suffix = f"{suffix} {_country}".strip()

        queries = [
            f"{quoted_name}{suffix}",
            f"{quoted_name}{suffix} results",
            f"{quoted_name}{suffix} CEO",
            f"{quoted_name}{suffix} expansion",
        ]

        # India-specific publisher domains to block when not targeting India
        _india_sources = {
            "printweek.in", "thehindu.com", "thewire.in", "livemint.com",
            "economictimes.indiatimes.com", "moneycontrol.com", "ndtv.com",
            "business-standard.com", "financialexpress.com", "timesofindia.indiatimes.com",
            "yourstory.com", "inc42.com", "entrackr.com",
        }
        _block_india = bool(_country) and _country.lower() not in ("india", "")

        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        all_items: list[dict] = []
        seen = set()
        for q in queries:
            url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-{_c}&gl={_c}&ceid={_c}:en"
            try:
                feed = feedparser.parse(url)
                for entry in feed.entries[:30]:
                    title = entry.get("title", "")
                    if not title or title in seen:
                        continue
                    pub = entry.get("published_parsed")
                    pub_dt = datetime(*pub[:6], tzinfo=timezone.utc) if pub else None
                    if pub_dt and pub_dt < cutoff:
                        continue
                    link = entry.get("link", "")
                    # Drop India-specific sources when targeting non-India countries
                    if _block_india and any(d in link.lower() for d in _india_sources):
                        continue
                    seen.add(title)
                    all_items.append({
                        "title": title,
                        "date": pub_dt.strftime("%Y-%m-%d") if pub_dt else "",
                        "source": entry.get("source", {}).get("title", ""),
                        "link": link,
                    })
            except Exception:
                continue
        all_items.sort(key=lambda x: x["date"], reverse=True)
        return all_items[:max_items]
    except Exception as e:
        return [{"error": str(e)}]


# ─── 4. DDG text search ─────────────────────────────────────────────────────

def _fetch_ddg_search(company_name: str) -> dict:
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(f"{company_name} company India", max_results=10))
        out: dict = {"raw_results": [], "official_website": "", "marketplace_urls": []}
        marketplaces = ["indiamart.com", "tradeindia.com", "tracxn.com", "tofler.in",
                        "thecompanycheck.com", "zaubacorp.com", "linkedin.com/company"]
        slug = company_name.lower().replace(" ", "")
        for r in results:
            href = r.get("href", "")
            title = r.get("title", "")
            body = r.get("body", "")
            out["raw_results"].append({"title": title, "url": href, "snippet": body[:300]})
            host = href.lower()
            if not out["official_website"] and slug in host.replace(".", "") and not any(m in host for m in marketplaces):
                out["official_website"] = href
            for m in marketplaces:
                if m in host:
                    out["marketplace_urls"].append({"site": m, "url": href, "title": title})
                    break
        return out
    except Exception as e:
        return {"error": str(e)}


# ─── 5. Tofler.in (MCA data for Indian companies) ───────────────────────────

def _fetch_tofler(company_name: str) -> dict:
    """Scrape Tofler.in for MCA data: CIN, directors, capital, address."""
    try:
        import requests
        from bs4 import BeautifulSoup

        # Step 1: search Tofler
        search_url = f"https://www.tofler.in/search?q={quote_plus(company_name)}"
        r = requests.get(search_url, headers=DEFAULT_HEADERS, timeout=15)
        if r.status_code != 200:
            return {"error": f"search HTTP {r.status_code}"}

        soup = BeautifulSoup(r.text, "html.parser")
        # Find result links — Tofler patterns include /company/, /llp/
        company_links = []
        seen_urls = set()
        for a in soup.find_all("a", href=True):
            href = a.get("href", "")
            text = a.get_text(strip=True)
            if not text or len(text) < 3:
                continue
            if ("/company/" in href or "/llp/" in href) and href not in seen_urls:
                # Relevance check
                slug = company_name.lower()
                if any(w in text.lower() for w in slug.split()):
                    seen_urls.add(href)
                    full = href if href.startswith("http") else f"https://www.tofler.in{href}"
                    company_links.append({"name": text, "url": full})

        if not company_links:
            return {}

        # Step 2: fetch first match's detail page
        detail_url = company_links[0]["url"]
        try:
            r2 = requests.get(detail_url, headers=DEFAULT_HEADERS, timeout=15)
            if r2.status_code != 200:
                return {"matches": company_links[:5], "detail_error": f"HTTP {r2.status_code}"}
            soup2 = BeautifulSoup(r2.text, "html.parser")
        except Exception as e:
            return {"matches": company_links[:5], "detail_error": str(e)}

        data: dict = {
            "name": company_links[0]["name"],
            "url": detail_url,
            "cin": "",
            "incorporation_date": "",
            "status": "",
            "authorized_capital": "",
            "paid_up_capital": "",
            "registered_address": "",
            "industry": "",
            "directors": [],
            "matches": company_links[:5],
        }

        # Extract structured facts via regex on visible text
        text = soup2.get_text(separator="\n")
        patterns = {
            "cin": r"CIN[:\s]+([UL][0-9]{5}[A-Z]{2}[0-9]{4}[A-Z]{3}[0-9]{6})",
            "incorporation_date": r"(?:Date of Incorporation|Incorporation Date)[:\s]+([0-9]{1,2}[\s/-]+[A-Za-z]+[\s/-]+[0-9]{2,4}|[0-9]{4}[\s/-]+[0-9]{1,2}[\s/-]+[0-9]{1,2})",
            "status": r"(?:Status|Company Status)[:\s]+(Active|Strike Off|Dormant|Under Liquidation|Amalgamated)",
            "authorized_capital": r"Authori[sz]ed Capital[:\s]+(₹?\s*[\d,.]+\s*(?:Cr|Crores?|Lakh|L|Lac)?)",
            "paid_up_capital": r"Paid[\s\-]?up Capital[:\s]+(₹?\s*[\d,.]+\s*(?:Cr|Crores?|Lakh|L|Lac)?)",
        }
        for key, pat in patterns.items():
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                data[key] = m.group(1).strip()

        # Industry — look for NIC code line
        nic_match = re.search(r"(?:Industry|Activity)[:\s]+([A-Za-z][^\n]{10,120})", text)
        if nic_match:
            data["industry"] = nic_match.group(1).strip()[:120]

        # Registered address — look for Address: pattern
        addr_match = re.search(r"(?:Registered Address|Address)[:\s]+([^\n]{20,250})", text)
        if addr_match:
            data["registered_address"] = addr_match.group(1).strip()

        # Directors — find a Directors / Signatories section
        directors: list[str] = []
        # Try table-based directors
        for table in soup2.find_all("table"):
            caption = ""
            cap_el = table.find("caption")
            if cap_el:
                caption = cap_el.get_text(strip=True).lower()
            heading = ""
            prev = table.find_previous(["h2", "h3", "h4", "p", "div"])
            if prev:
                heading = prev.get_text(strip=True).lower()[:50]
            if "director" in caption or "director" in heading or "signator" in caption or "signator" in heading:
                for row in table.find_all("tr"):
                    cells = row.find_all("td")
                    if cells:
                        name = cells[0].get_text(strip=True)
                        if name and len(name) > 4 and name not in directors:
                            role = cells[1].get_text(strip=True) if len(cells) > 1 else ""
                            directors.append(f"{name}{f' ({role})' if role else ''}")
                if directors:
                    break

        # Fallback: any link with 'director' nearby
        if not directors:
            for a in soup2.find_all("a", href=True):
                href = a.get("href", "")
                text_a = a.get_text(strip=True)
                if "/director/" in href and text_a and len(text_a) > 4:
                    if text_a not in [d.split(" (")[0] for d in directors]:
                        directors.append(text_a)
                if len(directors) >= 10:
                    break

        data["directors"] = directors[:10]
        return data

    except Exception as e:
        return {"error": str(e)}


# ─── 6. yfinance ────────────────────────────────────────────────────────────

def _format_money_inr(amount: float | int | None, currency: str = "INR") -> str:
    """Format a raw amount into a human-readable string the LLM can copy verbatim.

    For INR, converts to crores/lakh crores. For other currencies, uses
    millions/billions. Returns "" if amount is empty/None/0.
    """
    if not amount:
        return ""
    try:
        amount = float(amount)
    except (TypeError, ValueError):
        return ""
    if currency == "INR":
        cr = amount / 1e7  # 1 crore = 10 million
        if cr >= 100000:
            return f"₹{cr/100000:.2f} Lakh Cr"
        if cr >= 1000:
            return f"₹{cr:,.0f} Cr"
        if cr >= 1:
            return f"₹{cr:,.1f} Cr"
        return f"₹{amount:,.0f}"
    # USD / other
    if amount >= 1e9:
        return f"{currency} {amount/1e9:.2f}B"
    if amount >= 1e6:
        return f"{currency} {amount/1e6:.2f}M"
    return f"{currency} {amount:,.0f}"


def _fetch_yfinance(ticker: str, anchors: dict | None = None) -> dict:
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.info or {}

        # Country-anchor flag: if the anchor country differs from where yfinance thinks the
        # company is headquartered, keep the data but mark `_country_mismatch` so downstream
        # prompts can label these numbers as "(global)" instead of treating them as local.
        anchors = anchors or {}
        anchor_country = (anchors.get("country") or "").lower().strip()
        info_country = (info.get("country") or "").lower().strip()
        country_mismatch = False
        if anchor_country and info_country and anchor_country != info_country:
            synonyms = {"india": {"india", "in"}, "us": {"united states", "usa", "us"}}
            anchor_set = synonyms.get(anchor_country, {anchor_country})
            if info_country not in anchor_set:
                country_mismatch = True

        currency = info.get("currency", "INR")
        market_cap = info.get("marketCap")
        total_revenue = info.get("totalRevenue")
        gross_profits = info.get("grossProfits")
        ebitda = info.get("ebitda")
        return {
            "longName": info.get("longName", ""),
            "sector": info.get("sector", ""),
            "industry": info.get("industry", ""),
            "country": info.get("country", ""),
            "city": info.get("city", ""),
            "address": info.get("address1", ""),
            "website": info.get("website", ""),
            "fullTimeEmployees": info.get("fullTimeEmployees", ""),
            "currency": currency,
            # Raw numeric values (kept for downstream validators)
            "marketCap_raw": market_cap,
            "totalRevenue_raw": total_revenue,
            "grossProfits_raw": gross_profits,
            "ebitda_raw": ebitda,
            # PRE-FORMATTED human-readable strings (the LLM is told to copy these verbatim)
            "marketCap_formatted": _format_money_inr(market_cap, currency),
            "totalRevenue_formatted": _format_money_inr(total_revenue, currency),
            "grossProfits_formatted": _format_money_inr(gross_profits, currency),
            "ebitda_formatted": _format_money_inr(ebitda, currency),
            "trailingEps": info.get("trailingEps", ""),
            "trailingPE": info.get("trailingPE", ""),
            "businessSummary": (info.get("longBusinessSummary", "") or "")[:600],
            "officers": [
                {"name": o.get("name", ""), "title": o.get("title", ""), "age": o.get("age", "")}
                for o in (info.get("companyOfficers", []) or [])[:10]
            ],
            "_country_mismatch": country_mismatch,
            "_anchor_country": anchor_country,
        }
    except Exception as e:
        return {"error": str(e)}


# ─── 7. Screener.in ─────────────────────────────────────────────────────────

def _fetch_screener(ticker: str) -> dict:
    try:
        import requests
        from bs4 import BeautifulSoup
        url = f"https://www.screener.in/company/{ticker}/consolidated/"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}"}
        soup = BeautifulSoup(r.text, "html.parser")
        ratios = {}
        for li in soup.select("ul#top-ratios li"):
            label = li.select_one(".name")
            value = li.select_one(".number")
            if label and value:
                ratios[label.get_text(strip=True)] = value.get_text(strip=True)
        about = ""
        about_el = soup.select_one(".company-info .sub p, .about p")
        if about_el:
            about = about_el.get_text(strip=True)[:600]
        quarterly = []
        section = soup.find("section", id="quarters")
        if section:
            t = section.find("table")
            if t:
                rows = t.find_all("tr")
                if rows:
                    headers = [th.get_text(strip=True) for th in rows[0].find_all("th")]
                    for row in rows[1:6]:
                        cells = row.find_all("td")
                        if cells:
                            label = cells[0].get_text(strip=True)
                            vals = [c.get_text(strip=True) for c in cells[1:]]
                            quarterly.append({"metric": label, "headers": headers[1:], "values": vals})
        return {"url": url, "top_ratios": ratios, "about": about, "quarterly_results": quarterly[:5]}
    except Exception as e:
        return {"error": str(e)}


# ─── 8. NSE corporate announcements ─────────────────────────────────────────

def _fetch_nse_announcements(ticker: str, days: int = 90) -> list[dict]:
    try:
        import requests
        sess = requests.Session()
        sess.headers.update({
            **DEFAULT_HEADERS,
            "Accept": "application/json, text/plain, */*",
            "Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={ticker}",
        })
        # Single warm-up call (was 2 sequential calls — too slow)
        try:
            sess.get("https://www.nseindia.com/", timeout=4)
        except Exception:
            pass
        from_date = (datetime.now() - timedelta(days=days)).strftime("%d-%m-%Y")
        to_date = datetime.now().strftime("%d-%m-%Y")
        url = (f"https://www.nseindia.com/api/corporate-announcements"
               f"?index=equities&symbol={ticker}&from_date={from_date}&to_date={to_date}")
        r = sess.get(url, timeout=6)
        if r.status_code != 200:
            return [{"error": f"HTTP {r.status_code}"}]
        data = r.json()
        items = data if isinstance(data, list) else data.get("data", [])
        return [{
            "subject": a.get("desc") or a.get("subject", ""),
            "date": a.get("an_dt") or "",
            "category": a.get("smIndustry") or a.get("category", ""),
            "url": a.get("attchmntFile", ""),
        } for a in items[:20]]
    except Exception as e:
        return [{"error": str(e)}]


# ─── 8.5  ScrapeGraphAI fallback (Tier 4 — for companies with no public data) ─

# Sitemap fetch + URL pattern matching: ports the relevant bits of
# scripts/test_scrapegraph_company.py into the production module so that
# small/private companies (no Wikipedia, no yfinance, no news) still get
# real structured data extracted from their own website.

_SCRAPEGRAPH_USER_AGENT = "Mozilla/5.0 (compatible; CoherentConnect/1.0)"

# URL path patterns to find the most relevant pages on a company website.
_SG_ROLE_PATTERNS: dict[str, list[tuple[str, int]]] = {
    "about": [
        (r"^/about[-_]?us/?$", 100),
        (r"^/about/?$", 95),
        (r"^/our[-_]story/?$", 90),
        (r"^/who[-_]we[-_]are/?$", 90),
        (r"^/company[-_]?profile/?$", 85),
        (r"^/company/?$", 80),
    ],
    "leadership": [
        (r"^/leadership/?$", 95),
        (r"^/our[-_]leadership/?$", 95),
        (r"^/board[-_]of[-_]directors/?$", 90),
        (r"^/management[-_]team/?$", 90),
        (r"^/our[-_]team/?$", 85),
        (r"^/team/?$", 80),
    ],
}


def _is_safe_external_url(url: str) -> bool:
    """Block SSRF targets: internal IPs, metadata endpoints, private ranges."""
    import ipaddress
    from urllib.parse import urlparse
    try:
        p = urlparse(url)
        if p.scheme not in ("http", "https"):
            return False
        host = p.hostname or ""
        # Block cloud metadata endpoints and localhost
        _BLOCKED_HOSTS = {
            "169.254.169.254", "metadata.google.internal",
            "localhost", "127.0.0.1", "::1",
        }
        if host.lower() in _BLOCKED_HOSTS:
            return False
        # Block private/link-local IP ranges
        try:
            addr = ipaddress.ip_address(host)
            if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
                return False
        except ValueError:
            pass  # hostname (not IP) — allow
        return True
    except Exception:
        return False


def _sg_fetch(url: str) -> bytes | None:
    if not _is_safe_external_url(url):
        return None
    try:
        import requests
        r = requests.get(url, timeout=10, headers={"User-Agent": _SCRAPEGRAPH_USER_AGENT})
        if r.status_code == 200 and r.content:
            return r.content
    except Exception:
        pass
    return None


def _sg_parse_sitemap_xml(xml_bytes: bytes) -> list[str]:
    """Parse a sitemap or sitemap-index, recursing one level. Returns flat URL list."""
    import gzip
    from xml.etree import ElementTree as ET
    urls: list[str] = []
    try:
        if xml_bytes[:2] == b"\x1f\x8b":
            xml_bytes = gzip.decompress(xml_bytes)
        root = ET.fromstring(xml_bytes)
    except Exception:
        return urls

    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    for sm in root.findall("sm:sitemap/sm:loc", ns):
        child_url = (sm.text or "").strip()
        if child_url:
            child_bytes = _sg_fetch(child_url)
            if child_bytes:
                urls.extend(_sg_parse_sitemap_xml(child_bytes))
                if len(urls) > 500:  # cap to keep things fast
                    break
    for loc in root.findall("sm:url/sm:loc", ns):
        u = (loc.text or "").strip()
        if u:
            urls.append(u)
    return urls


def _sg_discover_sitemap(domain: str) -> list[str]:
    """Try common sitemap paths + robots.txt. Returns deduped URL list."""
    parsed = urlparse(domain)
    base = f"{parsed.scheme}://{parsed.netloc}"
    candidates: list[str] = []

    robots = _sg_fetch(urljoin(base, "/robots.txt"))
    if robots:
        for line in robots.decode("utf-8", errors="ignore").splitlines():
            if line.lower().startswith("sitemap:"):
                candidates.append(line.split(":", 1)[1].strip())

    for path in ("/sitemap.xml", "/sitemap_index.xml", "/wp-sitemap.xml"):
        candidates.append(urljoin(base, path))

    seen: set[str] = set()
    candidates = [c for c in candidates if not (c in seen or seen.add(c))]

    all_urls: list[str] = []
    for cand in candidates[:5]:  # cap candidates to keep latency bounded
        body = _sg_fetch(cand)
        if body:
            urls = _sg_parse_sitemap_xml(body)
            if urls:
                all_urls.extend(urls)
                if len(all_urls) > 200:
                    break

    final_seen: set[str] = set()
    return [u for u in all_urls if not (u in final_seen or final_seen.add(u))]


def _sg_pick_relevant_pages(urls: list[str]) -> dict[str, str]:
    """For each role, return the BEST-scoring URL based on path regex."""
    out: dict[str, str] = {}
    for role, patterns in _SG_ROLE_PATTERNS.items():
        compiled = [(re.compile(p, re.IGNORECASE), s) for p, s in patterns]
        best_score = -1
        best_url = ""
        for u in urls:
            path = urlparse(u).path.rstrip("/").lower() or "/"
            for rx, score in compiled:
                if rx.search(path):
                    if score > best_score or (score == best_score and len(path) < len(urlparse(best_url).path)):
                        best_score = score
                        best_url = u
                    break
        if best_url:
            out[role] = best_url
    return out


_SG_COMPANY_PROFILE_PROMPT = """Extract a structured company profile from this page. Return JSON with these EXACT fields:

- company_name (string)
- tagline (string)
- about_us (string, 3-5 sentences describing the company)
- what_they_do (string, what products/services they sell)
- founded_year (string, just the year)
- industry (string)
- headquarters (string, full address if available)
- revenue (string, latest revenue figure with year)
- employee_count (string)
- leadership: array of {name, role} for EVERY named executive on the page
- key_products: array of strings
- services: array of strings
- contact_email (string)
- contact_phone (string)
- contact_address (string)

ALSO extract any of the following structured facts if they are visible on the page (Indian business sites often have these in footers, /about, or compliance pages):
- cin (Corporate Identification Number, e.g. "U24239DL2018PTC329834")
- gstin (GST Identification Number, e.g. "24ABCDE1234F1Z5")
- pan (Permanent Account Number)
- authorized_capital (string)
- paid_up_capital (string)
- registered_address (string, if different from headquarters)
- certifications (array of strings, e.g. ["ISO 9001:2015", "ISO 22000:2005", "GMP", "FDA approved"])
- awards (array of strings with year if shown)
- subsidiaries (array of strings)
- parent_company (string)
- stock_ticker (string with exchange e.g. "NSE: SUPREMEIND")
- hsn_codes (array of strings)
- countries_served (array of strings)
- patents_filed (string or array)

CRITICAL: Use ONLY information visible on the page. NEVER invent names, numbers, or facts.
If a field is not on the page, return empty string or empty array."""


_SG_LEADERSHIP_PROMPT = """Extract every named executive / board member / leader visible on this page.
Return JSON: {"leadership": [{"name": "...", "role": "...", "bio_snippet": "1 sentence if visible"}]}
Include EVERY person on the page. NEVER invent names. If no people are listed, return {"leadership": []}."""


def _sg_run_scrapegraph(prompt: str, url: str, api_key: str) -> dict:
    """Run a single ScrapeGraphAI extraction. Returns the parsed dict or {}.

    ScrapeGraphAI wraps the LLM output in a {"content": {...}} envelope —
    we unwrap it so downstream code sees the flat fields directly.
    """
    try:
        from scrapegraphai.graphs import SmartScraperGraph
    except ImportError:
        logger.debug("scrapegraphai not installed — skipping ScrapeGraphAI extraction for %s", url)
        return {}
    try:
        graph = SmartScraperGraph(
            prompt=prompt,
            source=url,
            config={
                "llm": {
                    "api_key": api_key,
                    "model": "openai/gpt-4o-mini",
                    "temperature": 0.0,
                },
                "verbose": False,
                "headless": True,
            },
        )
        result = graph.run()
        # Cost tracking — flat-rate per scrapegraph call (ScrapeGraphAI doesn't
        # surface token counts, so we use the configured per-call estimate).
        try:
            from backend.cost.meter import record, estimate_flat_cost_inr
            record(source="scrapegraph", operation="website_extraction",
                   cost_inr=estimate_flat_cost_inr("scrapegraph"))
        except Exception:
            pass
        if not isinstance(result, dict):
            return {}
        # Unwrap the {"content": {...}} envelope ScrapeGraphAI uses
        if "content" in result and isinstance(result["content"], dict):
            return result["content"]
        return result
    except Exception as e:
        logger.warning("ScrapeGraphAI extraction failed for %s: %s", url, e)
        return {"error": str(e)}


def _guess_official_websites(company_name: str) -> list[str]:
    """Generate candidate website URLs from a company name. Tried in order.

    TLD fallbacks are region-aware so Africa companies don't get .in/.co.in
    (India TLDs) that will never resolve.
    """
    slug = company_name.lower().strip()
    # Strip common corporate suffixes
    for suffix in [" limited", " ltd", " ltd.", " pvt", " pvt.", " private", " inc", " inc.",
                   " corp", " corp.", " corporation", " llc", " llp", " group"]:
        if slug.endswith(suffix):
            slug = slug[:-len(suffix)].strip()
    # Replace separators
    base = re.sub(r"[^a-z0-9]+", "", slug)
    if not base:
        return []

    from backend.config import get_settings
    region = get_settings().region or ""
    if region == "africa":
        tld_variants = [".com", ".co.za", ".co.ke", ".co.ng", ".com.gh", ".africa"]
    elif region == "india":
        tld_variants = [".com", ".in", ".co.in"]
    else:
        tld_variants = [".com", ".co"]

    urls = []
    for tld in tld_variants:
        urls.append(f"https://www.{base}{tld}/")
        urls.append(f"https://{base}{tld}/")
    return urls


def _fetch_scrapegraph_website_legacy(
    company_name: str,
    api_key: str,
    known_website: str = "",
) -> dict:
    """LEGACY Tier 4 fallback (ScrapeGraphAI). Kept as a safety fallback in case
    the new smart_crawl-based implementation fails. See _fetch_scrapegraph_website
    below for the new entry point.

    Discovers the company's website + scrapes its about/leadership
    pages with ScrapeGraphAI. Used only when Tier 1-3 sources gave us nothing.

    Returns a dict with: website, about_url, leadership_url, profile (extracted data),
    leadership (extracted), or {"error": "..."} if nothing worked.
    """
    # Step 1: figure out the website URL
    if known_website and known_website.startswith("http"):
        candidates = [known_website]
    else:
        candidates = _guess_official_websites(company_name)
        if not candidates:
            return {"error": "could not guess any website URL from name"}

    working_url = ""
    for url in candidates:
        if _sg_fetch(url) is not None:
            working_url = url
            break
    if not working_url:
        return {"error": f"no reachable website found among: {candidates[:3]}"}

    # Step 2: discover sitemap and pick best pages
    sitemap_urls = _sg_discover_sitemap(working_url)
    # Filter to URLs on the same hostname — sitemaps sometimes leak staging/CDN
    # hostnames (e.g. Pavan Nutra's hostingersite.com staging URL) which return
    # empty pages. If the sitemap is entirely cross-domain (a sign of broken
    # autogeneration), discard it and just scrape the homepage directly.
    working_host = urlparse(working_url).netloc.lower()
    same_host_urls = [u for u in sitemap_urls if urlparse(u).netloc.lower() == working_host]
    picks = _sg_pick_relevant_pages(same_host_urls)
    about_url = picks.get("about") or working_url
    leadership_url = picks.get("leadership")

    result: dict = {
        "website": working_url,
        "sitemap_count": len(sitemap_urls),
        "about_url": about_url,
        "leadership_url": leadership_url or "",
    }

    # Step 3: scrape the About page
    profile = _sg_run_scrapegraph(_SG_COMPANY_PROFILE_PROMPT, about_url, api_key)
    if profile and not profile.get("error"):
        result["profile"] = profile
    elif profile.get("error"):
        result["profile_error"] = profile["error"]

    # Step 4: scrape leadership page if separate from about
    if leadership_url and leadership_url != about_url:
        ld = _sg_run_scrapegraph(_SG_LEADERSHIP_PROMPT, leadership_url, api_key)
        if ld and not ld.get("error"):
            result["leadership"] = ld
        elif ld.get("error"):
            result["leadership_error"] = ld["error"]

    return result


# ─── 8.5b  Smart-crawl Tier 4 (new default) ─────────────────────────────────
# Replaces the legacy ScrapeGraphAI-based Tier 4 with smart_crawl.py — a
# multi-page BFS crawler that pulls richer structured data (products, leadership,
# certifications, contact, etc.) from the company's own website. The legacy
# function is kept as a safety fallback in case smart_crawl errors or returns
# nothing meaningful.

_EMAIL_RE = re.compile(r'\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b')
_EMAIL_NOISE = {'example.com', 'test.com', 'gmail.com', 'yahoo.com', 'hotmail.com',
                'outlook.com', 'domain.com', 'email.com', 'mail.com', 'sentry.io',
                'wix.com', 'wordpress.com', 'squarespace.com'}

def _regex_extract_email(smart_crawl_result: dict) -> str:
    """Regex-scan the raw smart_crawl text blob for contact email addresses.

    Returns the best candidate — prefers info@/contact@/sales@ over personal
    addresses. Returns empty string if nothing found.
    """
    try:
        # smart_crawl stores raw text in result["blob"] or nested data fields
        blob = smart_crawl_result.get("blob") or ""
        if not blob:
            # Fall back to stringifying the data dict
            data = smart_crawl_result.get("data") or {}
            blob = str(data)
        candidates = []
        for email in _EMAIL_RE.findall(blob):
            domain_part = email.split("@")[-1].lower()
            if domain_part in _EMAIL_NOISE:
                continue
            local = email.split("@")[0].lower()
            # Prefer generic contact addresses
            if any(local.startswith(p) for p in ("info", "contact", "sales", "hello", "enquir", "support", "mail")):
                return email  # best candidate — return immediately
            candidates.append(email)
        return candidates[0] if candidates else ""
    except Exception:
        return ""


def _fetch_smart_crawl_website(
    company_name: str,
    api_key: str,
    known_website: str = "",
) -> dict:
    """Run smart_crawl on the company's website (mode='company') and map its
    output to the same shape that the legacy scrapegraph fetcher returned, so
    downstream code (synthesizer / company_enricher / email_brain) needs no
    changes.

    Returns: {website, about_url, profile: {...}, leadership: {...}} or {"error": ...}.
    """
    # Step 1: discover a working website URL
    if known_website and known_website.startswith("http"):
        candidates = [known_website]
    else:
        candidates = _guess_official_websites(company_name)
        if not candidates:
            return {"error": "could not guess any website URL from name"}

    # Probe ALL candidates and pick the richest (parked domains are often <10KB,
    # real company sites are usually 30KB+). Avoids picking recove.com (parked,
    # 4.5KB) when recove.in (real, 45KB) exists.
    best_url, best_len = "", 0
    for url in candidates:
        html = _sg_fetch(url)
        if html is not None and len(html) > best_len:
            best_url, best_len = url, len(html)
            if best_len > 30_000:  # clearly a real site, stop probing
                break
    if not best_url:
        return {"error": f"no reachable website found among: {candidates[:3]}"}
    working_url = best_url

    domain = urlparse(working_url).netloc

    # Step 2: run smart_crawl in 'company' mode. Always run inside a dedicated
    # worker thread with a fresh event loop, so we work both from sync callers
    # (company_enricher) and async callers (gather_all_sources via to_thread)
    # without ever colliding with an already-running loop.
    from backend.enrichment.smart_crawl import smart_crawl
    import threading
    import contextvars
    # Capture the parent thread's contextvars (cost_meter run_id / company_name)
    # so cost rows recorded inside smart_crawl get tagged with the right run.
    parent_ctx = contextvars.copy_context()
    box: dict = {}
    def _worker() -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            # 12 pages is the knee — enough to catch About / Leadership / Products /
            # Contact / a few news posts without paying the ~100s cost of a 25-page
            # BFS crawl. The remaining intel-surface is plenty for stakeholder
            # extraction + company_summary + product catalog.
            box["r"] = loop.run_until_complete(
                smart_crawl(domain, max_pages=12, mode="company")
            )
        except Exception as ex:
            import traceback
            box["err"] = f"{type(ex).__name__}: {ex}"
            box["tb"] = traceback.format_exc()
        finally:
            try:
                loop.close()
            except Exception:
                pass
    # Run the worker inside the parent's contextvar snapshot
    t = threading.Thread(target=lambda: parent_ctx.run(_worker), daemon=True)
    t.start()
    # 60s cap: anything past this rarely improves the report and risks blowing
    # the whole deep-research budget (final GPT synthesis still needs 60-90s).
    t.join(timeout=60)
    if t.is_alive():
        return {"error": "smart_crawl timed out (>60s)"}
    if "err" in box:
        logger.warning("smart_crawl thread error: %s\n%s", box["err"], box.get("tb", "")[:800])
        return {"error": f"smart_crawl failed: {box['err']}"}
    result = box.get("r") or {}

    if not result or result.get("error"):
        return {"error": result.get("error", "smart_crawl returned no data")}

    data = result.get("data") or {}
    company_blk       = data.get("company") or {}
    location_blk      = data.get("location") or {}
    business_blk      = data.get("business") or {}
    financials_blk    = data.get("financials") or {}
    people_blk        = data.get("people") or {}
    media_blk         = data.get("media") or {}
    contact_blk       = data.get("contact") or {}
    relationships_blk = data.get("relationships") or {}
    intel_blk         = data.get("intel") or {}

    industries = business_blk.get("industries") or []
    # Products — carry the full shape including features, target_customers, pricing
    # so the frontend RichProductsTable can render the real catalog.
    products   = [p.get("name", "") for p in (business_blk.get("products") or []) if p.get("name")]
    products_detail = [
        {
            "name":             p.get("name", ""),
            "category":         p.get("category", ""),
            "description":      p.get("description", ""),
            "features":         p.get("features") or [],
            "target_customers": p.get("target_customers", ""),
            "pricing":          p.get("pricing", ""),
        }
        for p in (business_blk.get("products") or []) if p.get("name")
    ]
    services_detail = [
        {
            "name":             s.get("name", ""),
            "category":         s.get("category", ""),
            "description":      s.get("description", ""),
            "target_customers": s.get("target_customers", ""),
        }
        for s in (business_blk.get("services") or []) if s.get("name")
    ]
    leadership_list = [
        {
            "name":     p.get("name", ""),
            "title":    p.get("title", ""),
            "bio":      p.get("bio", ""),
            "linkedin": p.get("linkedin", ""),
        }
        for p in (people_blk.get("leadership") or []) if p.get("name")
    ]
    board_list = [
        {"name": p.get("name", ""), "title": p.get("title", ""), "bio": p.get("bio", "")}
        for p in (people_blk.get("board") or []) if p.get("name")
    ]
    advisors_list = [
        {"name": p.get("name", ""), "title": p.get("title", "")}
        for p in (people_blk.get("advisors") or []) if p.get("name")
    ]

    # Trim media — drop full_text (can be 10K+ chars per article), cap to top 10.
    press_releases = [
        {
            "title":      r.get("title", ""),
            "date":       r.get("date", ""),
            "url":        r.get("url", ""),
            "summary":    r.get("summary", ""),
            "highlights": (r.get("highlights") or [])[:5],
        }
        for r in (media_blk.get("press_releases") or [])[:10] if r.get("title")
    ]
    articles = [
        {
            "title":   a.get("title", ""),
            "date":    a.get("date", ""),
            "type":    a.get("type", ""),
            "url":     a.get("url", ""),
            "summary": a.get("summary", ""),
        }
        for a in (media_blk.get("articles") or [])[:10] if a.get("title")
    ]
    investor_presentations = [
        {
            "title":      ip.get("title", ""),
            "date":       ip.get("date", ""),
            "url":        ip.get("url", ""),
            "summary":    ip.get("summary", ""),
            "highlights": (ip.get("highlights") or [])[:5],
        }
        for ip in (media_blk.get("investor_presentations") or [])[:5] if ip.get("title")
    ]

    profile = {
        # ── Company identity ──
        "company_name":          company_blk.get("name") or company_name,
        "legal_name":            company_blk.get("legal_name") or "",
        "tagline":               company_blk.get("tagline") or "",
        "about_us":              company_blk.get("description") or "",
        "founded_year":          company_blk.get("founded_year") or "",
        "ticker":                company_blk.get("ticker") or "",
        "stock_exchange":        company_blk.get("stock_exchange") or "",
        "company_type":          company_blk.get("type") or "",
        "regulatory_status":     company_blk.get("regulatory_status") or "",
        # ── Industry / sub-industries ──
        "industry":              industries[0] if industries else "",
        "industries":            industries,
        # ── Products & services ──
        "key_products":          products,
        "products_detail":       products_detail,
        "services_detail":       services_detail,
        "certifications":        business_blk.get("certifications") or [],
        "awards":                business_blk.get("awards") or [],
        "technology":            business_blk.get("technology") or [],
        "competitive_advantages": business_blk.get("competitive_advantages") or [],
        "regulatory_compliance": business_blk.get("regulatory_compliance") or [],
        # ── People ──
        "leadership":            leadership_list,
        "board":                 board_list,
        "advisors":              advisors_list,
        # ── Financials (from the site itself — often the only source for private cos) ──
        "revenue":               financials_blk.get("revenue") or "",
        "employee_count":        financials_blk.get("employee_count") or "",
        "funding":               financials_blk.get("funding") or "",
        "key_numbers":           financials_blk.get("key_numbers") or [],
        "market_cap":            financials_blk.get("market_cap") or "",
        "fiscal_year":           financials_blk.get("fiscal_year") or "",
        "recent_fundraise":      financials_blk.get("recent_fundraise") or "",
        "profitability":         financials_blk.get("profitability") or "",
        # ── Published content (press releases = trigger goldmine) ──
        "press_releases":        press_releases,
        "articles":              articles,
        "investor_presentations": investor_presentations,
        # ── Relationships ──
        "partnerships":          (relationships_blk.get("partnerships") or [])[:20],
        "customers":             (relationships_blk.get("customers") or [])[:20],
        "competitors":           (relationships_blk.get("competitors") or [])[:20],
        "subsidiaries":          relationships_blk.get("subsidiaries") or [],
        "parent_company":        relationships_blk.get("parent_company") or "",
        "distributors":          relationships_blk.get("distributors") or [],
        "suppliers":             (relationships_blk.get("suppliers") or [])[:20],
        "investors":             (relationships_blk.get("investors") or [])[:20],
        # ── Operational footprint ──
        "headquarters":          location_blk.get("headquarters") or "",
        "offices":               location_blk.get("offices") or [],
        "countries":             location_blk.get("countries") or [],
        "manufacturing_locations": location_blk.get("manufacturing_locations") or [],
        "regions_served":        location_blk.get("regions_served") or [],
        "key_markets":           business_blk.get("key_markets") or [],
        # ── Contact + social footprint ──
        # Augment LLM-extracted email with regex scan of raw crawl text —
        # catches emails that appear in page text but the LLM missed.
        "contact_email":         contact_blk.get("email") or _regex_extract_email(result) or "",
        "contact_phone":         contact_blk.get("phone") or "",
        "contact_address":       contact_blk.get("address") or "",
        "social_linkedin":       contact_blk.get("linkedin") or "",
        "social_twitter":        contact_blk.get("twitter") or "",
        "social_facebook":       contact_blk.get("facebook") or "",
        "social_instagram":      contact_blk.get("instagram") or "",
        "social_youtube":        contact_blk.get("youtube") or "",
        "other_social":          contact_blk.get("other_social") or [],
        # ── Crawler-inferred strategic analysis (pre-digested for the synthesizer) ──
        "key_insights":          intel_blk.get("key_insights") or [],
        "recent_developments":   intel_blk.get("recent_developments") or [],
        "strategic_focus":       intel_blk.get("strategic_focus") or [],
        "risks_challenges":      intel_blk.get("risks_challenges") or [],
        "opportunities":         intel_blk.get("opportunities") or [],
        "market_position":       intel_blk.get("market_position") or "",
        "growth_drivers":        intel_blk.get("growth_drivers") or [],
    }

    # Decide if we got anything useful — accept even partial data
    has_content = any(profile.get(k) for k in (
        "about_us", "tagline", "key_products", "leadership", "headquarters",
        "industry", "certifications", "contact_email", "contact_phone", "contact_address",
        "offices", "countries", "regions_served", "key_markets",
    ))
    if not has_content:
        logger.warning(
            "smart_crawl returned empty profile for %s (pages=%s, chars=%s)",
            company_name, result.get("pages_fetched"), result.get("blob_chars"),
        )
        return {"error": "smart_crawl returned empty profile"}

    return {
        "website": working_url,
        "about_url": working_url,
        "leadership_url": "",
        "profile": profile,
        "leadership": {"leaders": leadership_list} if leadership_list else {},
        "_smart_crawl_meta": {
            "pages_fetched": result.get("pages_fetched"),
            "blob_chars":    result.get("blob_chars"),
            "elapsed_s":     result.get("elapsed_s"),
        },
    }


def _fetch_scrapegraph_website(
    company_name: str,
    api_key: str,
    known_website: str = "",
) -> dict:
    """Tier 4 dispatcher. Tries the new smart_crawl-based fetcher first; if it
    errors or returns nothing usable, falls back to the legacy ScrapeGraphAI
    implementation. Public signature is unchanged so callers don't need updates.
    """
    try:
        result = _fetch_smart_crawl_website(company_name, api_key, known_website)
        if result and not result.get("error") and result.get("profile"):
            logger.info("Tier 4: smart_crawl succeeded for %s", company_name)
            return result
        logger.warning("Tier 4: smart_crawl failed for %s (%s) — falling back to legacy scrapegraph",
                       company_name, (result or {}).get("error", "unknown"))
    except Exception as e:
        logger.warning("Tier 4: smart_crawl raised for %s: %s — falling back to legacy", company_name, e)

    return _fetch_scrapegraph_website_legacy(company_name, api_key, known_website)


# ─── 8.6  LLM-based data sufficiency assessor ───────────────────────────────

# Used to decide whether the Tier 1-3 data is "good enough" or whether we
# should escalate to Tier 4 (scrapegraph). Replaces hardcoded count-based rules
# with a single small LLM call that judges the actual quality of what we have.

def _assess_data_sufficiency(company_name: str, sources: dict, api_key: str) -> dict:
    """Ask the LLM to look at gathered sources and decide if we have enough.

    Returns: {
      "sufficient": bool,
      "reason": "1-line explanation",
      "missing_areas": ["business_description", "leadership", "products", ...],
    }
    """
    # Build a compact summary of what each source returned
    summary_parts: list[str] = []

    wiki = sources.get("wikipedia") or {}
    if isinstance(wiki, dict) and wiki.get("title"):
        summary_parts.append(f"WIKIPEDIA: {wiki.get('summary', '')[:300]}")
    else:
        summary_parts.append("WIKIPEDIA: empty")

    wd = sources.get("wikidata") or {}
    if isinstance(wd, dict) and wd.get("companyLabel"):
        summary_parts.append(
            f"WIKIDATA: name={wd.get('companyLabel')} hq={wd.get('hqLabel', '')} "
            f"founded={wd.get('inception', '')} industry={wd.get('industryLabel', '')}"
        )
    else:
        summary_parts.append("WIKIDATA: empty")

    yf = sources.get("yfinance") or {}
    if isinstance(yf, dict) and yf.get("longName"):
        summary_parts.append(
            f"YFINANCE: name={yf.get('longName')} sector={yf.get('sector', '')} "
            f"employees={yf.get('fullTimeEmployees', '')} officers_count={len(yf.get('officers') or [])}"
        )
    else:
        summary_parts.append("YFINANCE: empty")

    news = sources.get("google_news") or []
    if news:
        sample = "; ".join((n.get("title", "") or "")[:100] for n in news[:5])
        summary_parts.append(f"GOOGLE_NEWS ({len(news)} items): {sample}")
    else:
        summary_parts.append("GOOGLE_NEWS: empty")

    tof = sources.get("tofler") or {}
    if isinstance(tof, dict) and (tof.get("name") or tof.get("directors")):
        summary_parts.append(
            f"TOFLER: name={tof.get('name', '')} directors={len(tof.get('directors') or [])}"
        )
    else:
        summary_parts.append("TOFLER: empty")

    wa = sources.get("website_about") or []
    if wa:
        first_text = (wa[0].get("text", "") if wa else "")[:200]
        summary_parts.append(f"WEBSITE_ABOUT ({len(wa)} pages): {first_text}")
    else:
        summary_parts.append("WEBSITE_ABOUT: empty")

    md = sources.get("marketplace_data") or []
    if md:
        sites = ", ".join(m.get("site", "") for m in md[:3])
        summary_parts.append(f"MARKETPLACE ({len(md)} pages): sites={sites}")
    else:
        summary_parts.append("MARKETPLACE: empty")

    summary = "\n".join(summary_parts)

    prompt = f"""You are evaluating whether we have enough public data to write a useful sales brief about "{company_name}".

GATHERED DATA SUMMARY:
{summary}

Decide if this is enough to write a meaningful sales brief that would help a salesperson reach out. A useful brief needs at minimum:
- A real description of what the company does (not just a name)
- Some signal of recent activity OR a clear value proposition
- Ideally: leadership names, location, scale

Return JSON:
{{
  "sufficient": true | false,
  "reason": "1 short sentence explaining the decision",
  "missing_areas": ["business_description" | "leadership" | "products" | "recent_activity" | "location" | "scale"]
}}

Be STRICT: if all sources are empty or returned only stock-mover noise / generic news without anything specific to {company_name}'s actual business, return sufficient=false.
Be PRACTICAL: if Wikipedia gave a 3-sentence summary or yfinance has officers + financials or Tofler has directors + address, that's sufficient.
"""
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
            max_tokens=300,
        )
        # Cost tracking — assessor LLM call
        try:
            from backend.cost.meter import record, estimate_llm_cost_inr
            tin = resp.usage.prompt_tokens if resp.usage else 0
            tout = resp.usage.completion_tokens if resp.usage else 0
            record(source="openai", operation="assessor",
                   cost_inr=estimate_llm_cost_inr("gpt-4o-mini", tin, tout),
                   tokens_in=tin, tokens_out=tout, company_name=company_name)
        except Exception:
            pass
        data = json.loads(resp.choices[0].message.content or "{}")
        return {
            "sufficient": bool(data.get("sufficient", False)),
            "reason": str(data.get("reason", ""))[:200],
            "missing_areas": data.get("missing_areas", []) or [],
        }
    except Exception as e:
        logger.warning("Data sufficiency assessor failed for %s: %s", company_name, e)
        # Conservative default: assume sufficient (don't waste a Tier 4 call on every error)
        return {"sufficient": True, "reason": f"assessor failed: {e}", "missing_areas": []}


# ─── 9. URL scraper (Newspaper4k → Trafilatura fallback) ────────────────────

def _scrape_url(url: str) -> dict:
    """Try Trafilatura (with timeout) first since it's faster, then Newspaper4k."""
    # Trafilatura first — faster and respects requests timeout
    try:
        import trafilatura
        import requests
        # Manual fetch with timeout (trafilatura's fetch_url has no timeout)
        if not _is_safe_external_url(url):
            return None
        r = requests.get(url, headers=DEFAULT_HEADERS, timeout=6)
        if r.status_code == 200 and r.text:
            text = trafilatura.extract(r.text, include_comments=False, include_tables=True)
            if text and len(text) > 100:
                return {"title": "", "text": text[:2500], "source": "trafilatura"}
    except Exception:
        pass
    # Newspaper4k fallback (slower, less reliable timeout)
    try:
        from newspaper import Article
        from newspaper.configuration import Configuration
        cfg = Configuration()
        cfg.request_timeout = 6
        cfg.browser_user_agent = DEFAULT_HEADERS["User-Agent"]
        a = Article(url, config=cfg)
        a.download()
        a.parse()
        if a.text and len(a.text) > 100:
            return {"title": a.title or "", "text": a.text[:2500], "source": "newspaper4k"}
    except Exception:
        pass
    return {}


def _scrape_about_pages(official_url: str) -> list[dict]:
    """Scrape /about /company etc. — sequential but each scrape has 6s timeout."""
    if not official_url:
        return []
    p = urlparse(official_url)
    base = f"{p.scheme}://{p.netloc}"
    # Only try the homepage + 1-2 most likely about pages to keep total time bounded
    candidates = [official_url, f"{base}/about-us", f"{base}/about"]
    out = []
    seen = set()
    for url in candidates:
        result = _scrape_url(url)
        if result and result.get("text"):
            sig = result["text"][:200]
            if sig not in seen:
                seen.add(sig)
                result["url"] = url
                out.append(result)
        if len(out) >= 2:
            break  # 2 pages is enough
    return out


# ─── Ticker discovery ───────────────────────────────────────────────────────

def _discover_ticker(company_name: str, wikidata: dict, anchors: dict | None = None) -> str:
    """Try Wikidata first, then yfinance Search.

    When anchors specify country=India (default), prefers .NS (NSE) or .BO (BSE)
    tickers and rejects foreign exchanges (.JK Indonesia, .AX Australia, etc.).
    """
    if isinstance(wikidata, dict) and wikidata.get("ticker"):
        return wikidata["ticker"]

    anchors = anchors or {}
    country = (anchors.get("country") or "india").lower().strip()

    # Indian-exchange-only suffixes when country is India
    indian_suffixes = (".NS", ".BO")
    foreign_suffixes = (".JK", ".AX", ".HK", ".KS", ".T", ".TO", ".L", ".PA", ".DE", ".SI", ".SS", ".SZ")

    try:
        import yfinance as yf
        s = yf.Search(company_name)
        quotes = s.quotes or []
        if not quotes:
            return ""

        if country == "india":
            # Prefer NSE/BSE listed only — reject all foreign exchanges
            for q in quotes:
                sym = q.get("symbol", "") or ""
                if sym.endswith(indian_suffixes):
                    return sym
            # No Indian match — refuse to pick a foreign one (was the Mitra/Indonesia bug)
            for q in quotes:
                sym = q.get("symbol", "") or ""
                if not sym.endswith(foreign_suffixes):
                    # Bare ticker (US) — accept only if quoteType is EQUITY and exchange is reasonable
                    exch = (q.get("exchange") or "").upper()
                    if exch in ("NSI", "BSE", "NMS", "NYQ"):
                        return sym
            return ""  # No safe match
        # Default: accept first quote (legacy behaviour for non-India queries)
        return quotes[0].get("symbol", "") or ""
    except Exception:
        pass
    return ""


# ─── Parallel orchestration ─────────────────────────────────────────────────

# Per-source hard timeouts (seconds). Anything that exceeds this returns empty
# instead of blocking the whole gather.
TIMEOUTS = {
    "wikipedia": 8,
    "wikidata": 8,
    "google_news": 10,
    "ddg_search": 10,
    "tofler": 8,
    "yfinance": 12,
    "screener": 8,
    "nse": 12,
    "scrape": 8,  # per individual URL scrape
    "scrapegraph": 150,  # Tier 4: smart_crawl (BFS up to 25 pages + chunked LLM); legacy scrapegraph fallback
}


async def _run_with_timeout(name: str, coro, timeout: float, default):
    """Wrap a coroutine with a hard timeout. Returns `default` on timeout/error."""
    try:
        return await asyncio.wait_for(coro, timeout=timeout)
    except asyncio.TimeoutError:
        logger.warning("Source '%s' timed out after %ss", name, timeout)
        return default if not isinstance(default, type) else default()
    except Exception as e:
        logger.warning("Source '%s' failed: %s", name, e)
        return default if not isinstance(default, type) else default()


async def gather_all_sources(
    company_name: str,
    target_industry: str = "",
    ticker: str = "",
    anchors: dict | None = None,
) -> tuple[dict, str]:
    """Fetch all sources in parallel with hard timeouts. Returns (sources, ticker).

    anchors: optional dict with disambiguation facts from upstream discovery.
        Recognised keys: country (default "India"), industry, ceo_hint,
        founded_year, headquarters_hint
    """
    # Default country pulled from settings (country_name; default "India"). Still honours
    # an explicit anchors["country"] override passed by callers.
    anchors = dict(anchors or {})
    if not anchors.get("country"):
        from backend.config import get_settings as _gs
        anchors["country"] = get_active_country_name() or "India"
    # If target_industry was passed but anchors.industry is empty, use target_industry
    if target_industry and not anchors.get("industry"):
        anchors["industry"] = target_industry

    sources: dict = {}

    # ─── Tier 1: always run, fully parallel ────────────────────────────────
    tier1 = await asyncio.gather(
        _run_with_timeout("wikipedia", asyncio.to_thread(_fetch_wikipedia, company_name),
                          TIMEOUTS["wikipedia"], {}),
        _run_with_timeout("wikidata", asyncio.to_thread(_fetch_wikidata, company_name, anchors),
                          TIMEOUTS["wikidata"], {}),
        _run_with_timeout("google_news", asyncio.to_thread(_fetch_google_news, company_name, 365, 25, anchors),
                          TIMEOUTS["google_news"], []),
        _run_with_timeout("ddg_search", asyncio.to_thread(_fetch_ddg_search, company_name),
                          TIMEOUTS["ddg_search"], {}),
        _run_with_timeout("tofler", asyncio.to_thread(_fetch_tofler, company_name),
                          TIMEOUTS["tofler"], {}),
    )
    sources["wikipedia"], sources["wikidata"], sources["google_news"], sources["ddg_search"], sources["tofler"] = tier1

    # Discover ticker if not provided (anchor-aware: prefers .NS/.BO when country=India)
    if not ticker:
        ticker = _discover_ticker(company_name, sources.get("wikidata", {}), anchors)

    # ─── Tier 2: ticker-dependent sources, parallel ────────────────────────
    if ticker:
        clean_ticker = ticker.replace(".NS", "").replace(".BO", "")
        yf_ticker = ticker if "." in ticker else f"{ticker}.NS"
        tier2 = await asyncio.gather(
            _run_with_timeout("yfinance", asyncio.to_thread(_fetch_yfinance, yf_ticker, anchors),
                              TIMEOUTS["yfinance"], {}),
            _run_with_timeout("screener", asyncio.to_thread(_fetch_screener, clean_ticker),
                              TIMEOUTS["screener"], {}),
            _run_with_timeout("nse", asyncio.to_thread(_fetch_nse_announcements, clean_ticker, 90),
                              TIMEOUTS["nse"], []),
        )
        sources["yfinance"], sources["screener"], sources["nse"] = tier2

        # If yfinance flagged the company as HQ'd outside the anchor country, screener.in
        # (India-only) and NSE filings won't have data for it — drop those two to avoid
        # misleading empties, but keep yfinance itself so the synthesizer can present
        # global numbers with a "(global)" label.
        if isinstance(sources.get("yfinance"), dict) and sources["yfinance"].get("_country_mismatch"):
            logger.info("Dropping screener+nse for %s (HQ outside %s); keeping yfinance as global data",
                        company_name, anchors.get("country"))
            sources["screener"] = {}
            sources["nse"] = []

    # ─── Tier 3: scrape website + marketplaces (parallel) ──────────────────
    ddg = sources.get("ddg_search", {})
    if isinstance(ddg, dict):
        official = ddg.get("official_website", "")
        marketplaces = ddg.get("marketplace_urls", [])[:3]

        tier3_tasks = []
        if official:
            tier3_tasks.append(("website_about",
                _run_with_timeout("website_about",
                                  asyncio.to_thread(_scrape_about_pages, official),
                                  TIMEOUTS["scrape"] * 2,  # multi-page scrape gets 2x
                                  [])))
        for m in marketplaces:
            tier3_tasks.append((f"marketplace::{m['site']}",
                _run_with_timeout(f"marketplace::{m['site']}",
                                  asyncio.to_thread(_scrape_url, m["url"]),
                                  TIMEOUTS["scrape"], {})))

        if tier3_tasks:
            results = await asyncio.gather(*[t for _, t in tier3_tasks])
            marketplace_data: list[dict] = []
            for (label, _), result in zip(tier3_tasks, results):
                if label == "website_about":
                    sources["website_about"] = result
                else:
                    if isinstance(result, dict) and result.get("text"):
                        site = label.split("::", 1)[1]
                        matching = next((m for m in marketplaces if m["site"] == site), {})
                        marketplace_data.append({**result, "site": site, "url": matching.get("url", "")})
            if marketplace_data:
                sources["marketplace_data"] = marketplace_data

    # ─── Tier 4: LLM-gated ScrapeGraphAI fallback ─────────────────────────
    # Instead of a hardcoded "all sources empty" rule, ask the LLM to look at
    # what we gathered and decide if it's enough. This catches the case where
    # we have 5 news articles but they're all stock-mover noise that doesn't
    # actually tell us anything about the company's business.
    from backend.config import get_settings as _get_settings
    _api_key = _get_settings().openai_api_key

    if _api_key:
        assessment = await asyncio.to_thread(
            _assess_data_sufficiency, company_name, sources, _api_key,
        )
        sources["_data_assessment"] = assessment
        logger.info(
            "Data assessment for %s: sufficient=%s reason=%s",
            company_name, assessment.get("sufficient"), assessment.get("reason"),
        )

        # Look for any website hint we have
        known_website = ""
        ddg_data = sources.get("ddg_search") or {}
        if isinstance(ddg_data, dict):
            known_website = ddg_data.get("official_website", "") or ""
        if not known_website and isinstance(sources.get("wikidata"), dict):
            known_website = sources["wikidata"].get("website", "") or ""

        # Tier 4a: ALWAYS try smart_crawl on the company's own website. It gives
        # unique data (products, leadership, certifications) that no other tier
        # can see, regardless of how rich the news/financial sources are.
        logger.info("Tier 4a (smart_crawl) firing for %s", company_name)
        sc_result = await _run_with_timeout(
            "smart_crawl_website",
            asyncio.to_thread(_fetch_smart_crawl_website, company_name, _api_key, known_website),
            TIMEOUTS["scrapegraph"],
            {},
        )
        if sc_result and not sc_result.get("error") and sc_result.get("profile"):
            sources["scrapegraph_website"] = sc_result
            logger.info("Tier 4a success for %s: scraped %s", company_name, sc_result.get("website", "?"))
        else:
            logger.info("Tier 4a smart_crawl failed for %s: %s",
                        company_name, (sc_result or {}).get("error", "no profile"))
            # Tier 4b: only fall back to legacy scrapegraph if assessor said insufficient
            if not assessment.get("sufficient"):
                logger.info("Tier 4b (legacy scrapegraph) firing for %s", company_name)
                sg_result = await _run_with_timeout(
                    "scrapegraph_website_legacy",
                    asyncio.to_thread(_fetch_scrapegraph_website_legacy, company_name, _api_key, known_website),
                    TIMEOUTS["scrapegraph"],
                    {},
                )
                if sg_result and not sg_result.get("error"):
                    sources["scrapegraph_website"] = sg_result
                    logger.info("Tier 4b success for %s: scraped %s", company_name, sg_result.get("website", "?"))
                elif sg_result.get("error"):
                    logger.info("Tier 4b failed for %s: %s", company_name, sg_result["error"])

    return sources, ticker


# ─── Deterministic post-validator + auto-correct ────────────────────────────

def _extract_section(markdown: str, heading: str) -> tuple[int, int, str]:
    """Find a `## {heading}` section in the markdown and return (start, end, body).

    `start` is the index of the `##` line, `end` is the index of the next `##` or end-of-string.
    Returns (-1, -1, '') if the section is not found.
    """
    pattern = re.compile(rf"^##\s+{re.escape(heading)}\s*$", re.MULTILINE | re.IGNORECASE)
    m = pattern.search(markdown)
    if not m:
        return (-1, -1, "")
    start = m.start()
    next_h = re.search(r"^##\s+", markdown[m.end():], re.MULTILINE)
    end = m.end() + next_h.start() if next_h else len(markdown)
    return (start, end, markdown[start:end])


def _build_correct_leadership_section(yf_data: dict, tofler_data: dict) -> str:
    """Generate a verbatim-correct Leadership markdown section from raw source data."""
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()

    # yfinance officers (priority)
    if isinstance(yf_data, dict):
        for o in yf_data.get("officers", []) or []:
            name = (o.get("name") or "").strip()
            title = (o.get("title") or "").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                rows.append((name, title or "—", "—"))

    # Tofler directors (fallback)
    if isinstance(tofler_data, dict):
        for d in tofler_data.get("directors", []) or []:
            m = re.match(r"^([^()]+?)(?:\s*\(([^)]+)\))?$", str(d).strip())
            if not m:
                continue
            name = m.group(1).strip()
            role = (m.group(2) or "Director").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                rows.append((name, role, "—"))

    if not rows:
        return "## Leadership\n\nLeadership data not publicly available.\n\n"

    rows = rows[:10]
    out = ["## Leadership\n", "| Name | Role | Notes |", "|---|---|---|"]
    for name, role, notes in rows:
        # Escape pipes in cell content to avoid breaking the markdown table
        out.append(f"| {name.replace('|', '\\|')} | {role.replace('|', '\\|')} | {notes} |")
    return "\n".join(out) + "\n\n"


def _build_correct_financial_section(yf_data: dict, screener_data: dict) -> str:
    """Generate a verbatim-correct Financial Snapshot markdown section."""
    rows: list[tuple[str, str, str]] = []

    if isinstance(yf_data, dict) and not yf_data.get("error"):
        currency = yf_data.get("currency", "INR")
        prefix = "₹" if currency == "INR" else f"{currency} "

        if yf_data.get("marketCap_formatted"):
            rows.append(("Market Cap", yf_data["marketCap_formatted"], "yfinance"))
        if yf_data.get("totalRevenue_formatted"):
            rows.append(("Revenue (TTM)", yf_data["totalRevenue_formatted"], "yfinance"))
        if yf_data.get("grossProfits_formatted"):
            rows.append(("Gross Profit", yf_data["grossProfits_formatted"], "yfinance"))
        if yf_data.get("ebitda_formatted"):
            rows.append(("EBITDA", yf_data["ebitda_formatted"], "yfinance"))
        if yf_data.get("trailingEps") not in (None, "", 0):
            try:
                eps_val = float(yf_data["trailingEps"])
                rows.append(("EPS (TTM)", f"{prefix}{eps_val:.2f}" if currency == "INR" else f"{eps_val:.2f}", "yfinance"))
            except (TypeError, ValueError):
                pass
        if yf_data.get("trailingPE") not in (None, "", 0):
            try:
                pe_val = float(yf_data["trailingPE"])
                rows.append(("P/E (TTM)", f"{pe_val:.1f}", "yfinance"))
            except (TypeError, ValueError):
                pass
        if yf_data.get("fullTimeEmployees"):
            rows.append(("Employees", f"{int(yf_data['fullTimeEmployees']):,}", "yfinance"))
        if yf_data.get("sector"):
            rows.append(("Sector", yf_data["sector"], "yfinance"))
        if yf_data.get("industry"):
            rows.append(("Industry", yf_data["industry"], "yfinance"))

    # Screener ratios — append any not already present
    if isinstance(screener_data, dict) and not screener_data.get("error"):
        ratios = screener_data.get("top_ratios") or {}
        already = {r[0].lower() for r in rows}
        priority = ["Stock P/E", "ROCE", "ROE", "Book Value", "Dividend Yield",
                    "Market Cap", "Current Price", "High / Low", "Face Value"]
        for key in priority:
            if key in ratios and key.lower() not in already:
                rows.append((key, ratios[key], "Screener.in"))

    if not rows:
        return "## Financial Snapshot\n\nFinancial details not publicly available — see Tofler section for capital structure.\n\n"

    out = ["## Financial Snapshot\n", "| Metric | Value | Source |", "|---|---|---|"]
    for metric, value, source in rows:
        out.append(f"| {metric} | {value} | {source} |")
    return "\n".join(out) + "\n\n"


def validate_and_correct_report(markdown: str, sources: dict) -> tuple[str, list[str]]:
    """Run deterministic validation on the LLM-generated report. If the Leadership
    or Financial Snapshot sections contain hallucinated values, REPLACE them with
    correct ones built directly from the source data.

    Returns (corrected_markdown, list_of_corrections_applied).
    """
    corrections: list[str] = []
    yf = sources.get("yfinance") or {}
    tofler = sources.get("tofler") or {}
    screener = sources.get("screener") or {}

    # ── Leadership validation ────────────────────────────────────────────
    yf_officers = (yf.get("officers") if isinstance(yf, dict) else None) or []
    real_names = {(o.get("name") or "").strip().lower() for o in yf_officers if o.get("name")}
    if isinstance(tofler, dict):
        for d in tofler.get("directors", []) or []:
            m = re.match(r"^([^()]+?)(?:\s*\(", str(d).strip())
            if m:
                real_names.add(m.group(1).strip().lower())

    start, end, leadership_section = _extract_section(markdown, "Leadership")
    if start >= 0 and real_names:
        # Extract names from the table rows in the section
        # Match `| Name | ...` lines, skipping header + separator
        table_rows = re.findall(r"^\|\s*([^|]+?)\s*\|", leadership_section, re.MULTILINE)
        # Drop header rows like "Name", "---", etc.
        candidate_names = [
            n.strip() for n in table_rows
            if n.strip().lower() not in {"name", "---", ""}
            and not re.match(r"^[-:]+$", n.strip())
        ]
        # Check how many are valid
        invalid_names = [
            n for n in candidate_names
            if n.lower() not in real_names
            and not any(n.lower() in rn or rn in n.lower() for rn in real_names)
        ]
        if invalid_names:
            # Rebuild the entire section
            replacement = _build_correct_leadership_section(yf, tofler)
            markdown = markdown[:start] + replacement + markdown[end:]
            corrections.append(f"replaced Leadership section ({len(invalid_names)} invalid names: {invalid_names[:3]})")

    # ── Financial Snapshot validation ────────────────────────────────────
    start, end, finance_section = _extract_section(markdown, "Financial Snapshot")
    if start >= 0 and isinstance(yf, dict) and not yf.get("error"):
        needs_replace = False

        # Check market cap — if mentioned in section, must contain the formatted string
        mc_formatted = yf.get("marketCap_formatted") or ""
        if mc_formatted:
            mc_section_lower = finance_section.lower()
            # Strip the "₹" and look for the numeric portion
            mc_numeric = re.sub(r"[^\d]", "", mc_formatted)[:5]  # first 5 digits
            if "market cap" in mc_section_lower and mc_numeric and mc_numeric not in re.sub(r"[^\d]", "", finance_section):
                needs_replace = True
                corrections.append(f"market cap mismatch (expected {mc_formatted})")

        # Check revenue
        rev_formatted = yf.get("totalRevenue_formatted") or ""
        if rev_formatted and not needs_replace:
            rev_numeric = re.sub(r"[^\d]", "", rev_formatted)[:5]
            if "revenue" in finance_section.lower() and rev_numeric and rev_numeric not in re.sub(r"[^\d]", "", finance_section):
                needs_replace = True
                corrections.append(f"revenue mismatch (expected {rev_formatted})")

        # Check employee count
        emp = yf.get("fullTimeEmployees")
        if emp and not needs_replace:
            try:
                emp_int = int(emp)
                emp_str_no_commas = str(emp_int)
                emp_str_with_commas = f"{emp_int:,}"
                if "employee" in finance_section.lower():
                    section_no_commas = re.sub(r"[^\d]", "", finance_section)
                    if emp_str_no_commas not in section_no_commas:
                        needs_replace = True
                        corrections.append(f"employee count mismatch (expected {emp_str_with_commas})")
            except (TypeError, ValueError):
                pass

        if needs_replace:
            replacement = _build_correct_financial_section(yf, screener)
            markdown = markdown[:start] + replacement + markdown[end:]

    return markdown, corrections


# ─── LLM synthesis ──────────────────────────────────────────────────────────

def synthesize_with_llm(
    company_name: str,
    target_industry: str,
    sources: dict,
    api_key: str,
    model: str = "gpt-4o-mini",
    anchors: dict | None = None,
    industry_trends: list[dict] | None = None,
    user_company_name: str = "",
    user_products: list[dict] | None = None,
) -> dict:
    """Take all gathered source data and produce a markdown report.

    `anchors` may include a flagging_event / flagging_signals from the
    upstream pipeline — these tell the synthesizer WHY this company was
    originally surfaced, even if there's no recent news in the 12-month window.
    `industry_trends` is a list of macro trends ({trend_title, trend_summary,
    trend_type, severity, ...}) for the company's sector. When the company has
    stale news, these trends become the primary pitch hook.
    """
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key)
    except Exception:
        logger.exception("Synthesis client init failed")
        return {"report_markdown": "Report generation unavailable — please try again.", "sources": []}

    anchors = anchors or {}
    industry_trends = industry_trends or []

    # Remap vendor-specific source keys to neutral labels AND drop raw error
    # payloads before the LLM sees them. Error strings can contain vendor names
    # ("openai.APIError: ...", "scrapegraphai failed: ...") which would otherwise
    # surface in the generated markdown report as a cited source.
    _SOURCE_KEY_REMAP = {
        "scrapegraph_website": "company_site_extract",
    }
    _VENDOR_IN_STR = re.compile(
        r"\b(?:GPT|OpenAI|Claude|Anthropic|Gemini|ChatGPT|ScrapeGraph(?:AI)?|scrapegraphai|gpt-[34])\b",
        re.IGNORECASE,
    )
    def _scrub_value(v):
        if isinstance(v, dict):
            # Drop raw error payloads entirely — they're the main leak vector
            if set(v.keys()) == {"error"} or (v.get("error") and len(v) <= 2):
                return {"status": "unavailable"}
            return {k: _scrub_value(val) for k, val in v.items()}
        if isinstance(v, list):
            return [_scrub_value(x) for x in v]
        if isinstance(v, str):
            return _VENDOR_IN_STR.sub("[redacted]", v)
        return v
    sources_for_llm = {
        _SOURCE_KEY_REMAP.get(k, k): _scrub_value(v) for k, v in sources.items()
    }

    # Compact JSON of all sources for the LLM
    data_block = json.dumps(sources_for_llm, indent=2, default=str, ensure_ascii=False)
    if len(data_block) > 35000:
        data_block = data_block[:35000] + "\n...(truncated)"

    industry_clause = f' in the {target_industry} sector' if target_industry else ''

    # Geographic focus — frame all narrative sections around this country's operations.
    target_country = (anchors.get("country") or "India").strip() or "India"
    yf_src = sources.get("yfinance") or {}
    yf_country_mismatch = bool(isinstance(yf_src, dict) and yf_src.get("_country_mismatch"))
    geo_block = (
        f"\n\nGEOGRAPHIC FOCUS — HARD RULE:\n"
        f"- Target country: **{target_country}**. The salesperson is selling INTO {target_country}.\n"
        f"- If this company is a global multinational (e.g. Amazon, Google, Microsoft, Unilever), "
        f"center ALL narrative around its **{target_country} subsidiary / operations** — the {target_country} "
        f"country head, {target_country}-specific news, {target_country} revenue/employees, {target_country} "
        f"partnerships, {target_country} regulatory moves, {target_country} product launches.\n"
        f"- If the source data only has GLOBAL numbers (revenue, employee count, CEO, market cap) "
        f"and no {target_country}-specific breakout, you MUST append the literal suffix **\"(global)\"** "
        f"to those values so the reader knows they are not local. Example: "
        f"\"Revenue ₹5.9T (global) (yfinance)\" or \"CEO: Andy Jassy (global CEO) (yfinance)\".\n"
        f"- Trigger Signals table: PREFER {target_country}-specific news. If a global headline has no "
        f"clear {target_country} implication, skip it rather than fill rows with irrelevant news.\n"
        f"- Leadership: if a {target_country} country head / MD is named anywhere in the data, surface "
        f"that person FIRST. Global CEO comes second and is labelled \"(global)\".\n"
        + (f"- yfinance flagged: this company's HQ is OUTSIDE {target_country}. Treat yfinance "
           f"revenue, employees, market cap, and officers as GLOBAL and label them accordingly.\n"
           if yf_country_mismatch else "")
    )

    # Build the FLAGGING CONTEXT block from anchors. This tells the synthesizer
    # WHY the upstream pipeline flagged this company (even if older than 12 months).
    flagging_lines: list[str] = []
    if anchors.get("flagging_event"):
        flagging_lines.append(f'- **Original flagging event:** {anchors["flagging_event"]}')
    if anchors.get("flagging_signals"):
        sigs = anchors["flagging_signals"]
        if isinstance(sigs, list) and sigs:
            flagging_lines.append("- **Hot signals from discovery:**")
            for s in sigs[:5]:
                flagging_lines.append(f"  - {s}")
    if anchors.get("upstream_summary"):
        flagging_lines.append(f'- **Upstream pipeline summary:** {anchors["upstream_summary"]}')
    if anchors.get("known_products"):
        prods = anchors["known_products"]
        if isinstance(prods, list) and prods:
            flagging_lines.append(f'- **Known products:** {", ".join(prods[:6])}')

    flagging_block = ""
    if flagging_lines:
        flagging_block = (
            "\n\nFLAGGING CONTEXT (the reason the upstream pipeline surfaced this company — "
            "this is the salesperson's *why am I looking at this company* answer; use it as a "
            "fallback Trigger Signal if google_news has nothing recent):\n"
            + "\n".join(flagging_lines)
            + "\n"
        )

    # Recency cutoff for flagging events: anything older than this year should be
    # treated as background colour, not as a headline Trigger Signal row.
    current_year = datetime.now(timezone.utc).year
    flagging_cutoff_year = current_year - 2

    # Industry trends block — macro signals the LLM can pivot to when company-level
    # news is stale or missing.
    industry_trends_block = ""
    if industry_trends:
        trends_json = json.dumps(industry_trends[:6], indent=2, ensure_ascii=False)
        industry_trends_block = (
            "\n\nINDUSTRY TRENDS (macro themes currently affecting companies in this sector — "
            "fetched fresh from Google News within the last 48 hours; use these to enrich the "
            "pitch when company-level news is stale, or to reinforce a company-level signal):\n"
            f"{trends_json}\n"
        )

    # Build a concise user-context block so the LLM can tie reasons + weaknesses
    # to concrete offerings the salesperson actually has.
    user_label = user_company_name.strip() if user_company_name else "the user's company"
    user_context_block = ""
    if user_company_name or (user_products or []):
        _prods = user_products or []
        _compact = []
        for p in _prods[:10]:
            if not isinstance(p, dict):
                continue
            name = (p.get("name") or "").strip()
            vp = (p.get("value_prop") or p.get("description") or "").strip()
            if not name:
                continue
            # Cap each value_prop so the prompt stays small.
            vp_short = vp if len(vp) <= 220 else vp[:217] + "..."
            _compact.append({"name": name, "value_prop": vp_short})
        prods_json = json.dumps(_compact, indent=2, ensure_ascii=False) if _compact else "[]"
        user_context_block = (
            "\n\nUSER CONTEXT — THE SALESPERSON'S OWN COMPANY AND PRODUCT CATALOG:\n"
            f'- User\'s company: "{user_label}"\n'
            f"- Product catalog (use these for Key Reasons + Weakness Analysis — only cite products that LITERALLY appear here):\n"
            f"{prods_json}\n"
        )

    prompt = f"""You are a senior B2B sales strategist. Convert the structured source data below into an actionable SALES BRIEF for "{company_name}"{industry_clause}.

Your audience is a salesperson who has 60 seconds to decide whether to reach out — they need triggers, reasons, objectives, and a pitch angle. NOT a research report.

SOURCE DATA (Wikipedia, Wikidata, Google News, yfinance, Screener.in, NSE filings, Tofler MCA, DDG, company website, marketplace profiles, company_site_extract [directly extracted from the company's own About / Leadership pages for small/private companies]):

{data_block}{flagging_block}{industry_trends_block}{geo_block}{user_context_block}

Produce a markdown brief with EXACTLY these sections in this order:

## Why This Company Is On Your Radar
A **3-5 sentence narrative paragraph** that explains, in plain language, why a salesperson is looking at this company right now. This is the FIRST thing the salesperson reads and it must answer: "what's actually happening at this company that creates an opening for me?"

Build this paragraph by synthesizing the FLAGGING CONTEXT + the most relevant items in `google_news` + any recent NSE filings + the INDUSTRY TRENDS block. The paragraph should:
- Start with the strongest trigger event (the one most likely to create a buying need) — name it specifically with a date if known
- Reference 1-2 supporting signals that reinforce the story (e.g. "this comes alongside X and Y")
- End with WHY NOW — what makes this the right moment to reach out

**Freshness-driven source priority:**
1. If the company has fresh (≤12 months) corporate events in google_news/nse, LEAD with those and use an industry trend as the "this comes alongside" reinforcement.
2. If company events are stale (older than 12 months) or the only flagging_event is from {flagging_cutoff_year - 1} or earlier, DO NOT open with that stale event. Instead, lead with the strongest macro industry trend from the INDUSTRY TRENDS block and explain why it creates an opening for this specific company (e.g. "The sector is seeing X right now — companies like {company_name} will feel the effect because…"). A stale one-line fact like "Series A in 2011" is NOT a valid "why now" hook.
3. If both fresh company events AND industry trends exist, synthesise them together — the paragraph should read like the company is living through the sector shift in real time.

Tone: confident, factual, ~80-130 words. Reads like a senior analyst explaining the situation in a single breath.

DO NOT use bullet points here. Write it as a flowing paragraph. DO NOT include source citations inline (those go in the Trigger Signals table below). DO NOT invent events — only synthesize what's actually in the source data, FLAGGING CONTEXT, or INDUSTRY TRENDS block.

If the source data has NO usable trigger events AND no FLAGGING CONTEXT, write: _"This company surfaced through industry-level discovery but has limited recent public news. Recommend on-call discovery to confirm fit."_ — and stop. Don't pad.

## Industry Trends
3-5 bullets summarising the macro trends from the INDUSTRY TRENDS block above that are most likely to affect this specific company. Format each bullet as:
- **Trend title** (severity) — 1 sentence explaining the trend, then 1 sentence connecting it to this company (why this company would feel it). Cite sample headline source if useful.

Ordering rule:
- If the company's most recent usable corporate event is older than {flagging_cutoff_year} or missing, the Industry Trends section becomes the PRIMARY pitch hook — write 4-5 bullets, each tying a trend to a plausible company consequence.
- If the company has fresh (≤12 months) corporate events AND industry trends are available, write 3 bullets that REINFORCE the company-level story (connect the dots between company news and sector trends).
- If the INDUSTRY TRENDS block is empty, OMIT this section entirely (do NOT invent trends).

Never fabricate trend titles — only use titles that literally appear in the INDUSTRY TRENDS block.

## Company Snapshot
2-3 sentence overview: what they do, scale (revenue/employees if available), HQ, founding year. Pull from yfinance/Wikipedia/Wikidata/Tofler. Cite sources inline like (yfinance).

**Operational Presence by Region** — immediately after the snapshot paragraph, add a bullet list under a bold "Operational Presence" sub-heading. Pull each line from the source fields listed; if a field is empty/missing, OMIT that line entirely. **Do NOT fabricate presence — every entry must trace to a source field.**
- **HQ:** from `company_site_extract.profile.headquarters`, Tofler registered address, yfinance `address`/`city`/`country`. One line: city, country.
- **Offices:** from `company_site_extract.profile.offices` (list) and `company_site_extract.profile.contact_address`. List each office verbatim, comma-separated.
- **Countries of Operation:** from `company_site_extract.profile.countries` — the full list of countries where they have physical presence.
- **Manufacturing / Ops Footprint:** from `company_site_extract.profile.manufacturing_locations`, if applicable.
- **Markets Served / Regions:** from `company_site_extract.profile.regions_served` and `company_site_extract.profile.key_markets` — geographic markets they SELL into (often broader than offices, e.g. "GCC", "APAC"). Comma-separated.
- **Subsidiaries / Parent:** from `company_site_extract.profile.subsidiaries` and `parent_company`. List subsidiaries comma-separated; if parent is set, add "Parent: X".
- **Distributors:** from `company_site_extract.profile.distributors`, if present.
- If NONE of these fields have data, skip the whole Operational Presence block — don't write "not available".

## Products & Services
List EVERY distinct product / service that literally appears in company_site_extract.profile.key_products, products_detail, or services_detail. Goal: a ground-truth catalog, not an LLM narration.

Format — ONE line per product, using this exact shape:
- **Product Name** — <one-sentence description pulled verbatim or near-verbatim from the source>. Customers: <target user if stated>. Monetization: <if stated>. Update: <launch/pivot mention from the last 12 months with source, if any>.

STRICT RULES:
- Pull the description FROM company_site_extract first (it's the richest, extracted directly from the company's own site). Only use yfinance businessSummary or news when site-extract is silent.
- Cover every entry in the source lists — do NOT merge, skip, or rename.
- If the source only has a name and no description, write: `- **Product Name** — (no description in source data)`. Do NOT fabricate a description.
- If Customers / Monetization / Update aren't signalled, OMIT those segments entirely (don't write "not available").
- Keep each line to a single line of markdown — no nested sub-bullets, no line breaks within an item.
- If the source data contains NO product or service information at all, OMIT this section entirely.

## Trigger Signals
A markdown table with columns: `Date | Signal | Source`

**HARD PRECONDITION: Every row in this table must come from a CORPORATE EVENT that LITERALLY APPEARS in either (a) the `google_news` / `nse` arrays of the source data above, OR (b) the FLAGGING CONTEXT block.** You may not invent dates, signals, or paraphrase sector-wide headlines as if they were about this company.

PROCESS — try these in order:

**Step A — Check google_news / nse / company's own press releases:**
- `company_site_extract.profile.press_releases` is a FIRST-CLASS source — company-issued announcements with dates. Treat each entry as a candidate Trigger Signal row. Date = press release date, Signal = title (+ ~10 words from summary/highlights), Source = "Company press release".
- `company_site_extract.profile.recent_developments` (intel block) also counts — use these when site press releases aren't found.
1. For each headline, read the title verbatim.
2. Does it CLEARLY name "{company_name}" as the subject (not as a substring of another word, not as a generic term, not as a list item among many companies)?
3. If yes → eligible row. Use the EXACT date from the source.

**Step B — If Step A finds < 2 rows, fall back to FLAGGING CONTEXT — but only if it's not ancient:**
- The FLAGGING CONTEXT block (if present above) tells you WHY the upstream pipeline flagged this company.
- **AGE CUTOFF:** If the flagging_event contains a year LESS THAN {flagging_cutoff_year} (e.g. "Series A in 2011", "founded 2007 IPO 2013"), that event is too old to use as a Trigger Signal row — it has zero relevance to a sales conversation happening today. DROP it. Do NOT add a row for it.
- If the flagging_event year is {flagging_cutoff_year} or newer (or no year is stated at all), add a row: Date = the event's year if present else "Earlier", Signal = the `flagging_event` text, Source = "Upstream discovery"
- Add additional rows for `flagging_signals` if present and similarly fresh.

**Step C — If Step A + Step B still yield < 2 rows, fall back to INDUSTRY TRENDS:**
- If the INDUSTRY TRENDS block is present above, add 1-2 rows sourced from those trends. Each row: Date = the trend's date_range end (or current year), Signal = the trend_title + ~10 words of why-it-matters, Source = "Industry trend"
- This ensures the salesperson always has *something* to pitch — a sector-level opening — even when company-specific news is stale.

**Step D — Only if Steps A, B, and C ALL yield nothing**, write this single line:
> _No corporate events found for {company_name}. Recommend on-call discovery._

ROW REQUIREMENTS:
- 3-6 rows max, sorted newest first
- The "Signal" column must be the actual event text (or a tight 1-line summary). Cite the source name.
- Format dates as YYYY-MM-DD if known, otherwise use the year, otherwise use "Earlier"
- **NEVER put a date earlier than {flagging_cutoff_year} in the Date column** — an old year signals "nothing is happening here" to the salesperson and defeats the purpose of this section.

DO NOT FABRICATE. DO NOT INVENT DATES. Google_news/NSE rows must be from the last 12 months. Flagging_context rows must be ≥ {flagging_cutoff_year}. Industry trend rows are allowed as fallback.

## Key Reasons
3-5 numbered bullets explaining WHY the user's company (see USER CONTEXT block) would target this account NOW — **every bullet MUST name a specific product from the user's catalog and the concrete mechanism that ties that product to a signal from the source data**.

HARD REQUIREMENTS:
- Each bullet names ONE product (from the USER CONTEXT catalog — do NOT invent product names) and ONE signal (a fact from google_news / nse / flagging_context / industry trends / company_site_extract)
- The bullet must explain the *mechanism*: "Signal X → creates need Y → Product Z solves Y because…"
- Focus on WHY NOW — a product fit that would have been true 3 years ago is not a valid reason
- If the USER CONTEXT block is empty or has no products, write 3-5 generic reasons instead and add a one-line note: "_Product-specific reasoning unavailable — user catalog not loaded._"
- Example format: "1. **Interactive Ads for their mobile gaming pivot** — Nazara's ₹500 Cr capital raise for AI Gaming and Acquisitions (Economic Times, {flagging_cutoff_year}) creates immediate demand for user-acquisition channels that convert within the ad itself. VMG's Interactive Ads let prospective players try the mechanic before installing, shortening CAC payback during this expansion window."

## Weakness Analysis — Why {company_name} Needs {user_label}
3-5 numbered bullets framed as: "{company_name} has a gap → the gap is evidenced by specific signals → a specific product from the user's catalog closes that gap".

HARD REQUIREMENTS:
- Each bullet must identify a CONCRETE WEAKNESS or GAP at {company_name} — e.g. a regulatory pressure they've been hit by, a product line they are pivoting away from, a market they're newly entering without local expertise, a leadership departure, a funding/revenue squeeze, a stale digital presence flagged by company_site_extract, a dependency on a channel that the industry trends show is declining.
- Each weakness MUST be backed by AT LEAST ONE literal signal from the source data. Richest sources to reach for (in order):
  1. `company_site_extract.profile.risks_challenges` and `opportunities` (intel block) — the crawler's pre-analysis; use these as direct evidence.
  2. `company_site_extract.profile.press_releases` — what they've been announcing (gaps become visible in what they DON'T announce).
  3. `company_site_extract.profile.competitors` — if they name competitors, frame the weakness as falling behind a named competitor.
  4. `google_news` / `nse` / `flagging_context` / `industry_trends` / yfinance businessSummary.
- Cite inline — e.g. "(company_site_extract.intel.risks_challenges)", "(Press release, 2026-02-14)", "(Industry trend: Real-Money Gaming Ban)".
- Each bullet MUST name the specific user product from the USER CONTEXT catalog that addresses that weakness — and explain the mechanism in one sentence.
- Do NOT invent weaknesses that aren't supported by a signal. If you cannot find evidence for a weakness, drop the bullet. It's better to return 2 strong bullets than 5 weak ones.
- If the USER CONTEXT block is empty, OMIT this entire section (do not write "not available" — just don't include the heading).
- Example bullet: "1. **Regulatory squeeze on real-money gaming is collapsing a revenue line** — India's recent ban on real-money gaming has forced a pivot to casual titles (google_news: 'Real-money gaming ban impacts Nazara revenue', 2026-01-20). This opens a user-acquisition gap for the new casual portfolio — **VMG's Interactive Ads** let Nazara market unfamiliar casual games with try-before-install previews, accelerating time-to-scale on the replacement catalog."

## What We Can Pitch
Two sub-sections:

### Lead Angle
Single 2-sentence outreach hook that quotes a specific recent event from the data and proposes a concrete next step.

### Per-Persona Pitch
A markdown table with columns: `Buyer | Concern | Pitch Angle`
- One row per executive named in the source data (yfinance officers, Tofler directors)
- "Concern" = what THIS specific person is likely worried about based on their role + company signals
- "Pitch Angle" = how to position your offering to address that concern
- Maximum 6 rows

### Avoid
Bulleted list of 2-3 things NOT to lead with for this account (based on signals — e.g. "long PoC cycles" if they just had stock volatility).

## Additional Information
DYNAMIC SECTION — only include this section if the source data contains specific structured facts that don't fit the sections above. Include only the items that are actually present in the data; OMIT this section entirely if there's nothing to put here.

Look for and include any of the following if found anywhere in the source data (Tofler, company_site_extract.profile, yfinance, wikidata, marketplace_data):
- **CIN** (Corporate Identification Number)
- **GSTIN** (GST Identification Number)
- **PAN**
- **Authorized capital** / **Paid-up capital**
- **Registered address** (if different from headquarters above)
- **ISO / BIS / FDA / GMP certifications** (with version e.g. "ISO 9001:2015")
- **Awards / recognition** with the year
- **Patents filed**
- **Subsidiaries** / **Parent company**
- **Stock ticker symbols** with exchange
- **Year founded** (if not already in snapshot)
- **Listed exchanges**
- **Trade licenses** / **regulatory approvals**
- **HSN codes** for product categories
- **Languages of operation** / **countries served**
- Anything else structured and verifiable that might matter to a B2B salesperson

Format as a bullet list: `**Field name:** value (source)`. Only include fields that are LITERALLY present in the source data — never guess or invent. If there's nothing extra to add, OMIT this section entirely (do not write "no additional information available").

## Sources
Bulleted list of source names actually used, with specifics where useful:
- yfinance (financials, officers)
- Google News - [outlet] [YYYY-MM-DD] (specific article subject)
- NSE [YYYY-MM-DD] (filing subject)
- Tofler (CIN, directors)
- etc.

CRITICAL RULES:
1. ONLY state facts present in the source data. If something isn't there, omit it — do NOT invent.
2. Cite sources inline for every specific number, date, or named fact.
3. Only include events from the last 12 months in Trigger Signals.
4. Be SPECIFIC. Generic sales advice is useless. Every sentence must reference an actual signal from the data.
5. If source data is sparse for a section, write "Limited public data available — recommend on-the-call discovery." rather than padding with generic content.
6. Keep total length to ~600 words. The salesperson has 60 seconds.
7. End with a "_Last verified: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}_" line.
8. **CONSISTENCY**: If two sources give conflicting numbers for the same fact (e.g. employees, revenue, founding year), pick the value from the MOST AUTHORITATIVE source in this priority order: Tofler/screener > yfinance > company_site_extract > marketplace_data > news headlines. Do NOT use both. NEVER let two different employee counts or two different founding years appear in the same report.
9. **NAME COLLISION CHECK**: If "{company_name}" is also a common English term or industry term (e.g. "Micro Plastics" / "microplastics", "Bird" / the animal, "Apple" / the fruit), be EXTRA strict — only include facts that clearly refer to the corporate entity, not the common term.
10. **NO VENDOR NAMES**: Never mention AI providers, model names, or crawling tools in the output. Forbidden terms: GPT, OpenAI, Claude, Anthropic, Gemini, ChatGPT, ScrapeGraph, LLM, language model. If you need to reference a source, use the source label from SOURCE DATA above (e.g. "company website", "news"), never the underlying tool.
"""

    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=2000,
        )
        # Cost tracking — deep-research markdown synthesis
        try:
            from backend.cost.meter import record, estimate_llm_cost_inr
            tin = resp.usage.prompt_tokens if resp.usage else 0
            tout = resp.usage.completion_tokens if resp.usage else 0
            record(source="openai", operation="deep_research_synthesis",
                   cost_inr=estimate_llm_cost_inr(model, tin, tout),
                   tokens_in=tin, tokens_out=tout, company_name=company_name)
        except Exception:
            pass
        markdown = resp.choices[0].message.content or ""
        corrections: list[str] = []  # validator disabled — Leadership/Financial sections removed

        # Extract the "Why This Company Is On Your Radar" paragraph as a separate
        # field so the frontend modal can render it as a rich banner above the report.
        why_flagged_explanation = ""
        m = re.search(
            r"##\s+Why This Company Is On Your Radar\s*\n+(.*?)(?=\n##\s|\Z)",
            markdown,
            re.DOTALL | re.IGNORECASE,
        )
        if m:
            why_flagged_explanation = m.group(1).strip()
            # Strip surrounding markdown italic markers / quote markers
            why_flagged_explanation = why_flagged_explanation.lstrip("_>").rstrip("_").strip()

        # Extract URLs from the gathered data for the modal sources list
        url_pattern = re.compile(r"https?://[^\s)\]'\"]+")
        urls = list(dict.fromkeys(url_pattern.findall(data_block)))

        return {
            "report_markdown": markdown,
            "why_flagged_explanation": why_flagged_explanation,
            "sources": urls,
            "auto_corrections": corrections,
        }
    except Exception:
        logger.exception("LLM synthesis failed")
        return {"report_markdown": "Report generation failed — please try again.", "sources": []}


# ─── Top-level entry ────────────────────────────────────────────────────────

async def run_free_deep_research(
    company_name: str,
    target_industry: str = "",
    ticker: str = "",
    anchors: dict | None = None,
    user_company_name: str = "",
    user_products: list[dict] | None = None,
) -> dict:
    """Top-level: gather all sources in parallel + LLM synthesis.

    anchors: optional disambiguation facts from upstream discovery
        (country, industry, ceo_hint, founded_year, headquarters_hint)
        Critical for short/ambiguous names like 'Mitra' that collide with
        government schemes, foreign companies, or unrelated entities.

    Returns a dict matching the shape expected by the frontend modal.
    """
    from backend.config import get_settings
    settings = get_settings()
    start = time.time()

    sources, discovered_ticker = await gather_all_sources(company_name, target_industry, ticker, anchors)
    gather_time = time.time() - start

    # Fetch macro industry trends so the synthesizer has a sector-level fallback
    # when company-specific news is sparse or stale. Cached for 2 days per industry
    # so repeat calls within the same session are ~free.
    industry_trends: list[dict] = []
    try:
        yf_src = sources.get("yfinance") or {}
        resolved_industry = (
            target_industry
            or (yf_src.get("industry") if isinstance(yf_src, dict) else "")
            or (yf_src.get("sector") if isinstance(yf_src, dict) else "")
            or ""
        )
        resolved_industry = (resolved_industry or "").strip()
        if resolved_industry and settings.openai_api_key:
            from backend.trends.industry_trend_synthesizer import get_industry_trends
            industry_trends = await asyncio.to_thread(
                get_industry_trends, resolved_industry, "", company_name
            )
    except Exception as exc:
        logger.warning("Industry trend fetch failed for %s: %s", company_name, exc)
        industry_trends = []

    synthesis: dict = {"report_markdown": "", "sources": []}
    if settings.openai_api_key:
        # Pass anchors so the synthesizer can surface the flagging context as a
        # fallback Trigger Signal when no recent news exists. industry_trends gives
        # it a sector-level fallback when the company itself is quiet.
        def _synth():
            return synthesize_with_llm(
                company_name, target_industry, sources, settings.openai_api_key,
                anchors=anchors,
                industry_trends=industry_trends,
                user_company_name=user_company_name,
                user_products=user_products,
            )
        synthesis = await asyncio.to_thread(_synth)

    return {
        "company_name": company_name,
        "target_industry": target_industry,
        "ticker": discovered_ticker or ticker,
        "report_markdown": synthesis.get("report_markdown", ""),
        "why_flagged_explanation": synthesis.get("why_flagged_explanation", ""),
        "sources": synthesis.get("sources", []),
        "gather_time_sec": round(gather_time, 1),
        "total_time_sec": round(time.time() - start, 1),
        "sources_gathered": [k for k, v in sources.items() if v and not (isinstance(v, dict) and v.get("error"))],
        "sources_data": sources,
        "industry_trends": industry_trends,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cached": False,
    }
