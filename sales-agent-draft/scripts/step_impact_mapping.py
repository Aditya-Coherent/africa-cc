"""Step: Impact mapping on fresh trends — parallel, OpenAI-only."""
import sys, os, json, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from backend.trends.impact_mapper import _collect_trends, build_graph

# Load trends from the step_test run
run_dir = os.path.join(os.path.dirname(__file__), "..", "backend", "data", "step_test")
tree_path = os.path.join(run_dir, "trends_tree.json")
tree = json.loads(Path(tree_path).read_text(encoding="utf-8"))

trends = []
_collect_trends(tree, 0, trends, max_depth=2)

print("=" * 100)
print(f"IMPACT MAPPING: {len(trends)} trends, parallel (5 concurrent), OpenAI gpt-4o-mini")
print("=" * 100)

graph = build_graph()
all_impacts = []
t0 = time.time()

def _map_one(args):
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
    results = list(pool.map(_map_one, enumerate(trends)))

for idx, res in sorted(results, key=lambda x: x[0]):
    all_impacts.extend(res)

elapsed = time.time() - t0

# Save impacts
impacts_path = os.path.join(run_dir, "industry_impacts.json")
with open(impacts_path, "w", encoding="utf-8") as f:
    json.dump(all_impacts, f, indent=2, ensure_ascii=False)

# Analyze
print(f"\n{'='*100}")
print(f"RESULTS: {len(all_impacts)} impacts in {elapsed:.0f}s ({elapsed/60:.1f} min)")
print(f"{'='*100}")

all_direct = []
all_indirect = []
for imp in all_impacts:
    direct = imp.get("direct_industries", [])
    indirect = imp.get("indirect_industries", [])
    all_direct.extend([d.get("name", "") if isinstance(d, dict) else d for d in direct])
    all_indirect.extend([d.get("name", "") if isinstance(d, dict) else d for d in indirect])

unique_direct = list(set(all_direct))
unique_indirect = list(set(all_indirect))
all_unique = list(set(all_direct + all_indirect))

print(f"\n  Total industry mentions: {len(all_direct)} direct + {len(all_indirect)} indirect")
print(f"  Unique industries: {len(unique_direct)} direct + {len(unique_indirect)} indirect = {len(all_unique)} total")

# Show each trend's mapping
print(f"\n  PER-TREND BREAKDOWN:")
for imp in all_impacts:
    label = imp.get("trend_label", "")[:50]
    d = len(imp.get("direct_industries", []))
    i = len(imp.get("indirect_industries", []))
    direct_names = [x.get("name","")[:30] if isinstance(x,dict) else x[:30] for x in imp.get("direct_industries",[])[:3]]
    print(f"    [{d:2d}d+{i:2d}i] {label:50s} | {', '.join(direct_names)}")

# Topic distribution of industries
print(f"\n  INDUSTRY TOPIC DISTRIBUTION:")
industry_words = {}
for name in all_unique:
    for word in name.lower().split():
        if len(word) > 3:
            industry_words[word] = industry_words.get(word, 0) + 1

for word, cnt in sorted(industry_words.items(), key=lambda x: -x[1])[:20]:
    print(f"    {cnt:3d}x {word}")
