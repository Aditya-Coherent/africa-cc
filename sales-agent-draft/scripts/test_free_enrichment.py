"""Test script: enrich a company using ONLY free sources.

Tier 1 (known/listed companies):
  1. Wikipedia API           — overview, history, sections
  2. Wikidata SPARQL         — structured: CEO, founder, HQ, employees, ticker, parent
  3. Google News RSS         — recent news with proper dates
  4. yfinance                — global financial data (revenue, profit, EPS, market cap)
  5. Screener.in             — Indian listed financials (10-yr history)
  6. NSE corporate filings   — real-time announcements (Indian listed)

Tier 2 (small/unknown company fallbacks):
  7. DDG text search         — finds website, marketplaces, profiles
  8. Company website scrape  — about/company info pages via Newspaper4k/Trafilatura
  9. Marketplace profiles    — IndiaMart / TradeIndia / Tracxn extracted text

Usage:
  python scripts/test_free_enrichment.py "Supreme Industries" --ticker SUPREMEIND
  python scripts/test_free_enrichment.py "Pavan Nutra"
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_plus

import requests
import feedparser
import wikipediaapi


# Tame Windows console encoding
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


# ─── Helpers ────────────────────────────────────────────────────────────────

def section(title: str) -> None:
    print(f"\n{'─' * 78}")
    print(f"  {title}")
    print(f"{'─' * 78}")


def kv(key: str, val) -> None:
    if val in (None, "", [], {}):
        return
    if isinstance(val, list):
        if len(val) == 1:
            print(f"  {key:22s} {val[0]}")
        else:
            print(f"  {key:22s}")
            for v in val:
                print(f"    - {v}")
    elif isinstance(val, dict):
        print(f"  {key:22s} {json.dumps(val, ensure_ascii=False)[:200]}")
    else:
        s = str(val)
        if len(s) > 200:
            s = s[:197] + "..."
        print(f"  {key:22s} {s}")


# ─── 1. Wikipedia ───────────────────────────────────────────────────────────

def fetch_wikipedia(company_name: str) -> dict:
    wiki = wikipediaapi.Wikipedia(
        user_agent="FreeEnrichmentTest/1.0 (research@example.com)",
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
    return {}


# ─── 2. Wikidata SPARQL ─────────────────────────────────────────────────────

def fetch_wikidata(company_name: str) -> dict:
    """Query Wikidata for structured company facts."""
    sparql = f"""
    SELECT DISTINCT ?company ?companyLabel
                    ?inception ?hq ?hqLabel ?employees
                    ?ceo ?ceoLabel ?founder ?founderLabel
                    ?industry ?industryLabel ?ticker ?parent ?parentLabel
                    ?website ?revenue ?countryLabel
    WHERE {{
      ?company rdfs:label "{company_name}"@en.
      ?company wdt:P31/wdt:P279* wd:Q4830453 .   # instance of: business
      OPTIONAL {{ ?company wdt:P571 ?inception. }}        # founding date
      OPTIONAL {{ ?company wdt:P159 ?hq. }}                # HQ
      OPTIONAL {{ ?company wdt:P1128 ?employees. }}        # employee count
      OPTIONAL {{ ?company wdt:P169 ?ceo. }}               # CEO
      OPTIONAL {{ ?company wdt:P112 ?founder. }}           # founder
      OPTIONAL {{ ?company wdt:P452 ?industry. }}          # industry
      OPTIONAL {{ ?company wdt:P249 ?ticker. }}            # ticker symbol
      OPTIONAL {{ ?company wdt:P749 ?parent. }}            # parent org
      OPTIONAL {{ ?company wdt:P856 ?website. }}           # website
      OPTIONAL {{ ?company wdt:P2139 ?revenue. }}          # revenue
      OPTIONAL {{ ?company wdt:P17 ?country. }}            # country
      SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
    }}
    LIMIT 5
    """
    try:
        r = requests.get(
            "https://query.wikidata.org/sparql",
            params={"query": sparql, "format": "json"},
            headers={"User-Agent": "FreeEnrichmentTest/1.0", "Accept": "application/sparql-results+json"},
            timeout=15,
        )
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}"}
        data = r.json()
        bindings = data.get("results", {}).get("bindings", [])
        if not bindings:
            return {}
        # Take the first match and merge multi-valued fields
        out: dict = {}
        for b in bindings:
            for k, v in b.items():
                val = v.get("value", "")
                if k.endswith("Label") or k in ("inception", "employees", "ticker", "website", "revenue"):
                    if k not in out:
                        out[k] = val
                    elif val and val not in (out[k] if isinstance(out[k], list) else [out[k]]):
                        if isinstance(out[k], list):
                            out[k].append(val)
                        else:
                            out[k] = [out[k], val]
        return out
    except Exception as e:
        return {"error": str(e)}


# ─── 3. Google News RSS (last 90 days) ──────────────────────────────────────

def fetch_google_news(company_name: str, days: int = 90, max_items: int = 20) -> list[dict]:
    queries = [
        company_name,
        f"{company_name} results",
        f"{company_name} CEO",
        f"{company_name} expansion",
    ]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    all_items: list[dict] = []
    seen = set()
    for q in queries:
        url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:30]:
                title = entry.get("title", "")
                if not title or title in seen:
                    continue
                # Parse pub date
                pub = entry.get("published_parsed")
                pub_dt = datetime(*pub[:6], tzinfo=timezone.utc) if pub else None
                if pub_dt and pub_dt < cutoff:
                    continue
                seen.add(title)
                all_items.append({
                    "title": title,
                    "date": pub_dt.strftime("%Y-%m-%d") if pub_dt else "",
                    "source": entry.get("source", {}).get("title", ""),
                    "link": entry.get("link", ""),
                })
        except Exception as e:
            print(f"  [!] Google News query failed: {e}")
    # Sort newest first
    all_items.sort(key=lambda x: x["date"], reverse=True)
    return all_items[:max_items]


# ─── 4. yfinance (global financials) ────────────────────────────────────────

def fetch_yfinance(ticker: str) -> dict:
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.info or {}
        return {
            "longName": info.get("longName", ""),
            "sector": info.get("sector", ""),
            "industry": info.get("industry", ""),
            "country": info.get("country", ""),
            "city": info.get("city", ""),
            "address": info.get("address1", ""),
            "website": info.get("website", ""),
            "fullTimeEmployees": info.get("fullTimeEmployees", ""),
            "marketCap": info.get("marketCap", ""),
            "totalRevenue": info.get("totalRevenue", ""),
            "grossProfits": info.get("grossProfits", ""),
            "ebitda": info.get("ebitda", ""),
            "trailingEps": info.get("trailingEps", ""),
            "trailingPE": info.get("trailingPE", ""),
            "dividendYield": info.get("dividendYield", ""),
            "currency": info.get("currency", ""),
            "businessSummary": (info.get("longBusinessSummary", "") or "")[:600],
            "officers_count": len(info.get("companyOfficers", []) or []),
            "officers": [
                {"name": o.get("name", ""), "title": o.get("title", ""), "age": o.get("age", "")}
                for o in (info.get("companyOfficers", []) or [])[:8]
            ],
        }
    except Exception as e:
        return {"error": str(e)}


# ─── 5. Screener.in (Indian listed) ─────────────────────────────────────────

def fetch_screener(ticker: str) -> dict:
    """Fetch from screener.in. They serve HTML, not JSON, so we parse the HTML."""
    try:
        url = f"https://www.screener.in/company/{ticker}/consolidated/"
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        if r.status_code != 200:
            return {"error": f"HTTP {r.status_code}"}
        html = r.text
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, "html.parser")

        # Top ratios block
        ratios = {}
        for li in soup.select("ul#top-ratios li"):
            label = li.select_one(".name")
            value = li.select_one(".number")
            if label and value:
                ratios[label.get_text(strip=True)] = value.get_text(strip=True)

        # About section
        about = ""
        about_el = soup.select_one(".company-info .sub p, .about p")
        if about_el:
            about = about_el.get_text(strip=True)[:600]

        # Latest quarterly numbers (revenue, profit) from the quarterly results table
        quarterly = []
        table = soup.find("section", id="quarters")
        if table:
            t = table.find("table")
            if t:
                rows = t.find_all("tr")
                if rows:
                    headers = [th.get_text(strip=True) for th in rows[0].find_all("th")]
                    for row in rows[1:6]:  # first 5 metrics
                        cells = row.find_all("td")
                        if cells:
                            label = cells[0].get_text(strip=True)
                            vals = [c.get_text(strip=True) for c in cells[1:]]
                            quarterly.append({"metric": label, "headers": headers[1:], "values": vals})

        return {
            "url": url,
            "top_ratios": ratios,
            "about": about,
            "quarterly_results": quarterly[:5],
        }
    except Exception as e:
        return {"error": str(e)}


# ─── 6. NSE corporate announcements ─────────────────────────────────────────

def fetch_nse_announcements(ticker: str, days: int = 90) -> list[dict]:
    """NSE serves JSON but blocks generic User-Agents — needs a session with cookies."""
    try:
        from datetime import datetime as dt
        sess = requests.Session()
        sess.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": f"https://www.nseindia.com/get-quotes/equity?symbol={ticker}",
        })
        # Warm up cookies by hitting the home page
        sess.get("https://www.nseindia.com/", timeout=10)
        sess.get(f"https://www.nseindia.com/get-quotes/equity?symbol={ticker}", timeout=10)

        from_date = (dt.now() - timedelta(days=days)).strftime("%d-%m-%Y")
        to_date = dt.now().strftime("%d-%m-%Y")
        url = (f"https://www.nseindia.com/api/corporate-announcements"
               f"?index=equities&symbol={ticker}&from_date={from_date}&to_date={to_date}")
        r = sess.get(url, timeout=15)
        if r.status_code != 200:
            return [{"error": f"HTTP {r.status_code}"}]
        data = r.json()
        items = data if isinstance(data, list) else data.get("data", [])
        return [{
            "subject": a.get("desc") or a.get("subject", ""),
            "date": a.get("an_dt") or a.get("attchmntFile", ""),
            "category": a.get("smIndustry") or a.get("category", ""),
            "url": a.get("attchmntFile", ""),
        } for a in items[:20]]
    except Exception as e:
        return [{"error": str(e)}]


# ─── 7. DDG text search (small company fallback) ───────────────────────────

def fetch_ddg_search(company_name: str) -> dict:
    """For small companies — find their website, marketplaces, and profile pages."""
    try:
        from ddgs import DDGS
        with DDGS() as ddgs:
            results = list(ddgs.text(f"{company_name} company India", max_results=10))
        out: dict = {"raw_results": [], "official_website": "", "marketplace_urls": [], "profile_urls": []}
        marketplaces = ["indiamart.com", "tradeindia.com", "tracxn.com", "tofler.in",
                        "thecompanycheck.com", "zaubacorp.com", "linkedin.com/company"]
        for r in results:
            href = r.get("href", "")
            title = r.get("title", "")
            body = r.get("body", "")
            out["raw_results"].append({"title": title, "url": href, "snippet": body[:300]})
            host = href.lower()
            # Detect official website (no marketplace, mentions company name in domain)
            slug = company_name.lower().replace(" ", "")
            if not out["official_website"] and slug in host.replace(".", "") and not any(m in host for m in marketplaces):
                out["official_website"] = href
            # Marketplace listings
            for m in marketplaces:
                if m in host:
                    out["marketplace_urls"].append({"site": m, "url": href, "title": title})
                    break
        return out
    except Exception as e:
        return {"error": str(e)}


# ─── 8. Website + marketplace scraper ───────────────────────────────────────

def scrape_url(url: str) -> dict:
    """Try Newspaper4k first, fallback to Trafilatura. Returns title + text."""
    try:
        from newspaper import Article
        a = Article(url)
        a.download()
        a.parse()
        if a.text and len(a.text) > 100:
            return {"title": a.title or "", "text": a.text[:2500], "source": "newspaper4k"}
    except Exception:
        pass
    try:
        import trafilatura
        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            text = trafilatura.extract(downloaded, include_comments=False, include_tables=True)
            if text and len(text) > 100:
                return {"title": "", "text": text[:2500], "source": "trafilatura"}
    except Exception:
        pass
    return {}


def scrape_about_pages(official_url: str) -> list[dict]:
    """Try to scrape /about, /company, /company-information from the official site."""
    if not official_url:
        return []
    from urllib.parse import urlparse
    p = urlparse(official_url)
    base = f"{p.scheme}://{p.netloc}"
    candidates = [
        official_url,
        f"{base}/about",
        f"{base}/about-us",
        f"{base}/company",
        f"{base}/company-information.html",
        f"{base}/about.html",
        f"{base}/our-company",
    ]
    out = []
    seen_text = set()
    for url in candidates[:6]:
        result = scrape_url(url)
        if result and result.get("text"):
            sig = result["text"][:200]
            if sig not in seen_text:
                seen_text.add(sig)
                result["url"] = url
                out.append(result)
    return out


# ─── Main ───────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("company", help="Company name (e.g. 'Supreme Industries')")
    parser.add_argument("--ticker", default="", help="Stock ticker symbol (e.g. SUPREMEIND for NSE, SUPREMEIND.NS for yfinance)")
    parser.add_argument("--no-news", action="store_true", help="Skip news fetching")
    args = parser.parse_args()

    company = args.company
    ticker = args.ticker
    yf_ticker = ticker if "." in ticker else (f"{ticker}.NS" if ticker else "")

    print(f"\n{'═' * 78}")
    print(f"  FREE ENRICHMENT TEST: {company.upper()}")
    print(f"  ticker: {ticker or '(not provided)'}    yfinance: {yf_ticker or '(skipped)'}")
    print(f"  generated: {datetime.now().isoformat(timespec='seconds')}")
    print(f"{'═' * 78}")

    full_report: dict = {"company": company, "ticker": ticker, "generated_at": datetime.now().isoformat()}

    # 1. Wikipedia
    section("[1/6] WIKIPEDIA")
    wiki = fetch_wikipedia(company)
    full_report["wikipedia"] = wiki
    if wiki:
        kv("Title", wiki.get("title"))
        kv("URL", wiki.get("url"))
        kv("Summary", wiki.get("summary"))
        kv("Sections", wiki.get("section_titles"))
    else:
        print("  Not found.")

    # 2. Wikidata
    section("[2/6] WIKIDATA (structured facts)")
    wd = fetch_wikidata(company)
    full_report["wikidata"] = wd
    if wd and "error" not in wd:
        for k in ["companyLabel", "inception", "hqLabel", "countryLabel", "industryLabel",
                  "employees", "ceoLabel", "founderLabel", "parentLabel", "ticker", "website", "revenue"]:
            kv(k, wd.get(k))
    elif "error" in wd:
        print(f"  Error: {wd['error']}")
    else:
        print("  No structured data found.")

    # 3. Google News
    section("[3/6] GOOGLE NEWS RSS (last 90 days)")
    if args.no_news:
        print("  skipped")
        news = []
    else:
        news = fetch_google_news(company, days=90, max_items=15)
        full_report["news"] = news
        if news:
            print(f"  Found {len(news)} articles in last 90 days:\n")
            for n in news[:15]:
                date = n["date"] or "no-date"
                src = n["source"][:30] if n["source"] else "?"
                print(f"  [{date}] [{src:30s}] {n['title'][:90]}")
        else:
            print("  No news found.")

    # 4. yfinance
    section("[4/6] YFINANCE (global financial data)")
    if yf_ticker:
        yf_data = fetch_yfinance(yf_ticker)
        full_report["yfinance"] = yf_data
        if yf_data and "error" not in yf_data:
            for k in ["longName", "sector", "industry", "country", "city", "website",
                      "fullTimeEmployees", "marketCap", "totalRevenue", "grossProfits",
                      "ebitda", "trailingEps", "trailingPE", "currency"]:
                kv(k, yf_data.get(k))
            if yf_data.get("businessSummary"):
                kv("businessSummary", yf_data["businessSummary"])
            if yf_data.get("officers"):
                print(f"  {'officers':22s}")
                for o in yf_data["officers"]:
                    age_str = f" (age {o['age']})" if o.get("age") else ""
                    print(f"    - {o['name']:30s} {o['title']}{age_str}")
        elif "error" in yf_data:
            print(f"  Error: {yf_data['error']}")
    else:
        print("  No ticker provided — skipped.")

    # 5. Screener.in
    section("[5/6] SCREENER.IN (Indian listed)")
    if ticker and not ticker.endswith(".NS") and not ticker.endswith(".BO"):
        scr = fetch_screener(ticker)
        full_report["screener"] = scr
        if scr and "error" not in scr:
            kv("URL", scr.get("url"))
            if scr.get("about"):
                kv("about", scr["about"])
            if scr.get("top_ratios"):
                print(f"  {'top_ratios':22s}")
                for k, v in scr["top_ratios"].items():
                    print(f"    {k:30s} {v}")
            if scr.get("quarterly_results"):
                print(f"  {'quarterly_results':22s}")
                for q in scr["quarterly_results"]:
                    print(f"    {q['metric']}: {' | '.join(q['values'][:6])}")
        elif "error" in scr:
            print(f"  Error: {scr['error']}")
    else:
        print("  Need plain ticker (e.g. SUPREMEIND) — skipped.")

    # 6. NSE announcements
    section("[6/9] NSE CORPORATE ANNOUNCEMENTS (last 90 days)")
    if ticker and not ticker.endswith(".NS") and not ticker.endswith(".BO"):
        nse = fetch_nse_announcements(ticker, days=90)
        full_report["nse_announcements"] = nse
        if nse and isinstance(nse, list) and "error" not in (nse[0] if nse else {}):
            print(f"  Found {len(nse)} announcements:\n")
            for a in nse[:15]:
                date = (a.get("date") or "")[:10]
                subj = (a.get("subject") or "")[:90]
                print(f"  [{date}] {subj}")
        else:
            print(f"  Error or empty: {nse[0] if nse else 'no data'}")
    else:
        print("  Need plain ticker — skipped.")

    # ─── Tier 2: small/unknown company fallbacks ───────────────────────────
    # Trigger fallbacks if Tier 1 sources returned little
    tier1_thin = (
        not wiki and (not wd or "error" in wd)
        and (not news or len(news) < 3)
    )

    # 7. DDG general search
    section("[7/9] DDG TEXT SEARCH (small company fallback)")
    if tier1_thin or args.ticker == "":
        ddg = fetch_ddg_search(company)
        full_report["ddg_search"] = ddg
        if ddg and "error" not in ddg:
            kv("Official website", ddg.get("official_website"))
            if ddg.get("marketplace_urls"):
                print(f"  {'Marketplace listings':22s}")
                for m in ddg["marketplace_urls"][:6]:
                    print(f"    [{m['site']:25s}] {m['title'][:60]}")
                    print(f"      {m['url']}")
            if ddg.get("raw_results"):
                print(f"  {'Top results':22s}")
                for r in ddg["raw_results"][:5]:
                    print(f"    > {r['title'][:80]}")
                    print(f"      {r['snippet'][:140]}")
        elif ddg.get("error"):
            print(f"  Error: {ddg['error']}")
    else:
        print("  Tier 1 had enough data — skipped.")
        ddg = full_report.get("ddg_search", {})

    # 8. Scrape company website /about pages
    section("[8/9] OFFICIAL WEBSITE SCRAPE (about/company pages)")
    official = (ddg or {}).get("official_website", "") if isinstance(ddg, dict) else ""
    if official:
        about_pages = scrape_about_pages(official)
        full_report["website_about"] = about_pages
        if about_pages:
            print(f"  Scraped {len(about_pages)} pages from {official}\n")
            for p in about_pages[:3]:
                print(f"  > {p.get('url', '')}  [{p.get('source', '')}]")
                if p.get("title"):
                    print(f"    title: {p['title'][:80]}")
                print(f"    text:  {p['text'][:300].strip()}")
                print()
        else:
            print("  No about/company pages found or scrapeable.")
    else:
        print("  No official website discovered — skipped.")

    # 9. Scrape marketplace profiles (Tracxn, IndiaMart, etc.)
    section("[9/9] MARKETPLACE PROFILE SCRAPE")
    marketplaces = (ddg or {}).get("marketplace_urls", []) if isinstance(ddg, dict) else []
    if marketplaces:
        marketplace_data = []
        for m in marketplaces[:3]:
            print(f"  Scraping {m['site']}: {m['url'][:70]}...")
            result = scrape_url(m["url"])
            if result and result.get("text"):
                result["site"] = m["site"]
                result["url"] = m["url"]
                marketplace_data.append(result)
                print(f"    [{result.get('source', '')}] {result['text'][:300].strip()}")
                print()
        full_report["marketplace_data"] = marketplace_data
        if not marketplace_data:
            print("  No marketplace pages were scrapeable.")
    else:
        print("  No marketplace listings found — skipped.")

    # Save full JSON report
    out_file = f"{company.lower().replace(' ', '_')}_free_enrichment.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2, ensure_ascii=False, default=str)
    print(f"\n{'═' * 78}")
    print(f"  Full JSON report saved → {out_file}")
    print(f"{'═' * 78}\n")


if __name__ == "__main__":
    main()
