"""Pitch Synthesizer — single LLM call that ranks products against a lead.

Contract:
  - Always returns at least one match if the catalog is non-empty.
  - Multi-product → returns a RANKED list of all products with per-product
    confidence. The caller can pick `primary` for the email body and surface
    the rest on the UI as alternatives.
  - Single-product → still calls the LLM, but the prompt is "frame this one
    product for this company" rather than "pick from a catalog". The angle
    varies per company.
  - Empty catalog → returns no matches; caller should prompt the user to
    upload products.
  - NEVER blocks. The synthesizer does not decide whether to pitch — that
    decision belongs to the upstream prequalifier. Confidence is a tightness
    signal (high / medium / low) so the frontend can warn on weak fits.

Caching: deterministic key per (company_signature, trend_signature, profile_id,
products_hash). First call costs ~₹0.02; cache hits are free.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field, asdict
from typing import Optional


# Strip C0 control chars (except \t \n \r) and DEL.  These slip in from
# scraped HTML / smart_crawl text and cause OpenAI to reject the request as
# "could not parse the JSON body of your request".
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _sanitize(value) -> str:
    """Coerce a value to a clean UTF-8 string safe to embed in an LLM prompt."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    # Re-encode to drop any malformed bytes (replaces with U+FFFD)
    value = value.encode("utf-8", errors="replace").decode("utf-8", errors="replace")
    # Strip control chars
    return _CTRL_RE.sub(" ", value)

from backend.cache import cache_key, cached_get, cached_set, TTL_LLM
from backend.config import get_settings
from backend.cost.meter import record, estimate_llm_cost_inr
from backend.product.store import list_products

logger = logging.getLogger(__name__)


# ── Result types ─────────────────────────────────────────────────────────

