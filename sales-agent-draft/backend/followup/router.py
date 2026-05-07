"""Follow-up scheduler — tracks sent outreach and surfaces due follow-ups.

Follow-up delivery goes through the desktop client (Outlook), not Nylas.
When the user triggers a follow-up, this router:
  1. Generates the email content (same-signal thread reply OR new-signal fresh email)
  2. Inserts a DesktopEmailBatch so the desktop client picks it up on its next poll
  3. Marks the OutreachRecord as "queued"

The desktop reports back via POST /api/desktop/status. That handler reads
`outreach_record_id` from the batch payload and flips the record to "sent"/"failed".

followup_status lifecycle:
  pending → queued (batch created, desktop hasn't sent yet)
           → sent   (desktop confirmed)
           → failed (desktop reported failure)
           → dismissed
           → snoozed (re-enters pending with new due date)

Endpoints (all require JWT auth, mounted at /api/v1/followup):
  GET  /due                     — list records where follow-up is due now
  GET  /all                     — full outreach history for the user
  POST /send/{record_id}        — generate email + queue desktop batch
  POST /dismiss/{record_id}     — mark dismissed (no follow-up needed)
  POST /snooze/{record_id}      — push due date forward by N days
  POST /record                  — manually create an outreach record
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.accounts.auth import get_current_user
from backend.accounts.db import get_db
from backend.accounts.models import DesktopEmailBatch
from backend.database import FOLLOWUP_DAYS, Lead, OutreachRecord, get_session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/followup", tags=["Followup"])

# ── Pydantic schemas ──────────────────────────────────────────────────────────

class RecordOutreachRequest(BaseModel):
    company_name: str
    company_domain: str = ""
    contact_email: str
    contact_name: str = ""
    contact_role: str = ""
    lead_id: int | None = None
    trigger_signal: str = ""
    trigger_title: str = ""
    original_subject: str
    original_body: str


class SnoozeRequest(BaseModel):
    days: int = FOLLOWUP_DAYS


class FollowupRecordOut(BaseModel):
    id: str
    company_name: str
    company_domain: str | None
    contact_email: str
    contact_name: str | None
    contact_role: str | None
    lead_id: int | None
    trigger_signal: str | None
    trigger_title: str | None
    original_subject: str
    sent_at: datetime
    followup_due_at: datetime
    followup_status: str
    followup_sent_at: datetime | None
    followup_subject: str | None
    followup_body: str | None
    followup_mode: str | None
    followup_batch_id: str | None
    followup_matched_products: str | None   # raw JSON string
    followup_cited_signals: str | None      # raw JSON string
    created_at: datetime

    model_config = {"from_attributes": True}


class QueueFollowupResponse(BaseModel):
    batch_id: str
    mode: str     # "followup" | "new_signal"
    subject: str


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_record(record_id: str, user_id: str, session: Session) -> OutreachRecord:
    rec = session.get(OutreachRecord, record_id)
    if not rec or rec.user_id != user_id:
        raise HTTPException(404, detail="Outreach record not found")
    return rec


def _latest_lead_for_company(company_name: str, session: Session) -> Lead | None:
    return (
        session.query(Lead)
        .filter(Lead.company_name.ilike(f"%{company_name}%"))
        .order_by(Lead.created_at.desc())
        .first()
    )


def _sender_info(user_id: str, db: Session) -> dict:
    row = db.execute(
        text("SELECT user_name, profile_json FROM user_profiles WHERE auth_user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return {"sender_name": "", "sender_company": "", "products": []}
    pj = row.profile_json
    if isinstance(pj, str):
        pj = json.loads(pj) if pj else {}
    return {
        "sender_name":    row.user_name or "",
        "sender_company": pj.get("own_company", ""),
        "products":       pj.get("own_products") or [],
    }


def _require_desktop_pat(user_id: str, db: Session) -> None:
    row = db.execute(
        text("SELECT desktop_pat FROM users WHERE id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row or not row.desktop_pat:
        raise HTTPException(
            400,
            detail=(
                "Desktop client not configured. "
                "Generate a PAT in Settings → Desktop and connect the desktop app."
            ),
        )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/due", response_model=list[FollowupRecordOut], summary="Follow-ups due now")
def list_due_followups(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> list[FollowupRecordOut]:
    session = get_session()
    try:
        now = datetime.now(timezone.utc)
        records = (
            session.query(OutreachRecord)
            .filter(
                OutreachRecord.user_id == user["user_id"],
                OutreachRecord.followup_status == "pending",
                OutreachRecord.followup_due_at <= now,
            )
            .order_by(OutreachRecord.followup_due_at.asc())
            .all()
        )
        return records  # type: ignore[return-value]
    finally:
        session.close()


@router.get("/all", response_model=list[FollowupRecordOut], summary="Full outreach history")
def list_all_outreach(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> list[FollowupRecordOut]:
    session = get_session()
    try:
        records = (
            session.query(OutreachRecord)
            .filter(OutreachRecord.user_id == user["user_id"])
            .order_by(OutreachRecord.sent_at.desc())
            .limit(200)
            .all()
        )
        return records  # type: ignore[return-value]
    finally:
        session.close()


@router.post(
    "/send/{record_id}",
    response_model=QueueFollowupResponse,
    summary="Generate follow-up email and queue it for the desktop client (Outlook)",
)
def send_followup(
    record_id: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> QueueFollowupResponse:
    user_id = user["user_id"]

    # Desktop client must be configured — it is the send path
    _require_desktop_pat(user_id, db)

    session = get_session()
    try:
        rec = _get_record(record_id, user_id, session)

        if rec.followup_status in ("sent", "queued"):
            raise HTTPException(400, detail="Follow-up already sent or queued for this record.")
        if rec.followup_status == "dismissed":
            raise HTTPException(400, detail="This record was dismissed. Snooze it to re-enable.")

        sender = _sender_info(user_id, db)

        # ── Source context for the brain ──────────────────────────────────────
        tagged_signals: list[dict] = []
        company_understanding = ""
        from backend.database import SavedCompany
        saved = (
            session.query(SavedCompany)
            .filter_by(company_name=rec.company_name)
            .first()
        )
        if saved and saved.generated_emails_json:
            try:
                cached = json.loads(saved.generated_emails_json) if isinstance(saved.generated_emails_json, str) else saved.generated_emails_json
                tagged_signals = cached.get("tagged_signals") or []
                company_understanding = cached.get("company_understanding") or ""
            except Exception:
                pass

        # ── New signal detection ──────────────────────────────────────────────
        # Compare event_types in current tagged_signals against original trigger.
        # If new event_types have appeared since the first email, use new_signal mode.
        latest_lead = _latest_lead_for_company(rec.company_name, session)
        current_event_types: set[str] = set()
        for ts in tagged_signals:
            for et in (ts.get("event_types") or []):
                if et:
                    current_event_types.add(et)
        if latest_lead and latest_lead.event_type:
            current_event_types.add(latest_lead.event_type)

        original_trigger = rec.trigger_signal or ""
        new_event_types = current_event_types - {original_trigger} if original_trigger else set()
        new_signal = bool(new_event_types)

        new_trigger_title = ""
        new_trigger_signal = ""
        if new_signal:
            for ts in tagged_signals:
                for et in (ts.get("event_types") or []):
                    if et in new_event_types:
                        new_trigger_title  = ts.get("signal_summary") or ts.get("verbatim_phrase") or ""
                        new_trigger_signal = et
                        break
                if new_trigger_signal:
                    break
            if not new_trigger_signal and latest_lead:
                new_trigger_title  = latest_lead.trend_title or latest_lead.event_type or ""
                new_trigger_signal = latest_lead.event_type or ""

        # ── Call the brain ─────────────────────────────────────────────────────
        # Always generate fresh content addressed to the ORIGINAL contact
        # (rec.contact_name / rec.contact_role / rec.contact_email).
        # Never reuse a pre-generated email from a different lead — that email
        # was written for whoever happened to be in that lead, not our target.
        from backend.config import get_settings
        from backend.email.brain import generate_followup_script
        api_key = get_settings().openai_api_key or ""
        result = generate_followup_script(
            company_name=rec.company_name,
            target_industry="",
            contact_name=rec.contact_name or "",
            contact_role=rec.contact_role or "",
            original_subject=rec.original_subject,
            original_body=rec.original_body,
            trigger_title=rec.trigger_title or rec.trigger_signal or "",
            trigger_signal=rec.trigger_signal or "",
            tagged_signals=tagged_signals,
            company_understanding=company_understanding,
            user_company=sender["sender_company"],
            user_sender_name=sender["sender_name"],
            products=sender["products"],
            api_key=api_key,
            new_trigger_title=new_trigger_title,
            new_trigger_signal=new_trigger_signal,
            attempt=(rec.followup_count or 0) + 1,
        )
        if "error" in result and not result.get("subject"):
            raise HTTPException(500, detail=f"Follow-up generation failed: {result['error']}")
        subject = result.get("subject") or f"Re: {rec.original_subject}"
        body = result.get("body") or ""
        mode = result.get("followup_mode") or ("new_signal" if new_signal else "same_signal")

        # Build the desktop batch payload — same structure the desktop client expects
        batch_payload = {
            "user_company": sender["sender_company"],
            "company_understanding": (
                f"Follow-up ({mode.replace('_', ' ')}) on previous outreach"
            ),
            # stored for the /api/desktop/status callback to close the loop
            "outreach_record_id": record_id,
            "emails": [
                {
                    "stakeholder_name": rec.contact_name or "",
                    "stakeholder_role": rec.contact_role or "",
                    "recipient_email": rec.contact_email,
                    "email_confidence": 80,
                    "subject": subject,
                    "body": body,
                    "matched_products": result.get("matched_products") or [],
                    "cited_signals": result.get("cited_signals") or [],
                }
            ],
        }

        batch = DesktopEmailBatch(
            user_id=user_id,
            company_name=rec.company_name,
            target_industry="",
            payload=batch_payload,
            status="pending",
        )
        db.add(batch)
        db.flush()   # get batch.id before committing
        batch_id = str(batch.id)

        # Persist every detail from the brain result before the desktop sends it.
        rec.followup_status = "queued"
        rec.followup_subject = subject
        rec.followup_body = body
        rec.followup_mode = mode
        rec.followup_batch_id = batch_id
        rec.followup_matched_products = json.dumps(result.get("matched_products") or [])
        rec.followup_cited_signals = json.dumps(result.get("cited_signals") or [])

        # Create WarmupScheduleItem so desktop_v2 (schedule/next) picks it up immediately.
        import uuid as _uuid
        from backend.database import WarmupScheduleItem
        session.add(WarmupScheduleItem(
            id           = str(_uuid.uuid4()),
            user_id      = user_id,
            batch_id     = batch_id,
            company_name = rec.company_name,
            contact_email= rec.contact_email,
            contact_name = rec.contact_name,
            contact_role = rec.contact_role,
            subject      = subject,
            body         = body,
            status       = "pending",
            scheduled_for= datetime.now(timezone.utc),
        ))

        db.commit()
        session.commit()

        return QueueFollowupResponse(batch_id=batch_id, mode=mode, subject=subject)
    finally:
        session.close()


@router.post("/dismiss/{record_id}", summary="Dismiss a follow-up")
def dismiss_followup(
    record_id: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    session = get_session()
    try:
        rec = _get_record(record_id, user["user_id"], session)
        rec.followup_status = "dismissed"
        session.commit()
        return {"ok": True}
    finally:
        session.close()


@router.post("/snooze/{record_id}", summary="Snooze a follow-up by N days")
def snooze_followup(
    record_id: str,
    body: SnoozeRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    days = max(1, min(body.days, 90))
    session = get_session()
    try:
        rec = _get_record(record_id, user["user_id"], session)
        rec.followup_status = "pending"
        rec.followup_due_at = datetime.now(timezone.utc) + timedelta(days=days)
        session.commit()
        return {"ok": True, "followup_due_at": rec.followup_due_at.isoformat()}
    finally:
        session.close()


@router.post("/record", response_model=FollowupRecordOut, summary="Manually record an outreach")
def record_outreach(
    body: RecordOutreachRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> FollowupRecordOut:
    now = datetime.now(timezone.utc)
    session = get_session()
    try:
        rec = OutreachRecord(
            user_id=user["user_id"],
            company_name=body.company_name,
            company_domain=body.company_domain or None,
            contact_email=body.contact_email,
            contact_name=body.contact_name or None,
            contact_role=body.contact_role or None,
            lead_id=body.lead_id,
            trigger_signal=body.trigger_signal or None,
            trigger_title=body.trigger_title or None,
            original_subject=body.original_subject,
            original_body=body.original_body,
            sent_at=now,
            followup_due_at=now + timedelta(days=FOLLOWUP_DAYS),
            followup_status="pending",
        )
        session.add(rec)
        session.commit()
        session.refresh(rec)
        return rec  # type: ignore[return-value]
    finally:
        session.close()
