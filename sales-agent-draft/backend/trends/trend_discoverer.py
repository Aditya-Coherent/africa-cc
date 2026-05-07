"""Trend discovery — hierarchical bisecting K-Means + GPT labeling.

Self-contained: all logic from legacy trends.py is inlined here.
No imports from legacy scripts.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from openai import OpenAI
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import silhouette_samples, silhouette_score
from sklearn.preprocessing import normalize

from backend.config import get_settings
from backend.enrichment.common import log, get_connection, preprocess_text

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# PARAMETERS
# ---------------------------------------------------------------------------

MAX_DEPTH = 4           # macro(1) -> micro(2) -> sub-micro(3) -> sub-sub(4)
FORCE_SPLIT_DEPTH = 2   # always split at depths 0 and 1
K_RANGE = (2, 7)        # test K=2..6 at each split


def _load_trend_params() -> tuple[int, float]:
    settings = get_settings()
    if settings.trends_use_tuning:
        return settings.trends_min_cluster_size, settings.trends_stop_threshold
    return 5, 0.15


_MIN_CS, _STOP = _load_trend_params()
MIN_CLUSTER_SIZE: int = _MIN_CS
STOP_THRESHOLD: float = _STOP


# ---------------------------------------------------------------------------
# DATA STRUCTURES
# ---------------------------------------------------------------------------

@dataclass
class TrendNode:
    label: str
    size: int
    depth: int
    node_type: str                          # "root", "macro_trend", "micro_trend", "sub_micro_trend", "leaf"
    top_terms: list[str] = field(default_factory=list)
    silhouette: float | None = None
    split_silhouette: float | None = None
    split_k: int | None = None
    description: str = ""
    article_ids: list[int] = field(default_factory=list)
    children: list[TrendNode] = field(default_factory=list)
    sample_titles: list[str] = field(default_factory=list)

    @property
    def is_leaf(self) -> bool:
        return len(self.children) == 0

    def flatten_article_ids(self) -> list[int]:
        if self.is_leaf:
            return list(self.article_ids)
        ids: list[int] = []
        for child in self.children:
            ids.extend(child.flatten_article_ids())
        return ids

    def to_dict(self) -> dict:
        d = {
            "label": self.label,
            "description": self.description,
            "size": self.size,
            "depth": self.depth,
            "type": self.node_type,
            "top_terms": self.top_terms,
            "silhouette": self.silhouette,
            "split_silhouette": self.split_silhouette,
            "split_k": self.split_k,
        }
        if self.is_leaf:
            d["article_ids"] = self.article_ids
            d["sample_titles"] = self.sample_titles
        else:
            d["children"] = [c.to_dict() for c in self.children]
        return d


# ---------------------------------------------------------------------------
# TEXT PREPROCESSING — uses shared preprocess_text from common.py
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# DATA LOADING
# ---------------------------------------------------------------------------

def load_all(db_path: str, run_dir: str) -> tuple[list[dict], np.ndarray]:
    conn = get_connection(db_path)
    rows = conn.execute(
        "SELECT id, title, summary, content, source, url, published_at FROM articles ORDER BY id"
    ).fetchall()
    conn.close()
    articles = [dict(r) for r in rows]

    run_path = Path(run_dir)
    embeddings = np.load(str(run_path / "embeddings.npy"))
    with open(str(run_path / "embeddings_ids.json")) as f:
        emb_ids = json.load(f)

    id_to_emb = {aid: i for i, aid in enumerate(emb_ids)}
    valid_arts = [a for a in articles if a["id"] in id_to_emb]
    valid_idx = [id_to_emb[a["id"]] for a in valid_arts]
    valid_emb = embeddings[valid_idx]

    return valid_arts, normalize(valid_emb)


# ---------------------------------------------------------------------------
# AUTO-LABELING
# ---------------------------------------------------------------------------

def label_cluster(articles: list[dict], n_terms: int = 6) -> tuple[str, list[str]]:
    docs = []
    for a in articles:
        raw = f"{a['title'] or ''} {a['summary'] or ''} {a['content'] or ''}"
        docs.append(preprocess_text(raw))

    if len(docs) < 2 or all(len(d) == 0 for d in docs):
        fallback = (articles[0]["title"] or "Unknown")[:40]
        return fallback, []

    try:
        vec = TfidfVectorizer(max_features=1000, min_df=1, max_df=0.9,
                              ngram_range=(1, 2), sublinear_tf=True)
        tfidf = vec.fit_transform(docs)
        terms = vec.get_feature_names_out()
        mean = np.asarray(tfidf.mean(axis=0)).flatten()
        top_idx = mean.argsort()[::-1][:n_terms]
        top_terms = [terms[i] for i in top_idx]
        label = " / ".join(top_terms[:3]).title()
        return label, list(top_terms)
    except Exception:
        fallback = (articles[0]["title"] or "Unknown")[:40]
        return fallback, []


# ---------------------------------------------------------------------------
# GPT-POWERED LABELING
# ---------------------------------------------------------------------------

def _gpt_label_node(client: OpenAI, titles: list[str], depth: int,
                    parent_label: str = "") -> tuple[str, str]:
    depth_name = {0: "overarching theme", 1: "macro trend",
                  2: "micro trend"}.get(depth, "sub-trend")

    sample = titles[:40]
    titles_block = "\n".join(f"- {t}" for t in sample)
    extra = f"\n(... and {len(titles) - 40} more articles)" if len(titles) > 40 else ""

    parent_ctx = ""
    if parent_label:
        parent_ctx = f'\nThis cluster is a sub-group of the parent trend: "{parent_label}".'

    prompt = (
        f"You are an expert business news analyst covering India.\n"
        f"Below are {len(titles)} article headlines from a single cluster.{parent_ctx}\n\n"
        f"Headlines:\n{titles_block}{extra}\n\n"
        f"Task:\n"
        f"1. Give this cluster a SHORT, specific {depth_name} name (3-8 words, no quotes).\n"
        f"   - Be specific: use sector names, company names, policy names if dominant.\n"
        f"   - Bad: 'Business News' or 'Market Updates'. Good: 'Defence Sector Deal Flow' or 'RBI Monetary Policy'.\n"
        f"2. Write a 1-sentence description (max 25 words) explaining the trend.\n\n"
        f"Reply EXACTLY in this format (no extra text):\n"
        f"NAME: <trend name>\n"
        f"DESC: <one sentence description>"
    )

    try:
        from backend.config import get_settings
        resp = client.chat.completions.create(
            model=get_settings().model_trend,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=120,
        )
        text = resp.choices[0].message.content.strip()
        name_line = ""
        desc_line = ""
        for line in text.split("\n"):
            if line.upper().startswith("NAME:"):
                name_line = line.split(":", 1)[1].strip().strip('"')
            elif line.upper().startswith("DESC:"):
                desc_line = line.split(":", 1)[1].strip()
        return name_line or "Unnamed Trend", desc_line or ""
    except Exception as e:
        logger.warning("GPT label failed: %s", e)
        return "Unnamed Trend", ""


def relabel_tree_with_gpt(node: TrendNode, client: OpenAI,
                          db_path: str, parent_label: str = "") -> None:
    """Label the tree with GPT — parallel within each depth level.

    Strategy: label the current node first (needs parent_label),
    then label all children concurrently (they all share the same parent_label).
    """
    from concurrent.futures import ThreadPoolExecutor, as_completed

    all_ids = node.flatten_article_ids()
    if not all_ids:
        return

    # Batch-fetch ALL titles for the entire subtree in one query
    conn = get_connection(db_path)
    rows = conn.execute(
        f"SELECT id, title FROM articles WHERE id IN ({','.join(['%s'] * len(all_ids))})",
        tuple(all_ids),
    ).fetchall()
    conn.close()
    id_to_title: dict[int, str] = {r["id"]: r["title"] for r in rows if r["title"]}

    def _get_titles(n: TrendNode) -> list[str]:
        return [id_to_title[aid] for aid in n.flatten_article_ids() if aid in id_to_title]

    def _label_subtree(n: TrendNode, p_label: str) -> None:
        """Label node, then label children in parallel."""
        titles = _get_titles(n)
        name, desc = _gpt_label_node(client, titles, n.depth, p_label)
        n.label = name
        n.description = desc
        logger.info("  %s[d%d] %s  --  %s", "  " * n.depth, n.depth, name, desc)

        if not n.children:
            return

        # Label all children concurrently (they share the same parent label)
        with ThreadPoolExecutor(max_workers=10) as pool:  # LLM concurrency cap
            futures = {pool.submit(_label_subtree, child, name): child for child in n.children}
            for fut in as_completed(futures):
                fut.result()  # propagate exceptions

    _label_subtree(node, parent_label)


# ---------------------------------------------------------------------------
# RECURSIVE BISECTING K-MEANS
# ---------------------------------------------------------------------------

def _depth_label(depth: int) -> str:
    return {0: "root", 1: "macro_trend", 2: "micro_trend"}.get(depth, "sub_micro_trend")


def _find_best_split(embeddings: np.ndarray) -> tuple[int, float, np.ndarray | None]:
    best_k = 2
    best_sil = -1.0
    best_labels: np.ndarray | None = None
    k_min, k_max = K_RANGE
    k_max = min(k_max, embeddings.shape[0])

    for k in range(k_min, k_max):
        if k >= embeddings.shape[0]:
            break
        km = KMeans(n_clusters=k, n_init=10, max_iter=300, random_state=42)
        labels = km.fit_predict(embeddings)
        if len(set(labels)) < 2:
            continue
        sil = silhouette_score(embeddings, labels, metric="cosine")
        if sil > best_sil:
            best_sil = sil
            best_k = k
            best_labels = labels

    return best_k, best_sil, best_labels


def discover_trends(
    articles: list[dict],
    embeddings: np.ndarray,
    depth: int = 0,
    parent_sil: float | None = None,
    indent: str = "",
) -> TrendNode:
    n = len(articles)
    label, top_terms = label_cluster(articles)
    node_type = _depth_label(depth)
    sample_titles = [a["title"] for a in articles[:5]]
    article_ids = [a["id"] for a in articles]

    # --- STOP: too few articles ---
    if n < MIN_CLUSTER_SIZE * 2:
        logger.info("%s[LEAF] %s (%d articles) -- too small to split", indent, label, n)
        return TrendNode(
            label=label, size=n, depth=depth, node_type=node_type,
            top_terms=top_terms, silhouette=parent_sil,
            article_ids=article_ids, sample_titles=sample_titles,
        )

    # --- STOP: max depth ---
    if depth >= MAX_DEPTH:
        logger.info("%s[LEAF] %s (%d articles) -- max depth reached", indent, label, n)
        return TrendNode(
            label=label, size=n, depth=depth, node_type=node_type,
            top_terms=top_terms, silhouette=parent_sil,
            article_ids=article_ids, sample_titles=sample_titles,
        )

    # --- Try splitting ---
    best_k, split_sil, split_labels = _find_best_split(embeddings)

    if split_labels is None:
        logger.info("%s[LEAF] %s (%d articles) -- split failed", indent, label, n)
        return TrendNode(
            label=label, size=n, depth=depth, node_type=node_type,
            top_terms=top_terms, silhouette=parent_sil,
            article_ids=article_ids, sample_titles=sample_titles,
        )

    # --- STOP: cluster is already cohesive (only at depth >= FORCE_SPLIT_DEPTH) ---
    if depth >= FORCE_SPLIT_DEPTH and parent_sil is not None and parent_sil >= STOP_THRESHOLD:
        logger.info("%s[LEAF] %s (%d articles, sil=%.3f) -- cohesive, no split",
                     indent, label, n, parent_sil)
        return TrendNode(
            label=label, size=n, depth=depth, node_type=node_type,
            top_terms=top_terms, silhouette=parent_sil,
            article_ids=article_ids, sample_titles=sample_titles,
        )

    if depth < FORCE_SPLIT_DEPTH:
        logger.info("%s[FORCE-SPLIT] %s (%d articles) -- forced split at depth %d",
                     indent, label, n, depth)

    # --- SPLIT ---
    action = "SPLIT" if depth > 0 else "ROOT"
    sil_str = f", parent_sil={parent_sil:.3f}" if parent_sil is not None else ""
    logger.info("%s[%s] %s (%d articles%s) -> K=%d, split_sil=%.3f",
                indent, action, label, n, sil_str, best_k, split_sil)

    node = TrendNode(
        label=label, size=n, depth=depth, node_type=node_type,
        top_terms=top_terms, silhouette=parent_sil,
        split_silhouette=split_sil, split_k=best_k,
    )

    sil_samples = silhouette_samples(embeddings, split_labels, metric="cosine")

    for cid in range(best_k):
        mask = split_labels == cid
        child_articles = [articles[i] for i in range(n) if mask[i]]
        child_embeddings = embeddings[mask]
        child_sil = float(sil_samples[mask].mean())

        child_node = discover_trends(
            child_articles, child_embeddings,
            depth=depth + 1, parent_sil=child_sil,
            indent=indent + "  ",
        )
        node.children.append(child_node)

    return node


# ---------------------------------------------------------------------------
# TREE OUTPUT
# ---------------------------------------------------------------------------

def tree_to_summary_lines(node: TrendNode, prefix: str = "", is_last: bool = True) -> list[str]:
    lines: list[str] = []
    connector = "`-- " if is_last else "|-- "
    sil_str = f"sil={node.silhouette:.3f}" if node.silhouette is not None else ""
    leaf_tag = " [LEAF]" if node.is_leaf else ""
    depth_tag = {"root": "", "macro_trend": "[Macro] ", "micro_trend": "[Micro] ",
                 "sub_micro_trend": "[Sub]   "}.get(node.node_type, "")

    lines.append(f"{prefix}{connector}{depth_tag}{node.label} ({node.size} articles, {sil_str}){leaf_tag}")

    cp = prefix + ("    " if is_last else "|   ")
    if node.description:
        lines.append(f"{cp}  {node.description}")

    if node.is_leaf and node.sample_titles:
        for t in node.sample_titles[:3]:
            lines.append(f"{cp}  > {(t or '')[:80]}")

    for i, child in enumerate(node.children):
        lines.extend(tree_to_summary_lines(child, cp, i == len(node.children) - 1))
    return lines


def _log_tree(node: TrendNode, prefix: str = "", is_last: bool = True) -> None:
    connector = "`-- " if is_last else "|-- "
    sil_str = f"sil={node.silhouette:.3f}" if node.silhouette is not None else ""
    split_str = f", split_sil={node.split_silhouette:.3f}" if node.split_silhouette else ""
    leaf_tag = "" if not node.is_leaf else " [LEAF]"
    depth_tag = {"root": "", "macro_trend": "[Macro] ", "micro_trend": "[Micro] ",
                 "sub_micro_trend": "[Sub]   "}.get(node.node_type, "")

    line = f"{prefix}{connector}{depth_tag}{node.label} ({node.size} articles, {sil_str}{split_str}){leaf_tag}"
    logger.info(line)

    child_prefix = prefix + ("    " if is_last else "|   ")
    if node.description:
        logger.info("%s  %s", child_prefix, node.description)

    if node.is_leaf and node.sample_titles:
        for t in node.sample_titles[:2]:
            safe = (t or "")[:75].encode("ascii", errors="replace").decode("ascii")
            logger.info("%s  > %s", child_prefix, safe)

    for i, child in enumerate(node.children):
        _log_tree(child, child_prefix, i == len(node.children) - 1)


# ---------------------------------------------------------------------------
# COLLECT TREND ASSIGNMENTS FOR DB
# ---------------------------------------------------------------------------

def _collect_assignments(node: TrendNode, macro: str = "", micro: str = "") -> list[dict]:
    assignments: list[dict] = []

    if node.depth == 0:
        current_macro = ""
        current_micro = ""
    elif node.depth == 1:
        current_macro = node.label
        current_micro = ""
    elif node.depth == 2:
        current_macro = macro
        current_micro = node.label
    else:
        current_macro = macro
        current_micro = micro if micro else node.label

    if node.is_leaf:
        for aid in node.article_ids:
            assignments.append({
                "id": aid,
                "trend_macro": current_macro or node.label,
                "trend_micro": current_micro or node.label,
            })
    else:
        for child in node.children:
            assignments.extend(_collect_assignments(child, current_macro, current_micro))

    return assignments


# ---------------------------------------------------------------------------
# SAVE TO DB + EXPORT
# ---------------------------------------------------------------------------

def save_to_db(db_path: str, assignments: list[dict]) -> None:
    conn = get_connection(db_path)
    # Columns created by init_db in collector.py — no ALTER TABLE needed

    for a in assignments:
        conn.execute(
            "UPDATE articles SET trend_macro=%s, trend_micro=%s WHERE id=%s",
            (a["trend_macro"], a["trend_micro"], a["id"]),
        )
    conn.commit()
    conn.close()
    logger.info("Saved trend_macro + trend_micro for %d articles to DB.", len(assignments))


def export_tree(root: TrendNode, run_dir: str) -> None:
    out = Path(run_dir)
    tree_dict = root.to_dict()
    tree_path = out / "trends_tree.json"
    tree_path.write_text(json.dumps(tree_dict, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Saved: %s", tree_path)

    lines = tree_to_summary_lines(root)
    summary_path = out / "trends_summary.txt"
    summary_path.write_text(
        "HIERARCHICAL TREND TREE\n" + "=" * 60 + "\n\n" + "\n".join(lines) + "\n",
        encoding="utf-8",
    )
    logger.info("Saved: %s", summary_path)


# ---------------------------------------------------------------------------
# POST-CLUSTERING CLEANUP — pool garbage leaves, re-cluster, remove noise
# ---------------------------------------------------------------------------

GARBAGE_THRESHOLD = 0.10   # leaves below this silhouette are "garbage"
MIN_POOL_SIZE = 10         # need at least this many articles to re-cluster
NOISE_THRESHOLD = 0.0      # per-article silhouette below this = noise


def cleanup_garbage_clusters(
    root: TrendNode,
    articles: list[dict],
    embeddings: np.ndarray,
) -> tuple[TrendNode, dict]:
    """Pool garbage leaf clusters, re-cluster them, remove noise articles.

    Returns (modified_root, stats_dict).
    """
    stats = {"garbage_leaves_before": 0, "garbage_articles": 0,
             "new_clusters": 0, "noise_removed": 0, "avg_sil_before": 0.0,
             "avg_sil_after": 0.0, "clean_articles": 0}

    # Build article lookup: id -> (article_dict, embedding_index)
    id_to_article = {a["id"]: a for a in articles}
    id_to_emb_idx = {a["id"]: i for i, a in enumerate(articles)}

    # Collect all garbage leaves
    garbage_leaves: list[TrendNode] = []
    _collect_garbage_leaves(root, garbage_leaves)

    stats["garbage_leaves_before"] = len(garbage_leaves)
    if len(garbage_leaves) < 2:
        logger.info("Cleanup: %d garbage leaves — nothing to merge", len(garbage_leaves))
        return root, stats

    # Pool article IDs from all garbage leaves
    garbage_ids: list[int] = []
    for leaf in garbage_leaves:
        garbage_ids.extend(leaf.article_ids)

    # Deduplicate (a single article could appear in overlapping nodes — shouldn't but be safe)
    garbage_ids = list(dict.fromkeys(garbage_ids))
    stats["garbage_articles"] = len(garbage_ids)

    if len(garbage_ids) < MIN_POOL_SIZE:
        logger.info("Cleanup: only %d garbage articles — too few to re-cluster", len(garbage_ids))
        return root, stats

    # Filter to articles with valid embeddings
    valid_ids = [aid for aid in garbage_ids if aid in id_to_emb_idx]
    if len(valid_ids) < MIN_POOL_SIZE:
        logger.info("Cleanup: only %d valid embeddings — skipping", len(valid_ids))
        return root, stats

    before_sils = [leaf.silhouette for leaf in garbage_leaves if leaf.silhouette is not None]
    stats["avg_sil_before"] = float(np.mean(before_sils)) if before_sils else 0.0

    # Extract embeddings for garbage articles
    emb_indices = [id_to_emb_idx[aid] for aid in valid_ids]
    pool_embeddings = embeddings[emb_indices]
    normed = normalize(pool_embeddings)

    # Find best K by silhouette
    best_k, best_sil, best_labels = 2, -1.0, None
    k_max = min(13, len(valid_ids) - 1)
    for k in range(2, max(3, k_max)):
        km = KMeans(n_clusters=k, n_init=10, max_iter=300, random_state=42)
        labels = km.fit_predict(normed)
        if len(set(labels)) < 2:
            continue
        sil = silhouette_score(normed, labels, metric="cosine")
        if sil > best_sil:
            best_sil = sil
            best_k = k
            best_labels = labels

    if best_labels is None:
        logger.info("Cleanup: re-clustering failed")
        return root, stats

    sil_samples_arr = silhouette_samples(normed, best_labels, metric="cosine")

    # Identify noise articles (negative silhouette)
    noise_mask = sil_samples_arr < NOISE_THRESHOLD
    noise_count = int(noise_mask.sum())
    stats["noise_removed"] = noise_count

    logger.info("Cleanup: pooled %d garbage articles -> re-clustered into K=%d (sil=%.4f), removing %d noise",
                len(valid_ids), best_k, best_sil, noise_count)

    # Build new leaf nodes from re-clustered groups
    new_children: list[TrendNode] = []
    for cid in range(best_k):
        mask = best_labels == cid
        # Exclude noise articles from this cluster
        cluster_ids = [
            valid_ids[i] for i in range(len(valid_ids))
            if mask[i] and not noise_mask[i]
        ]
        if len(cluster_ids) < 2:
            continue

        cluster_articles = [id_to_article[aid] for aid in cluster_ids if aid in id_to_article]
        if not cluster_articles:
            continue

        cluster_sil = float(sil_samples_arr[mask & ~noise_mask].mean()) if (mask & ~noise_mask).any() else 0.0
        label, top_terms = label_cluster(cluster_articles)
        sample_titles = [a["title"] for a in cluster_articles[:5]]

        child = TrendNode(
            label=label,
            size=len(cluster_articles),
            depth=2,  # these become micro-level nodes
            node_type="micro_trend",
            top_terms=top_terms,
            silhouette=cluster_sil,
            article_ids=cluster_ids,
            sample_titles=sample_titles,
        )
        new_children.append(child)

    if not new_children:
        logger.info("Cleanup: re-clustering produced no viable clusters")
        return root, stats

    stats["new_clusters"] = len(new_children)
    after_sils = [c.silhouette for c in new_children if c.silhouette is not None]
    stats["avg_sil_after"] = float(np.mean(after_sils)) if after_sils else 0.0
    stats["clean_articles"] = sum(c.size for c in new_children)

    # Remove garbage leaves from the tree and insert new children
    _remove_garbage_leaves(root, garbage_leaves)

    # Add new re-clustered nodes as a macro-level group under root
    reclustered_parent = TrendNode(
        label="Re-clustered Trends",
        size=stats["clean_articles"],
        depth=1,
        node_type="macro_trend",
        top_terms=[],
        silhouette=best_sil,
        split_silhouette=best_sil,
        split_k=best_k,
    )
    reclustered_parent.children = new_children
    root.children.append(reclustered_parent)

    # Update root size
    root.size = sum(c.size for c in root.children)

    logger.info("Cleanup complete: %d garbage leaves -> %d clean clusters, %d noise articles removed",
                len(garbage_leaves), len(new_children), noise_count)
    logger.info("Cleanup: avg silhouette %.4f -> %.4f (%.1fx improvement)",
                stats["avg_sil_before"], stats["avg_sil_after"],
                stats["avg_sil_after"] / max(stats["avg_sil_before"], 0.001))

    return root, stats


def _collect_garbage_leaves(node: TrendNode, out: list[TrendNode]) -> None:
    """Recursively collect leaf nodes with silhouette below GARBAGE_THRESHOLD."""
    if node.is_leaf:
        if node.silhouette is not None and node.silhouette < GARBAGE_THRESHOLD:
            out.append(node)
        return
    for child in node.children:
        _collect_garbage_leaves(child, out)


def _remove_garbage_leaves(node: TrendNode, garbage_set: list[TrendNode]) -> None:
    """Recursively remove garbage leaves from the tree.

    When a parent loses all children, it becomes a leaf itself (empty)
    and will be pruned if its parent is cleaned next.
    """
    garbage_ids_set = {id(g) for g in garbage_set}

    def _prune(n: TrendNode) -> None:
        # Remove direct garbage children
        n.children = [c for c in n.children if id(c) not in garbage_ids_set]
        # Recurse into remaining children
        for c in n.children:
            _prune(c)
        # Prune empty internal nodes (lost all their children)
        n.children = [c for c in n.children if c.is_leaf or len(c.children) > 0]
        # Update size
        if n.children:
            n.size = sum(c.size for c in n.children)

    _prune(node)


# ---------------------------------------------------------------------------
# COUNT TREE STATS
# ---------------------------------------------------------------------------

def _count_nodes(node: TrendNode) -> dict:
    stats = {"macro": 0, "micro": 0, "sub": 0, "leaves": 0, "total": 1}
    if node.is_leaf:
        stats["leaves"] = 1
    if node.depth == 1:
        stats["macro"] = 1
    elif node.depth == 2:
        stats["micro"] = 1
    elif node.depth >= 3:
        stats["sub"] = 1
    for child in node.children:
        cs = _count_nodes(child)
        for k in stats:
            stats[k] += cs[k]
    return stats


def _count_small_leaves(node: TrendNode, max_size: int = 3) -> int:
    if node.is_leaf:
        return 1 if node.size <= max_size else 0
    return sum(_count_small_leaves(c, max_size) for c in node.children)


def _count_trends(node: dict) -> int:
    children = node.get("children", [])
    return sum(_count_trends(c) for c in children) if children else 1


# ---------------------------------------------------------------------------
# MAIN RUN FUNCTION
# ---------------------------------------------------------------------------

def run(db_path: str, run_dir: str, do_plot: bool = False) -> TrendNode | None:
    settings = get_settings()

    logger.info("=" * 65)
    logger.info("  HIERARCHICAL TREND DISCOVERY  (GPT-powered labeling)")
    logger.info("  Stop threshold : silhouette >= %s", STOP_THRESHOLD)
    logger.info("  Min cluster    : %d articles", MIN_CLUSTER_SIZE)
    logger.info("  Max depth      : %d", MAX_DEPTH)
    logger.info("=" * 65)

    logger.info("[1/5] Loading articles + embeddings...")
    articles, embeddings = load_all(db_path, run_dir)
    logger.info("  %d articles, %d-dim embeddings", len(articles), embeddings.shape[1])

    logger.info("[2/6] Discovering trend hierarchy (silhouette-based splitting)...")
    root = discover_trends(articles, embeddings, depth=0)

    stats = _count_nodes(root)
    total_nodes = stats["macro"] + stats["micro"] + stats["sub"] + 1
    small_leaves = _count_small_leaves(root, max_size=3)
    logger.info("  Structure found: %d macro, %d micro, %d sub-micro, %d leaf nodes",
                stats["macro"], stats["micro"], stats["sub"], stats["leaves"])
    logger.info("  (Leaves with <=3 articles: %d — lower is cleaner)", small_leaves)

    logger.info("[3/6] Cleaning up garbage clusters (sil < %.2f)...", GARBAGE_THRESHOLD)
    root, cleanup_stats = cleanup_garbage_clusters(root, articles, embeddings)
    if cleanup_stats["garbage_leaves_before"] > 0:
        logger.info("  Garbage: %d leaves (%d articles) -> %d clean clusters (%d articles), %d noise removed",
                     cleanup_stats["garbage_leaves_before"], cleanup_stats["garbage_articles"],
                     cleanup_stats["new_clusters"], cleanup_stats["clean_articles"],
                     cleanup_stats["noise_removed"])
        logger.info("  Silhouette: %.4f -> %.4f",
                     cleanup_stats["avg_sil_before"], cleanup_stats["avg_sil_after"])
        # Recount after cleanup
        stats = _count_nodes(root)
        total_nodes = stats["macro"] + stats["micro"] + stats["sub"] + 1

    logger.info("[4/6] Relabeling %d nodes with OpenAI GPT...", total_nodes)
    client = OpenAI(api_key=settings.openai_api_key)
    relabel_tree_with_gpt(root, client, db_path)

    logger.info("[5/6] Final trend tree:")
    _log_tree(root)

    logger.info("[6/6] Saving results...")
    assignments = _collect_assignments(root)
    save_to_db(db_path, assignments)
    export_tree(root, run_dir)

    logger.info("=" * 65)
    logger.info("  DONE")
    logger.info("=" * 65)

    return root


# ---------------------------------------------------------------------------
# PIPELINE STEP
# ---------------------------------------------------------------------------

class TrendDiscovererStep:
    name = "discovering_trends"
    progress_start = 50
    progress_end = 70

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        if mock := context.get("_mock"):
            tree = mock.load("trends")
            num_trends = len(tree.get("children", []))
            out = Path(context["run_dir"])
            out.mkdir(parents=True, exist_ok=True)
            tree_path = out / "trends_tree.json"
            tree_path.write_text(json.dumps(tree, indent=2, ensure_ascii=False), encoding="utf-8")
            log(on_progress, f"[MOCK] Loaded {num_trends} trends")
            return {**context, "num_trends": num_trends, "trends_tree_path": str(tree_path),
                    "trends_tree": tree, "_step_summary": f"[MOCK] {num_trends} trends"}

        db_path = context["db_path"]
        run_dir = context["run_dir"]

        # Check shared trend cache (same embeddings → same trends)
        shared_dir = str(Path(run_dir).parent)
        shared_tree = Path(shared_dir) / "shared_trends_tree.json"
        shared_key_path = Path(shared_dir) / "shared_trends_cache_key.txt"
        emb_ids_path = Path(run_dir) / "embeddings_ids.json"

        if shared_tree.exists() and shared_key_path.exists() and emb_ids_path.exists():
            import hashlib
            current_key = hashlib.md5(emb_ids_path.read_bytes()).hexdigest()[:16]
            cached_key = shared_key_path.read_text().strip()
            if current_key == cached_key:
                log(on_progress, "Trends cached — reusing previous discovery")
                tree = json.loads(shared_tree.read_text(encoding="utf-8"))
                out = Path(run_dir)
                tree_path = out / "trends_tree.json"
                tree_path.write_text(json.dumps(tree, indent=2, ensure_ascii=False), encoding="utf-8")
                num_trends = _count_trends(tree)
                # Also copy summary
                shared_summary = Path(shared_dir) / "shared_trends_summary.txt"
                if shared_summary.exists():
                    (out / "trends_summary.txt").write_text(shared_summary.read_text(encoding="utf-8"), encoding="utf-8")
                log(on_progress, f"Loaded {num_trends} cached trends")
                return {**context, "num_trends": num_trends, "trends_tree_path": str(tree_path),
                        "trends_tree": tree, "_step_summary": f"Cached {num_trends} trends"}

        log(on_progress, "Discovering trends (hierarchical clustering + GPT labeling)...")
        root = run(db_path=db_path, run_dir=run_dir, do_plot=False)

        out = Path(run_dir)
        tree_path = out / "trends_tree.json"
        tree: dict | None = None
        num_trends = 0
        if tree_path.exists():
            tree = json.loads(tree_path.read_text(encoding="utf-8"))
            num_trends = _count_trends(tree)

            # Save to shared cache
            import hashlib, shutil
            if emb_ids_path.exists():
                shutil.copy2(str(tree_path), str(shared_tree))
                summary_path = out / "trends_summary.txt"
                if summary_path.exists():
                    shutil.copy2(str(summary_path), str(Path(shared_dir) / "shared_trends_summary.txt"))
                cache_key = hashlib.md5(emb_ids_path.read_bytes()).hexdigest()[:16]
                shared_key_path.write_text(cache_key)

        log(on_progress, f"Discovered {num_trends} trends")
        return {**context, "num_trends": num_trends, "trends_tree_path": str(tree_path),
                "trends_tree": tree, "_step_summary": f"Discovered {num_trends} trends"}