@dataclass
class ProductMatch:
    product_id: str
    product_name: str
    confidence: str           # "high" | "medium" | "low"
    match_reason: str         # one sentence
    pitch_angle: str          # one sentence

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class PitchResult:
    matches: list[ProductMatch] = field(default_factory=list)
    source: str = "llm"       # "llm" | "cache" | "empty_catalog"
    cost_inr: float = 0.0

    @property
    def primary(self) -> ProductMatch | None:
        return self.matches[0] if self.matches else None

    def to_dict(self) -> dict:
        return {
            "matches": [m.to_dict() for m in self.matches],
            "source": self.source,
            "cost_inr": self.cost_inr,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PitchResult":
        return cls(
            matches=[ProductMatch(**m) for m in d.get("matches", [])],
            source=d.get("source", "cache"),
            cost_inr=float(d.get("cost_inr", 0.0)),
        )


# ── Hashing helpers (deterministic cache keys) ───────────────────────────

def _company_signature(lead: dict) -> str:
    parts = [
        (lead.get("company_name") or "").lower().strip(),
        (lead.get("industry") or "").lower().strip(),
        (lead.get("most_recent_event") or "")[:200],
    ]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


def _trend_signature(trend_context: str) -> str:
    return hashlib.sha256((trend_context or "").encode()).hexdigest()[:16]


def _products_hash(products: list[dict]) -> str:
    norm = sorted(
        f"{p.get('name', '')}::{p.get('description', '')[:200]}"
        for p in products
    )
    return hashlib.sha256("\n".join(norm).encode()).hexdigest()[:16]


# ── Prompt blocks ────────────────────────────────────────────────────────

def _format_products(products: list[dict]) -> str:
    blocks = []
    for i, p in enumerate(products, start=1):
        name = _sanitize(p.get("name") or f"Product {i}")
        desc = _sanitize(p.get("description") or "")[:400]
        pains = [_sanitize(x) for x in (p.get("pain_points_solved") or []) if x]
        diffs = [_sanitize(x) for x in (p.get("differentiators") or []) if x]
        inds = [_sanitize(x) for x in (p.get("target_industries") or []) if x]

        block = [f"PRODUCT {i}: {name}"]
        block.append(f"  id: {_sanitize(p.get('id', ''))}")
        if desc:
            block.append(f"  description: {desc}")
        if inds:
            block.append(f"  target industries: {', '.join(inds[:6])}")
        if pains:
            block.append(f"  solves: {'; '.join(pains[:5])}")
        if diffs:
            block.append(f"  differentiators: {'; '.join(diffs[:4])}")
        blocks.append("\n".join(block))
    return "\n\n".join(blocks)


def _format_company_context(lead: dict) -> str:
    bits = []
    name = _sanitize(lead.get("company_name") or "Unknown")
    bits.append(f"COMPANY: {name}")
    if lead.get("industry"):
        bits.append(f"INDUSTRY: {_sanitize(lead['industry'])}")
    desc = lead.get("company_description") or lead.get("company_summary") or ""
    if desc:
        bits.append(f"WHAT THEY DO: {_sanitize(desc)[:500]}")
    if lead.get("revenue"):
        bits.append(f"SCALE: {_sanitize(lead['revenue'])}")
    if lead.get("headquarters"):
        bits.append(f"HQ: {_sanitize(lead['headquarters'])}")
    trigger = lead.get("trigger_event") or lead.get("most_recent_event") or ""
    if trigger:
        bits.append(f"WHY ON RADAR: {_sanitize(trigger)[:400]}")
    elif lead.get("hot_signals"):
        sigs = [_sanitize(s) for s in lead['hot_signals'][:3] if s]
        bits.append(f"WHY ON RADAR: {'; '.join(sigs)[:400]}")
    else:
        bits.append("WHY ON RADAR: industry-wide trend (no company-specific event)")
    if lead.get("pain_point"):
        bits.append(f"OBSERVED PAIN: {_sanitize(lead['pain_point'])[:300]}")
    contact_role = lead.get("contact_role") or ""
    if contact_role:
        bits.append(f"PITCHING TO: {_sanitize(contact_role)}")
    return "\n".join(bits)


# ── Prompts ──────────────────────────────────────────────────────────────

_CONFIDENCE_RUBRIC = """CONFIDENCE RUBRIC (use as a tightness signal — never as a reason to refuse)
  high   — the product directly addresses a stated pain, recent trigger, or named gap
  medium — the product is adjacent / a credible reframing fits, but the link is not 1:1
  low    — stretch fit; included only because something must be ranked"""


def _build_multi_prompt(company_block: str, trend_block: str, products_block: str, n_products: int) -> str:
    return f"""You are a B2B sales strategist. RANK every product in the catalog by how well it fits this company. You MUST return all {n_products} products in your ranking — never refuse, never drop any.

TREND / WHY NOW
{trend_block}

LEAD CONTEXT
{company_block}

AVAILABLE PRODUCTS
{products_block}

{_CONFIDENCE_RUBRIC}

INSTRUCTIONS
1. Order all {n_products} products best-fit first. The top product is the one you would pitch.
2. For EVERY product (including weak fits) write a one-sentence reason and a one-sentence pitch angle tailored to THIS company. The angle should be different per product.
3. Set confidence honestly using the rubric. It is OK — and important — to mark the bottom of the list as "low". That signal is what the UI uses to badge weak fits.
4. NEVER refuse to rank. If nothing fits perfectly, the lowest-confidence product still gets a ranking and an honest reason ("the only adjacency is X").
5. Reason from buyer-fit logic, not keyword overlap. The pitch angle should reference the company's actual situation (revenue, trigger, pain, role) — not generic benefits.

Return JSON:
{{
  "ranking": [
    {{
      "product_id":   "<the id of the product>",
      "product_name": "<the name of the product>",
      "confidence":   "<high|medium|low>",
      "match_reason": "<one sentence: which company pain or trigger maps to which product capability — or honest 'closest adjacency' explanation for low fits>",
      "pitch_angle":  "<one sentence: how to open the outreach for THIS company, referencing their specific situation>"
    }},
    ... (one entry per product, exactly {n_products} entries)
  ]
}}"""


def _build_single_prompt(company_block: str, trend_block: str, product: dict) -> str:
    """Single-product mode: don't pick anything, just frame the angle."""
    name = _sanitize(product.get("name") or "Product")
    desc = _sanitize(product.get("description") or "")[:500]
    pains = [_sanitize(x) for x in (product.get("pain_points_solved") or []) if x]
    diffs = [_sanitize(x) for x in (product.get("differentiators") or []) if x]
    return f"""You are a B2B sales strategist. The user has ONE product in their catalog. Your job is NOT to decide whether to pitch — that decision is already made. Your job is to frame the BEST angle for this specific company.

TREND / WHY NOW
{trend_block}

LEAD CONTEXT
{company_block}

THE PRODUCT
  Name: {name}
  Description: {desc}
  Pain points solved: {'; '.join(pains[:5]) if pains else '(none listed)'}
  Differentiators: {'; '.join(diffs[:4]) if diffs else '(none listed)'}

{_CONFIDENCE_RUBRIC}

INSTRUCTIONS
1. Find the strongest credible link between this company's situation and this product's capabilities. Even if the link is weak, find SOMETHING.
2. Write a one-sentence reason citing the company's specific trigger or pain.
3. Write a one-sentence pitch angle that opens the outreach for THIS company. The angle MUST reference the company's specific situation (revenue, trigger, role) — never generic.
4. Set confidence honestly. It is OK to mark this "low" if the fit is a stretch — that signals the frontend to badge it.

Return JSON:
{{
  "confidence":   "<high|medium|low>",
  "match_reason": "<one sentence>",
  "pitch_angle":  "<one sentence, references company specifics>"
}}"""


# ── Public API ──────────────────────────────────────────────────────────

def synthesize_pitch(
    lead: dict,
    profile_id: str,
    trend_context: str = "",
    products: list[dict] | None = None,
    use_cache: bool = True,
) -> PitchResult:
    """Rank the user's products against one lead.

    Always returns matches if the catalog is non-empty. Use `result.primary`
    for the email body and `result.matches` for the UI.
    """
    if products is None:
        products = list_products(profile_id) if profile_id else []

    if not products:
        return PitchResult(matches=[], source="empty_catalog", cost_inr=0.0)

    # Cache lookup
    company_sig = _company_signature(lead)
    trend_sig = _trend_signature(trend_context or lead.get("trigger_event", ""))
    prod_hash = _products_hash(products)
    key = cache_key("pitch_synth_v2", company_sig, trend_sig, profile_id, prod_hash)

    if use_cache:
        cached = cached_get(key)
        if cached is not None:
            r = PitchResult.from_dict(cached)
            r.source = "cache"
            r.cost_inr = 0.0
            return r

    company_block = _format_company_context(lead)
    trend_block = _sanitize(trend_context or lead.get("trigger_event") or "(no specific trend; use industry context)")[:600]

    settings = get_settings()
    if not settings.openai_api_key:
        logger.warning("synthesize_pitch: no OpenAI key")
        # Visibility row so the cost dashboard sees the failure
        try:
            record(source="openai", operation="pitch_synthesis_skipped",
                   cost_inr=0.0, company_name=lead.get("company_name", ""))
        except Exception:
            pass
        # Degraded fallback — return all products with low confidence and canned angles
        return PitchResult(
            matches=[
                ProductMatch(
                    product_id=p.get("id", ""),
                    product_name=p.get("name", ""),
                    confidence="low",
                    match_reason="no openai key — fallback ranking",
                    pitch_angle=(p.get("description") or "")[:200],
                ) for p in products
            ],
            source="empty_catalog",
            cost_inr=0.0,
        )

    try:
        from openai import OpenAI
        client = OpenAI(api_key=settings.openai_api_key)

        if len(products) == 1:
            # Single-product mode
            p = products[0]
            prompt = _build_single_prompt(company_block, trend_block, p)
            resp = client.chat.completions.create(
                model=settings.model_email,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=300,
            )
            data = json.loads(resp.choices[0].message.content or "{}")
            matches = [ProductMatch(
                product_id=p.get("id", ""),
                product_name=p.get("name", ""),
                confidence=str(data.get("confidence") or "medium").lower(),
                match_reason=str(data.get("match_reason") or ""),
                pitch_angle=str(data.get("pitch_angle") or ""),
            )]
        else:
            # Multi-product mode — rank everything
            products_block = _format_products(products)
            prompt = _build_multi_prompt(company_block, trend_block, products_block, len(products))
            resp = client.chat.completions.create(
                model=settings.model_email,
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.0,
                max_tokens=1500,
            )
            data = json.loads(resp.choices[0].message.content or "{}")
            ranking = data.get("ranking", []) or []

            # Validate against catalog (drop hallucinated names, restore by id when possible)
            valid_by_id = {p.get("id", ""): p for p in products if p.get("id")}
            valid_by_name = {p.get("name", "").lower(): p for p in products if p.get("name")}
            seen_ids: set[str] = set()
            matches: list[ProductMatch] = []
            for entry in ranking:
                pid = str(entry.get("product_id") or "")
                pname = str(entry.get("product_name") or "")
                # Resolve to a real product
                resolved = None
                if pid and pid in valid_by_id:
                    resolved = valid_by_id[pid]
                elif pname and pname.lower() in valid_by_name:
                    resolved = valid_by_name[pname.lower()]
                if not resolved:
                    logger.debug("synthesizer ranking dropped (unknown id/name): %s / %s", pid, pname)
                    continue
                rid = resolved.get("id", "")
                if rid in seen_ids:
                    continue  # de-dupe
                seen_ids.add(rid)
                matches.append(ProductMatch(
                    product_id=rid,
                    product_name=resolved.get("name", ""),
                    confidence=str(entry.get("confidence") or "low").lower(),
                    match_reason=str(entry.get("match_reason") or ""),
                    pitch_angle=str(entry.get("pitch_angle") or ""),
                ))

            # Append any catalog products the LLM missed (rare but possible)
            for p in products:
                if p.get("id") and p.get("id") not in seen_ids:
                    matches.append(ProductMatch(
                        product_id=p.get("id", ""),
                        product_name=p.get("name", ""),
                        confidence="low",
                        match_reason="not ranked by LLM; appended for completeness",
                        pitch_angle=(p.get("description") or "")[:200],
                    ))

        # Cost tracking
        cost = 0.0
        try:
            tin = resp.usage.prompt_tokens if resp.usage else 0
            tout = resp.usage.completion_tokens if resp.usage else 0
            cost = estimate_llm_cost_inr(settings.model_email, tin, tout)
            record(
                source="openai",
                operation="pitch_synthesis",
                cost_inr=cost,
                tokens_in=tin,
                tokens_out=tout,
                company_name=lead.get("company_name", ""),
            )
        except Exception:
            pass

        result = PitchResult(matches=matches, source="llm", cost_inr=cost)

        if use_cache and matches:
            cached_set(key, result.to_dict(), TTL_LLM)

        return result

    except Exception as e:
        logger.warning("synthesize_pitch failed for %s: %s", lead.get("company_name", "?"), e)
        # Visibility row so the cost dashboard sees the failure (cost is genuinely 0
        # because the LLM call errored before billing, but we want a count).
        try:
            record(source="openai", operation="pitch_synthesis_error",
                   cost_inr=0.0, company_name=lead.get("company_name", ""))
        except Exception:
            pass
        # Degraded fallback — return all products as low-confidence
        return PitchResult(
            matches=[
                ProductMatch(
                    product_id=p.get("id", ""),
                    product_name=p.get("name", ""),
                    confidence="low",
                    match_reason=f"synthesizer error: {e}",
                    pitch_angle=(p.get("description") or "")[:200],
                ) for p in products
            ],
            source="llm",
            cost_inr=0.0,
        )
