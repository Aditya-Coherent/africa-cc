"""Pilot: Niche industry → hot leads with news context."""
import sys, os, json, time, feedparser
from urllib.parse import quote_plus
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))
from openai import OpenAI

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

niche_industries = [
    "Nutraceutical manufacturers in India",
    "Drone delivery startups in India",
    "Green hydrogen electrolyzer manufacturers in India",
]

print("=" * 100)
print("PILOT: Niche industry → companies with news + hot lead insights")
print("=" * 100)

for industry in niche_industries:
    print(f"\n{'='*80}")
    print(f"  INDUSTRY: {industry}")
    print(f"{'='*80}")

    t0 = time.time()

    # Broader queries — core keywords only
    core = industry.lower().replace("in india", "").replace("manufacturers", "").replace("startups", "").strip()
    queries = [
        f"{core} India",
        f"{core} India company",
        f"{core} India startup",
        f"{core} India market growth",
        f"{core} India manufacturing",
    ]

    all_headlines = []
    seen = set()
    for q in queries:
        url = f"https://news.google.com/rss/search?q={quote_plus(q.strip())}&hl=en-IN&gl=IN&ceid=IN:en"
        feed = feedparser.parse(url)
        for e in feed.get("entries", []):
            title = e.get("title", "")
            if title and title not in seen:
                seen.add(title)
                all_headlines.append(title)

    print(f"  Headlines: {len(all_headlines)}")

    if not all_headlines:
        print(f"  No news found")
        continue

    # LLM: extract niche companies strictly
    headlines_text = "\n".join(f"- {h[:120]}" for h in all_headlines[:100])

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": f"""I need companies in this SPECIFIC niche: "{industry}"

News headlines (from broader search):
{headlines_text}

Extract ONLY companies that fit this exact niche. Be strict:
- A generic pharma company does NOT qualify as "nutraceutical manufacturer"
- A general tech company does NOT qualify as "drone delivery startup"
- Must actually operate in this specific sub-sector

Return JSON: {{"companies": [{{"name": "Company", "headline": "the news headline", "why_relevant": "why they fit THIS niche"}}]}}

Return empty list if no companies fit."""}],
        temperature=0.1,
        max_tokens=2000,
    )

    companies = json.loads(resp.choices[0].message.content).get("companies", [])
    elapsed = time.time() - t0

    print(f"  Companies found: {len(companies)} in {elapsed:.0f}s")

    for i, c in enumerate(companies[:10]):
        print(f"\n    {i+1}. {c.get('name', '?')}")
        print(f"       News: {c.get('headline', '')[:70]}")
        print(f"       Why:  {c.get('why_relevant', '')[:70]}")

    # Hot lead insights for top 3
    if companies[:3]:
        print(f"\n  HOT LEADS:")
        for c in companies[:3]:
            resp2 = client.chat.completions.create(
                model="gpt-4o-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": f"""Hot lead brief for "{c.get('name','')}" in "{industry}".
News: {c.get('headline', '')}
Return JSON: {{"company_size": "large|mid|sme|startup", "why_hot": "why hot lead NOW (1-2 sentences)", "pain_point": "their specific challenge", "buying_signal": "what suggests readiness to buy"}}"""}],
                temperature=0.3,
                max_tokens=200,
            )
            insight = json.loads(resp2.choices[0].message.content)
            print(f"\n    [{insight.get('company_size','?'):7s}] {c.get('name','?')}")
            print(f"    WHY HOT: {insight.get('why_hot','')[:90]}")
            print(f"    PAIN:    {insight.get('pain_point','')[:80]}")
            print(f"    SIGNAL:  {insight.get('buying_signal','')[:80]}")
