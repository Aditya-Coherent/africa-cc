"""Pilot: Full product catalog flow — extract, match, email."""
import sys, os, json, asyncio, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

api_key = os.getenv("OPENAI_API_KEY")

from backend.product.catalog import extract_product_catalog, match_product_to_lead

# ═══════════════════════════════════════════════════════════════
# STEP 1: Simulate PDF content (ERP company with multiple modules)
# ═══════════════════════════════════════════════════════════════
sample_brochure = """
CloudERP Solutions — Enterprise Resource Planning for Growing Indian Businesses

About Us:
CloudERP Solutions is a Pune-based SaaS company providing cloud ERP solutions
tailored for mid-sized Indian enterprises. Our platform integrates seamlessly
with Indian banking systems, GST/TDS compliance, and supports multi-location
operations.

PRODUCT 1: CloudERP Finance & Accounting
Comprehensive financial management with automated GST filing, TDS computation,
bank reconciliation, and multi-entity consolidation. Real-time dashboards for
CFOs with drill-down from P&L to individual vouchers. Supports Indian GAAP
and Ind AS standards.
- Target: CFOs, Finance Heads, Controllers at mid-sized companies
- Industries: Manufacturing, Retail, Services, NBFC, Logistics
- Key pain: Manual GST returns, reconciliation errors, delayed MIS reports

PRODUCT 2: CloudERP Supply Chain & Inventory
End-to-end supply chain management with real-time inventory across warehouses,
automated PO generation, vendor rating system, and batch/lot tracking.
Integrates with barcode scanners and IoT sensors for temperature monitoring.
- Target: VP Operations, Supply Chain Heads, Plant Managers
- Industries: Manufacturing, Cold Chain, Food Processing, Pharma, Chemicals
- Key pain: Disconnected warehouse systems, stockouts, manual tracking

PRODUCT 3: CloudERP HR & Payroll
Complete HRMS with attendance, leave, payroll (PF/ESI/TDS compliant),
recruitment pipeline, performance management, and employee self-service portal.
Supports multi-location payroll with state-specific compliance.
- Target: HR Directors, CHRO, Admin Heads
- Industries: IT Services, Manufacturing, Retail, Hospitality, BPO
- Key pain: Manual payroll processing, compliance penalties, attrition tracking

PRODUCT 4: CloudERP CRM & Sales
Lead management, quotation builder, order tracking, and customer analytics.
Integrates with WhatsApp Business API for customer communication.
Territory-wise sales tracking with commission automation.
- Target: Sales Directors, VP Sales, Business Development Heads
- Industries: FMCG, Consumer Goods, SaaS, Real Estate, Insurance
- Key pain: Pipeline visibility, lost follow-ups, manual quotation process
"""

print("=" * 100)
print("STEP 1: Extract product catalog from brochure text")
print("=" * 100)

t0 = time.time()
catalog = extract_product_catalog(sample_brochure, company_name="CloudERP Solutions", api_key=api_key)
extract_time = time.time() - t0

print(f"\n  Extraction time: {extract_time:.1f}s")
print(f"  Company: {catalog.get('company_overview', 'N/A')}")
print(f"  Products found: {len(catalog.get('products', []))}")

for i, p in enumerate(catalog.get("products", [])):
    print(f"\n  Product {i+1}: {p.get('name', '?')}")
    print(f"    Description: {p.get('description', '')[:80]}...")
    print(f"    Industries:  {', '.join(p.get('target_industries', [])[:5])}")
    print(f"    Roles:       {', '.join(p.get('target_roles', [])[:4])}")
    print(f"    Pains:       {', '.join(p.get('pain_points_solved', [])[:3])}")


# ═══════════════════════════════════════════════════════════════
# STEP 2: Match products to different leads
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 2: Match products to leads")
print(f"{'='*100}")

test_leads = [
    {
        "company_name": "Snowman Logistics",
        "contact_role": "VP Operations",
        "trend_title": "Cold Chain Infrastructure Expansion",
        "pain_point": "Managing 40+ warehouses with disconnected systems",
    },
    {
        "company_name": "Vardhman Textiles",
        "contact_role": "Chief Financial Officer",
        "trend_title": "Indian Textile Export Growth",
        "pain_point": "Manual GST filing across multiple manufacturing locations",
    },
    {
        "company_name": "Lendingkart",
        "contact_role": "VP Sales",
        "trend_title": "NBFC Digital Transformation",
        "pain_point": "Pipeline visibility and lost follow-ups in loan origination",
    },
    {
        "company_name": "Data Patterns",
        "contact_role": "HR Director",
        "trend_title": "Defence Electronics Hiring Surge",
        "pain_point": "Scaling from 500 to 1200 employees with manual payroll",
    },
    {
        "company_name": "Ather Energy",
        "contact_role": "Head of Supply Chain",
        "trend_title": "EV Manufacturing Scale-up",
        "pain_point": "Batch tracking for battery components across vendors",
    },
]

for lead in test_leads:
    match = match_product_to_lead(lead, catalog, api_key=api_key)
    product = match.get("product", {})
    print(f"\n  {lead['company_name']} ({lead['contact_role']})")
    print(f"    Pain: {lead['pain_point'][:60]}")
    print(f"    MATCHED: {product.get('name', '?')} (score={match['match_score']}, reason={match['match_reason']})")
    print(f"    Pitch: {match.get('pitch', '')[:80]}")

    # Store match on lead for email generation
    lead["_matched_product"] = product
    lead["service_pitch"] = match.get("pitch", "")


# ═══════════════════════════════════════════════════════════════
# STEP 3: Generate emails with matched products
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 3: Generate emails with matched products")
print(f"{'='*100}")

from backend.email.engine import build_email_prompt

user_profile = {
    "own_company": "CloudERP Solutions",
    "own_products": catalog.get("products", []),
    "user_name": "Aditya",
}

async def generate_emails():
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key)

    for lead in test_leads[:3]:  # first 3 to save tokens
        lead["company_news"] = []
        lead["company_description"] = ""
        lead["_outreach_tone"] = "consultative"
        lead["trigger_event"] = lead["trend_title"]
        lead["lead_type"] = "opportunity"
        lead["reason_relevant"] = lead["pain_point"]
        lead["causal_chain"] = []
        lead["buying_signals"] = ""
        lead["trigger_type"] = ""
        lead["contact_name"] = lead["contact_role"].split()[-1]  # fake first name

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

        print(f"\n  {'─'*80}")
        print(f"  {lead['company_name']} → {lead['contact_role']} [Product: {matched_name}]")
        print(f"  Subject: {result.get('subject_line', '')}")
        print(f"  {'─'*80}")
        body = result.get("email_body", "")
        print(f"  {body}")

        # Check: does email mention the MATCHED product only?
        mentions_correct = matched_name.lower().split()[0] in body.lower() if matched_name != "?" else True
        other_products = [p["name"] for p in catalog.get("products", []) if p["name"] != matched_name]
        mentions_wrong = any(op.lower().split()[-1] in body.lower() for op in other_products)
        print(f"\n  CHECK: Mentions matched product: {'YES' if mentions_correct else 'NO'}")
        print(f"  CHECK: Mentions wrong product:   {'YES (BAD)' if mentions_wrong else 'NO (GOOD)'}")

asyncio.run(generate_emails())
