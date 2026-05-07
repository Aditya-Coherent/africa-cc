"""Product catalog extraction from PDF + product-to-lead matching.

Step 1: PDF → raw text (pdfplumber, local, $0)
Step 2: Raw text → structured product catalog (gpt-4o-mini, $0.01-0.03)
Step 3: Lead + catalog → best matching product (rules + LLM fallback)
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# STEP 1: PDF → raw text
# ---------------------------------------------------------------------------

def extract_text_from_pdf(file_path: str) -> str:
    """Extract clean text from a PDF file. Returns full text as string."""
    import pdfplumber

    pages_text: list[str] = []
    try:
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text() or ""
                if text.strip():
                    pages_text.append(text.strip())
    except Exception as e:
        logger.error("PDF extraction failed for %s: %s", file_path, e)
        raise ValueError(f"Could not read PDF: {e}")

    if not pages_text:
        raise ValueError("PDF has no extractable text")

    raw = "\n\n".join(pages_text)

    # Clean: remove excessive whitespace, page numbers, headers/footers
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    raw = re.sub(r"(?m)^\s*Page\s+\d+\s*$", "", raw)
    raw = re.sub(r"(?m)^\s*\d+\s*$", "", raw)  # standalone page numbers

    logger.info("Extracted %d chars from %d pages of %s", len(raw), len(pages_text), file_path)
    return raw.strip()


# ---------------------------------------------------------------------------
# STEP 2: Raw text → structured product catalog
# ---------------------------------------------------------------------------

def extract_product_catalog(
    text: str,
    company_name: str = "",
    api_key: str = "",
    model: str = "gpt-4o-mini",
) -> dict:
    """Extract structured product catalog from raw text using LLM.

    Returns:
        {
            "company_overview": "...",
            "products": [
                {
                    "name": "Product Name",
                    "description": "2-3 sentences",
                    "target_industries": ["Industry1", "Industry2"],
                    "use_cases": ["Supply chain visibility", "GST automation"],
                }
            ]
        }
    """
    from openai import OpenAI

    if not api_key:
        from backend.config import get_settings
        api_key = get_settings().openai_api_key
    if not api_key:
        raise ValueError("No OpenAI API key available")

    client = OpenAI(api_key=api_key)

    # Chunk if text is very long (> 12000 chars ~= 3000 tokens)
    chunks = _chunk_text(text, max_chars=12000)
    logger.info("Extracting product catalog: %d chars, %d chunks", len(text), len(chunks))

    if len(chunks) == 1:
        # Single call
        catalog = _extract_single_chunk(client, model, chunks[0], company_name)
    else:
        # Multi-chunk: extract per chunk, then merge
        all_products = []
        for i, chunk in enumerate(chunks):
            partial = _extract_single_chunk(client, model, chunk, company_name)
            all_products.extend(partial.get("products", []))
            logger.info("Chunk %d/%d: extracted %d products", i + 1, len(chunks),
                        len(partial.get("products", [])))

        # Merge and deduplicate
        catalog = _merge_products(client, model, all_products, company_name)

    num_products = len(catalog.get("products", []))
    logger.info("Product catalog extracted: %d products for %s", num_products, company_name or "unknown")
    return catalog


def _chunk_text(text: str, max_chars: int = 12000) -> list[str]:
    """Split text into chunks, trying to break on paragraph boundaries."""
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    paragraphs = text.split("\n\n")
    current = ""

    for para in paragraphs:
        if len(current) + len(para) + 2 > max_chars:
            if current:
                chunks.append(current.strip())
            current = para
        else:
            current = f"{current}\n\n{para}" if current else para

    if current.strip():
        chunks.append(current.strip())

    return chunks or [text[:max_chars]]


def _extract_single_chunk(client, model: str, text: str, company_name: str) -> dict:
    """Extract products from a single text chunk."""
    company_hint = f" for {company_name}" if company_name else ""

    resp = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[{
            "role": "user",
            "content": f"""Extract every individual product and service listed in this company document{company_hint}.

