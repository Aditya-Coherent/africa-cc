"""End-to-end pipeline test — all layers, real data, minimal API spend.

What runs fresh:
  - Impact mapping (cache cleared, uses new OpenAI-only mapper)
  - Company discovery (Google News RSS + LLM)
  - Company scoring (parallel LLM)
  - Contact finding (Hunter free + Apollo free search, 0 reveals)
  - Email generation (3 sample emails)

What uses cache:
  - Articles (already in DB)
  - Embeddings (already computed)
  - Clustering + trends (already computed)

Budget: ~$0.30 OpenAI, 0 Apollo credits, ~50 Hunter requests
"""
import sys, os, json, time, asyncio
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from pathlib import Path

DATA_DIR = Path(os.path.dirname(__file__)) / ".." / "backend" / "data"
DB_PATH = str(Path(os.path.dirname(__file__)) / ".." / "backend" / "coherent_connect.db")
RUN_DIR = str(DATA_DIR)

t_start = time.time()
layer_times = {}


def log(msg):
    elapsed = time.time() - t_start
    print(f"  [{elapsed:6.1f}s] {msg}")


def layer_start(name):
    print(f"\n{'='*100}")
    print(f"  LAYER: {name}")
    print(f"{'='*100}")
    return time.time()


def layer_end(name, t0, result_summary):
    elapsed = time.time() - t0
    layer_times[name] = elapsed
    print(f"\n  RESULT: {result_summary} ({elapsed:.1f}s)")


# ═══════════════════════════════════════════════════════════════
# LAYER 1: Check articles + embeddings + clusters + trends (cached)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Articles + Embeddings + Clustering + Trends (CACHED)")

import sqlite3
import numpy as np

conn = sqlite3.connect(DB_PATH)
article_count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
conn.close()

embeddings = np.load(str(DATA_DIR / "shared_embeddings.npy"))
trends_tree = json.loads((DATA_DIR / "shared_trends_tree.json").read_text(encoding="utf-8"))

# Count trends
def count_leaves(node):
    children = node.get("children", [])
    if not children:
        return 1
    return sum(count_leaves(c) for c in children)

num_trends = count_leaves(trends_tree)

log(f"Articles: {article_count}")
log(f"Embeddings: {embeddings.shape}")
log(f"Trends: {num_trends} leaves")

layer_end("Cached data", t0, f"{article_count} articles, {embeddings.shape[0]} embeddings, {num_trends} trends")


# ═══════════════════════════════════════════════════════════════
# LAYER 2: Impact Mapping (FRESH — OpenAI only, no Groq/Gemini)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Impact Mapping (OpenAI gpt-4o-mini, 2 hops)")

from backend.trends.impact_mapper import _collect_trends, build_graph

trends_to_map = []
_collect_trends(trends_tree, 0, trends_to_map, max_depth=2)
log(f"Trends to map: {len(trends_to_map)} (macro + micro)")

# Limit to 5 trends for the test to save cost
test_trends = trends_to_map[:5]
log(f"Testing with {len(test_trends)} trends (capped for cost)")

graph = build_graph()
impacts = []
for i, trend in enumerate(test_trends):
    log(f"  Mapping {i+1}/{len(test_trends)}: {trend.get('label', '')[:50]}")
    try:
        final = graph.invoke({
            "trends_to_process": [trend], "current_index": 0, "current_trend": None,
            "direct_industries": [], "indirect_industries": [],
            "results": [], "error": None,
        })
        if final.get("results"):
            impacts.extend(final["results"])
    except Exception as e:
        log(f"  ERROR: {e}")

total_industries = sum(
    len(imp.get("direct_industries", [])) + len(imp.get("indirect_industries", []))
    for imp in impacts
)

layer_end("Impact Mapping", t0, f"{len(impacts)} impacts, {total_industries} total industries")

# Show sample
for imp in impacts[:2]:
    d = len(imp.get("direct_industries", []))
    i = len(imp.get("indirect_industries", []))
    log(f"  {imp.get('trend_label', '')[:50]}: {d} direct + {i} indirect")


# ═══════════════════════════════════════════════════════════════
# LAYER 3: Company Discovery (Google News RSS + LLM)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Company Discovery (Google News RSS + LLM extraction)")

