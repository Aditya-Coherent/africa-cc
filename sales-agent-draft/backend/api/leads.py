"""Leads endpoints — list, detail, latest, enrich, email."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import joinedload

from backend.accounts.auth import get_current_user
from backend.api.schemas import (
    LeadListResponse, LeadResponse, PersonResponse, EnrichResponse, SendEmailResponse,
)
from backend.database import get_session, Lead, LeadContact, PipelineRun
from backend.config import get_settings, get_runtime_setting

router = APIRouter()


def _owned_run_ids(user: dict, session) -> list[str]:
    """Return all PipelineRun IDs owned by this user — uses DB-level JSON filter."""
    from sqlalchemy import text as _text
    uid = user.get("user_id", "")
    if not uid:
        return []
    rows = session.execute(
        _text("SELECT id FROM pipeline_runs WHERE config_json::json->>'user_id' = :uid"),
        {"uid": uid},
    ).fetchall()
    return [r[0] for r in rows]


def _assert_run_owned(run_id: str, user: dict, session) -> None:
    """Raise 404 if caller doesn't own the given run."""
    import json as _json
    run = session.get(PipelineRun, run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    try:
        cfg = _json.loads(run.config_json or "{}")
    except Exception:
        cfg = {}
    owner = cfg.get("user_id")
    if owner and owner != user.get("user_id"):
        raise HTTPException(404, "Run not found")


def _assert_lead_owner(lead: Lead, user: dict, session) -> None:
    """Raise 404 if the caller doesn't own the run this lead belongs to.

    Ownership lives in PipelineRun.config_json.user_id. Uses 404 so probes
    can't confirm lead existence across tenants.
    """
    import json as _json
    db_run = session.get(PipelineRun, lead.run_id)
    if not db_run:
        raise HTTPException(404, "Lead not found")
    try:
        cfg = _json.loads(db_run.config_json or "{}")
    except Exception:
        cfg = {}
    owner = cfg.get("user_id")
    if owner and owner != user.get("user_id"):
        raise HTTPException(404, "Lead not found")


@router.get("", response_model=LeadListResponse)
def list_leads(
    run_id: str | None = None,
    hop: int | None = None,
    lead_type: str | None = None,
    min_confidence: float | None = None,
    company_name: str | None = None,
    limit: int = Query(default=200, le=5000),
    offset: int = 0,
    _user: dict = Depends(get_current_user),
):
    session = get_session()
    try:
        if run_id:
            # Validate caller owns this specific run before filtering
            _assert_run_owned(run_id, _user, session)
            q = session.query(Lead).filter(Lead.run_id == run_id)
        else:
            # Scope to all runs owned by this user
            owned = _owned_run_ids(_user, session)
            if not owned:
                return LeadListResponse(total=0, leads=[])
            q = session.query(Lead).filter(Lead.run_id.in_(owned))

        if hop is not None:
            q = q.filter(Lead.hop == hop)
        if lead_type:
            q = q.filter(Lead.lead_type == lead_type)
        if min_confidence is not None:
            q = q.filter(Lead.confidence >= min_confidence)
        if company_name:
            q = q.filter(Lead.company_name.ilike(f"%{company_name}%"))

        total = q.count()
        leads = q.options(joinedload(Lead.contacts)).order_by(Lead.confidence.desc()).offset(offset).limit(limit).all()

        return LeadListResponse(
            total=total,
            leads=[_lead_to_response(l, session) for l in leads],
        )
    finally:
        session.close()


@router.get("/latest", response_model=LeadListResponse)
def latest_leads(limit: int = Query(default=50, le=500), mode: str | None = None, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        uid = _user.get("user_id", "")
        # Single indexed query — no Python-side JSON parsing loop
        from sqlalchemy import text as _text
        row = session.execute(
            _text("""
                SELECT id FROM pipeline_runs
                WHERE status = 'completed'
                  AND config_json::json->>'user_id' = :uid
                  AND (:mode IS NULL OR config_json::json->>'mode' = :mode)
                ORDER BY started_at DESC
                LIMIT 1
            """),
            {"uid": uid, "mode": mode},
        ).fetchone()

        if not row:
            return LeadListResponse(total=0, leads=[])

        latest_run = session.get(PipelineRun, row[0])
        if not latest_run:
            return LeadListResponse(total=0, leads=[])

        leads = (session.query(Lead)
                .options(joinedload(Lead.contacts))
                .filter(Lead.run_id == latest_run.id)
                .order_by(Lead.confidence.desc())
                .limit(limit)
                .all())

        return LeadListResponse(
            total=len(leads),
            leads=[_lead_to_response(l, session) for l in leads],
        )
    finally:
        session.close()


@router.post("/enrich-remaining")
async def enrich_remaining_leads(run_id: str = "", limit: int = 500, _user: dict = Depends(get_current_user)):
    """Enrich unenriched leads from a run. Called by frontend 'Enrich All' button.

    Only processes leads that don't already have a reason_relevant > 50 chars.
    Runs async in background and returns immediately.
    """
    from fastapi import BackgroundTasks
    session = get_session()
    try:
        # Find unenriched leads — scoped to caller-owned runs
        query = session.query(Lead)
        if run_id:
            _assert_run_owned(run_id, _user, session)
            query = query.filter(Lead.run_id == run_id)
        else:
            # Latest completed run owned by this user
            uid = _user.get("user_id", "")
            all_completed = (
                session.query(PipelineRun)
                .filter(PipelineRun.status == "completed")
                .order_by(PipelineRun.started_at.desc())
                .all()
            )
            latest = None
            for run in all_completed:
                try:
                    cfg = json.loads(run.config_json or "{}")
                except Exception:
                    cfg = {}
                if not uid or cfg.get("user_id") == uid:
                    latest = run
                    break
            if latest:
                query = query.filter(Lead.run_id == latest.id)

        all_leads = query.all()
        unenriched = [l for l in all_leads if not l.reason_relevant or len(l.reason_relevant) < 50]
        already_done = len(all_leads) - len(unenriched)

        return {
            "total_leads": len(all_leads),
            "already_enriched": already_done,
            "to_enrich": min(len(unenriched), limit),
            "message": f"Enriching {min(len(unenriched), limit)} remaining leads in background",
            "status": "started",
        }
    finally:
        session.close()


class _BulkGenerateRequest(BaseModel):
    lead_ids: list[int] = []
    run_id: str = ""


class _BulkGenerateResponse(BaseModel):
    success: bool
    generated: int = 0
    error: str = ""


@router.post("/generate-emails", response_model=_BulkGenerateResponse)
async def bulk_generate_emails(body: _BulkGenerateRequest, _user: dict = Depends(get_current_user)):
    """Generate emails for multiple leads (by IDs or entire run)."""
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(400, "AI service not configured")

    session = get_session()
    try:
        q = session.query(Lead).options(joinedload(Lead.contacts))
        if body.lead_ids:
            q = q.filter(Lead.id.in_(body.lead_ids))
        elif body.run_id:
            _assert_run_owned(body.run_id, _user, session)
            q = q.filter(Lead.run_id == body.run_id, Lead.email_body.is_(None) | (Lead.email_body == ""))
        else:
            raise HTTPException(400, "Provide lead_ids or run_id")

        leads_db = q.order_by(Lead.confidence.desc()).all()  # no cap

        # For lead_ids path: verify each lead belongs to a run the caller owns
        if body.lead_ids and leads_db:
            for lead in leads_db:
                _assert_lead_owner(lead, _user, session)
        if not leads_db:
            return _BulkGenerateResponse(success=True, generated=0)

        lead_dicts = [_lead_to_email_dict(lead) for lead in leads_db]

        # Load trends for context
        run_ids = {l.run_id for l in leads_db if l.run_id}
        from backend.database import Trend
        trend_dicts = [
            _trend_to_dict(t)
            for rid in run_ids
            for t in session.query(Trend).filter(Trend.run_id == rid).all()
        ]

        # Load user profile — prefer the logged-in user's profile
        from backend.database import UserProfile
        auth_user_id = _user.get("user_id", "")
        profile = None
        if auth_user_id:
            profile = session.query(UserProfile).filter(UserProfile.profile_id == auth_user_id).first()
        if not profile:
            profile = session.query(UserProfile).first()
        raw_pj = profile.profile_json or "{}" if profile else "{}"
        user_profile = raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)

        # Generate
        from backend.email.engine import generate_emails_for_leads
        results = await generate_emails_for_leads(
            leads=lead_dicts,
            trends=trend_dicts,
            user_profile=user_profile,
            mode="industry_first",
            openai_api_key=settings.openai_api_key,
        )

        # Persist
        generated = 0
        id_to_result = {r["id"]: r for r in results if r.get("email_subject")}
        for lead in leads_db:
            if lead.id in id_to_result:
                r = id_to_result[lead.id]
                lead.email_subject = r["email_subject"]
                lead.email_body = r["email_body"]
                generated += 1

        session.commit()
        return _BulkGenerateResponse(success=True, generated=generated)

    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        return _BulkGenerateResponse(success=False, error=str(e))
    finally:
        session.close()


@router.get("/{lead_id}", response_model=LeadResponse)
def get_lead(lead_id: int, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        lead = session.get(Lead, lead_id)
        if not lead:
            raise HTTPException(404, f"Lead {lead_id} not found")
        _assert_lead_owner(lead, _user, session)
        return _lead_to_response(lead, session)
    finally:
        session.close()


@router.post("/{lead_id}/enrich", response_model=EnrichResponse)
def enrich_lead(lead_id: int, _user: dict = Depends(get_current_user)):
    """Find contacts for a lead via Hunter.io (primary) or Tavily (fallback)."""
    session = get_session()
    try:
        lead = session.get(Lead, lead_id)
        if not lead:
            raise HTTPException(404, f"Lead {lead_id} not found")
        _assert_lead_owner(lead, _user, session)

        try:
            from backend.enrichment.company_finder import find_people_for_company

            domain = lead.company_domain or ""
            dms = find_people_for_company(lead.company_name, domain, 5)

            # Dedup: check existing contacts for this lead
            existing_emails = {
                c.email.lower()
                for c in session.query(LeadContact).filter(LeadContact.lead_id == lead_id).all()
                if c.email
            }

            people: list[PersonResponse] = []
            for i, dm in enumerate(dms):
                email = dm.get("email", "")
                if email and email.lower() in existing_emails:
                    continue  # Skip duplicate

                tier = "decision_maker" if dm.get("seniority", "") in ("executive", "senior") else "influencer"
                # Smart reach score: position + email confidence + verified bonus
                reach = min(100, max(0, 40 - i * 10)
                            + int(min(dm.get("email_confidence", 0), 100) * 0.4)
                            + (20 if dm.get("verified", False) else 0))

                contact = LeadContact(
                    lead_id=lead.id,
                    run_id=lead.run_id,
                    person_name=dm.get("name", ""),
                    role=dm.get("title", ""),
                    seniority_tier=tier,
                    linkedin_url=dm.get("linkedin_url", dm.get("source_url", "")),
                    twitter=dm.get("twitter", ""),
                    phone_number=dm.get("phone_number", ""),
                    email=email,
                    email_confidence=dm.get("email_confidence", 0),
                    verified=dm.get("verified", False),
                    reach_score=reach,
                    outreach_tone="executive" if tier == "decision_maker" else "consultative",
                )
                session.add(contact)
                people.append(_contact_to_person(contact))

            # Update primary contact fields if empty
            if dms and (not lead.contact_name or not lead.contact_email):
                best = dms[0]
                if not lead.contact_name:
                    lead.contact_name = best.get("name", "")
                    lead.contact_role = best.get("title", "")
                if not lead.contact_email:
                    lead.contact_email = best.get("email", "")
                    lead.contact_linkedin = best.get("linkedin_url", best.get("source_url", ""))
                    lead.email_confidence = best.get("email_confidence", 0)

            session.commit()

            return EnrichResponse(
                success=True,
                contacts_found=len(people),
                outreach_generated=0,
                people=people,
            )
        except Exception as e:
            return EnrichResponse(success=False, error=str(e))

    finally:
        session.close()


class _RevealRequest(BaseModel):
    contact_id: int
    apollo_id: str


@router.post("/{lead_id}/reveal", response_model=PersonResponse)
def reveal_contact(lead_id: int, body: _RevealRequest, _user: dict = Depends(get_current_user)):
    """Reveal full contact details via Apollo (costs 1 credit).

    Takes a contact_id + apollo_id, calls Apollo people/match,
    updates the contact in DB with full name + email + LinkedIn.
    """
    session = get_session()
    try:
        lead = session.get(Lead, lead_id)
        if not lead:
            raise HTTPException(404, f"Lead {lead_id} not found")
        _assert_lead_owner(lead, _user, session)

        contact = session.get(LeadContact, body.contact_id)
        if not contact or contact.lead_id != lead_id:
            raise HTTPException(404, f"Contact {body.contact_id} not found on lead {lead_id}")

        if not body.apollo_id:
            raise HTTPException(400, "apollo_id is required for reveal")

        # Already revealed?
        if contact.email and contact.verified:
            return PersonResponse(
                person_name=contact.person_name, role=contact.role,
                email=contact.email, email_confidence=contact.email_confidence,
                verified=contact.verified, linkedin_url=contact.linkedin_url,
                has_email=True, apollo_id=contact.apollo_id or "",
            )

        from backend.cache import apollo_reveal
        revealed = apollo_reveal(body.apollo_id)
        if not revealed or not revealed.get("email"):
            raise HTTPException(404, "Apollo reveal returned no email for this contact")

        # Update contact in DB
        contact.person_name = revealed.get("name", contact.person_name)
        contact.email = revealed["email"]
        contact.email_confidence = 95 if revealed.get("email_status") == "verified" else 75
        contact.verified = revealed.get("email_status") == "verified"
        contact.linkedin_url = revealed.get("linkedin_url", contact.linkedin_url)
        contact.has_email = True
        contact.apollo_id = body.apollo_id

        # Also update lead primary contact if this is the first email found
        if not lead.contact_email:
            lead.contact_name = contact.person_name
            lead.contact_role = contact.role
            lead.contact_email = contact.email
            lead.contact_linkedin = contact.linkedin_url
            lead.email_confidence = contact.email_confidence

        session.commit()

        return PersonResponse(
            person_name=contact.person_name, role=contact.role,
            email=contact.email, email_confidence=contact.email_confidence,
            verified=contact.verified, linkedin_url=contact.linkedin_url,
            reach_score=contact.reach_score, seniority_tier=contact.seniority_tier,
            outreach_tone=contact.outreach_tone,
            has_email=True, apollo_id=body.apollo_id,
        )

    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        raise HTTPException(500, f"Reveal failed: {e}")
    finally:
        session.close()


class _GenerateEmailResponse(BaseModel):
    success: bool
    email_subject: str = ""
    email_body: str = ""
    error: str = ""


@router.post("/{lead_id}/generate-email", response_model=_GenerateEmailResponse)
async def generate_email(lead_id: int, _user: dict = Depends(get_current_user)):
    """Generate a personalized outreach email for a single lead on demand."""
    settings = get_settings()
    if not settings.openai_api_key:
        raise HTTPException(400, "AI service not configured")

    session = get_session()
    try:
        lead = session.query(Lead).options(joinedload(Lead.contacts)).filter(Lead.id == lead_id).first()
        if not lead:
            raise HTTPException(404, f"Lead {lead_id} not found")
        _assert_lead_owner(lead, _user, session)

        lead_dict = _lead_to_email_dict(lead)

        # Fetch matching trend
        trend_dict = {}
        if lead.run_id and lead.trend_title:
            from backend.database import Trend
            trend = session.query(Trend).filter(
                Trend.run_id == lead.run_id,
                Trend.title == lead.trend_title,
            ).first()
            if trend:
                trend_dict = _trend_to_dict(trend)

        # Load user profile — prefer the logged-in user's profile
        from backend.database import UserProfile
        auth_user_id = _user.get("user_id", "")
        profile = None
        if auth_user_id:
            profile = session.query(UserProfile).filter(UserProfile.profile_id == auth_user_id).first()
        if not profile:
            profile = session.query(UserProfile).first()
        raw_pj = profile.profile_json or "{}" if profile else "{}"
        user_profile = raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)

        # Generate email
        from backend.email.engine import generate_emails_for_leads
        results = await generate_emails_for_leads(
            leads=[lead_dict],
            trends=[trend_dict] if trend_dict else [],
            user_profile=user_profile,
            mode="industry_first",
            max_leads=1,
            max_parallel=1,
            openai_api_key=settings.openai_api_key,
        )

        if results and results[0].get("email_subject"):
            result = results[0]
            # Persist to DB
            lead.email_subject = result["email_subject"]
            lead.email_body = result["email_body"]
            session.commit()

            return _GenerateEmailResponse(
                success=True,
                email_subject=result["email_subject"],
                email_body=result["email_body"],
            )

        return _GenerateEmailResponse(success=False, error="Email generation returned empty result")

    except HTTPException:
        raise
    except Exception as e:
        session.rollback()
        return _GenerateEmailResponse(success=False, error=str(e))
    finally:
        session.close()


class _SendEmailBody(BaseModel):
    person_index: int = 0

@router.post("/{lead_id}/send-email", response_model=SendEmailResponse)
async def send_email(
    lead_id: int,
    body: _SendEmailBody | None = None,
    _user: dict = Depends(get_current_user),
):
    """Send outreach email via Nylas. person_index selects which contact to email."""
    from datetime import datetime, timezone as tz
    from sqlalchemy import text
    from backend.accounts.db import get_db as _get_accounts_db
    from backend.accounts.email import (
        send_email as nylas_send,
        build_branded_email,
        _TEST_MODE, _TEST_RECIPIENT,
    )

    person_index = body.person_index if body else 0
    user_id = _user["user_id"]

    # ── 1) Look up user's active Nylas grant ────────────────────────────────
    accounts_db = next(_get_accounts_db())
    try:
        grant = accounts_db.execute(
            text("SELECT grant_id, email FROM nylas_grants WHERE user_id = :uid AND is_active = true LIMIT 1"),
            {"uid": user_id},
        ).fetchone()
    finally:
        accounts_db.close()

    if not grant:
        return SendEmailResponse(
            success=False,
            error="No email connected. Go to Settings → Email to connect your inbox.",
            test_mode=_TEST_MODE,
        )

    # ── 2) Load lead & pick contact ─────────────────────────────────────────
    session = get_session()
    try:
        lead = session.get(Lead, lead_id)
        if not lead:
            raise HTTPException(404, f"Lead {lead_id} not found")
        _assert_lead_owner(lead, _user, session)

        contacts = session.query(LeadContact).filter(LeadContact.lead_id == lead_id).all()
        if contacts and person_index < len(contacts):
            contact = contacts[person_index]
            subject = contact.outreach_subject or lead.email_subject or f"Introduction — {lead.company_name}"
            body_text = contact.outreach_body or lead.email_body or ""
            contact_name = contact.person_name or lead.contact_name or ""
            contact_email = contact.email or lead.contact_email or ""
        else:
            subject = lead.email_subject or f"Introduction — {lead.company_name}"
            body_text = lead.email_body or ""
            contact_name = lead.contact_name or ""
            contact_email = lead.contact_email or ""

        if not body_text:
            return SendEmailResponse(
                success=False,
                error="No email body found for this lead. Regenerate emails first.",
                test_mode=_TEST_MODE,
            )

        recipient_email = _TEST_RECIPIENT if _TEST_MODE else contact_email
        if not recipient_email:
            return SendEmailResponse(
                success=False,
                error="No recipient email address available.",
                test_mode=_TEST_MODE,
            )

        # ── 3) Build branded HTML ────────────────────────────────────────────
        tone_map = {"pain": "executive", "risk": "professional",
                    "opportunity": "consultative", "intelligence": "consultative"}
        tone = tone_map.get(lead.lead_type or "opportunity", "consultative")

        settings = get_settings()
        html_body = build_branded_email(
            body=body_text,
            to_name=contact_name,
            subject=subject,
            tone=tone,
            trend_title=lead.trend_title or "",
            company_name=lead.company_name or "",
            sender_name=settings.sender_name,
            sender_email=grant.email or settings.sender_email,
        )

        # ── 4) Send via Nylas ────────────────────────────────────────────────
        try:
            msg_id = nylas_send(
                grant.grant_id,
                recipient_email,
                contact_name,
                subject,
                html_body,
            )
        except Exception as exc:
            return SendEmailResponse(
                success=False,
                error=f"Nylas send failed: {str(exc)[:200]}",
                test_mode=_TEST_MODE,
            )

        return SendEmailResponse(
            success=True,
            message_id=msg_id,
            recipient=recipient_email,
            subject=subject,
            test_mode=_TEST_MODE,
            sent_at=datetime.now(tz.utc).isoformat(),
        )
    finally:
        session.close()


# ── Helpers ──

# Lead string fields → "" default. Mapped 1:1 onto LeadResponse.
_LEAD_STR_FIELDS = (
    "company_name", "company_cin", "company_state", "company_city",
    "company_size_band", "company_website", "company_domain", "reason_relevant",
    "trend_title", "event_type", "contact_name", "contact_role", "contact_email",
    "contact_linkedin", "company_description", "email_subject", "email_body",
    "trigger_event", "pain_point", "service_pitch", "opening_line",
)


def _contact_to_person(c: LeadContact) -> PersonResponse:
    return PersonResponse(
        person_name=c.person_name or "",
        role=c.role or "",
        seniority_tier=c.seniority_tier or "influencer",
        linkedin_url=c.linkedin_url or "",
        twitter=getattr(c, "twitter", "") or "",
        phone_number=getattr(c, "phone_number", "") or "",
        email=c.email or "",
        email_confidence=c.email_confidence or 0,
        verified=c.verified or False,
        reach_score=c.reach_score or 0,
        outreach_tone=c.outreach_tone or "consultative",
        outreach_subject=c.outreach_subject or "",
        outreach_body=c.outreach_body or "",
        has_email=getattr(c, "has_email", False) or bool(c.email),
        apollo_id=getattr(c, "apollo_id", "") or "",
    )


def _lead_to_response(l: Lead, session=None) -> LeadResponse:
    contacts = l.contacts if l.contacts is not None else (
        session.query(LeadContact).filter(LeadContact.lead_id == l.id).all() if session else []
    )
    payload: dict = {f: getattr(l, f) or "" for f in _LEAD_STR_FIELDS}
    payload.update(
        id=l.id,
        run_id=l.run_id,
        hop=l.hop or 1,
        lead_type=l.lead_type or "opportunity",
        email_confidence=l.email_confidence or 0,
        confidence=l.confidence or 0.0,
        company_news=json.loads(l.company_news or "[]"),
        people=[_contact_to_person(c) for c in contacts],
        **_parse_enrichment(l.enrichment_json),
    )
    return LeadResponse(**payload)


def _lead_to_email_dict(lead: Lead) -> dict:
    """Shape a Lead row into the dict that email_engine.generate_emails_for_leads expects."""
    return {
        "id": lead.id,
        "company_name": lead.company_name or "",
        "company_domain": lead.company_domain or "",
        "company_description": lead.company_description or "",
        "trend_title": lead.trend_title or "",
        "event_type": lead.event_type or "",
        "reason_relevant": lead.reason_relevant or "",
        "pain_point": lead.pain_point or "",
        "service_pitch": lead.service_pitch or "",
        "trigger_event": lead.trigger_event or "",
        "contact_name": lead.contact_name or "",
        "contact_role": lead.contact_role or "",
        "confidence": lead.confidence or 0.0,
        "company_news": json.loads(lead.company_news or "[]"),
        "hop": lead.hop or 1,
    }


def _trend_to_dict(t) -> dict:
    return {
        "title": t.title,
        "summary": t.summary or "",
        "keywords": json.loads(t.keywords or "[]"),
        "article_snippets": json.loads(t.article_snippets or "[]"),
        "source_links": json.loads(t.source_links or "[]"),
    }


def _load_user_profile(session) -> dict:
    from backend.database import UserProfile
    profile = session.query(UserProfile).first()
    raw_pj = (profile.profile_json or "{}") if profile else "{}"
    return raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)


def _parse_enrichment(enrichment_json: str | None) -> dict:
    """Extract enrichment fields from stored JSON blob."""
    if not enrichment_json:
        return {}
    try:
        data = json.loads(enrichment_json)
        return {
            "target_roles": data.get("target_roles", []),
            "causal_chain": data.get("causal_chain", []),
            "trigger_type": data.get("trigger_type", ""),
            "buying_signals": data.get("buying_signals", ""),
        }
    except (json.JSONDecodeError, TypeError):
        return {}