TEXT:
{text[:12000]}

CRITICAL RULES:
1. List EACH item separately — do NOT merge, group, or collapse multiple offerings into one entry.
2. Use the EXACT name as it appears in the document (e.g. "Syndicated Reports", "Assignments", "Trade Intelligence").
3. If a section heading like "Business Intelligence Services" contains several sub-items (e.g. pricing analysis, go-to-market strategy), list BOTH the parent AND each named sub-item as separate entries.
4. If a numbered or bulleted list appears, every bullet/number is a separate product entry.
5. Do NOT invent names — only extract what is explicitly named in the text.

For EACH distinct product or service, extract:
- "name": exact product/service name from the document
- "type": classify as "product" if it is a tangible deliverable (report, database, tool, platform, publication), or "service" if it is advisory, consulting, research, or people-delivered engagement
- "description": 2-3 sentences describing what it does (based on document text, not generic knowledge)
- "target_industries": which industries would buy this (list 3-8)
- "use_cases": specific scenarios where this applies (list 2-4)

Also extract:
- "company_overview": one sentence about what the company does

Return JSON:
{{
    "company_overview": "...",
    "products": [{{...}}, {{...}}]
}}""",
        }],
        temperature=0.2,
        max_tokens=4096,
    )

    try:
        return json.loads(resp.choices[0].message.content)
    except json.JSONDecodeError:
        logger.error("LLM returned invalid JSON during product extraction")
        return {"company_overview": "", "products": []}


def _merge_products(client, model: str, products: list[dict], company_name: str) -> dict:
    """Merge and deduplicate products extracted from multiple chunks."""
    if len(products) <= 5:
        # Small enough, just deduplicate by name
        seen = {}
        for p in products:
            name = p.get("name", "").lower().strip()
            if name not in seen:
                seen[name] = p
        return {"company_overview": "", "products": list(seen.values())}

    # Use LLM to merge
    resp = client.chat.completions.create(
        model=model,
        response_format={"type": "json_object"},
        messages=[{
            "role": "user",
            "content": f"""These products were extracted from different sections of {company_name}'s brochure.
Remove only true duplicates (identical or near-identical names). Do NOT merge different products together even if they seem related.

Products:
{json.dumps(products, default=str)[:8000]}

CRITICAL: Keep every distinct offering as a separate entry. Only remove exact duplicates (same product extracted twice).

Return JSON:
{{
    "company_overview": "one sentence about {company_name}",
    "products": [{{deduplicated product objects}}]
}}

