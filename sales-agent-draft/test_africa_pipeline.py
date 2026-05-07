"""Quick pipeline smoke test — verifies Africa RSS collection + impact mapping.

Run from sales-agent-draft/:
    python test_africa_pipeline.py
"""
from __future__ import annotations
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

# Force Africa region before any config import
os.environ["REGION"] = "africa"
os.environ["COUNTRY_NAME"] = "Africa"
os.environ["COUNTRY"] = "us"

from dotenv import load_dotenv
load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

import json, tempfile, pathlib
from datetime import datetime, timezone, timedelta

from backend.config import get_settings
from backend.trends.collector import collect_articles, init_db

settings = get_settings()
print(f"\n=== REGION={settings.region}  COUNTRY_NAME={settings.country_name} ===\n")

# ── Step 1: Collect articles ──────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmpdir:
    db_path = os.path.join(tmpdir, "test.db")
    init_db(db_path)

    def progress(msg):
        print(" ", msg)

    print("--- Collecting articles (target: 300, lookback: 48h) ---")
    total = collect_articles(
        db_path=db_path,
        lookback_hours=48,
        target_count=300,
        on_progress=progress,
    )
    print(f"\nCollected: {total} articles\n")

    if total < 10:
        print("ERROR: Too few articles — feeds may be broken.")
        sys.exit(1)

    # ── Step 2: Sample headlines to verify they are Africa-specific ──────────
    from backend.enrichment.common import get_connection
    conn = get_connection(db_path)
    rows = conn.execute(
        "SELECT title, source FROM articles ORDER BY RANDOM() LIMIT 20"
    ).fetchall()
    conn.close()

    print("--- Sample headlines (should be Africa-specific) ---")
    for r in rows:
        print(f"  [{r['source']:<20}] {r['title'][:90]}")

# ── Step 3: Test impact mapper uses Africa in prompts ────────────────────────
print("\n--- Testing impact mapper country_name in prompts ---")
from backend.trends.impact_mapper import extract_direct

# Fake a minimal state with an Africa-relevant trend
fake_state = {
    "current_trend": {
        "label": "M-Pesa Super-App Expansion",
        "description": "Safaricom is expanding M-Pesa into a full super-app with lending, insurance and merchant payments.",
        "sample_titles": [
            "Safaricom M-Pesa adds insurance products in Kenya",
            "MTN Mobile Money hits 50 million users in West Africa",
            "Flutterwave raises $250m Series D to expand across Africa",
        ],
    },
    "direct_industries": [],
    "indirect_industries": [],
    "results": [],
    "error": None,
    "trends_to_process": [],
    "current_index": 0,
}

print("Calling extract_direct on Africa fintech trend...")
result = extract_direct(fake_state)
direct = result.get("direct_industries", [])
print(f"\nDirect industries identified ({len(direct)}):")
for ind in direct:
    print(f"  - {ind['name']}: {ind['reasoning'][:80]}")

africa_terms = ["africa", "kenya", "nigeria", "ghana", "mobile money", "mpesa",
                "safaricom", "fintech", "mtn", "telecom", "bank"]
hits = [
    ind for ind in direct
    if any(t in (ind["name"] + ind["reasoning"]).lower() for t in africa_terms)
]
print(f"\nAfrica-specific industries: {len(hits)}/{len(direct)}")
if len(direct) > 0:
    pct = len(hits) / len(direct) * 100
    print(f"Africa relevance: {pct:.0f}%")
    if pct >= 50:
        print("PASS — impact mapper is producing Africa-specific output")
    else:
        print("WARN — less than 50% Africa-specific, check COUNTRY_NAME setting")
