"""industry_match.py — Industry-grounded lead generation.

Public entry point:
    run_industry_grounded_leads(industry, ...) -> dict

For a user-supplied industry name, this module:
  1. Calls niche_industry_discovery.discover_niche_companies(industry)
     → fresh trends + raw companies from Google News (no Postgres dependency)
  2. Enriches the top N companies via free_deep_research.run_free_deep_research
     (parallel, streamed via on_progress as each completes)
  3. Embeds company profiles + trend titles, scores (company × trend) by
     cosine_similarity * recency_decay
  4. For the top trends per company, calls get_company_specific_chain to
     produce a grounded "why now" sentence

Returns a single dict with full visibility into every section so the caller
can eyeball which trends were mapped, which companies enriched, which crawler
sources fired, which similarity scores survived, and which chains came back
empty.

Constraints (per spec):
  - Does NOT modify any existing pipeline file.
  - Does NOT import from email_brain.
  - Reuses backend.cache, backend.config, backend.enrichment.common.
  - Uses numpy for similarity (no faiss/pgvector).
  - All LLM calls cached via backend.cache.

Cost estimate per uncached call: ~$0.15-0.30, ~2-5 min wall time for 5 enrich.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable, Optional

import numpy as np
from openai import OpenAI

from backend.cache import TTL_LLM, cache_key, cached_get, cached_set
from backend.config import get_settings, get_active_country_name
from backend.enrichment.common import log
from backend.enrichment.niche_industry_discovery import discover_niche_companies

# ── Env propagation ──────────────────────────────────────────────────────
# Pydantic Settings loads OPENAI_API_KEY from .env into Settings but does NOT
# export it to os.environ.  smart_crawl + several lazy OpenAI() / AsyncOpenAI()
# clients downstream read directly from os.environ.  Export once at import.
_settings = get_settings()
if _settings.openai_api_key and not os.environ.get("OPENAI_API_KEY"):
    os.environ["OPENAI_API_KEY"] = _settings.openai_api_key

logger = logging.getLogger(__name__)

# ── Tunables (module-level so test scripts can monkeypatch) ──────────────
EMBED_MODEL = "text-embedding-3-small"
RECENCY_HALF_LIFE_DAYS = 30
DEFAULT_MAX_COMPANIES = 5
DEFAULT_MAX_TRENDS_PER_COMPANY = 2
DEFAULT_MIN_SIMILARITY = 0.30   # niche-discovery trend titles are short, scores tend to be modest
PROFILE_CHAR_CAP = 2400


# =========================================================================
# EMBEDDING HELPERS (cached)
# =========================================================================

def _openai_client() -> OpenAI:
    s = get_settings()
    if not s.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY not set")
    return OpenAI(api_key=s.openai_api_key)


def _embed_text(text: str) -> np.ndarray:
    """Embed a single text. Cached by text hash."""
    text = (text or "").strip()
    if not text:
        return np.zeros(1536, dtype=np.float32)
    key = cache_key("embed_v1", EMBED_MODEL, text)
    cached = cached_get(key)
    if cached is not None:
        return np.array(cached, dtype=np.float32)
    client = _openai_client()
    resp = client.embeddings.create(model=EMBED_MODEL, input=text[:8000])
    vec = resp.data[0].embedding
    cached_set(key, vec, TTL_LLM)
    return np.array(vec, dtype=np.float32)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na = float(np.linalg.norm(a))
    nb = float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _recency_decay(days: int, half_life: int = RECENCY_HALF_LIFE_DAYS) -> float:
    if days < 0:
        days = 0
    return math.exp(-days / half_life)


def _trend_age_days(trend: dict) -> int:
    """Try to derive an age from the trend's date_range. Fallback: 0 (assume fresh)."""
    rng = trend.get("date_range") or ""
    if "→" in rng:
        try:
            newest = rng.split("→")[-1].strip()
            dt = datetime.strptime(newest, "%Y-%m-%d").replace(tzinfo=timezone.utc)
            return max(0, (datetime.now(timezone.utc) - dt).days)
        except Exception:
            return 0
    return 0