Keep all fields: name, description, target_industries, use_cases.""",
        }],
        temperature=0.1,
        max_tokens=3000,
    )

    try:
        return json.loads(resp.choices[0].message.content)
    except json.JSONDecodeError:
        # Fallback: simple name-based dedup
        seen = {}
        for p in products:
            name = p.get("name", "").lower().strip()
            if name not in seen:
                seen[name] = p
        return {"company_overview": "", "products": list(seen.values())}


# ---------------------------------------------------------------------------
# STEP 3: Product-to-lead matching
# ---------------------------------------------------------------------------

def match_product_to_lead(
    lead: dict,
    product_catalog: dict,
    api_key: str = "",
) -> dict:
    """Match the best product from catalog to a lead.

    Uses rule cascade (free, fast) with LLM fallback (cheap, accurate).

    Returns:
        {
            "product": {matched product dict},
            "match_reason": "industry_match" | "role_match" | "pain_match" | "llm_match",
            "match_score": 0-100,
            "pitch": "one-liner connecting product to lead's pain"
        }
    """
    products = product_catalog.get("products", [])
    if not products:
        return {"product": None, "match_reason": "no_products", "match_score": 0, "pitch": ""}

    if len(products) == 1:
        # Only one product — always match
        p = products[0]
        return {
            "product": p,
            "match_reason": "only_product",
            "match_score": 100,
            "pitch": _build_pitch(p, lead),
        }

    # Score each product against the lead
    lead_industry = (lead.get("trend_title", "") + " " + lead.get("reason_relevant", "")).lower()
    lead_role = (lead.get("contact_role") or "").lower()
    lead_pain = (lead.get("pain_point") or "").lower()

    scored: list[tuple[int, dict, str]] = []

    for product in products:
        score = 0
        reason = "none"

        # Industry match (+40)
        target_industries = [i.lower() for i in product.get("target_industries", [])]
        if any(ind in lead_industry for ind in target_industries):
            score += 40
            reason = "industry_match"

        # Role match (+30)
        target_roles = [r.lower() for r in product.get("target_roles", [])]
        if any(role in lead_role or lead_role in role for role in target_roles):
            score += 30
            reason = "role_match" if score <= 30 else reason

        # Pain match (+20)
        pain_points = [p.lower() for p in product.get("pain_points_solved", [])]
        if any(pain in lead_pain for pain in pain_points):
            score += 20
            if score <= 20:
                reason = "pain_match"

        # Use case match (+10)
        use_cases = [u.lower() for u in product.get("use_cases", [])]
        if any(uc in lead_industry or uc in lead_pain for uc in use_cases):
            score += 10

        scored.append((score, product, reason))

    # Sort by score
    scored.sort(key=lambda x: -x[0])
    best_score, best_product, best_reason = scored[0]

    # If best score > 0, use rule match
    if best_score > 0:
        return {
            "product": best_product,
            "match_reason": best_reason,
            "match_score": min(100, best_score),
            "pitch": _build_pitch(best_product, lead),
        }

    # LLM fallback — no rule matched
    return _llm_match(lead, products, api_key)


def _build_pitch(product: dict, lead: dict) -> str:
    """Build a one-liner connecting the product to the lead's situation."""
    name = product.get("name", "our solution")
    pain = lead.get("pain_point", "")
    diff = product.get("differentiators", [])

    if pain and diff:
        return f"{name}: addresses {pain[:60]} with {diff[0][:60]}"
    elif diff:
        return f"{name}: {diff[0][:80]}"
    else:
        desc = product.get("description", "")[:80]
        return f"{name}: {desc}"


def _llm_match(lead: dict, products: list[dict], api_key: str = "") -> dict:
    """LLM fallback when rules can't match."""
    from openai import OpenAI

    if not api_key:
        from backend.config import get_settings
        api_key = get_settings().openai_api_key
    if not api_key:
        # No API key — return first product as fallback
        return {
            "product": products[0],
            "match_reason": "fallback",
            "match_score": 20,
            "pitch": _build_pitch(products[0], lead),
        }

    client = OpenAI(api_key=api_key)

    product_summaries = []
    for i, p in enumerate(products):
        product_summaries.append(f"{i}: {p.get('name', '?')} — {p.get('description', '')[:100]}")

    try:
        resp = client.chat.completions.create(
            model="gpt-4o-mini",
            response_format={"type": "json_object"},
            messages=[{
                "role": "user",
                "content": f"""Which product best fits this lead?

Lead:
- Company: {lead.get('company_name', '?')}
- Role: {lead.get('contact_role', '?')}
- Industry context: {lead.get('trend_title', '')}
- Pain: {lead.get('pain_point', '')}

Products:
{chr(10).join(product_summaries)}

Return JSON: {{"product_index": 0, "reason": "why this product fits"}}""",
            }],
            temperature=0.1,
            max_tokens=200,
        )
        result = json.loads(resp.choices[0].message.content)
        idx = result.get("product_index", 0)
        if 0 <= idx < len(products):
            matched = products[idx]
            return {
                "product": matched,
                "match_reason": "llm_match",
                "match_score": 60,
                "pitch": _build_pitch(matched, lead),
            }
    except Exception as e:
        logger.warning("LLM product match failed: %s", e)

    return {
        "product": products[0],
        "match_reason": "fallback",
        "match_score": 20,
        "pitch": _build_pitch(products[0], lead),
    }
