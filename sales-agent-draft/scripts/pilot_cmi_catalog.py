"""Pilot: Extract CMI product catalog from real PDF and match to leads."""
import sys, os, json, asyncio, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

api_key = os.getenv("OPENAI_API_KEY")

from backend.product.catalog import extract_text_from_pdf, extract_product_catalog, match_product_to_lead

pdf_path = os.path.join(os.path.dirname(__file__), "..", "backend", "data",
                         "Strategic Intelligence Servcies - CMI_compressed (1).pdf")

# ═══════════════════════════════════════════════════════════════
# STEP 1: Extract text from real PDF
# ═══════════════════════════════════════════════════════════════
print("=" * 100)
print("STEP 1: Extract text from CMI PDF")
print("=" * 100)

t0 = time.time()
raw_text = extract_text_from_pdf(pdf_path)
extract_time = time.time() - t0
print(f"  Pages: 12")
print(f"  Text extracted: {len(raw_text)} chars in {extract_time:.1f}s")
print(f"  Preview: {raw_text[:200]}...")

# ═══════════════════════════════════════════════════════════════
# STEP 2: LLM structured extraction
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 2: LLM extracts structured product catalog")
print("=" * 100)

t0 = time.time()
catalog = extract_product_catalog(raw_text, company_name="Coherent Market Insights", api_key=api_key)
catalog_time = time.time() - t0

print(f"\n  Extraction time: {catalog_time:.1f}s")
print(f"  Company: {catalog.get('company_overview', 'N/A')}")
print(f"  Products/Services found: {len(catalog.get('products', []))}")

for i, p in enumerate(catalog.get("products", [])):
    print(f"\n  {'─'*80}")
    print(f"  Product {i+1}: {p.get('name', '?')}")
    print(f"    Description:    {p.get('description', '')[:120]}")
    print(f"    Industries:     {', '.join(p.get('target_industries', [])[:6])}")
    print(f"    Roles:          {', '.join(p.get('target_roles', [])[:5])}")
    print(f"    Pains solved:   {', '.join(p.get('pain_points_solved', [])[:4])}")
    print(f"    Differentiators:{', '.join(p.get('differentiators', [])[:3])}")
    print(f"    Use cases:      {', '.join(p.get('use_cases', [])[:3])}")

# ═══════════════════════════════════════════════════════════════
# STEP 3: Match to real leads across different industries
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 3: Match CMI products to leads")
print("=" * 100)

test_leads = [
    {
        "company_name": "Sun Pharma",
        "contact_role": "VP Strategy",
        "trend_title": "Pharma Biosimilar Market Growth in India",
        "pain_point": "Need clinical trial intelligence for biosimilar pipeline decisions",
        "reason_relevant": "Major pharma company expanding biosimilar portfolio",
    },
    {
        "company_name": "Tata Consumer Products",
        "contact_role": "Head of Market Research",
        "trend_title": "FMCG Premiumization Trend in India",
        "pain_point": "Lack of granular demand analysis across tier-2/3 cities",
        "reason_relevant": "FMCG company expanding distribution to smaller cities",
    },
    {
        "company_name": "Bajaj Finance",
        "contact_role": "Chief Strategy Officer",
        "trend_title": "NBFC Digital Transformation",
        "pain_point": "Need competitive intelligence on fintech disruptors",
        "reason_relevant": "NBFC facing competition from digital lenders",
    },
    {
        "company_name": "Snowman Logistics",
        "contact_role": "VP Business Development",
        "trend_title": "Cold Chain Infrastructure Expansion",
        "pain_point": "Identifying procurement opportunities in pharma cold chain",
        "reason_relevant": "Cold chain company looking to expand pharma vertical",
    },
    {
        "company_name": "Daikaffil Chemicals",
        "contact_role": "Managing Director",
        "trend_title": "Specialty Chemicals Export Growth via China+1",
        "pain_point": "Need export market sizing for EU and US specialty chemicals",
        "reason_relevant": "Mid-sized chemical company exploring export markets",
    },
]

for lead in test_leads:
    match = match_product_to_lead(lead, catalog, api_key=api_key)
    product = match.get("product", {})
    print(f"\n  {lead['company_name']} ({lead['contact_role']})")
    print(f"    Context: {lead['trend_title']}")
    print(f"    Pain:    {lead['pain_point'][:60]}")
    print(f"    MATCHED: {product.get('name', '?')}")
    print(f"    Reason:  {match['match_reason']} (score={match['match_score']})")
    print(f"    Pitch:   {match.get('pitch', '')[:80]}")
    lead["_matched_product"] = product
    lead["service_pitch"] = match.get("pitch", "")

# ═══════════════════════════════════════════════════════════════
# STEP 4: Generate emails for 3 leads
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 4: Generate emails with matched CMI products")
print("=" * 100)

from backend.email.engine import build_email_prompt
import feedparser
from urllib.parse import quote_plus

user_profile = {
    "own_company": "Coherent Market Insights",
    "own_products": catalog.get("products", []),
    "user_name": "Ujjwal",
}


async def generate():
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key)

    for lead in test_leads[:3]:
        # Fetch real news
        url = f"https://news.google.com/rss/search?q={quote_plus(lead['company_name'])}+India&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            feed = feedparser.parse(url)
            news = [{"title": e.get("title", ""), "source": e.get("source", {}).get("title", "")}
                    for e in feed.get("entries", [])[:5]]
        except Exception:
            news = []

        lead["company_news"] = news
        lead["company_description"] = news[0]["title"] if news else ""
        lead["_outreach_tone"] = "executive"
        lead["trigger_event"] = lead["trend_title"]
        lead["lead_type"] = "opportunity"
        lead["causal_chain"] = []
        lead["buying_signals"] = ""
        lead["trigger_type"] = ""
        lead["contact_name"] = lead["contact_role"].split()[-1]

        trend = {"title": lead["trend_title"], "summary": lead["trend_title"]}
        prompt = build_email_prompt(lead, trend, user_profile, "industry_first")

        resp = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Return valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.6,
            max_tokens=500,
        )
        result = json.loads(resp.choices[0].message.content)
        matched_name = lead.get("_matched_product", {}).get("name", "?")

        print(f"\n  {'='*80}")
        print(f"  {lead['company_name']} -> {lead['contact_role']}")
        print(f"  Matched: {matched_name}")
        print(f"  Subject: {result.get('subject_line', '')}")
        print(f"  {'='*80}")
        print(result.get("email_body", ""))

asyncio.run(generate())
