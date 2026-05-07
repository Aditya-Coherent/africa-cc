"""Full-text scraping — uses newspaper3k with concurrent execution."""
from __future__ import annotations

import concurrent.futures
import logging
from typing import Callable, Optional

logger = logging.getLogger(__name__)

from newspaper import Article

from backend.enrichment.common import log, get_connection

SCRAPE_TIMEOUT = 10
MAX_SCRAPE_WORKERS = 10
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}


def get_articles_without_content(db_path: str, limit: Optional[int] = None) -> list[dict]:
    conn = get_connection(db_path)
    # scrape_failed column is created by init_db in collector.py
    query = ("SELECT id, url, title FROM articles "
             "WHERE (content IS NULL OR content = '') AND url IS NOT NULL "
             "AND COALESCE(scrape_failed, 0) = 0")
    if limit:
        query += f" LIMIT {limit}"
    rows = conn.execute(query).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def scrape_article(url: str) -> Optional[str]:
    try:
        art = Article(url, headers=HEADERS)
        art.download()
        art.parse()
        text = art.text.strip()
        return text if len(text) > 50 else None
    except Exception:
        logger.debug("Failed to scrape %s", url)
        return None


def update_content(db_path: str, article_id: int, content: str) -> None:
    conn = get_connection(db_path)
    conn.execute("UPDATE articles SET content = %s WHERE id = %s", (content, article_id))
    conn.commit()
    conn.close()


class ScraperStep:
    name = "scraping_content"
    progress_start = 15
    progress_end = 25

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        db_path: str = context["db_path"]

        if mock := context.get("_mock"):
            articles_data = mock.load("articles")
            articles = articles_data.get("articles") if isinstance(articles_data, dict) else articles_data

            conn = get_connection(db_path)
            updated = 0
            for art in articles:
                content = art.get("content", "")
                if content:
                    fp = art.get("fingerprint", art["url"])
                    cur = conn.execute("UPDATE articles SET content = %s WHERE fingerprint = %s", (content, fp))
                    if cur.rowcount:
                        updated += 1
            conn.commit()
            conn.close()
            log(on_progress, f"[MOCK] {updated} articles already have content")
            return {**context, "_step_summary": f"[MOCK] Skipped scraping ({updated} articles)"}

        articles = get_articles_without_content(db_path, 300)
        total = len(articles)
        log(on_progress, f"Scraping {total} articles...")

        if total == 0:
            return {**context, "_step_summary": "Nothing to scrape"}

        success = 0
        failed_ids: list[int] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_SCRAPE_WORKERS) as executor:
            future_to_art = {executor.submit(scrape_article, a["url"]): a for a in articles}
            for future in concurrent.futures.as_completed(future_to_art, timeout=SCRAPE_TIMEOUT * total):
                art = future_to_art[future]
                try:
                    content = future.result(timeout=SCRAPE_TIMEOUT)
                    if content:
                        update_content(db_path, art["id"], content)
                        success += 1
                    else:
                        failed_ids.append(art["id"])
                except Exception:
                    failed_ids.append(art["id"])

        # Mark failed scrapes so we don't retry them
        if failed_ids:
            conn = get_connection(db_path)
            for aid in failed_ids:
                conn.execute("UPDATE articles SET scrape_failed = 1 WHERE id = %s", (aid,))
            conn.commit()
            conn.close()

        log(on_progress, f"Scraped {success}/{total} articles")
        return {**context, "_step_summary": f"Scraped {success}/{total} articles"}
