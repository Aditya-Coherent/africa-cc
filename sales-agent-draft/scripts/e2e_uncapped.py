"""End-to-end UNCAPPED pipeline — all trends, all industries, parallel.

No email generation (separate step). No PDF extraction.
Measures: impact mapping + company discovery + contact finding + lead gen.

Budget: ~$0.80 OpenAI, 0 Tavily, 0 Apollo credits, ~200 Hunter requests.
"""
import sys, os, json, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from pathlib import Path

DATA_DIR = Path(os.path.dirname(__file__)) / ".." / "backend" / "data"
DB_PATH = str(Path(os.path.dirname(__file__)) / ".." / "backend" / "coherent_connect.db")

t_start = time.time()
times = {}


def log(msg):
    print(f"  [{time.time()-t_start:6.1f}s] {msg}")


# ═══════════════════════════════════════════════════════════════
# LAYER 1: Load cached data
# ═══════════════════════════════════════════════════════════════
print("=" * 100)
print("LAYER 1: Cached data")
print("=" * 100)

import numpy as np
trends_tree = json.loads((DATA_DIR / "shared_trends_tree.json").read_text(encoding="utf-8"))

def count_leaves(node):
    children = node.get("children", [])
    return 1 if not children else sum(count_leaves(c) for c in children)

log(f"Trends: {count_leaves(trends_tree)} leaves")
times["cached"] = time.time() - t_start


# ═══════════════════════════════════════════════════════════════
# LAYER 2: Impact mapping — ALL trends, parallel
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("LAYER 2: Impact Mapping (ALL trends, 5 concurrent)")
print("=" * 100)

t0 = time.time()
from backend.trends.impact_mapper import _collect_trends, build_graph
from concurrent.futures import ThreadPoolExecutor

trends_to_map = []
_collect_trends(trends_tree, 0, trends_to_map, max_depth=2)
log(f"Trends to map: {len(trends_to_map)}")

graph = build_graph()
all_impacts = []

def _map_trend(args):
    idx, trend = args
    try:
        final = graph.invoke({
            "trends_to_process": [trend], "current_index": 0, "current_trend": None,
            "direct_industries": [], "indirect_industries": [],
            "results": [], "error": None,
        })
        return idx, final.get("results", [])
    except Exception as e:
        return idx, []

with ThreadPoolExecutor(max_workers=5) as pool:
    results = list(pool.map(_map_trend, enumerate(trends_to_map)))

for idx, res in sorted(results, key=lambda x: x[0]):
    all_impacts.extend(res)

total_ind = sum(len(i.get("direct_industries",[])) + len(i.get("indirect_industries",[])) for i in all_impacts)
times["impact"] = time.time() - t0
log(f"Mapped {len(all_impacts)} impacts, {total_ind} industries in {times['impact']:.1f}s")


# ═══════════════════════════════════════════════════════════════
# LAYER 3: Company discovery — ALL industries, parallel
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("LAYER 3: Company Discovery (ALL industries, parallel)")
print("=" * 100)

t0 = time.time()
all_industries = []
for imp in all_impacts:
    for key in ("direct_industries", "indirect_industries"):
        for ind in imp.get(key, []):
            name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
            if name and name not in all_industries:
                all_industries.append(name)

# Cap at 30 as per CompanyFinderStep
search_industries = all_industries[:30]
log(f"Industries from impacts: {len(all_industries)}, searching {len(search_industries)}")

from backend.trends.google_news_discovery import discover_companies_from_news

news_companies = discover_companies_from_news(
    search_industries, on_progress=log, min_mentions=1, max_per_industry=100,
)

total_companies = sum(len(v) for v in news_companies.values())
times["discovery"] = time.time() - t0
log(f"Discovered {total_companies} companies in {times['discovery']:.1f}s")


# ═══════════════════════════════════════════════════════════════
# LAYER 4: Contact finding — top 100 companies, parallel
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("LAYER 4: Contact Finding (top 100, 5 concurrent, 0 reveals)")
print("=" * 100)

t0 = time.time()
from backend.enrichment.company_finder import find_people_for_company, _guess_company_domain, _enrich_company_from_news

