"""
Industry Impact Mapper — self-contained LangGraph pipeline step.

For each macro/micro trend, uses OpenAI gpt-4o-mini to map:
  - Direct impact industries (niche, country-specific)
  - Indirect impact industries (first-order: supply/demand chain)
  - Second-order indirect industries

After extraction, enriches each trend with sales intelligence (pain_points,
target_roles, causal_chain, service_match, trigger_type, buying_signals) via
a single gpt-4o-mini call.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from backend.config import get_settings, get_active_country_name, get_active_country_code
from backend.enrichment.common import log

logger = logging.getLogger(__name__)

MAX_TRENDS_DEFAULT = 50


# ---------------------------------------------------------------------------
# STATE
# ---------------------------------------------------------------------------
class IndustryEntry(TypedDict):
    name: str
    reasoning: str


class ImpactState(TypedDict):
    trends_to_process: list[dict]
    current_index: int
    current_trend: dict | None
    direct_industries: list[IndustryEntry]
    indirect_industries: list[IndustryEntry]
    results: list[dict]
    error: str | None


# ---------------------------------------------------------------------------
# COLLECT TRENDS FROM TREE
# ---------------------------------------------------------------------------
def _collect_trends(node: dict, depth: int, out: list[dict], max_depth: int = 99) -> None:
    """Collect LEAF nodes only — these are the most specific, actionable trends.

    Parent nodes (which have children) are umbrella categories too broad for company discovery.
    Leaf nodes are the actual trends: "Green Ammonia Supply Agreements", not "Renewable Energy".
    """
    children = node.get("children", [])

    if depth < 1:
        # Root node — just recurse
        for ch in children:
            _collect_trends(ch, depth + 1, out, max_depth)
        return

    if not children:
        # LEAF node — this is an actual trend, collect it
        label = node.get("label") or "Unnamed"
        desc = node.get("description") or ""
        sample = node.get("sample_titles") or []
        size = node.get("size", 0)

        # Skip tiny leaves (< 3 articles) — not enough signal
        if size < 3:
            return

        out.append({
            "label": label,
            "description": desc,
            "depth": depth,
            "sample_titles": sample[:10],
            "size": size,
            "silhouette": node.get("silhouette"),
        })
    else:
        # Parent node — recurse into children, don't collect this node
        for ch in children:
            _collect_trends(ch, depth + 1, out, max_depth)


# ---------------------------------------------------------------------------
# LLM CLIENT — OpenAI only
# ---------------------------------------------------------------------------
def _get_openai_client():
    from openai import OpenAI
    settings = get_settings()
    if not settings.openai_api_key or settings.openai_api_key.startswith("your_"):
        raise ValueError("Set OPENAI_API_KEY in .env")
    return OpenAI(api_key=settings.openai_api_key)


def _parse_industry_list(text: str) -> list[IndustryEntry]:
    """Parse LLM output into list of {name, reasoning}."""
    entries: list[IndustryEntry] = []
    text = text.strip()
    # Try markdown list or numbered: "- Industry (reasoning)" or "1. Industry: reasoning"
    blocks = re.split(r"\n\s*[\n\-*]\s*|\n\d+[\.\)]\s*", text)
    for block in blocks:
        block = block.strip()
        if not block or len(block) < 4:
            continue
        # Split on first colon or dash to get name / reasoning
        if ":" in block:
            name, _, reason = block.partition(":")
            name, reason = name.strip(), reason.strip()
        elif "\u2014" in block or " - " in block:
            parts = re.split(r"\s+[\u2014\-]\s+", block, 1)
            name = parts[0].strip() if parts else block
            reason = parts[1].strip() if len(parts) > 1 else ""
        else:
            name = block[:80].strip()
            reason = block[80:].strip() if len(block) > 80 else ""
        if name:
            name = name.lstrip("-* ").strip()
            if name:
                entries.append({"name": name[:200], "reasoning": (reason or "")[:500]})
    return entries[:30]  # cap per layer


# ---------------------------------------------------------------------------
# SALES ENRICHMENT (single LLM call per trend)
# ---------------------------------------------------------------------------
def enrich_for_sales(
    trend_label: str,
    trend_desc: str,
    sample_titles: list[str],
    industries: list[str],
    user_products: list[dict],
) -> dict:
    """Single gpt-4o-mini call returning pain_points, target_roles, causal_chain,
    service_match, trigger_type, buying_signals. Returns {} on any failure."""
    from backend.cache import cache_key, cached_get, cached_set, TTL_LLM

    key = cache_key("enrich_sales_v5", trend_label, industries)
    cached = cached_get(key)
    if cached is not None:
        return cached

    settings = get_settings()
    if not settings.openai_api_key:
        return {}

    products_block = ""
    service_match_instruction = ""
    if user_products:
        products_block = f"\nSeller's products: {json.dumps(user_products[:5], default=str)}"
        first_name = (user_products[0].get("name") or "Product").replace('"', "'")
        service_match_instruction = (
            f'\nIMPORTANT: In service_match, use the EXACT product name "{first_name}" as the key.'
        )

    prompt = f"""Trend: {trend_label}
