"""Profile and feedback endpoints."""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from backend.accounts.auth import get_current_user

from backend.api.schemas import (
    FeedbackRequest,
    ProfileResponse, ProfileListResponse,
)
from backend.config import get_settings
from backend.database import get_session, UserProfile

logger = logging.getLogger(__name__)

# ── Feedback ──

feedback_router = APIRouter()


@feedback_router.post("")
async def submit_feedback(req: FeedbackRequest, _user: dict = Depends(get_current_user)):
    settings = get_settings()
    feedback_file = Path(settings.data_dir) / "feedback.json"
    feedback_file.parent.mkdir(parents=True, exist_ok=True)

    entry = {
        "feedback_type": req.feedback_type,
        "item_id": req.item_id,
        "rating": req.rating,
        "metadata": req.metadata,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    existing: list[dict] = []
    if feedback_file.exists():
        try:
            existing = json.loads(feedback_file.read_text())
        except Exception:
            logger.warning("Failed to parse feedback file, starting fresh")

    existing.append(entry)
    feedback_file.write_text(json.dumps(existing, indent=2))
    return {"saved": True}


# ── Profiles ──

profiles_router = APIRouter()


def _profile_to_response(up: UserProfile) -> ProfileResponse:
    raw = up.profile_json or "{}"
    data = raw if isinstance(raw, dict) else json.loads(raw)
    stored_method = data.get("target_method")
    if stored_method not in ("industry_first", "company_first"):
        account_list = data.get("account_list") or []
        target_industries = data.get("target_industries") or []
        stored_method = (
            "company_first"
            if account_list and not target_industries
            else "industry_first"
        )
    return ProfileResponse(
        profile_id=up.profile_id,
        user_name=up.user_name or "",
        user_role=data.get("user_role", ""),
        own_company=data.get("own_company", ""),
        website=data.get("website", ""),
        region=data.get("region", ""),
        own_products=data.get("own_products", []),
        target_industries=data.get("target_industries", []),
        account_list=data.get("account_list", []),
        report_title=data.get("report_title", ""),
        report_summary=data.get("report_summary", ""),
        contact_hierarchy=data.get("contact_hierarchy", []),
        min_lead_score=data.get("min_lead_score", 0.0),
        email_config=data.get("email_config", {"from_name": "", "from_email": ""}),
        path_preference=data.get("path_preference", "auto"),
        target_company_sizes=data.get("target_company_sizes", []),
        target_roles=data.get("target_roles", []),
        icp_personas=data.get("icp_personas", []),
        icp_lead_strategy=data.get("icp_lead_strategy", "specific"),
        icp_lead_persona_id=data.get("icp_lead_persona_id"),
        target_method=stored_method,
    )


def _load_owned(session, profile_id: str, user_id: str) -> UserProfile:
    """Load a profile only if it belongs to the caller. 404 in all other cases
    (including not-found AND foreign-owned) so we don't leak existence."""
    up = session.get(UserProfile, profile_id)
    if not up or up.auth_user_id != user_id:
        raise HTTPException(404, "Profile not found")
    return up


# ── Static routes MUST come before /{profile_id} dynamic routes ──

@profiles_router.get("", response_model=ProfileListResponse)
async def list_profiles(_user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        rows = (
            session.query(UserProfile)
            .filter(UserProfile.auth_user_id == _user["user_id"])
            .all()
        )
        profiles = [_profile_to_response(r) for r in rows]
        return ProfileListResponse(profiles=profiles, total=len(profiles))
    finally:
        session.close()


@profiles_router.post("")
async def create_profile(body: dict, _user: dict = Depends(get_current_user)):
    from sqlalchemy import text as _text
    session = get_session()
    try:
        uid = _user["user_id"]
        pid = body.get("profile_id")

        if pid:
            # Atomic ownership check — SELECT FOR UPDATE prevents race between check and merge.
            row = session.execute(
                _text("SELECT auth_user_id FROM user_profiles WHERE user_id = :pid FOR UPDATE"),
                {"pid": pid},
            ).fetchone()
            if row and row[0] != uid:
                raise HTTPException(404, "Profile not found")
        else:
            pid = str(uuid.uuid4())[:8]

        up = UserProfile(
            profile_id=pid,
            auth_user_id=uid,
            user_name=body.get("user_name", ""),
            profile_json=json.dumps(body),
        )
        session.merge(up)
        session.commit()
        return _profile_to_response(up)
    finally:
        session.close()


@profiles_router.post("/extract-target-industries")
async def extract_target_industries(body: dict, _user: dict = Depends(get_current_user)):
    """Suggest 10 target industries using LLM from company name, summary and offerings.

    No web crawl — uses only what the user has already provided, so responds in ~2s.

    Request body:
    {
      "company_name": "Volza",
      "company_summary": "Global trade intelligence platform...",
      "offerings": [{"name": "Trade Intelligence Tool", "description": "..."}]
    }
    """
    from openai import OpenAI

    company_name = body.get("company_name", "").strip()
    company_summary = body.get("company_summary", "").strip()
    offerings: list[dict] = body.get("offerings", [])
    discovery_answers: list[dict] = body.get("discovery_answers") or []

    if not company_name and not company_summary:
        raise HTTPException(400, "company_name or company_summary is required")

    settings = get_settings()
    if not settings.openai_api_key:
        logger.error("extract_target_industries: missing OPENAI_API_KEY")
        raise HTTPException(503, "Suggestion service is temporarily unavailable. Please try again later.")

    try:
        context_parts: list[str] = []
        if company_name:
            context_parts.append(f"Company: {company_name}")
        if company_summary:
            context_parts.append(f"What they do: {company_summary}")
        if offerings:
            product_lines = []
            for o in offerings[:6]:
                name = o.get("name", "").strip()
                desc = (o.get("description") or o.get("value_prop") or "").strip()
                if name:
                    product_lines.append(f"- {name}: {desc[:120]}" if desc else f"- {name}")
            if product_lines:
                context_parts.append("Products/Services:\n" + "\n".join(product_lines))
        if discovery_answers:
            qa_lines = []
            for a in discovery_answers:
                q = (a.get("question") or "").strip()
                ans = (a.get("answer") or "").strip()
                if q and ans:
                    qa_lines.append(f"- {q} → {ans}")
            if qa_lines:
                context_parts.append("Founder discovery answers (USE THESE to tune the industries):\n" + "\n".join(qa_lines))

        context = "\n\n".join(context_parts)

        client = OpenAI(api_key=settings.openai_api_key)
        prompt = f"""You are a B2B sales strategist. Based on this company profile, identify exactly 10 TARGET INDUSTRIES — the industries of the CUSTOMERS and BUYERS they should sell to.

{context}

Rules:
- Return CUSTOMER industries, not the company's own industry
- Use specific industry names (e.g. "Import & Export", "Logistics & Freight", not "Business")
- Each industry should be a realistic buyer of their products/services
- No geographic regions (not "North America", "Asia", etc.)

Return ONLY a JSON array of exactly 10 industry name strings, nothing else:
["Industry 1", "Industry 2", ..., "Industry 10"]"""

        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=300,
        )

        raw = response.choices[0].message.content.strip()
        # Find the JSON array anywhere in the response
        start = raw.find("[")
        end = raw.rfind("]") + 1
        if start != -1 and end > start:
            industries = json.loads(raw[start:end])
        else:
            industries = [s.strip().strip('"\'') for s in raw.split(",")]

        industries = [i for i in industries if isinstance(i, str) and i.strip()][:10]

        return {
            "company_name": company_name,
            "suggested_industries": industries,
        }

    except HTTPException:
        raise
    except Exception:
        logger.exception("Target industries extraction failed")
        raise HTTPException(500, "Could not generate suggestions right now. Please try again.")


@profiles_router.post("/discovery/next-question")
async def discovery_next_question(body: dict, _user: dict = Depends(get_current_user)):
    """Generate the next adaptive discovery question based on website-scan context
    and any prior answers. Returns {done: true} when 3 questions have been answered.

    Request body:
    {
      "company_name": "Volza",
      "company_summary": "Global trade intelligence platform...",
      "offerings": [{"name": "...", "description": "..."}],
      "prior_answers": [
        {"question_id": "audience_type", "question": "Who do you sell to?", "answer": "Mid-market exporters"}
      ]
    }

    Response:
    {
      "done": false,
      "question_id": "deal_motion",
      "question": "How does a typical deal close?",
      "choices": ["Self-serve trial", "Sales-led demo", "Partner referral"],
      "allow_text": true,
      "index": 2,
      "total": 3
    }
    """
    from openai import OpenAI

    company_name = (body.get("company_name") or "").strip()
    company_summary = (body.get("company_summary") or "").strip()
    offerings: list[dict] = body.get("offerings") or []
    prior_answers: list[dict] = body.get("prior_answers") or []

    if not company_name and not company_summary:
        raise HTTPException(400, "company_name or company_summary is required")

    TOTAL_QUESTIONS = 3
    answered = [a for a in prior_answers if (a.get("answer") or "").strip()]
    if len(answered) >= TOTAL_QUESTIONS:
        return {"done": True, "index": TOTAL_QUESTIONS, "total": TOTAL_QUESTIONS}

    settings = get_settings()
    if not settings.openai_api_key:
        logger.error("discovery_next_question: missing OPENAI_API_KEY")
        raise HTTPException(503, "Discovery is temporarily unavailable. Please try again later.")

    next_index = len(answered) + 1

    context_parts: list[str] = []
    if company_name:
        context_parts.append(f"Company: {company_name}")
    if company_summary:
        context_parts.append(f"What they do: {company_summary}")
    if offerings:
        product_lines = []
        for o in offerings[:6]:
            name = (o.get("name") or "").strip()
            desc = (o.get("description") or o.get("value_prop") or "").strip()
            if name:
                product_lines.append(f"- {name}: {desc[:120]}" if desc else f"- {name}")
        if product_lines:
            context_parts.append("Products/Services:\n" + "\n".join(product_lines))
    if answered:
        qa_lines = []
        for a in answered:
            q = (a.get("question") or "").strip()
            ans = (a.get("answer") or "").strip()
            if q and ans:
                qa_lines.append(f"Q: {q}\nA: {ans}")
        if qa_lines:
            context_parts.append("Prior answers:\n" + "\n\n".join(qa_lines))

    context = "\n\n".join(context_parts)

    prompt = f"""You are a B2B sales strategist running a 3-question discovery with a founder so we can recommend better target industries, products and personas.

{context}

Generate question {next_index} of {TOTAL_QUESTIONS}.

QUESTION INTENT (use this as a guide, but adapt):
- Q1: WHO they sell to — buyer/audience type, framed at the right abstraction for THEIR business
  (e.g. "industries" for a horizontal SaaS, "team types" for a dev tool, "business sizes" for a payment processor)
- Q2: HOW deals close — sales motion / decision process / who actually signs off
- Q3: WHAT OUTCOME the buyer cares about most — the metric or result they will judge success by

ADAPTATION RULES — these are non-negotiable when prior answers exist:
- Reference the prior answer explicitly in the question text or in the choices.
  Example: if Q1 answer was "Mid-market exporters", Q2 should say "How do mid-market exporters typically buy from you?" — NOT a generic "How do your customers buy?"
- Tailor every choice to the prior-answer context. Generic choices like "Direct sales" / "Self-service" are forbidden when you already know the buyer segment — sharpen to that segment.
- Do NOT re-ask anything already covered.

QUESTION CRAFT:
- ONE short sentence (max 16 words). Specific, not generic.
- Suggest 3-4 sharp, realistic choices for THEIR business (not generic SaaS buzzwords).
- Append exactly ONE final choice: "Other — I'll describe it" (this is required on every question; the UI will pair it with a text input).
- Total choices: 4 or 5 (3-4 specific + 1 "Other").

Return ONLY a JSON object, nothing else:
{{"question_id": "snake_case_id", "question": "...", "choices": ["specific 1", "specific 2", "specific 3", "Other — I'll describe it"]}}"""

    try:
        client = OpenAI(api_key=settings.openai_api_key)
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=300,
        )
        raw = response.choices[0].message.content.strip()
        start = raw.find("{")
        end = raw.rfind("}") + 1
        if start == -1 or end <= start:
            raise ValueError(f"no JSON object in LLM response: {raw[:200]}")
        parsed = json.loads(raw[start:end])

        qid = (parsed.get("question_id") or "").strip() or f"q{next_index}"
        question_text = (parsed.get("question") or "").strip()
        choices_raw = parsed.get("choices") or []
        choices = [c.strip() for c in choices_raw if isinstance(c, str) and c.strip()][:5]

        if not question_text:
            raise ValueError("LLM returned empty question text")

        return {
            "done": False,
            "question_id": qid,
            "question": question_text,
            "choices": choices,
            "allow_text": True,
            "index": next_index,
            "total": TOTAL_QUESTIONS,
        }

    except HTTPException:
        raise
    except Exception:
        logger.exception("Discovery question generation failed")
        raise HTTPException(500, "Could not generate the next question right now. Please try again.")