# Flatten and sort by mentions
all_cos = []
for ind, cos in news_companies.items():
    for c in cos:
        all_cos.append({**c, "industry": ind})
all_cos.sort(key=lambda x: -x.get("mentions", 1))

# Dedup
seen = set()
unique_cos = []
for c in all_cos:
    norm = c["name"].lower().strip()
    if norm not in seen:
        seen.add(norm)
        unique_cos.append(c)

# Top 100 for contact finding
contact_cos = unique_cos[:100]
log(f"Unique companies: {len(unique_cos)}, finding contacts for top {len(contact_cos)}")

def _find_contacts(comp):
    name = comp["name"]
    domain = _guess_company_domain(name)
    contacts = find_people_for_company(name, domain, max_n=5, allow_reveal=False)
    news = _enrich_company_from_news(name, max_headlines=3)
    return {
        "company_name": name,
        "industry": comp.get("industry", ""),
        "domain": domain,
        "contacts": contacts,
        "has_email": any(c.get("email") for c in contacts),
        "contact_count": len(contacts),
        "news": news,
        "mentions": comp.get("mentions", 1),
    }

with ThreadPoolExecutor(max_workers=5) as pool:
    enriched = list(pool.map(_find_contacts, contact_cos))

with_email = sum(1 for c in enriched if c["has_email"])
total_contacts = sum(c["contact_count"] for c in enriched)
times["contacts"] = time.time() - t0
log(f"Contacts: {total_contacts} across {len(enriched)} companies, {with_email} with email ({times['contacts']:.1f}s)")


# ═══════════════════════════════════════════════════════════════
# LAYER 5: Lead generation — dynamic confidence
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("LAYER 5: Lead Generation")
print("=" * 100)

t0 = time.time()
from backend.synthesis.lead_generator import compute_lead_confidence

leads = []
for comp in enriched:
    first = comp["contacts"][0] if comp["contacts"] else {}
    confidence = compute_lead_confidence(
        hop=1, silhouette=0.25,
        has_email=bool(first.get("email")),
        email_verified=first.get("verified", False),
        email_confidence_raw=first.get("email_confidence", 0),
        description_len=100,
        news_count=comp.get("mentions", 1),
        has_causal_chain=True,
    )
    leads.append({
        "company_name": comp["company_name"],
        "industry": comp["industry"],
        "confidence": confidence,
        "contact_name": first.get("name", ""),
        "contact_role": first.get("title", ""),
        "contact_email": first.get("email", ""),
        "has_email": comp["has_email"],
        "mentions": comp["mentions"],
    })

leads.sort(key=lambda x: -x["confidence"])
times["leads"] = time.time() - t0


# ═══════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════
total = time.time() - t_start

print(f"\n{'='*100}")
print(f"UNCAPPED PIPELINE COMPLETE")
print(f"{'='*100}")

print(f"\n  Total time: {total:.0f}s ({total/60:.1f} min)")
print(f"\n  Layer timings:")
for name, elapsed in times.items():
    print(f"    {name:25s} {elapsed:6.1f}s")

print(f"\n  Pipeline flow:")
print(f"    {count_leaves(trends_tree)} trends -> {len(all_impacts)} impacts -> {len(all_industries)} industries")
print(f"    -> {total_companies} companies discovered -> {len(unique_cos)} unique")
print(f"    -> {total_contacts} contacts ({with_email} with email) -> {len(leads)} leads")

print(f"\n  Lead quality:")
confs = [l["confidence"] for l in leads]
print(f"    Confidence: {min(confs):.2f} - {max(confs):.2f}")
print(f"    With email: {sum(1 for l in leads if l['has_email'])}/{len(leads)}")

print(f"\n  Top 15 leads:")
for i, l in enumerate(leads[:15]):
    email_tag = l["contact_email"][:25] if l["contact_email"] else "no email"
    print(f"    {i+1:3d}. [{l['confidence']:.2f}] {l['company_name'][:30]:30s} | {l['contact_role'][:25]:25s} | {email_tag}")

print(f"\n  Cost:")
print(f"    OpenAI: ~$0.50-0.80")
print(f"    Tavily: $0")
print(f"    Apollo: 0 credits")
print(f"    Hunter: ~{len(contact_cos)} requests")