# Extract industries from impacts
all_industries = []
for imp in impacts:
    for key in ("direct_industries", "indirect_industries"):
        for ind in imp.get(key, []):
            name = ind.get("name", ind) if isinstance(ind, dict) else str(ind)
            if name and name not in all_industries:
                all_industries.append(name)

log(f"Industries from impacts: {len(all_industries)}")
# Cap at 5 industries for test
test_industries = all_industries[:5]
log(f"Testing with {len(test_industries)} industries")

from backend.trends.google_news_discovery import discover_companies_from_news

news_companies = discover_companies_from_news(
    test_industries, on_progress=log, min_mentions=1, max_per_industry=20,
)

total_companies = sum(len(v) for v in news_companies.values())
log(f"Companies discovered: {total_companies} across {len(test_industries)} industries")

layer_end("Company Discovery", t0, f"{total_companies} companies from {len(test_industries)} industries")


# ═══════════════════════════════════════════════════════════════
# LAYER 4: Contact Finding (Hunter free + Apollo free, 0 reveals)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Contact Finding (Hunter + Apollo, 0 reveals)")

from backend.enrichment.company_finder import find_people_for_company, _guess_company_domain

# Pick top 10 companies by mentions
all_cos = []
for ind, cos in news_companies.items():
    for c in cos:
        all_cos.append({**c, "industry": ind})
all_cos.sort(key=lambda x: -x.get("mentions", 1))
test_cos = all_cos[:10]

contacts_found = 0
companies_with_email = 0
for comp in test_cos:
    name = comp["name"]
    domain = _guess_company_domain(name)
    contacts = find_people_for_company(name, domain, max_n=5, allow_reveal=False)
    has_email = any(c.get("email") for c in contacts)
    if has_email:
        companies_with_email += 1
    contacts_found += len(contacts)
    comp["contacts"] = contacts
    comp["domain"] = domain
    email_tag = "EMAIL" if has_email else "no email"
    log(f"  {name[:35]:35s} | {len(contacts)} contacts | {email_tag} | domain={domain}")

layer_end("Contact Finding", t0,
          f"{contacts_found} contacts across {len(test_cos)} companies, {companies_with_email} with email")


# ═══════════════════════════════════════════════════════════════
# LAYER 5: Lead Generation (dynamic confidence)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Lead Generation (dynamic confidence scoring)")

from backend.synthesis.lead_generator import compute_lead_confidence

leads = []
for comp in test_cos:
    contacts = comp.get("contacts", [])
    first_contact = contacts[0] if contacts else {}

    confidence = compute_lead_confidence(
        hop=1,
        silhouette=0.25,  # simulated — real value comes from trend tree
        has_email=bool(first_contact.get("email")),
        email_verified=first_contact.get("verified", False),
        email_confidence_raw=first_contact.get("email_confidence", 0),
        description_len=len(comp.get("name", "")),
        news_count=comp.get("mentions", 1),
        has_causal_chain=True,
    )

    lead = {
        "company_name": comp["name"],
        "industry": comp.get("industry", ""),
        "contact_name": first_contact.get("name", ""),
        "contact_role": first_contact.get("title", ""),
        "contact_email": first_contact.get("email", ""),
        "confidence": confidence,
        "mentions": comp.get("mentions", 1),
        "domain": comp.get("domain", ""),
        "hop": 1,
        "lead_type": "opportunity",
    }
    leads.append(lead)

leads.sort(key=lambda x: -x["confidence"])

log(f"Generated {len(leads)} leads")
log(f"Confidence range: {min(l['confidence'] for l in leads)} - {max(l['confidence'] for l in leads)}")
for l in leads[:5]:
    log(f"  [{l['confidence']:.2f}] {l['company_name'][:30]:30s} | {l['contact_role'][:25]:25s} | {l['contact_email'] or 'no email'}")

layer_end("Lead Generation", t0, f"{len(leads)} leads, confidence {min(l['confidence'] for l in leads):.2f}-{max(l['confidence'] for l in leads):.2f}")


# ═══════════════════════════════════════════════════════════════
# LAYER 6: Product Matching + Email Generation (3 sample emails)
# ═══════════════════════════════════════════════════════════════
t0 = layer_start("Product Matching + Email Generation (3 emails)")

from backend.product.catalog import extract_text_from_pdf, extract_product_catalog, match_product_to_lead
from backend.email.engine import build_email_prompt
import feedparser
from urllib.parse import quote_plus

