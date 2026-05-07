"""Step-by-step: Embed → Cluster → Discover Trends on fresh 2015 articles."""
import sys, os, json, time
sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

from pathlib import Path
from backend.config import get_settings, KEYWORDS

settings = get_settings()
db_path = settings.db_path
run_dir = str(Path(settings.data_dir) / "step_test")
Path(run_dir).mkdir(parents=True, exist_ok=True)

t_start = time.time()

def ts():
    return f"[{time.time()-t_start:6.1f}s]"

# ═══════════════════════════════════════════════════════════════
# STEP 1: Embed
# ═══════════════════════════════════════════════════════════════
print("=" * 100)
print("STEP 1: EMBEDDING")
print("=" * 100)
from backend.trends.embedder import EmbedderStep
step = EmbedderStep()
context = {"db_path": db_path, "run_dir": run_dir, "run_id": "step_test", "settings": settings, "articles_collected": 2015}
t0 = time.time()
context = step.run(context, lambda msg: print(f"  {ts()} {msg}"))
print(f"\n  Embedding done in {time.time()-t0:.1f}s")
print(f"  Articles embedded: {context.get('articles_embedded', '?')}")

# ═══════════════════════════════════════════════════════════════
# STEP 2: Cluster
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 2: CLUSTERING")
print("=" * 100)
from backend.trends.clusterer import ClustererStep
step = ClustererStep()
t0 = time.time()
context = step.run(context, lambda msg: print(f"  {ts()} {msg}"))
print(f"\n  Clustering done in {time.time()-t0:.1f}s")
print(f"  Clusters: {context.get('num_clusters', '?')}")
print(f"  Silhouette: {context.get('silhouette_score', '?')}")

# ═══════════════════════════════════════════════════════════════
# STEP 3: Discover Trends
# ═══════════════════════════════════════════════════════════════
print(f"\n{'='*100}")
print("STEP 3: TREND DISCOVERY")
print("=" * 100)
from backend.trends.trend_discoverer import TrendDiscovererStep
step = TrendDiscovererStep()
t0 = time.time()
context = step.run(context, lambda msg: print(f"  {ts()} {msg}"))
print(f"\n  Trends done in {time.time()-t0:.1f}s")
print(f"  Trends discovered: {context.get('num_trends', '?')}")

# ═══════════════════════════════════════════════════════════════
# ANALYZE RESULTS
# ═══════════════════════════════════════════════════════════════
tree = context.get("trends_tree")
if not tree:
    tree_path = Path(run_dir) / "trends_tree.json"
    if tree_path.exists():
        tree = json.loads(tree_path.read_text(encoding="utf-8"))

if tree:
    print(f"\n{'='*100}")
    print("TREND ANALYSIS")
    print("=" * 100)

    leaves = []
    def walk(node, depth=0):
        children = node.get("children", [])
        if not children:
            leaves.append({
                "label": node.get("label", "")[:60],
                "sil": node.get("silhouette"),
                "size": node.get("size", 0),
                "depth": depth,
            })
        for c in children:
            walk(c, depth+1)
    walk(tree)

    sils = [l["sil"] for l in leaves if l["sil"] is not None]
    print(f"\n  Leaf trends: {len(leaves)}")
    print(f"  Silhouette: min={min(sils):.3f} max={max(sils):.3f} avg={sum(sils)/len(sils):.3f}")

    # Quality buckets
    for name, lo, hi in [("Garbage <0.10", -1, 0.1), ("Borderline 0.10-0.20", 0.1, 0.2),
                          ("Decent 0.20-0.40", 0.2, 0.4), ("Strong 0.40+", 0.4, 2)]:
        count = sum(1 for s in sils if lo <= s < hi)
        articles = sum(l["size"] for l in leaves if l["sil"] is not None and lo <= l["sil"] < hi)
        print(f"    {name:25s}: {count:3d} trends, {articles:5d} articles")

    # Show all trends grouped by depth
    print(f"\n  ALL TRENDS (by silhouette):")
    for l in sorted(leaves, key=lambda x: -(x["sil"] or 0)):
        sil_str = f"{l['sil']:.3f}" if l["sil"] is not None else "None"
        print(f"    sil={sil_str:6s} size={l['size']:4d} d={l['depth']} {l['label']}")

    # Topic diversity check
    print(f"\n  TOPIC DIVERSITY:")
    topic_words = {}
    for l in leaves:
        for word in l["label"].lower().split()[:3]:
            if len(word) > 3:
                topic_words[word] = topic_words.get(word, 0) + 1
    print(f"  Top topic words:")
    for word, cnt in sorted(topic_words.items(), key=lambda x: -x[1])[:15]:
        print(f"    {cnt:3d}x {word}")

total = time.time() - t_start
print(f"\n{'='*100}")
print(f"TOTAL TIME: {total:.0f}s ({total/60:.1f} min)")
print(f"{'='*100}")