# ── Dynamic /{profile_id} routes ──

@profiles_router.get("/{profile_id}", response_model=ProfileResponse)
async def get_profile(profile_id: str, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        up = _load_owned(session, profile_id, _user["user_id"])
        return _profile_to_response(up)
    finally:
        session.close()


@profiles_router.put("/{profile_id}", response_model=ProfileResponse)
async def update_profile(profile_id: str, body: dict, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        up = _load_owned(session, profile_id, _user["user_id"])
        raw = up.profile_json or "{}"
        existing = raw if isinstance(raw, dict) else json.loads(raw)
        merged = {**existing, **body}
        up.user_name = body.get("user_name", up.user_name)
        up.profile_json = json.dumps(merged)
        session.commit()
        return _profile_to_response(up)
    finally:
        session.close()


@profiles_router.post("/{profile_id}/upload-catalog")
async def upload_product_catalog(profile_id: str):
    """Upload a PDF product brochure and extract structured product catalog."""
    from fastapi import UploadFile, File
    raise HTTPException(501, "Use the upload-catalog-file endpoint with multipart form data")


@profiles_router.post("/{profile_id}/upload-catalog-file")
async def upload_catalog_file(profile_id: str, file: bytes = None, body: dict = None, _user: dict = Depends(get_current_user)):
    """Extract product catalog from PDF bytes or raw text."""
    session = get_session()
    try:
        up = _load_owned(session, profile_id, _user["user_id"])

        from backend.product.catalog import extract_text_from_pdf, extract_product_catalog
        import time

        body = body or {}
        t0 = time.time()

        if body.get("file_path"):
            text = extract_text_from_pdf(body["file_path"])
        elif body.get("text"):
            text = body["text"]
        else:
            raise HTTPException(400, "Provide 'file_path' or 'text' in request body")

        raw_pj = up.profile_json or "{}"
        profile_data = raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)
        company_name = profile_data.get("own_company", "")

        catalog = extract_product_catalog(text, company_name=company_name)
        elapsed = int((time.time() - t0) * 1000)

        if not body.get("dry_run"):
            profile_data["product_catalog"] = catalog
            profile_data["own_products"] = catalog.get("products", [])
            up.profile_json = json.dumps(profile_data)
            session.commit()

        return {
            "products": catalog.get("products", []),
            "company_overview": catalog.get("company_overview", ""),
            "num_products": len(catalog.get("products", [])),
            "extraction_time_ms": elapsed,
        }

    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        logger.error("Catalog extraction failed: %s", e)
        raise HTTPException(500, "Catalog extraction failed. Please try again.")
    finally:
        session.close()


@profiles_router.delete("/{profile_id}")
async def delete_profile(profile_id: str, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        up = session.get(UserProfile, profile_id)
        if up and up.auth_user_id == _user["user_id"]:
            session.delete(up)
            session.commit()
        return {"deleted": True}
    finally:
        session.close()