Context: {trend_desc}
Headlines: {json.dumps(sample_titles[:10])}
Impacted industries: {json.dumps(industries[:10])}{products_block}{service_match_instruction}

Return JSON:
{{
  "trigger_type": "funding|hiring|ma|product_launch|regulatory|expansion|partnership|disruption",
  "causal_chain": ["Step 1...", "Step 2...", "Step 3..."],
  "pain_points": {{"IndustryName": ["pain1", "pain2"]}},
  "target_roles": ["CTO", "VP Supply Chain"],
  "service_match": {{"<exact product name>": "how it addresses this specific pain"}},
  "buying_signals": "one sentence summary of purchase readiness indicators"
}}"""

    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)
        resp = client.chat.completions.create(
            model=settings.model_email,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You are a B2B sales intelligence analyst."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=800,
        )
        result = json.loads(resp.choices[0].message.content)
        # Force the actual product name as service_match key regardless of LLM output
        if user_products and result.get("service_match"):
            correct_name = (user_products[0].get("name") or "").strip()
            if correct_name:
                first_val = next(iter(result["service_match"].values()), "")
                result["service_match"] = {correct_name: first_val}
        cached_set(key, result, TTL_LLM)
        return result
    except json.JSONDecodeError as e:
        logger.error("enrich_for_sales: LLM returned invalid JSON for %r: %s", trend_label[:50], e)
        return {"_error": f"LLM returned invalid JSON: {e}", "_enrichment_failed": True}
    except Exception as e:
        logger.error("enrich_for_sales failed for %r: %s", trend_label[:50], e)
        return {"_error": str(e), "_enrichment_failed": True}


# ---------------------------------------------------------------------------
# NODES: EXTRACT DIRECT
# ---------------------------------------------------------------------------
def extract_direct(state: ImpactState) -> dict:
    trend = state.get("current_trend") or {}
    label = trend.get("label", "")
    desc = trend.get("description", "")
    samples = "\n".join(trend.get("sample_titles", [])[:5])
    settings = get_settings()
    country = get_active_country_name()

    prompt = f"""You are an expert on {country} industry and policy impact.

TREND: {label}
DESCRIPTION: {desc}
SAMPLE HEADLINES:
{samples}

Task: List ALL {country} industries/sectors that would be DIRECTLY affected by this trend. Be as niche and specific as possible (e.g. "Cotton yarn exporters in Tamil Nadu", "EV two-wheeler OEMs", "Pharma API manufacturers"). Focus only on {country}.

Include every industry with a clear, direct causal link to this trend. Do not artificially limit the list — if 20 industries are directly affected, list all 20.

Output format (one per line):
- Industry name: One concise sentence reasoning (max 25 words).

No preamble."""

    try:
        client = _get_openai_client()
        r = client.chat.completions.create(
            model=settings.model_impact,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=1500,
        )
        text = (r.choices[0].message.content or "").strip()
        entries = _parse_industry_list(text)
        if not entries:
            entries = [{"name": label, "reasoning": "Direct impact inferred from trend."}]
        return {"direct_industries": entries, "error": None}
    except Exception as e:
        logger.error("extract_direct failed: %s", e)
        return {"direct_industries": [], "error": str(e)}


# ---------------------------------------------------------------------------
# NODES: EXTRACT INDIRECT (first-order)
# ---------------------------------------------------------------------------
def extract_indirect(state: ImpactState) -> dict:
    trend = state.get("current_trend") or {}
    direct = state.get("direct_industries") or []
    direct_str = "\n".join(f"- {d.get('name', '')}" for d in direct[:20])
    label = trend.get("label", "")
    settings = get_settings()
    country = get_active_country_name()

    prompt = f"""You are an expert on {country} industry linkages.

