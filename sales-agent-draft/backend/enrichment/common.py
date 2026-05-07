"""Shared utilities for pipeline steps."""
from __future__ import annotations

import logging
import re
from typing import Callable, Optional

import psycopg2
import psycopg2.extras

logger = logging.getLogger(__name__)


def log(callback: Optional[Callable[[str], None]], msg: str) -> None:
    """Log a message and forward to SSE callback if provided."""
    logger.info(msg)
    if callback:
        callback(msg)


class _PgConn:
    """Thin wrapper around psycopg2 connection that mimics sqlite3.Connection.

    Provides .execute(), .commit(), .close(), .rollback() so all existing
    pipeline code works without changes.  Each .execute() creates a cursor
    from the connection's cursor_factory (RealDictCursor) so rows are dicts.
    """

    def __init__(self, raw):
        self._conn = raw

    # --- sqlite3-compatible interface ---
    def execute(self, sql, params=None):
        cur = self._conn.cursor()
        cur.execute(sql, params or ())
        return cur

    def executemany(self, sql, params_seq):
        cur = self._conn.cursor()
        cur.executemany(sql, params_seq)
        return cur

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()

    def close(self):
        self._conn.close()

    @property
    def autocommit(self):
        return self._conn.autocommit

    @autocommit.setter
    def autocommit(self, val):
        self._conn.autocommit = val


def get_connection(db_path: str = "") -> _PgConn:
    """Open a PostgreSQL connection with dict-cursor (Row-like access).

    The db_path parameter is ignored — kept for backward compatibility.
    Connection details come from DATABASE_URL in settings.
    Returns a _PgConn wrapper that supports conn.execute() like sqlite3.
    """
    from backend.config import get_settings
    settings = get_settings()
    if not settings.database_url:
        raise ValueError("DATABASE_URL is required. Set it in .env")

    from urllib.parse import urlparse
    parsed = urlparse(settings.database_url)
    raw = psycopg2.connect(
        host=parsed.hostname,
        port=parsed.port or 5432,
        database=parsed.path.lstrip("/"),
        user=parsed.username,
        password=parsed.password,
        sslmode="require",
        cursor_factory=psycopg2.extras.RealDictCursor,
    )
    raw.autocommit = False
    return _PgConn(raw)


# ---------------------------------------------------------------------------
# Text preprocessing shared by clusterer and trend_discoverer
# ---------------------------------------------------------------------------

_HTML_TAG = re.compile(r"<[^>]+>")
_NON_ALPHA = re.compile(r"[^a-z0-9\s]")
_MULTI_SPACE = re.compile(r"\s+")

STOP_WORDS: frozenset[str] = frozenset({
    "the", "a", "an", "is", "are", "was", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "will", "would", "shall",
    "should", "may", "might", "must", "can", "could", "to", "of", "in",
    "for", "on", "with", "at", "by", "from", "as", "into", "through",
    "during", "before", "after", "above", "below", "between", "out",
    "off", "over", "under", "again", "further", "then", "once", "here",
    "there", "when", "where", "why", "how", "all", "each", "every",
    "both", "few", "more", "most", "other", "some", "such", "no", "nor",
    "not", "only", "own", "same", "so", "than", "too", "very", "just",
    "don", "now", "and", "but", "or", "if", "this", "that", "these",
    "those", "it", "its", "he", "she", "they", "we", "you", "i", "me",
    "my", "your", "his", "her", "our", "their", "what", "which", "who",
    "whom", "up", "about", "also", "said", "says", "say", "new", "news",
    "read", "get", "per", "one", "two", "first", "last", "time", "year",
    "years", "day", "days", "week", "month", "india", "indian", "rs",
    "crore", "lakh", "billion", "million", "cent", "according", "report",
    "reported", "reports", "company", "companies", "sector", "market",
    "amid", "like", "since", "make", "back", "still", "even", "well",
    "know", "take", "come", "see", "look", "think", "right", "let",
    "much", "need", "want", "way", "thing", "use", "set", "via",
    "nbsp", "href", "https", "com", "www", "html", "amp", "quot",
    "read more", "click", "share", "google", "also read", "related",
    "advertisement", "follow", "subscribe", "login", "sign", "cookie",
})


def preprocess_text(text: str) -> str:
    """Clean HTML, lowercase, remove non-alpha, filter stop words."""
    text = _HTML_TAG.sub(" ", text)
    text = text.lower()
    text = _NON_ALPHA.sub(" ", text)
    text = _MULTI_SPACE.sub(" ", text).strip()
    return " ".join(w for w in text.split() if w not in STOP_WORDS and len(w) > 2)
