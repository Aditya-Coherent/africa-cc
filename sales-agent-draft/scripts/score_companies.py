"""Score all discovered companies using parallel LLM calls."""
import sys, json, os, csv, time, asyncio

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

api_key = os.getenv("OPENAI_API_KEY")

# Load companies
csv_path = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "discovered_companies_9q.csv")
with open(csv_path, "r", encoding="utf-8") as f:
    all_companies = list(csv.DictReader(f))

print(f"Loaded {len(all_companies)} companies")
print("=" * 110)
print("PARALLEL LLM SCORING: size + buying intent + correct industry + reality check")
print("=" * 110)

# Build batches of 25
batches = []
for i in range(0, len(all_companies), 25):
    batches.append((i, all_companies[i:i+25]))

print(f"  Batches: {len(batches)}, Concurrency: 10")


async def score_batch(batch_idx, batch, client, sem):
    company_list = [
        {"name": c["Company Name"], "assigned_industry": c["Primary Industry"],
         "mentions": int(c.get("News Mentions", 1))}
        for c in batch
    ]
    prompt = (
        "For each Indian company, provide:\n"
        '1. "size": "large" (NSE/BSE top 500, revenue >5000Cr) OR "mid" (revenue 100-5000Cr) OR "sme" (<100Cr) OR "unknown"\n'
        '2. "buying_intent": 1-5 (5=actively expanding/hiring, 1=stable/shrinking)\n'
        '3. "correct_industry": ONLY change if the assigned_industry is CLEARLY WRONG '
        '(e.g. a cement company listed under Banking). Do NOT rename synonyms '
        '(e.g. "Specialty Chemicals" and "Chemicals" are the same — keep the assigned one). '
        'If the assigned_industry is broadly correct, keep it exactly as-is.\n'
        '4. "is_real": true if confident this is a real Indian company. '
        'If you have never heard of it but the name sounds like a real business, mark true. '
        'Only mark false for obvious non-companies (news sites, generic phrases, people names).\n\n'
        f"Companies:\n{json.dumps(company_list)}\n\n"
        'Return JSON: {"scores": [{"name": "...", "size": "...", "buying_intent": 1-5, "correct_industry": "...", "is_real": true|false}]}\n'
        'Be conservative with corrections — only fix clear mismatches, not minor label differences.'
    )

    async with sem:
        try:
            resp = await client.chat.completions.create(
                model="gpt-4o-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=3000,
            )
            scores = json.loads(resp.choices[0].message.content).get("scores", [])
            if batch_idx % 10 == 0:
                print(f"    Batch {batch_idx}/{len(batches)} done ({len(scores)} scored)")
            return batch_idx, scores
        except Exception as e:
            print(f"    Batch {batch_idx} failed: {e}")
            return batch_idx, []


async def run_all():
    from openai import AsyncOpenAI
    client = AsyncOpenAI(api_key=api_key)
    sem = asyncio.Semaphore(10)

    tasks = [score_batch(idx, batch, client, sem) for idx, batch in batches]

    t0 = time.time()
    results = await asyncio.gather(*tasks)
    elapsed = time.time() - t0

    print(f"\n  All {len(results)} batches done in {elapsed:.1f}s")
    return results, elapsed


results, elapsed = asyncio.run(run_all())

# Merge
llm_lookup = {}
for _, scores in results:
    for s in scores:
        llm_lookup[s["name"].lower().strip()] = s

print(f"  LLM scored: {len(llm_lookup)}/{len(all_companies)}")