# =========================================================================
# COMPANY PROFILE BUILDER
# =========================================================================

def _build_profile_string(enriched: dict, raw_company: dict) -> str:
    """Concatenate the most descriptive fields from the enrichment dict.

    Order: business description → industry → products → people → news → signals.
    Capped at PROFILE_CHAR_CAP characters.
    """
    parts: list[str] = []

    name = enriched.get("company_name") or raw_company.get("name") or ""
    parts.append(f"Company: {name}")

    # Long-form synthesised report has the richest description
    md = enriched.get("report_markdown") or ""
    if md:
        # First ~800 chars usually contains the company summary section
        parts.append(md[:1200])

    target_industry = enriched.get("target_industry") or raw_company.get("industry") or ""
    if target_industry:
        parts.append(f"Industry: {target_industry}")

    # Pull a few key fields out of sources_data if present
    sd = enriched.get("sources_data") or {}
    wiki = sd.get("wikipedia") or {}
    if isinstance(wiki, dict) and wiki.get("summary"):
        parts.append(f"Wikipedia: {wiki['summary'][:400]}")

    sg = sd.get("scrapegraph") or sd.get("smart_crawl") or {}
    if isinstance(sg, dict):
        for k in ("description", "products", "customers", "markets"):
            v = sg.get(k)
            if v:
                parts.append(f"{k.capitalize()}: {json.dumps(v)[:400]}")

    # Headlines from the niche discovery (signals what the company is doing right now)
    hls = raw_company.get("headlines") or []
    if hls:
        parts.append("Recent mentions: " + " | ".join(hls[:5]))

    sigs = raw_company.get("signals") or []
    if sigs:
        parts.append("Signals: " + ", ".join(s for s in sigs if s)[:400])

    return "\n".join(p for p in parts if p)[:PROFILE_CHAR_CAP]


# =========================================================================
# ENRICHMENT (one company at a time, async)
# =========================================================================

async def _enrich_one_company(
    raw_company: dict,
    on_progress: Optional[Callable[[str], None]],
) -> dict:
    """Run free_deep_research for a single company and return a debug-rich dict."""
    from backend.enrichment.free_deep_research import run_free_deep_research

    name = raw_company.get("name", "")
    industry = raw_company.get("industry", "")
    t0 = time.time()
    log(on_progress, f"  [enrich] START  {name}")
    try:
        intel = await run_free_deep_research(
            company_name=name,
            target_industry=industry,
            anchors={"country": get_active_country_name(), "industry": industry},
        )
    except Exception as e:
        log(on_progress, f"  [enrich] FAIL   {name} ({e})")
        return {
            "raw": raw_company,
            "enriched": {},
            "error": str(e),
            "elapsed_sec": round(time.time() - t0, 1),
            "sources_gathered": [],
        }

    elapsed = round(time.time() - t0, 1)
    sources = intel.get("sources_gathered", []) or []
    md_len = len(intel.get("report_markdown", "") or "")
    sd = intel.get("sources_data") or {}
    crawl_used = "smart_crawl" in sd or "scrapegraph" in sd
    crawl_status = "OK" if crawl_used else "skipped"
    log(
        on_progress,
        f"  [enrich] DONE   {name}  ({elapsed}s, sources={len(sources)}, "
        f"report={md_len}c, smart_crawl={crawl_status})",
    )
    return {
        "raw": raw_company,
        "enriched": intel,
        "error": None,
        "elapsed_sec": elapsed,
        "sources_gathered": sources,
        "report_markdown_len": md_len,
        "smart_crawl_fired": crawl_used,
    }


async def _enrich_all(
    companies: list[dict],
    on_progress: Optional[Callable[[str], None]],
    concurrency: int = 3,
) -> list[dict]:
    """Enrich all companies with bounded concurrency. Streams progress as each completes."""
    sem = asyncio.Semaphore(concurrency)

    async def _bounded(c):
        async with sem:
            return await _enrich_one_company(c, on_progress)

    tasks = [asyncio.create_task(_bounded(c)) for c in companies]
    results: list[dict] = []
    for fut in asyncio.as_completed(tasks):
        results.append(await fut)
    return results


