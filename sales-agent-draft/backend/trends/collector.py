"""Article collection — RSS feeds + news APIs + PostgreSQL storage.

All logic inlined: no imports from legacy scripts.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import socket
import time

logger = logging.getLogger(__name__)
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from typing import Callable, Optional

import feedparser
import requests

from backend.config import (
    get_settings,
    get_region_all_keywords as get_all_keywords,
    get_region_rss_feeds as get_rss_feeds,
    get_region_google_news_feeds as get_google_news_feeds,
    get_active_country_name,
    get_active_country_code,
)
from backend.enrichment.common import log, get_connection


# ---------------------------------------------------------------------------
# Storage helpers (PostgreSQL)
# ---------------------------------------------------------------------------

def _fingerprint(title: str, url: str | None) -> str:
    """SHA-256 fingerprint for deduplication."""
    norm_title = " ".join(title.lower().split())
    return hashlib.sha256(f"{norm_title}|{url or ''}".encode()).hexdigest()


def init_db(db_path: str) -> None:
    """Create the articles table and indexes if they don't exist (PostgreSQL)."""
    conn = get_connection(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id SERIAL PRIMARY KEY,
            title TEXT NOT NULL,
            url TEXT,
            source VARCHAR(100),
            feed_name VARCHAR(200),
            published_at VARCHAR(50),
            collected_at VARCHAR(50) NOT NULL,
            summary TEXT,
            content TEXT,
            categories TEXT DEFAULT '[]',
            matched_keywords TEXT DEFAULT '[]',
            fingerprint VARCHAR(64) UNIQUE NOT NULL,
            cluster_id INTEGER,
            cluster_label TEXT,
            topic_distribution TEXT,
            trend_macro TEXT,
            trend_micro TEXT,
            scrape_failed INTEGER DEFAULT 0,
            geo_score INTEGER DEFAULT 0
        )
    """)
    # Safe migration for existing tables without geo_score
    try:
        conn.execute("ALTER TABLE articles ADD COLUMN IF NOT EXISTS geo_score INTEGER DEFAULT 0")
        conn.commit()
    except Exception:
        pass
    conn.execute("CREATE INDEX IF NOT EXISTS idx_fingerprint ON articles(fingerprint)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_source ON articles(source)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_published ON articles(published_at)")
    conn.commit()
    conn.close()


def save_article(
    db_path: str,
    title: str,
    url: str | None,
    source: str,
    feed_name: str,
    published_at: str | None,
    summary: str | None,
    content: str | None,
    categories: list[str] | None,
    matched_keywords: list[str] | None = None,
    conn=None,
    geo_score: int = 0,
) -> bool:
    """Insert an article. Returns True if inserted, False on duplicate.

    Pass an open *conn* to avoid per-article connection overhead.
    geo_score: 2=region-local, 1=non-local/foreign, 0=neutral. Used to
    prioritise local articles first when feeding into embedding+clustering.
    """
    fp = _fingerprint(title, url)
    own_conn = conn is None
    if own_conn:
        conn = get_connection(db_path)
    try:
        cur = conn.execute(
            """INSERT INTO articles
               (title, url, source, feed_name, published_at, collected_at,
                summary, content, categories, matched_keywords, fingerprint, geo_score)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (fingerprint) DO NOTHING""",
            (
                title, url, source, feed_name, published_at,
                datetime.now(timezone.utc).isoformat(),
                summary, content,
                json.dumps(categories or []),
                json.dumps(matched_keywords or []),
                fp,
                geo_score,
            ),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        conn.rollback()
        return False
    finally:
        if own_conn:
            conn.close()


def get_article_count(
    db_path: str,
    cutoff: datetime | None = None,
    conn=None,
) -> int:
    own_conn = conn is None
    if own_conn:
        conn = get_connection(db_path)
    if cutoff:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM articles WHERE published_at >= %s",
            (cutoff.isoformat(),),
        ).fetchone()
    else:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM articles").fetchone()
    if own_conn:
        conn.close()
    return row["cnt"]


def purge_old_articles(db_path: str, cutoff: datetime) -> int:
    """Delete articles older than cutoff. Returns count deleted."""
    conn = get_connection(db_path)
    try:
        cur = conn.execute(
            "DELETE FROM articles WHERE published_at IS NOT NULL AND published_at < %s",
            (cutoff.isoformat(),),
        )
        count = cur.rowcount
        conn.commit()
        return count
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_COMPILED_KW_PATTERNS: dict[str, re.Pattern] = {}


def _ensure_compiled(all_keywords: set[str]) -> dict[str, re.Pattern]:
    """Pre-compile keyword regexes once, reuse across all articles."""
    if not _COMPILED_KW_PATTERNS:
        for kw in all_keywords:
            _COMPILED_KW_PATTERNS[kw] = re.compile(
                r'\b' + re.escape(kw) + r'\b', re.IGNORECASE
            )
    return _COMPILED_KW_PATTERNS


def _match_keywords(text: str, all_keywords: set[str]) -> list[str]:
    """Return keywords found in text (pre-compiled word-boundary match)."""
    patterns = _ensure_compiled(all_keywords)
    text_lower = text.lower()
    return [kw for kw, pat in patterns.items() if pat.search(text_lower)]


# ---------------------------------------------------------------------------
# RSS collection (inlined from legacy rss_collector.py)
# ---------------------------------------------------------------------------

def _parse_date(entry: object) -> datetime | None:
    """Extract a timezone-aware datetime from a feedparser entry."""
    for attr in ("published", "updated", "created"):
        raw = getattr(entry, attr, None)
        if not raw:
            continue
        try:
            dt = parsedate_to_datetime(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            pass
        struct = getattr(entry, f"{attr}_parsed", None)
        if struct:
            try:
                return datetime(*struct[:6], tzinfo=timezone.utc)
            except Exception:
                pass
    return None


def _is_within_window(entry: object, cutoff: datetime) -> tuple[bool, str | None]:
    """Check if entry is within the lookback window."""
    dt = _parse_date(entry)
    if dt is None:
        return True, None  # keep articles with no date
    return dt >= cutoff, dt.isoformat()


def _parse_summary(entry: object) -> str | None:
    summary = getattr(entry, "summary", None)
    return summary[:2000] if summary else None


def _parse_categories(entry: object) -> list[str]:
    tags = getattr(entry, "tags", [])
    return [t.get("term", "") for t in tags if t.get("term")]


_SOURCE_PREFIX_MAP: dict[str, str] = {
    "ET": "Economic Times",
    "Mint": "Livemint",
    "BS": "Business Standard",
    "MC": "Moneycontrol",
    "NDTV": "NDTV Profit",
    "FE": "Financial Express",
    "BT": "Business Today",
    "TH BL": "The Hindu Business Line",
    "Firstpost": "Firstpost",
    "ToI": "Times of India",
    "Google": "Google News",
    "GN:": "Google News",
}


def _source_from_feed_name(feed_name: str) -> str:
    for prefix, source in _SOURCE_PREFIX_MAP.items():
        if feed_name.startswith(prefix):
            return source
    return feed_name


_stats_lock = __import__("threading").Lock()


def _fetch_feed(
    db_path: str,
    feed_name: str,
    url: str,
    cutoff: datetime,
    all_keywords: set[str],
    stats: dict,
    require_keyword: bool = True,
) -> None:
    """Fetch a single RSS feed and save matching articles (thread-safe)."""
    try:
        feed = feedparser.parse(url)
        if feed.bozo and not feed.entries:
            with _stats_lock:
                stats["errors"].append(f"{feed_name}: parse error")
            return

        local_saved = 0
        local_dupes = 0
        local_date_filtered = 0
        local_kw_filtered = 0

        # Build region-specific domain sets for geo-scoring and filtering.
        # geo_score: 2=region-local, 1=known-foreign, 0=neutral.
        # India-origin articles are still collected for Africa runs (they may
        # be relevant to global trends) but ranked lower in the embedding pass.
        _region = get_settings().region
        # Use domain suffixes so subdomains match automatically:
        # e.g. "ndtvprofit.com" and "telecom.economictimes.indiatimes.com"
        # both contain their base domain as a substring.
        _india_domain_suffixes = (
            {
                "indiatimes.com", "livemint.com", "moneycontrol.com",
                "thehindubusinessline.com", "ndtv.com", "ndtvprofit.com",
                "business-standard.com", "financialexpress.com", "businesstoday.in",
                "yourstory.com", "inc42.com", "entrackr.com", "vccircle.com",
                "printweek.in", "printindia.in", "thehindu.com", "mint.com",
                "firstpost.com", "zeebiz.com", "cnbctv18.com",
            }
            if _region == "africa" else set()
        )
        _africa_local_domains = (
            {
                "businessday.ng", "businesslive.co.za", "nation.africa",
                "allafrica.com", "nairametrics.com", "myjoyonline.com",
                "standardmedia.co.ke", "theeastafrican.co.ke", "dailynation.africa",
                "monitor.co.ug", "newvision.co.ug", "herald.co.zw",
                "techcabal.com", "disrupt-africa.com", "ventureburn.com",
                "howwemadeitinafrica.com", "africa.com", "theafricareport.com",
            }
            if _region == "africa" else set()
        )

        for entry in feed.entries:
            title = entry.get("title", "").strip()
            link = entry.get("link", "").strip()
            if not title:
                continue

            # Compute geo_score before any filtering
            geo_score = 0
            if _africa_local_domains and any(d in link for d in _africa_local_domains):
                geo_score = 2
            elif _india_domain_suffixes and any(d in link for d in _india_domain_suffixes):
                geo_score = 1

            within, pub_date = _is_within_window(entry, cutoff)
            if not within:
                local_date_filtered += 1
                continue

            summary = _parse_summary(entry)
            search_text = f"{title} {summary or ''}"
            matched = _match_keywords(search_text, all_keywords)

            if require_keyword and not matched:
                local_kw_filtered += 1
                continue

            source = _source_from_feed_name(feed_name)
            saved = save_article(
                db_path=db_path,
                title=title,
                url=link or None,
                source=source,
                feed_name=feed_name,
                published_at=pub_date or getattr(entry, "published", None),
                summary=summary,
                content=None,
                categories=_parse_categories(entry),
                matched_keywords=matched,
                geo_score=geo_score,
            )
            if saved:
                local_saved += 1
            else:
                local_dupes += 1

        with _stats_lock:
            stats["feeds_succeeded"] += 1
            stats["articles_saved"] += local_saved
            stats["duplicates_skipped"] += local_dupes
            stats["date_filtered"] += local_date_filtered
            stats["keyword_filtered"] += local_kw_filtered

    except Exception as e:
        logger.warning("RSS feed %s failed: %s", feed_name, e)
        stats["errors"].append(f"{feed_name}: {e}")


def _collect_from_rss(
    db_path: str,
    cutoff: datetime,
    all_keywords: set[str],
    target: int | None = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    """Collect articles from all RSS feeds (parallel batches)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    import threading

    stats: dict = {
        "feeds_attempted": 0,
        "feeds_succeeded": 0,
        "articles_saved": 0,
        "duplicates_skipped": 0,
        "date_filtered": 0,
        "keyword_filtered": 0,
        "errors": [],
    }
    stats_lock = threading.Lock()

    rss_feeds = get_rss_feeds()
    gn_feeds = get_google_news_feeds()

    # Named RSS feeds FIRST (sector-specific, reduces bias), then Google News (volume)
    sector_feeds = [(k, v) for k, v in rss_feeds.items() if any(
        s in k for s in ["Healthcare", "Telecom", "Energy", "Infra", "Realty",
                         "Retail", "HR", "Startup", "Auto", "Tech", "CIO"]
    )]
    general_feeds = [(k, v) for k, v in rss_feeds.items() if (k, v) not in sector_feeds]
    all_feeds = sector_feeds + general_feeds + list(gn_feeds.items())

    def _fetch_one(feed_name: str, url: str) -> None:
        is_keyword_feed = feed_name.startswith("GN:")
        _fetch_feed(
            db_path, feed_name, url, cutoff, all_keywords,
            stats, require_keyword=not is_keyword_feed,
        )
        with stats_lock:
            stats["feeds_attempted"] += 1

    # Process feeds in parallel batches of 8
    BATCH_SIZE = 8
    for batch_start in range(0, len(all_feeds), BATCH_SIZE):
        if target and get_article_count(db_path, cutoff=cutoff) >= target:
            log(on_progress, f"Target {target} reached, stopping RSS collection.")
            break

        batch = all_feeds[batch_start:batch_start + BATCH_SIZE]
        log(on_progress, f"RSS batch {batch_start // BATCH_SIZE + 1} — {len(batch)} feeds")

        with ThreadPoolExecutor(max_workers=BATCH_SIZE) as pool:
            futures = [pool.submit(_fetch_one, name, url) for name, url in batch]
            for fut in as_completed(futures):
                try:
                    fut.result()
                except Exception as e:
                    stats["errors"].append(str(e))

        time.sleep(0.2)  # brief pause between batches to be polite

    return stats