# Load CMI catalog
pdf_path = str(DATA_DIR / "Strategic Intelligence Servcies - CMI_compressed (1).pdf")
try:
    raw_text = extract_text_from_pdf(pdf_path)
    catalog = extract_product_catalog(raw_text, company_name="Coherent Market Insights")
    log(f"Product catalog: {len(catalog.get('products', []))} products extracted from PDF")
except Exception as e:
    log(f"PDF extraction failed: {e}, using fallback catalog")
    catalog = {"products": [{"name": "Market Intelligence Report", "description": "Comprehensive market analysis",
                             "target_industries": [], "target_roles": [], "pain_points_solved": [],
                             "differentiators": ["Data-driven insights"], "use_cases": []}]}

user_profile = {
    "own_company": "Coherent Market Insights",
    "own_products": catalog.get("products", []),
    "user_name": "Ujjwal",
}

# Generate emails for top 3 leads
async def gen_emails():
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    for lead in leads[:3]:
        # Match product
        match = match_product_to_lead(lead, catalog)
        lead["_matched_product"] = match.get("product")
        lead["service_pitch"] = match.get("pitch", "")
        matched_name = match.get("product", {}).get("name", "?")

        # Fetch news
        try:
            url = f"https://news.google.com/rss/search?q={quote_plus(lead['company_name'])}+India&hl=en-IN&gl=IN&ceid=IN:en"
            feed = feedparser.parse(url)
            news = [{"title": e.get("title", ""), "source": e.get("source", {}).get("title", "")}
                    for e in feed.get("entries", [])[:5]]
        except Exception:
            news = []

        lead["company_news"] = news
        lead["company_description"] = news[0]["title"] if news else ""
        lead["_outreach_tone"] = "executive"
        lead["trigger_event"] = lead.get("industry", "")
        lead["trend_title"] = lead.get("industry", "")
        lead["pain_point"] = ""
        lead["reason_relevant"] = ""
        lead["causal_chain"] = []
        lead["buying_signals"] = ""
        lead["trigger_type"] = ""

        trend = {"title": lead.get("industry", ""), "summary": ""}
        prompt = build_email_prompt(lead, trend, user_profile, "industry_first")

        resp = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "system", "content": "Return valid JSON only."},
                      {"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            temperature=0.6, max_tokens=500,
        )
        result = json.loads(resp.choices[0].message.content)

        log(f"\n  {lead['company_name']} -> {lead['contact_role'] or 'Decision Maker'}")
        log(f"  Product: {matched_name} (match: {match.get('match_reason', '?')})")
        log(f"  Subject: {result.get('subject_line', '')}")
        body = result.get("email_body", "")
        for line in body.split("\n")[:8]:
            log(f"    {line}")
        if len(body.split("\n")) > 8:
            log(f"    ...")

        # Validate
        has_product = matched_name.lower().split()[0] in body.lower() if matched_name != "?" else True
        has_company = lead["company_name"].lower().split()[0] in body.lower()
        log(f"  CHECK: product mentioned={has_product}, company mentioned={has_company}")

asyncio.run(gen_emails())

layer_end("Email Generation", t0, "3 emails generated")


# ═══════════════════════════════════════════════════════════════
# SUMMARY
# ═══════════════════════════════════════════════════════════════
total_time = time.time() - t_start

print(f"\n{'='*100}")
print(f"END-TO-END TEST COMPLETE")
print(f"{'='*100}")
print(f"\n  Total time: {total_time:.0f}s ({total_time/60:.1f} min)")
print(f"\n  Layer timings:")
for name, elapsed in layer_times.items():
    print(f"    {name:45s} {elapsed:6.1f}s")
print(f"\n  Pipeline flow:")
print(f"    {article_count} articles -> {embeddings.shape[0]} embeddings -> {num_trends} trends")
print(f"    -> {len(impacts)} impacts -> {len(all_industries)} industries")
print(f"    -> {total_companies} companies -> {contacts_found} contacts")
print(f"    -> {len(leads)} leads -> 3 personalized emails")
print(f"\n  API spend:")
print(f"    OpenAI: ~$0.10 (5 impact maps + 5 industry discovery + catalog + 3 emails)")
print(f"    Tavily: $0")
print(f"    Apollo: 0 credits (free search only)")
print(f"    Hunter: ~{len(test_cos)} requests")