# =========================================================================
# PER-COMPANY CAUSAL CHAIN  (Deliverable 3)
# =========================================================================

_CHAIN_PROMPT = """You are a B2B sales analyst. Generate a 2-sentence chain explaining
why this trend matters to THIS specific company.

COMPANY FACTS:
{facts}

TREND:
- Title: {trend_title}
- Summary: {trend_summary}
- Type: {trend_type}
- Sample headlines:
{headlines}

RULES:
- Use ONLY the facts provided above. Do not invent customers, geographies, products, or relationships.
- Sentence 1 must name the trend's first-order effect on the company's customers, markets, or inputs.
- Sentence 2 must name the second-order effect on THIS company, citing a specific company fact verbatim.
- If the trend has no plausible causal link to this company's actual customers, geographies, or inputs, return:
    {{"chain": "", "confidence": "low", "binding_facts": []}}
  Do not strain to find a connection that isn't there. Returning empty is the correct answer when the link is weak.

Return JSON:
{{
  "chain": "Sentence 1. Sentence 2.",
  "confidence": "high" | "medium" | "low",
  "binding_facts": ["fact1 from company", "fact2 from company"]
}}

confidence rubric:
- "high"  = both sentences cite a concrete company fact (named customer, named product, named geography)
- "medium"= only one sentence cites a concrete fact
- "low"   = unable to ground; chain must be empty string
"""