# ---------------------------------------------------------------------------
# API collection (inlined from legacy api_collector.py)
# ---------------------------------------------------------------------------

def _is_recent(date_str: str | None, cutoff: datetime) -> bool:
    """Check if an ISO date string is within the lookback window."""
    if not date_str:
        return True
    try:
        dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt >= cutoff
    except Exception:
        return True


def _collect_newsapi(
    db_path: str,
    cutoff: datetime,
    all_keywords: set[str],
    api_key: str,
    target: int | None = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    stats: dict = {"source": "NewsAPI", "saved": 0, "duplicates": 0, "error": None}

    if not api_key or api_key.startswith("your_"):
        stats["error"] = "API key not configured"
        return stats

    from_date = cutoff.strftime("%Y-%m-%d")

    settings = get_settings()
    country_name = get_active_country_name()
    newsapi_country = get_active_country_code() or "us"

    search_batches = [
        f"{country_name} economy GDP inflation monetary policy",
        f"{country_name} FDI investment funding startup",
        f"{country_name} stock market IPO listing capital markets",
        f"{country_name} infrastructure energy renewables",
        f"{country_name} banking fintech digital payments",
        f"{country_name} trade export import tariff",
        f"{country_name} manufacturing industry growth",
        f"{country_name} real estate property construction",
        f"{country_name} technology digital economy",
        f"{country_name} mining resources commodities",
    ]

    endpoints: list[dict] = [
        {
            "url": "https://newsapi.org/v2/top-headlines",
            "params": {
                "country": newsapi_country, "category": "business",
                "pageSize": 100, "apiKey": api_key,
            },
            "feed": "NewsAPI Headlines",
        },
    ]
    for q in search_batches:
        endpoints.append({
            "url": "https://newsapi.org/v2/everything",
            "params": {
                "q": q, "language": "en", "from": from_date,
                "sortBy": "publishedAt", "pageSize": 100, "apiKey": api_key,
            },
            "feed": f"NewsAPI: {q[:35]}",
        })

    for ep in endpoints:
        if target and get_article_count(db_path, cutoff=cutoff) >= target:
            break
        try:
            log(on_progress, f"API {ep['feed']}")
            resp = requests.get(ep["url"], params=ep["params"], timeout=15)
            resp.raise_for_status()
            data = resp.json()

            for article in data.get("articles", []):
                title = (article.get("title") or "").strip()
                if not title or title == "[Removed]":
                    continue
                if not _is_recent(article.get("publishedAt"), cutoff):
                    continue

                search_text = f"{title} {article.get('description') or ''}"
                matched = _match_keywords(search_text, all_keywords)

                saved = save_article(
                    db_path=db_path,
                    title=title,
                    url=article.get("url"),
                    source="NewsAPI",
                    feed_name=ep["feed"],
                    published_at=article.get("publishedAt"),
                    summary=article.get("description"),
                    content=article.get("content"),
                    categories=[],
                    matched_keywords=matched,
                )
                if saved:
                    stats["saved"] += 1
                else:
                    stats["duplicates"] += 1

        except Exception as e:
            stats["error"] = str(e)

        time.sleep(1)

    return stats


def _collect_gnews(
    db_path: str,
    cutoff: datetime,
    all_keywords: set[str],
    api_key: str,
    target: int | None = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    stats: dict = {"source": "GNews", "saved": 0, "duplicates": 0, "error": None}

    if not api_key or api_key.startswith("your_"):
        stats["error"] = "API key not configured"
        return stats

    settings = get_settings()
    country_name = get_active_country_name()
    gnews_country = get_active_country_code() or "us"

    queries = [
        f"{country_name} economy GDP inflation",
        f"{country_name} IPO listing capital markets",
        f"{country_name} FDI investment funding",
        f"{country_name} startup venture capital",
        f"{country_name} trade agreement export",
        f"{country_name} stock market",
        f"{country_name} banking fintech digital",
        f"{country_name} infrastructure project",
        f"{country_name} renewable energy",
        f"{country_name} manufacturing industry",
        f"{country_name} real estate property",
        f"{country_name} export import tariff",
        f"{country_name} technology digital economy",
        f"{country_name} mining commodities resources",
    ]

    for q in queries:
        if target and get_article_count(db_path, cutoff=cutoff) >= target:
            break
        try:
            feed = f"GNews: {q[:30]}"
            log(on_progress, f"API {feed}")
            resp = requests.get(
                "https://gnews.io/api/v4/search",
                params={
                    "q": q, "lang": "en", "country": gnews_country,
                    "max": 10, "token": api_key,
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()

            for article in data.get("articles", []):
                title = (article.get("title") or "").strip()
                if not title:
                    continue
                if not _is_recent(article.get("publishedAt"), cutoff):
                    continue

                search_text = f"{title} {article.get('description') or ''}"
                matched = _match_keywords(search_text, all_keywords)

                saved = save_article(
                    db_path=db_path,
                    title=title,
                    url=article.get("url"),
                    source="GNews",
                    feed_name=feed,
                    published_at=article.get("publishedAt"),
                    summary=article.get("description"),
                    content=article.get("content"),
                    categories=[],
                    matched_keywords=matched,
                )
                if saved:
                    stats["saved"] += 1
                else:
                    stats["duplicates"] += 1

        except Exception as e:
            stats["error"] = str(e)

        time.sleep(1)

    return stats


def _collect_mediastack(
    db_path: str,
    cutoff: datetime,
    all_keywords: set[str],
    api_key: str,
    target: int | None = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    stats: dict = {"source": "MediaStack", "saved": 0, "duplicates": 0, "error": None}

    if not api_key or api_key.startswith("your_"):
        stats["error"] = "API key not configured"
        return stats

    date_from = cutoff.strftime("%Y-%m-%d")
    date_to = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    mediastack_country = get_settings().country or "us"

    keyword_batches = [
        "defence,military,IPO",
        "FDI,investment,startup",
        "GDP,inflation,economy",
        "export,import,tariff",
        "infrastructure,manufacturing,energy",
    ]

    for kws in keyword_batches:
        if target and get_article_count(db_path, cutoff=cutoff) >= target:
            break
        try:
            feed = f"MediaStack: {kws[:30]}"
            log(on_progress, f"API {feed}")
            resp = requests.get(
                "http://api.mediastack.com/v1/news",
                params={
                    "access_key": api_key,
                    "countries": mediastack_country, "categories": "business",
                    "languages": "en", "keywords": kws,
                    "date": f"{date_from},{date_to}",
                    "limit": 100,
                },
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()

            for article in data.get("data", []):
                title = (article.get("title") or "").strip()
                if not title:
                    continue

                search_text = f"{title} {article.get('description') or ''}"
                matched = _match_keywords(search_text, all_keywords)

                saved = save_article(
                    db_path=db_path,
                    title=title,
                    url=article.get("url"),
                    source="MediaStack",
                    feed_name=feed,
                    published_at=article.get("published_at"),
                    summary=article.get("description"),
                    content=None,
                    categories=[article.get("category", "")],
                    matched_keywords=matched,
                )
                if saved:
                    stats["saved"] += 1
                else:
                    stats["duplicates"] += 1

        except Exception as e:
            stats["error"] = str(e)

        time.sleep(1)

    return stats


def _collect_from_apis(
    db_path: str,
    cutoff: datetime,
    all_keywords: set[str],
    target: int | None = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> list[dict]:
    """Collect articles from NewsAPI, GNews, and MediaStack (parallel)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    settings = get_settings()
    collectors = [
        (_collect_newsapi, settings.newsapi_key),
        (_collect_gnews, settings.gnews_api_key),
        (_collect_mediastack, settings.mediastack_api_key),
    ]

    results: list[dict] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            pool.submit(fn, db_path, cutoff, all_keywords, key, target, on_progress): fn.__name__
            for fn, key in collectors
        }
        for fut in as_completed(futures):
            try:
                results.append(fut.result())
            except Exception as e:
                results.append({"source": futures[fut], "saved": 0, "error": str(e)})

    return results


# ---------------------------------------------------------------------------
# Top-level collection orchestrator
# ---------------------------------------------------------------------------

def collect_articles(
    db_path: str,
    lookback_hours: int,
    target_count: int,
    on_progress: Optional[Callable[[str], None]] = None,
    dynamic_keywords: set[str] | None = None,
) -> int:
    """Collect articles from RSS feeds and APIs into PostgreSQL."""
    init_db(db_path)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
    all_keywords = dynamic_keywords or get_all_keywords()

    log(on_progress, f"Collecting articles (target: {target_count}, lookback: {lookback_hours}h)")

    # RSS phase — with a socket timeout to avoid hanging on slow feeds
    prev_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(10)
    try:
        rss_stats = _collect_from_rss(
            db_path, cutoff, all_keywords, target_count, on_progress,
        )
    finally:
        socket.setdefaulttimeout(prev_timeout)

    log(on_progress, f"RSS done: {rss_stats['articles_saved']} saved, "
        f"{rss_stats['duplicates_skipped']} dupes, {len(rss_stats['errors'])} errors")

    # API phase — only if RSS didn't reach the target
    after_rss = get_article_count(db_path, cutoff=cutoff)
    if after_rss < target_count:
        api_results = _collect_from_apis(
            db_path, cutoff, all_keywords, target_count, on_progress,
        )
        api_saved = sum(r["saved"] for r in api_results)
        log(on_progress, f"APIs done: {api_saved} saved")

    total = get_article_count(db_path)
    log(on_progress, f"Collection complete: {total} articles")
    return total


# ---------------------------------------------------------------------------
# Pipeline step
# ---------------------------------------------------------------------------

class CollectorStep:
    name = "collecting_articles"
    progress_start = 0
    progress_end = 15

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        db_path: str = context["db_path"]

        # ── Mock mode ──
        if mock := context.get("_mock"):
            init_db(db_path)
            articles_data = mock.load("articles")
            articles = (
                articles_data.get("articles")
                if isinstance(articles_data, dict)
                else articles_data
            )

            inserted = 0
            for art in articles:
                fp = art.get("fingerprint") or _fingerprint(
                    art.get("title", ""), art.get("url", ""),
                )
                saved = save_article(
                    db_path=db_path,
                    title=art.get("title", ""),
                    url=art.get("url", ""),
                    source=art.get("source", ""),
                    feed_name=art.get("feed_name", ""),
                    published_at=art.get("published_at", ""),
                    summary=art.get("summary", ""),
                    content=art.get("content"),
                    categories=art.get("categories") or [],
                    matched_keywords=art.get("matched_keywords") or [],
                )
                if saved:
                    inserted += 1

            log(on_progress, f"[MOCK] Loaded {inserted} articles")
            return {
                **context,
                "articles_collected": inserted,
                "_errors": [],
                "_step_summary": f"[MOCK] Loaded {inserted} articles",
            }

        # ── Live mode ──
        # Generate dynamic keywords from user's target industries
        dynamic_kw = None
        user_profile = context.get("user_profile", {})
        target_industries = user_profile.get("target_industries", [])
        if target_industries:
            from backend.config import generate_industry_keywords
            dynamic_kw = generate_industry_keywords(target_industries)
            log(on_progress, f"Using {len(dynamic_kw)} industry-specific keywords")

        lookback_hours = context.get("hours", 120)
        cutoff = datetime.now(timezone.utc) - timedelta(hours=lookback_hours)
        purged = purge_old_articles(db_path, cutoff)
        if purged:
            log(on_progress, f"Purged {purged} old articles (outside {lookback_hours}h window)")

        total = collect_articles(
            db_path=db_path,
            lookback_hours=lookback_hours,
            target_count=context["settings"].target_article_count,
            on_progress=on_progress,
            dynamic_keywords=dynamic_kw,
        )

        # If too few articles with dynamic keywords, broaden to all
        if dynamic_kw and total < 10:
            log(on_progress, "Too few articles with industry keywords, broadening search...")
            total = collect_articles(
                db_path=db_path,
                lookback_hours=lookback_hours,
                target_count=context["settings"].target_article_count,
                on_progress=on_progress,
            )
        return {
            **context,
            "articles_collected": total,
            "_errors": [],
            "_step_summary": f"Collected {total} articles",
        }