TREND: {label}

DIRECT IMPACT INDUSTRIES (already listed):
{direct_str}

Task: List {country} industries/sectors that would be INDIRECTLY affected (first-order): they are affected because they supply to, buy from, or depend on the direct-impact industries above. Be niche and {country}-specific.

STRICT RULE: Only include an industry if you can explain a concrete supply-chain, procurement, or regulatory dependency on one of the direct-impact industries above. Do not include industries with vague or speculative connections.

Output format (one per line):
- Industry name: One concise sentence explaining the specific dependency (max 25 words).

Output up to 15 indirect industries. Quality over quantity — fewer strong connections beat many weak ones. No preamble."""

    try:
        client = _get_openai_client()
        r = client.chat.completions.create(
            model=settings.model_impact,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=1200,
        )
        text = (r.choices[0].message.content or "").strip()
        entries = _parse_industry_list(text)
        return {"indirect_industries": entries, "error": state.get("error")}
    except Exception as e:
        logger.error("extract_indirect failed: %s", e)
        return {"indirect_industries": [], "error": str(e)}


# ---------------------------------------------------------------------------
# NODES: SAVE RESULT AND ADVANCE
# ---------------------------------------------------------------------------
def save_and_advance(state: ImpactState) -> dict:
    trend = state.get("current_trend") or {}
    idx = state.get("current_index", 0)
    results = list(state.get("results") or [])

    results.append({
        "trend_label": trend.get("label", ""),
        "trend_description": trend.get("description", ""),
        "trend_depth": trend.get("depth", 0),
        "direct_industries": state.get("direct_industries") or [],
        "indirect_industries": state.get("indirect_industries") or [],
    })

    trends = state.get("trends_to_process") or []
    next_index = idx + 1
    next_trend = trends[next_index] if next_index < len(trends) else None

    return {
        "results": results,
        "current_index": next_index,
        "current_trend": next_trend,
        "direct_industries": [],
        "indirect_industries": [],
    }


def start(state: ImpactState) -> dict:
    trends = state.get("trends_to_process") or []
    if not trends:
        return {"current_trend": None}
    return {"current_trend": trends[0], "current_index": 0}


# ---------------------------------------------------------------------------
# BUILD GRAPH — 3 nodes: start → extract_direct → extract_indirect →
#                         save_and_advance → loop/END
# ---------------------------------------------------------------------------
def build_graph():
    workflow = StateGraph(ImpactState)

    workflow.add_node("start", start)
    workflow.add_node("extract_direct", extract_direct)
    workflow.add_node("extract_indirect", extract_indirect)
    workflow.add_node("save_and_advance", save_and_advance)

    workflow.add_edge(START, "start")
    workflow.add_edge("start", "extract_direct")
    workflow.add_edge("extract_direct", "extract_indirect")
    workflow.add_edge("extract_indirect", "save_and_advance")

    def next_trend_or_end(state: ImpactState):
        if state.get("current_trend") is not None:
            return "extract_direct"
        return END

    workflow.add_conditional_edges("save_and_advance", next_trend_or_end)

    return workflow.compile()


# ---------------------------------------------------------------------------
# PIPELINE STEP
# ---------------------------------------------------------------------------
class ImpactMapperStep:
    name = "mapping_impacts"
    progress_start = 70
    progress_end = 85

    def run(self, context: dict, on_progress: Callable[[str], None]) -> dict:
        if mock := context.get("_mock"):
            impacts_data = mock.load("impacts")
            log(on_progress, f"[MOCK] Loaded {len(impacts_data)} industry impacts")

            # Still enrich mock data for sales intelligence
            enrichments = self._enrich_impacts(impacts_data, context, on_progress)

            return {**context, "impacts_data": impacts_data,
                    "impacts_enrichment": enrichments,
                    "_step_summary": f"[MOCK] {len(impacts_data)} impacts, enriched {len(enrichments)}"}

        trends_path = context.get("trends_tree_path")
        if not trends_path:
            return {**context, "impacts_data": [], "_step_summary": "No trends to map"}

        tree = json.loads(Path(trends_path).read_text(encoding="utf-8"))
        trends: list = []
        _collect_trends(tree, 0, trends, max_depth=2)

        if not trends:
            log(on_progress, "No trends to process")
            return {**context, "impacts_data": [], "_step_summary": "No trends"}

        # Check shared impact cache
        run_dir = context["run_dir"]
        shared_dir = str(Path(run_dir).parent)
        shared_impacts = Path(shared_dir) / "shared_impacts.json"
        shared_enrichments = Path(shared_dir) / "shared_enrichments.json"
        shared_key_path = Path(shared_dir) / "shared_impacts_cache_key.txt"

        trend_labels = sorted(t.get("label", "") for t in trends)
        import hashlib
        trends_hash = hashlib.md5(json.dumps(trend_labels).encode()).hexdigest()[:16]

        if shared_impacts.exists() and shared_key_path.exists():
            cached_key = shared_key_path.read_text().strip()
            if cached_key == trends_hash:
                log(on_progress, "Impacts cached — reusing previous mapping")
                all_results = json.loads(shared_impacts.read_text(encoding="utf-8"))
                enrichments = {}
                if shared_enrichments.exists():
                    enrichments = json.loads(shared_enrichments.read_text(encoding="utf-8"))

                # Copy to run dir
                out = Path(run_dir) / "industry_impacts.json"
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_text(json.dumps(all_results, indent=2, ensure_ascii=False), encoding="utf-8")

                log(on_progress, f"Loaded {len(all_results)} cached impacts, {len(enrichments)} enrichments")
                return {**context, "impacts_data": all_results,
                        "impacts_enrichment": enrichments,
                        "_step_summary": f"Cached {len(all_results)} impacts, {len(enrichments)} enriched"}

        log(on_progress, f"Mapping impacts for {len(trends)} trends (parallel, 5 concurrent)...")
        graph = build_graph()
        all_results: list[dict] = []

        def _map_one(trend_with_idx):
            idx, trend = trend_with_idx
            try:
                final = graph.invoke({
                    "trends_to_process": [trend], "current_index": 0, "current_trend": None,
                    "direct_industries": [], "indirect_industries": [],
                    "results": [], "error": None,
                })
                return idx, final.get("results", [])
            except Exception as e:
                logger.warning("Impact mapping failed for trend %d: %s", idx, e)
                return idx, []

        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=10) as pool:
            futures = pool.map(_map_one, enumerate(trends))
            for idx, results in sorted(futures, key=lambda x: x[0]):
                all_results.extend(results)
                if results:
                    log(on_progress, f"  Mapped {idx+1}/{len(trends)}: {results[0].get('trend_label', '')[:50]}")

        enrichments = self._enrich_impacts(all_results, context, on_progress, trends)

        out = Path(context["run_dir"]) / "industry_impacts.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(all_results, indent=2, ensure_ascii=False), encoding="utf-8")

        # Save to shared cache
        try:
            import shutil
            shutil.copy2(str(out), str(shared_impacts))
            shared_enrichments.write_text(json.dumps(enrichments, ensure_ascii=False), encoding="utf-8")
            shared_key_path.write_text(trends_hash)
        except Exception:
            pass

        log(on_progress, f"Mapped {len(all_results)} impact sets, enriched {len(enrichments)}")
        return {**context, "impacts_data": all_results,
                "impacts_enrichment": enrichments,
                "_step_summary": f"Mapped {len(all_results)} impacts, enriched {len(enrichments)}"}

    def _enrich_impacts(
        self,
        impacts_data: list[dict],
        context: dict,
        on_progress: Callable[[str], None],
        trends: list[dict] | None = None,
    ) -> dict[str, dict]:
        """Enrich impacts with sales intelligence via gpt-4o-mini."""
        user_profile = context.get("user_profile", {})
        user_products = user_profile.get("own_products", [])
        enrichments: dict[str, dict] = {}

        for idx, result in enumerate(impacts_data[:20]):
            trend_label = result.get("trend_label", "")
            all_industries = [
                ind.get("name", "") for ind in
                result.get("direct_industries", []) + result.get("indirect_industries", [])
            ]
            sample_titles = []
            if trends:
                for t in trends:
                    if t.get("label") == trend_label:
                        sample_titles = t.get("sample_titles", [])
                        break

            log(on_progress, f"  Enriching {idx+1}/{min(len(impacts_data), 20)}: {trend_label[:50]}")
            enrichment = enrich_for_sales(
                trend_label=trend_label,
                trend_desc=result.get("trend_description", ""),
                sample_titles=sample_titles,
                industries=all_industries,
                user_products=user_products,
            )
            if enrichment:
                enrichments[trend_label] = enrichment
                result["enrichment"] = enrichment

        return enrichments