def get_company_specific_chain(
    company_facts: dict,
    trend: dict,
    *,
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    """Generate a grounded 2-sentence causal chain for one (company, trend) pair.

    company_facts: dict with at least 'company_name' and 'profile_string'.
    trend: dict from niche_industry_discovery with title/summary/sample_headlines.

    Returns: {"chain": str, "confidence": "high"|"medium"|"low", "binding_facts": list[str]}
    Cached.
    """
    name = company_facts.get("company_name", "")
    title = trend.get("title", "")
    key = cache_key("company_chain_v3", name, title)
    cached = cached_get(key)
    if cached is not None:
        return cached

    facts = company_facts.get("profile_string", "")[:PROFILE_CHAR_CAP]
    headlines = "\n".join(f"- {h}" for h in (trend.get("sample_headlines") or [])[:5]) or "- (none)"

    prompt = _CHAIN_PROMPT.format(
        facts=facts,
        trend_title=title,
        trend_summary=trend.get("summary", ""),
        trend_type=trend.get("trend_type", ""),
        headlines=headlines,
    )

    settings = get_settings()
    client = _openai_client()
    log(on_progress, f"  [chain] {name[:40]} × {title[:50]}")
    try:
        resp = client.chat.completions.create(
            model=settings.model_email,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "You are a strict B2B sales analyst who refuses to invent facts."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=500,
        )
        result = json.loads(resp.choices[0].message.content or "{}")
        # Normalize keys
        result = {
            "chain": (result.get("chain") or "").strip(),
            "confidence": (result.get("confidence") or "low").strip().lower(),
            "binding_facts": result.get("binding_facts") or [],
        }
        if result["confidence"] not in ("high", "medium", "low"):
            result["confidence"] = "low"
        cached_set(key, result, TTL_LLM)
        return result
    except Exception as e:
        logger.warning("get_company_specific_chain failed: %s", e)
        return {"chain": "", "confidence": "low", "binding_facts": [], "error": str(e)}


# =========================================================================
# MAIN ORCHESTRATOR
# =========================================================================

def run_industry_grounded_leads(
    industry: str,
    *,
    max_companies: int = DEFAULT_MAX_COMPANIES,
    max_trends_per_company: int = DEFAULT_MAX_TRENDS_PER_COMPANY,
    min_similarity: float = DEFAULT_MIN_SIMILARITY,
    target_size: str = "any",
    on_progress: Optional[Callable[[str], None]] = None,
) -> dict:
    """End-to-end: industry name → grounded leads with full visibility.

    Returns a dict with these top-level keys (everything is JSON-serialisable):
        - industry
        - target_size
        - elapsed_sec
        - discovery: { companies_raw_count, trends_raw_count, queries_used,
                       trends, companies (top max_companies before enrichment) }
        - enrichment: [ per-company enrichment debug rows ]
        - matches: [ {company_name, profile_preview, ranked_trends:[...] } ]
        - debug_log: list of timestamped log lines (for visibility in CLI)
    """
    t_start = time.time()
    debug_log: list[str] = []

    def _log(msg: str):
        ts = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        debug_log.append(line)
        logger.info(line)
        if on_progress:
            on_progress(line)

    _log(f"=== run_industry_grounded_leads(industry={industry!r}, size={target_size}) ===")

    # ── STEP 1: Niche discovery (fresh trends + raw companies)
    _log("STEP 1: niche_industry_discovery — fetching fresh news + clustering trends")
    raw_companies, trends = discover_niche_companies(
        industry=industry,
        on_progress=lambda m: _log(f"  niche: {m.strip()}"),
        target_size=target_size,
    )
    _log(f"STEP 1 done: {len(raw_companies)} raw companies, {len(trends)} trends")

    if not trends:
        _log("WARN: no trends discovered — returning empty result")
        return {
            "industry": industry,
            "target_size": target_size,
            "elapsed_sec": round(time.time() - t_start, 1),
            "discovery": {"companies_raw_count": len(raw_companies), "trends_raw_count": 0, "trends": [], "companies": []},
            "enrichment": [],
            "matches": [],
            "debug_log": debug_log,
            "warning": "no_trends_discovered",
        }

    if not raw_companies:
        _log("WARN: no companies discovered — returning trends only")
        return {
            "industry": industry,
            "target_size": target_size,
            "elapsed_sec": round(time.time() - t_start, 1),
            "discovery": {"companies_raw_count": 0, "trends_raw_count": len(trends), "trends": trends, "companies": []},
            "enrichment": [],
            "matches": [],
            "debug_log": debug_log,
            "warning": "no_companies_discovered",
        }

    # ── STEP 2: Pick top-N raw companies and enrich
    top_raw = raw_companies[:max_companies]
    _log(f"STEP 2: enriching top {len(top_raw)} companies in parallel (concurrency=3)")
    for c in top_raw:
        _log(f"  candidate: {c.get('name')} (mentions={c.get('mentions')})")

    # Asyncio dance — try to use the running loop, else create one
    try:
        loop = asyncio.get_event_loop()
        if loop.is_running():
            # We are inside an async context — caller should use the async variant.
            # For our test script we run from sync, so this branch shouldn't fire.
            raise RuntimeError("run_industry_grounded_leads called from inside a running loop; use _enrich_all directly")
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

    # NOTE: concurrency=1 because smart_crawl spawns its own worker thread + asyncio loop
    # for Playwright/scrapling, and on Windows ProactorEventLoop multiple concurrent
    # Playwright instances deadlock.  Serialise the enrichments so each smart_crawl
    # runs alone.  Wall time = sum of per-company time, but it actually completes.
    enrichment_results = loop.run_until_complete(_enrich_all(top_raw, _log, concurrency=1))
    _log(f"STEP 2 done: {sum(1 for e in enrichment_results if not e.get('error'))}/{len(enrichment_results)} enriched OK")

    # ── STEP 3: Embed company profiles + trend titles
    _log("STEP 3: embedding profiles + trend titles")
    trend_embeds: list[np.ndarray] = []
    for t in trends:
        text = f"{t.get('title','')}. {t.get('summary','')}"
        trend_embeds.append(_embed_text(text))
    _log(f"  embedded {len(trend_embeds)} trends")

    company_rows: list[dict] = []
    for er in enrichment_results:
        raw = er["raw"]
        enriched = er.get("enriched") or {}
        profile = _build_profile_string(enriched, raw)
        emb = _embed_text(profile)
        company_rows.append({
            "company_name": raw.get("name", ""),
            "profile_string": profile,
            "embedding": emb,
            "enrichment_meta": {
                "elapsed_sec": er.get("elapsed_sec"),
                "sources_gathered": er.get("sources_gathered", []),
                "report_markdown_len": er.get("report_markdown_len", 0),
                "smart_crawl_fired": er.get("smart_crawl_fired", False),
                "error": er.get("error"),
            },
        })
    _log(f"  embedded {len(company_rows)} company profiles")

    # ── STEP 4: Score (company × trend)
    _log("STEP 4: scoring (company × trend) pairs")
    matches: list[dict] = []
    for cr in company_rows:
        scored = []
        for ti, tr in enumerate(trends):
            sim = _cosine(cr["embedding"], trend_embeds[ti])
            age = _trend_age_days(tr)
            decay = _recency_decay(age)
            score = sim * decay
            scored.append({
                "trend_title": tr.get("title", ""),
                "trend_summary": tr.get("summary", ""),
                "trend_type": tr.get("trend_type", ""),
                "severity": tr.get("severity", ""),
                "sample_headlines": tr.get("sample_headlines", []),
                "date_range": tr.get("date_range", ""),
                "similarity": round(sim, 3),
                "recency_days": age,
                "recency_decay": round(decay, 3),
                "score": round(score, 3),
                "_trend_idx": ti,
            })
        scored.sort(key=lambda x: -x["score"])
        # Apply min_similarity floor on the best match — if even the top doesn't clear, log it
        survivors = [s for s in scored if s["similarity"] >= min_similarity]
        top_n = survivors[:max_trends_per_company]

        # ── STEP 5: Per-company causal chain on the top survivor(s)
        for s in top_n:
            chain_result = get_company_specific_chain(
                company_facts={
                    "company_name": cr["company_name"],
                    "profile_string": cr["profile_string"],
                },
                trend=trends[s["_trend_idx"]],
                on_progress=_log,
            )
            s["company_specific_chain"] = chain_result

        matches.append({
            "company_name": cr["company_name"],
            "profile_preview": cr["profile_string"][:400],
            "all_trend_scores": [{k: v for k, v in s.items() if k != "_trend_idx"} for s in scored],
            "top_trends": [{k: v for k, v in s.items() if k != "_trend_idx"} for s in top_n],
            "enrichment_meta": cr["enrichment_meta"],
            "no_match_above_threshold": len(survivors) == 0,
        })
        _log(
            f"  {cr['company_name'][:40]}: top={len(top_n)} survived "
            f"(best_sim={scored[0]['similarity'] if scored else 0:.3f})"
        )

    elapsed = round(time.time() - t_start, 1)
    _log(f"=== DONE in {elapsed}s ===")

    return {
        "industry": industry,
        "target_size": target_size,
        "elapsed_sec": elapsed,
        "discovery": {
            "companies_raw_count": len(raw_companies),
            "trends_raw_count": len(trends),
            "trends": trends,
            "companies": top_raw,
        },
        "enrichment": [
            {k: v for k, v in er.items() if k != "enriched"}  # drop the huge intel dict
            for er in enrichment_results
        ],
        "matches": matches,
        "debug_log": debug_log,
    }


# =========================================================================
# INDUSTRY DEDUPLICATION (merged from former industry_filter.py)
# =========================================================================
# Runs between impact mapping and company discovery to:
#   1. Deduplicate near-identical industry names
#   2. Remove too-generic industries
#   3. Trim industries that appear across too many trends as indirect impacts
#
# Used by company_finder.py before discovery calls.

# Industries too generic for company discovery — sector labels, not searchable
_GENERIC_INDUSTRY_PATTERNS = re.compile(
    r"^(construction|consulting|cybersecurity|fintech|biotech|edtech|healthtech|agritech|insurtech|regtech|legaltech)"
    r"\s+(firms|companies|providers|sector|industry)$",
    re.IGNORECASE,
)

_TOO_BROAD_INDUSTRIES = {
    "financial services", "financial services firms",
    "hospitality industry", "hospitality sector",
    "aviation industry", "aviation sector",
    "agriculture sector", "agriculture industry",
    "construction companies", "construction firms",
    "consulting firms", "consulting companies",
    "insurance companies", "insurance firms",
    "fmcg companies", "fmcg firms",
    "infrastructure companies", "infrastructure firms",
    "media and entertainment", "media and entertainment companies",
    "accounting firms", "accounting companies",
    "event management companies", "event management firms",
    "digital marketing agencies", "digital marketing firms",
    "training and certification organizations", "training and certification institutes",
    "research institutions", "research and development firms",
    "research and development institutions", "research and development service providers",
    "maintenance and repair services",
    "it services", "it companies", "it firms",
}


def _normalize_industry_name(name: str) -> str:
    """Normalize industry name for dedup comparison."""
    n = name.lower().strip()
    for suffix in [" companies", " firms", " providers", " services",
                   " developers", " suppliers", " manufacturers",
                   " organizations", " institutions", " agencies"]:
        if n.endswith(suffix) and len(n) > len(suffix) + 5:
            base = n[:-len(suffix)].strip()
            if len(base.split()) >= 2:
                n = base
                break
    return n


def deduplicate_industries(impacts: list[dict]) -> list[dict]:
    """Deduplicate and filter industries across all impacts.

    Modifies impacts in-place and returns the same list.
    """
    all_names: dict[str, list[tuple[int, str, dict]]] = {}

    for idx, imp in enumerate(impacts):
        for key in ("direct_industries", "indirect_industries"):
            for entry in imp.get(key, []):
                name = entry.get("name", "") if isinstance(entry, dict) else str(entry)
                if not name:
                    continue
                norm = _normalize_industry_name(name)
                if norm not in all_names:
                    all_names[norm] = []
                all_names[norm].append((idx, key, entry))

    removed_generic = 0
    removed_broad = 0
    kept = 0

    norm_to_originals: dict[str, set[str]] = {}
    for norm, occurrences in all_names.items():
        originals = set()
        for _, _, e in occurrences:
            originals.add((e.get("name", "") if isinstance(e, dict) else str(e)).lower().strip())
        norm_to_originals[norm] = originals

    for norm, occurrences in all_names.items():
        all_originals = norm_to_originals[norm]

        is_generic = any(_GENERIC_INDUSTRY_PATTERNS.match(n) for n in all_originals)
        is_broad = bool(all_originals & _TOO_BROAD_INDUSTRIES)

        if is_generic:
            for imp_idx, hop_key, entry in occurrences:
                entry_name = (entry.get("name", "") if isinstance(entry, dict) else str(entry))
                impacts[imp_idx][hop_key] = [
                    e for e in impacts[imp_idx].get(hop_key, [])
                    if (e.get("name", "") if isinstance(e, dict) else str(e)) != entry_name
                ]
            removed_generic += 1
            continue

        if is_broad:
            for imp_idx, hop_key, entry in occurrences:
                entry_name = (entry.get("name", "") if isinstance(entry, dict) else str(entry))
                impacts[imp_idx][hop_key] = [
                    e for e in impacts[imp_idx].get(hop_key, [])
                    if (e.get("name", "") if isinstance(e, dict) else str(e)) != entry_name
                ]
            removed_broad += 1
            continue

        # Trim if same industry appears in many trends as indirect
        if len(occurrences) >= 5:
            indirect_occ = [(i, k, e) for i, k, e in occurrences if k == "indirect_industries"]
            if len(indirect_occ) >= 4:
                for imp_idx, hop_key, entry in indirect_occ[2:]:
                    entry_name = (entry.get("name", "") if isinstance(entry, dict) else str(entry))
                    impacts[imp_idx][hop_key] = [
                        e for e in impacts[imp_idx].get(hop_key, [])
                        if (e.get("name", "") if isinstance(e, dict) else str(e)) != entry_name
                    ]

        kept += 1

    final_count = 0
    for imp in impacts:
        final_count += len(imp.get("direct_industries", []))
        final_count += len(imp.get("indirect_industries", []))

    logger.info("Industry filter: kept %d, removed %d generic + %d broad. Final: %d mentions",
                kept, removed_generic, removed_broad, final_count)

    return impacts
