"""India region config — re-exports from backend.config.

All India-specific keywords, RSS feeds, Google News queries, and the industry
list live in backend/config.py (the original home). This module is a thin
re-export so the region registry can load India the same way it loads Africa.
"""
from __future__ import annotations

from backend.config import (
    INDUSTRY_LIST,
    KEYWORDS,
    ALL_KEYWORDS,
    RSS_FEEDS,
    GOOGLE_NEWS_KEYWORD_FEEDS,
)


def get_keywords():
    from backend.config import get_keywords
    return get_keywords()


def get_all_keywords():
    from backend.config import get_all_keywords
    return get_all_keywords()


def get_rss_feeds():
    from backend.config import get_rss_feeds
    return get_rss_feeds()


def get_google_news_feeds():
    from backend.config import get_google_news_feeds
    return get_google_news_feeds()
