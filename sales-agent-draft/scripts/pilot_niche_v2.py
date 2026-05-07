"""Pilot v2: Niche industry — maximize companies, show signals."""
import sys, os, json, time, feedparser
from urllib.parse import quote_plus
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

niche = "Green hydrogen electrolyzer manufacturers in India"

print("=" * 100)
print(f"NICHE: {niche}")
print("=" * 100)

t0 = time.time()

# Step 1: Generate diverse search queries from the niche (LLM, 1 call)
print("\nStep 1: Generating search queries...")
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    response_format={"type": "json_object"},
    messages=[{"role": "user", "content": f"""Generate 15 diverse Google News search queries to find companies in this niche: "{niche}"

Include queries for:
- Direct players (manufacturers, producers)
- Adjacent players (suppliers, service providers)
- Startups and funding
- Partnerships and deals
- Government policies and schemes affecting this niche
- Industry events and conferences
- Competitor analysis
- Export/import in this niche

Return JSON: {{"queries": ["query1", "query2", ...]}}
Keep each query short (3-5 words). Include "India" in most."""}],
    temperature=0.3,
    max_tokens=500,
)
queries = json.loads(resp.choices[0].message.content).get("queries", [])
print(f"  Generated {len(queries)} queries")
for q in queries:
    print(f"    - {q}")

# Step 2: Fetch ALL headlines from all queries
print(f"\nStep 2: Fetching headlines from {len(queries)} queries...")
all_headlines = []
seen = set()
for q in queries:
    url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
    feed = feedparser.parse(url)
    for e in feed.get("entries", []):
        title = e.get("title", "")
        source = e.get("source", {}).get("title", "")
        if title and title not in seen:
            seen.add(title)
            all_headlines.append({"title": title, "source": source})

print(f"  Total unique headlines: {len(all_headlines)}")

# Step 3: Extract ALL companies — process in chunks of 80, NO cap
print(f"\nStep 3: Extracting companies from {len(all_headlines)} headlines...")
all_companies = []
for chunk_start in range(0, len(all_headlines), 80):
    chunk = all_headlines[chunk_start:chunk_start+80]
    headlines_text = "\n".join(f"- {h['title'][:120]}" for h in chunk)

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": f"""Extract ALL companies mentioned in these headlines that are relevant to: "{niche}"

Include:
- Direct manufacturers/producers in this niche
- Companies entering this space (new entrants)
- Companies partnering with players in this niche
- Companies funding or investing in this niche
- Government organizations involved in this niche
- Foreign companies operating in India in this niche

Headlines:
{headlines_text}

REJECT: news publications, generic terms, unrelated companies

Return JSON: {{"companies": [{{"name": "Company", "headline": "the headline", "signal": "what this news tells us about them (funding/expansion/partnership/launch/order)"}}]}}"""}],
        temperature=0.1,
        max_tokens=3000,
    )
    extracted = json.loads(resp.choices[0].message.content).get("companies", [])
    all_companies.extend(extracted)
    print(f"  Chunk {chunk_start//80 + 1}: {len(extracted)} companies")

# Step 4: Deduplicate and count
company_map = {}
for c in all_companies:
    name = c.get("name", "")
    norm = name.lower().strip()
    if len(norm) < 3:
        continue
    if norm not in company_map:
        company_map[norm] = {
            "name": name,
            "mentions": 1,
            "signals": [c.get("signal", "")],
            "headlines": [c.get("headline", "")],
        }
    else:
        company_map[norm]["mentions"] += 1
        sig = c.get("signal", "")
        if sig and sig not in company_map[norm]["signals"]:
            company_map[norm]["signals"].append(sig)
        hl = c.get("headline", "")
        if hl and hl not in company_map[norm]["headlines"]:
            company_map[norm]["headlines"].append(hl)

# Sort by mentions
sorted_companies = sorted(company_map.values(), key=lambda x: -x["mentions"])

elapsed = time.time() - t0

print(f"\n{'='*100}")
print(f"RESULTS: {len(sorted_companies)} unique companies in {elapsed:.0f}s")
print(f"{'='*100}")

for i, c in enumerate(sorted_companies):
    signals_str = " | ".join(c["signals"][:2])[:80]
    headline = c["headlines"][0][:70] if c["headlines"] else ""
    print(f"  {i+1:3d}. [{c['mentions']:2d}x] {c['name'][:35]:35s}")
    print(f"       Signal: {signals_str}")
    print(f"       News:   {headline}")

# Size categorization
print(f"\n  SIZE ESTIMATE (via LLM):")
top_20 = sorted_companies[:20]
names_str = ", ".join(c["name"] for c in top_20)
resp = client.chat.completions.create(
    model="gpt-4o-mini",
    response_format={"type": "json_object"},
    messages=[{"role": "user", "content": f"""Categorize these companies by size:
{names_str}

Return JSON: {{"large": ["name1"], "mid": ["name2"], "sme": ["name3"], "startup": ["name4"], "unknown": ["name5"]}}
Large = listed, >5000Cr revenue. Mid = 100-5000Cr. SME = <100Cr. Startup = funded but early."""}],
    temperature=0.1,
    max_tokens=500,
)
sizes = json.loads(resp.choices[0].message.content)
for size_cat in ["large", "mid", "sme", "startup", "unknown"]:
    names = sizes.get(size_cat, [])
    if names:
        print(f"    {size_cat:8s}: {', '.join(names[:5])}")
