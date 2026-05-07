"""Pilot: Generate personalized emails for 3 Tier A companies with real news data."""
import sys, os, json, asyncio, time, feedparser
from urllib.parse import quote_plus

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from backend.email.engine import build_email_prompt, validate_email, FRAMEWORKS

api_key = os.getenv("OPENAI_API_KEY")

# 3 Tier A mid-sized companies with realistic lead data
test_leads = [
    {
        "company_name": "Shiprocket",
        "contact_name": "Tanmay Kumar",
        "contact_role": "Chief Financial Officer",
        "trend_title": "E-commerce Logistics Expansion in India",
        "trigger_event": "India e-commerce logistics market growing 25% YoY, driven by quick commerce and tier-2 city expansion",
        "pain_point": "Rising last-mile delivery costs eating into margins as order volumes scale",
        "lead_type": "opportunity",
        "reason_relevant": "Direct logistics provider facing cost pressure from rapid scaling",
        "service_pitch": "Our analytics platform reduces delivery cost per order by 18% through route optimization",
        "causal_chain": ["E-commerce growth", "More deliveries to tier-2/3 cities", "Last-mile costs increase 30%"],
        "buying_signals": "Shiprocket raised Series E, actively expanding warehouse network",
        "trigger_type": "expansion",
    },
    {
        "company_name": "Data Patterns",
        "contact_name": "Srinivasagopalan Rangarajan",
        "contact_role": "Chairman & Managing Director",
        "trend_title": "Defence Electronics Indigenization Push",
        "trigger_event": "India defence electronics market at $15B, government mandating 75% indigenous content by 2027",
        "pain_point": "Need to scale production capacity while maintaining military-grade quality standards",
        "lead_type": "opportunity",
        "reason_relevant": "Key defence electronics manufacturer benefiting from Make in India push",
        "service_pitch": "Our quality management system is used by 40+ defence OEMs for MIL-STD compliance",
        "causal_chain": ["Defence budget increase", "Indigenous content mandate", "Demand for local electronics manufacturing surges"],
        "buying_signals": "Data Patterns won Rs 380Cr order from Indian Navy, expanding Chennai facility",
        "trigger_type": "regulatory",
    },
    {
        "company_name": "Ather Energy",
        "contact_name": "Anoop Jain",
        "contact_role": "Chief IP Counsel",
        "trend_title": "EV Charging Infrastructure Expansion",
        "trigger_event": "India targets 1M EV charging stations by 2030, current penetration at 12%",
        "pain_point": "Patent landscape getting crowded as Chinese EV players enter India market",
        "lead_type": "opportunity",
        "reason_relevant": "Leading Indian EV manufacturer expanding charging grid nationally",
        "service_pitch": "Our IP analytics platform tracks 50K+ EV patents globally, identifies white spaces for filing",
        "causal_chain": ["EV adoption accelerates", "Chinese competitors file India patents", "IP protection becomes critical"],
        "buying_signals": "Ather filed 45 patents in 2025, opened new manufacturing plant in Hosur",
        "trigger_type": "expansion",
    },
]


def fetch_company_news(company_name, max_n=5):
    """Get real news for the company."""
    url = f"https://news.google.com/rss/search?q={quote_plus(company_name)}+India&hl=en-IN&gl=IN&ceid=IN:en"
    try:
        feed = feedparser.parse(url)
        headlines = []
        for e in feed.get("entries", [])[:max_n]:
            title = e.get("title", "")
            source = e.get("source", {}).get("title", "")
            if title:
                headlines.append({"title": title, "source": source})
        return headlines
    except:
        return []


async def main():
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key)

    print("=" * 110)
    print("PILOT: Email generation for 3 Tier A companies (with real news)")
    print("=" * 110)

    user_profile = {
        "own_company": "Coherent Market Insights",
        "own_products": [{"name": "Market Intelligence Platform", "features": "Real-time industry analysis, competitive tracking, lead scoring"}],
        "user_name": "Ujjwal",
    }

    for lead in test_leads:
        company = lead["company_name"]
        print(f"\n{'='*90}")
        print(f"  {company} -> {lead['contact_name']} ({lead['contact_role']})")
        print(f"{'='*90}")

        # Fetch real news
        news = fetch_company_news(company)
        lead["company_news"] = news
        lead["company_description"] = news[0]["title"] if news else ""
        lead["_outreach_tone"] = "executive" if "chief" in lead["contact_role"].lower() or "director" in lead["contact_role"].lower() else "consultative"

        print(f"\n  Recent news ({len(news)} headlines):")
        for n in news[:3]:
            title = n["title"][:80].encode("ascii", "replace").decode()
            print(f"    - {title}")

        # Build prompt
        trend = {
            "title": lead["trend_title"],
            "summary": lead["trigger_event"],
        }
        prompt = build_email_prompt(lead, trend, user_profile, "industry_first")

        # Generate email
        resp = await client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "Return valid JSON only. No markdown."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.6,
            max_tokens=400,
        )

        try:
            result = json.loads(resp.choices[0].message.content)
        except json.JSONDecodeError:
            print(f"  ERROR: Invalid JSON response")
            continue

        subject = result.get("subject_line", "")
        body = result.get("email_body", "")
        opening = result.get("opening_line", "")

        # Validate
        issues = validate_email(subject, body, company)

        print(f"\n  SUBJECT: {subject}")
        print(f"\n  OPENING: {opening}")
        print(f"\n  BODY:")
        for line in body.split("\n"):
            print(f"    {line}")

        print(f"\n  VALIDATION: {'PASS' if not issues else 'ISSUES: ' + '; '.join(issues)}")
        print(f"  Word count: {len(body.split())}")

        # Quality analysis
        body_lower = body.lower()
        has_company_ref = company.lower().split()[0] in body_lower
        has_trend_ref = any(w in body_lower for w in lead["trend_title"].lower().split()[:3])
        has_pain_ref = any(w in body_lower for w in ["cost", "margin", "scale", "patent", "quality", "capacity"])
        has_cta = "?" in body
        starts_about_them = not (body.strip().startswith("I ") or body.strip().startswith("We ") or body.strip().startswith("Our "))

        print(f"\n  QUALITY CHECK:")
        print(f"    Company referenced:  {'YES' if has_company_ref else 'NO'}")
        print(f"    Trend referenced:    {'YES' if has_trend_ref else 'NO'}")
        print(f"    Pain point touched:  {'YES' if has_pain_ref else 'NO'}")
        print(f"    CTA question:        {'YES' if has_cta else 'NO'}")
        print(f"    Starts about them:   {'YES' if starts_about_them else 'NO'}")


asyncio.run(main())
