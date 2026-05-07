"""Verify Africa RSS feeds — checks which feeds return articles and which fail.

Run from the sales-agent-draft directory:
    python verify_africa_feeds.py
"""
from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import feedparser

# Import after setting env so config picks up REGION=africa
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("REGION", "africa")
os.environ.setdefault("COUNTRY_NAME", "Africa")

from backend.regions.africa import RSS_FEEDS, GOOGLE_NEWS_KEYWORD_FEEDS

socket.setdefaulttimeout(12)

RESULTS: list[dict] = []

def check_feed(name: str, url: str) -> dict:
    try:
        feed = feedparser.parse(url)
        entries = feed.get("entries", [])
        bozo = feed.get("bozo", False)
        bozo_exc = str(feed.get("bozo_exception", "")) if bozo else ""
        status = feed.get("status", 0)
        return {
            "name": name,
            "url": url[:80],
            "status": status,
            "articles": len(entries),
            "ok": len(entries) > 0,
            "bozo": bozo,
            "error": bozo_exc[:80] if bozo and not entries else "",
        }
    except Exception as e:
        return {"name": name, "url": url[:80], "status": 0, "articles": 0, "ok": False, "bozo": True, "error": str(e)[:80]}


def main():
    # Check RSS feeds + a sample of GN keyword feeds (first 20)
    all_feeds = list(RSS_FEEDS.items())
    gn_sample = list(GOOGLE_NEWS_KEYWORD_FEEDS.items())[:20]
    to_check = all_feeds + gn_sample

    print(f"\nChecking {len(all_feeds)} RSS feeds + {len(gn_sample)} GN keyword feeds...\n")

    results = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(check_feed, name, url): name for name, url in to_check}
        done = 0
        for fut in as_completed(futures):
            done += 1
            r = fut.result()
            results.append(r)
            icon = "OK" if r["ok"] else "XX"
            print(f"[{done:3d}/{len(to_check)}] {icon} {r['name'][:45]:<45} {r['articles']:3d} articles  {r['error']}")

    ok = [r for r in results if r["ok"]]
    fail = [r for r in results if not r["ok"]]

    total_articles = sum(r["articles"] for r in ok)

    print(f"\n{'='*70}")
    print(f"  WORKING : {len(ok)}/{len(results)} feeds")
    print(f"  FAILED  : {len(fail)}/{len(results)} feeds")
    print(f"  ARTICLES: {total_articles} total from working feeds")
    print(f"{'='*70}")

    if fail:
        print("\nFailed feeds:")
        for r in sorted(fail, key=lambda x: x["name"]):
            print(f"  XX {r['name']:<45} {r['error']}")

    print("\nTop feeds by article count:")
    for r in sorted(ok, key=lambda x: -x["articles"])[:15]:
        print(f"  {r['articles']:3d}  {r['name']}")


if __name__ == "__main__":
    main()
