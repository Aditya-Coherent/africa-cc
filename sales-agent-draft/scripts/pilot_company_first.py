"""Pilot: Company First mode — Google News alerts style."""
import sys, os, json, time, feedparser
from urllib.parse import quote_plus
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))
from openai import OpenAI
from concurrent.futures import ThreadPoolExecutor

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# Simulate user input
companies = ["Tata Steel", "Ola Electric", "Delhivery"]
focus_areas = ["IPO", "expansion"]

print("=" * 100)
print(f"COMPANY FIRST: {', '.join(companies)}")
print(f"FOCUS AREAS: {', '.join(focus_areas)}")
print("=" * 100)

for company in companies:
    t0 = time.time()
    print(f"\n{'='*80}")
    print(f"  {company}")
    print(f"{'='*80}")

    # Step 1: Fetch ALL news about this company (multiple query angles)
    queries = [
        f"{company}",
        f"{company} India",
        f"{company} business news",
        f"{company} quarterly results",
        f"{company} expansion investment",
    ]
    # Add focus area queries
    for fa in focus_areas:
        queries.append(f"{company} {fa}")

    all_headlines = []
    seen = set()

    def _fetch(q):
        url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        results = []
        try:
            feed = feedparser.parse(url)
            for e in feed.get("entries", []):
                title = e.get("title", "")
                pub = e.get("published", "")
                source = e.get("source", {}).get("title", "")
                link = e.get("link", "")
                if title:
                    results.append({"title": title, "source": source, "published": pub, "link": link})
        except:
            pass
        return results

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(_fetch, queries))

    for batch in results:
        for h in batch:
            if h["title"] not in seen:
                seen.add(h["title"])
                all_headlines.append(h)

    print(f"  Headlines: {len(all_headlines)}")

    # Step 2: LLM categorizes ALL news into signals
    headlines_text = "\n".join(f"- {h['title'][:120]} [{h['source'][:20]}]" for h in all_headlines[:150])

    resp = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": f"""Analyze these news headlines about "{company}" and categorize them.

Headlines:
{headlines_text}

For each distinct business event/signal, extract:
- "event": what happened (1 sentence)
- "category": one of: IPO, expansion, M&A, funding, partnership, earnings, product_launch, regulatory, leadership, market_move, other
- "sentiment": positive, negative, neutral
- "headline": the source headline

Return JSON: {{"signals": [{{"event": "...", "category": "...", "sentiment": "...", "headline": "..."}}]}}

Group similar headlines into single events. Max 20 signals."""}],
        temperature=0.2,
        max_tokens=3000,
    )

    signals = json.loads(resp.choices[0].message.content).get("signals", [])

    elapsed = time.time() - t0
    print(f"  Signals: {len(signals)} in {elapsed:.0f}s")

    # Step 3: Show all signals
    for i, sig in enumerate(signals):
        # Highlight if matches focus area
        is_focus = any(fa.lower() in sig.get("category", "").lower() for fa in focus_areas)
        marker = "★" if is_focus else " "
        sentiment_icon = {"positive": "↑", "negative": "↓", "neutral": "→"}.get(sig.get("sentiment", ""), "?")

        print(f"  {marker} {sentiment_icon} [{sig.get('category', '?'):15s}] {sig.get('event', '')[:70]}")

    # Step 4: Filter by focus areas
    if focus_areas:
        focused = [s for s in signals if any(fa.lower() in s.get("category", "").lower() for fa in focus_areas)]
        print(f"\n  FOCUS AREA MATCHES ({', '.join(focus_areas)}): {len(focused)}")
        for sig in focused:
            print(f"    ★ {sig.get('event', '')[:80]}")
            print(f"      Source: {sig.get('headline', '')[:70]}")

    # Step 5: Generate company brief
    resp2 = client.chat.completions.create(
        model="gpt-4o-mini",
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": f"""Based on these signals about {company}, generate a sales intelligence brief.

Signals:
{json.dumps(signals[:10])}

Return JSON: {{
  "company_summary": "2-3 sentences about what {company} is doing right now",
  "hot_signals": ["signal 1", "signal 2", "signal 3"],
  "pain_points": ["challenge 1", "challenge 2"],
  "buying_readiness": "high|medium|low",
  "recommended_approach": "1-2 sentences on how to approach them"
}}"""}],
        temperature=0.3,
        max_tokens=500,
    )

    brief = json.loads(resp2.choices[0].message.content)
    print(f"\n  BRIEF:")
    print(f"    Summary: {brief.get('company_summary', '')[:100]}")
    print(f"    Buying readiness: {brief.get('buying_readiness', '?')}")
    print(f"    Hot signals:")
    for s in brief.get("hot_signals", [])[:3]:
        print(f"      → {s[:70]}")
    print(f"    Pain points:")
    for p in brief.get("pain_points", [])[:2]:
        print(f"      → {p[:70]}")
    print(f"    Approach: {brief.get('recommended_approach', '')[:100]}")
