"""Step: Company discovery on filtered industries."""
import sys, os, json, time, copy
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from backend.enrichment.industry_match import deduplicate_industries
from backend.trends.google_news_discovery import discover_companies_from_news

# Load impacts
with open('backend/data/step_test/industry_impacts.json') as f:
    impacts = json.load(f)

# Filter
filtered = deduplicate_industries(copy.deepcopy(impacts))

# Collect industries — direct first
direct = []
indirect = []
for imp in filtered:
    for ind in imp.get("direct_industries", []):
        name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
        if name and name not in direct:
            direct.append(name)
    for ind in imp.get("indirect_industries", []):
        name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
        if name and name not in indirect and name not in direct:
            indirect.append(name)

all_industries = direct + indirect
search_industries = all_industries[:30]

print("=" * 100)
print(f"COMPANY DISCOVERY: {len(direct)} direct + {len(indirect)} indirect = {len(all_industries)} total")
print(f"Searching top {len(search_industries)} industries (parallel, 5 concurrent)")
print("=" * 100)

def log(msg):
    elapsed = time.time() - t0
    print(f"  [{elapsed:5.0f}s] {msg}")

t0 = time.time()
news_companies = discover_companies_from_news(
    search_industries, on_progress=log, min_mentions=1, max_per_industry=100,
)
elapsed = time.time() - t0

# Analyze
total_companies = sum(len(v) for v in news_companies.values())
all_cos = {}
for ind, cos in news_companies.items():
    for c in cos:
        norm = c["name"].lower().strip()
        if norm not in all_cos:
            all_cos[norm] = {"name": c["name"], "industries": [ind], "mentions": c.get("mentions", 1)}
        else:
            if ind not in all_cos[norm]["industries"]:
                all_cos[norm]["industries"].append(ind)
            all_cos[norm]["mentions"] += c.get("mentions", 1)

unique = len(all_cos)
multi = sum(1 for c in all_cos.values() if len(c["industries"]) > 1)

print(f"\n{'='*100}")
print(f"RESULTS: {elapsed:.0f}s ({elapsed/60:.1f} min)")
print(f"{'='*100}")
print(f"  Total entries: {total_companies}")
print(f"  Unique companies: {unique}")
print(f"  Cross-industry: {multi}")

# Per-industry counts
print(f"\n  PER-INDUSTRY:")
for ind in search_industries:
    cnt = len(news_companies.get(ind, []))
    bar = '#' * min(cnt // 2, 40)
    print(f"    {cnt:4d} {ind[:45]:45s} {bar}")

# Top companies by mentions
print(f"\n  TOP 20 COMPANIES:")
sorted_cos = sorted(all_cos.values(), key=lambda x: -x["mentions"])
for i, c in enumerate(sorted_cos[:20]):
    inds = ", ".join(c["industries"][:2])[:30]
    print(f"    {i+1:3d}. [{c['mentions']:2d}x] {c['name'][:35]:35s} ({inds})")

# Save for next step
output = {"industries": []}
for ind in search_industries:
    cos = news_companies.get(ind, [])
    from backend.enrichment.company_finder import _guess_company_domain
    output["industries"].append({
        "industry": ind,
        "companies": [
            {"company_name": c["name"], "domain": _guess_company_domain(c["name"]),
             "decision_makers": [], "company_news": [], "description": "",
             "mentions": c.get("mentions", 1)}
            for c in cos[:80]
        ]
    })

with open('backend/data/step_test/companies.json', 'w', encoding='utf-8') as f:
    json.dump(output, f, indent=2, ensure_ascii=False)

print(f"\n  Saved to backend/data/step_test/companies.json")