# Combined scoring
for c in all_companies:
    norm = c["Company Name"].lower().strip()
    llm = llm_lookup.get(norm, {})

    mentions = int(c.get("News Mentions", 1))
    has_cross = bool(c.get("Other Industries", "").strip())

    # Rule (0-50)
    rule = (40 if mentions >= 5 else 30 if mentions >= 3 else 20 if mentions >= 2 else 10)
    if has_cross:
        rule += 10

    size = llm.get("size", "unknown")
    buying = llm.get("buying_intent", 3)
    is_real = llm.get("is_real", True)
    correct_ind = llm.get("correct_industry", c["Primary Industry"])

    size_score = {"mid": 30, "sme": 20, "large": 15, "unknown": 5}.get(size, 5)
    intent_score = min(20, buying * 4)
    freshness = min(10, mentions * 2)
    real_penalty = 0 if is_real else -30

    combined = rule + size_score + intent_score + freshness + real_penalty

    c["rule_score"] = rule
    c["size"] = size
    c["buying_intent"] = buying
    c["is_real"] = is_real
    c["correct_industry"] = correct_ind
    c["industry_corrected"] = correct_ind.lower().strip() != c["Primary Industry"].lower().strip()
    c["freshness"] = freshness
    c["combined_score"] = combined

all_companies.sort(key=lambda x: -x["combined_score"])

# ── Print results ──
print(f"\n{'='*110}")
print(f"RESULTS: {len(all_companies)} scored in {elapsed:.1f}s, ~${len(batches)*0.001:.3f}")
print(f"{'='*110}")

print(f"\n  SIZE:")
for sz in ["mid", "large", "sme", "unknown"]:
    n = sum(1 for c in all_companies if c["size"] == sz)
    print(f"    {sz:8s}: {n:5d} ({100*n/len(all_companies):.0f}%)")

real = sum(1 for c in all_companies if c["is_real"])
print(f"\n  REAL: {real}, SUSPECT: {len(all_companies)-real} ({100*(len(all_companies)-real)/len(all_companies):.1f}%)")

corrected = sum(1 for c in all_companies if c["industry_corrected"])
print(f"  INDUSTRY CORRECTED: {corrected} ({100*corrected/len(all_companies):.1f}%)")

print(f"\n  TIERS:")
for lo, hi, label in [(90,999,"Elite 90+"), (70,89,"Strong 70-89"), (50,69,"Good 50-69"), (30,49,"Fair 30-49"), (0,29,"Low <30")]:
    n = sum(1 for c in all_companies if lo <= c["combined_score"] <= hi)
    mid_n = sum(1 for c in all_companies if lo <= c["combined_score"] <= hi and c["size"] == "mid")
    print(f"    {label:18s}: {n:5d} total, {mid_n:4d} mid-sized")

print(f"\n  TOP 50:")
print(f"  {'Rk':>3s} {'Sc':>4s} {'Sz':>5s} {'BI':>3s} {'Fr':>3s} {'R':>2s} {'Company':35s} {'Correct Industry':25s}")
print(f"  {'-'*3} {'-'*4} {'-'*5} {'-'*3} {'-'*3} {'-'*2} {'-'*35} {'-'*25}")
for i, c in enumerate(all_companies[:50]):
    r = "Y" if c["is_real"] else "N"
    print(f"  {i+1:3d} {c['combined_score']:4d} {c['size']:>5s} {c['buying_intent']:3d} {c['freshness']:3d} {r:>2s} {c['Company Name'][:35]:35s} {c['correct_industry'][:25]}")

# Mid-sized top 30
mid = [c for c in all_companies if c["size"] == "mid" and c["is_real"]]
print(f"\n  TOP 30 MID-SIZED ({len(mid)} total real mid-sized):")
for i, c in enumerate(mid[:30]):
    fix = f" [was: {c['Primary Industry'][:15]}]" if c["industry_corrected"] else ""
    print(f"    {i+1:3d}. [{c['combined_score']:3d}] {c['Company Name'][:35]:35s} {c['correct_industry'][:25]}{fix}")

# Write CSV
out_path = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "scored_companies.csv")
with open(out_path, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["Rank","Company","Score","Size","Buying Intent","Freshness","Is Real",
                "Original Industry","Correct Industry","Industry Fixed","News Mentions"])
    for i, c in enumerate(all_companies):
        w.writerow([i+1, c["Company Name"], c["combined_score"], c["size"],
                     c["buying_intent"], c["freshness"], c["is_real"],
                     c["Primary Industry"], c["correct_industry"],
                     c["industry_corrected"], c.get("News Mentions",1)])

print(f"\n  CSV: {out_path}")
