"""Desktop client API — Personal Access Token (PAT) auth, batch queue.

Two auth modes:
  - Web routes (PAT-management + transfer): use the existing `get_current_user`
    dependency (Auth0 JWT or proxy-header).
  - Desktop routes (pull/status): use Bearer PAT in `Authorization` header,
    matched against `users.desktop_pat`.

Flow:
  1. User generates a PAT in the web app (POST /api/desktop/pat).
  2. User clicks "Transfer to Desktop" on a generated pitch
     → POST /api/desktop/transfer with the OutreachEmailsResponse
     → row inserted into `desktop_email_batches` with status='pending'.
  3. Desktop client (PAT auth) polls GET /api/desktop/pending
     → returns oldest pending batch, marks it 'claimed'.
  4. Desktop sends through Outlook, then POST /api/desktop/status with results.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

from backend.accounts.auth import get_current_user
from backend.accounts.db import get_db
from backend.accounts.models import DesktopEmailBatch, User
from backend.database import WarmupScheduleItem, get_session as _get_main_session

router = APIRouter(tags=["Desktop"])

_PAT_PREFIX = "ccpat_"   # CoherentConnect PAT — easy to recognize


def _extract_trigger_fields(email_dict: dict, batch_payload: dict | None = None) -> tuple[str | None, str | None]:
    """Extract (trigger_signal, trigger_title) from a generated email dict.

    cited_signals is a flat list of verbatim phrase strings.
    tagged_signals (on the batch payload) is a list of dicts with event_types.
    Strategy:
      1. Match the first cited_signal phrase against tagged_signals verbatim_phrase
         to get the event_type — this is the most reliable source.
      2. Fall back to the first tagged_signal's event_types[0] if no match.
      3. trigger_title = the first cited_signal phrase (the actual hook sentence).
    """
    import json as _json

    cited: list[str] = []
    for c in (email_dict.get("cited_signals") or []):
        if isinstance(c, str) and c.strip():
            cited.append(c.strip())
        elif isinstance(c, dict):
            phrase = c.get("verbatim_phrase") or c.get("phrase") or ""
            if phrase:
                cited.append(phrase)

    trigger_title = cited[0] if cited else (email_dict.get("subject") or None)

    # Try to resolve event_type from tagged_signals on the batch payload
    tagged: list[dict] = []
    if batch_payload:
        tagged = batch_payload.get("tagged_signals") or []

    trigger_signal: str | None = None
    if cited and tagged:
        first_phrase_lower = cited[0].lower()[:60]
        for ts in tagged:
            vp = (ts.get("verbatim_phrase") or ts.get("signal_summary") or "").lower()
            if first_phrase_lower and (first_phrase_lower in vp or vp[:60] in first_phrase_lower):
                event_types = ts.get("event_types") or []
                if event_types:
                    trigger_signal = event_types[0]
                    break
    # Final fallback: first tagged_signal's first event_type
    if not trigger_signal and tagged:
        event_types = (tagged[0].get("event_types") or [])
        if event_types:
            trigger_signal = event_types[0]

    return trigger_signal or None, trigger_title or None
_pat_bearer = HTTPBearer(auto_error=False)


# ── PAT auth dependency ──────────────────────────────────────────────────────

def get_user_by_pat(
    creds: HTTPAuthorizationCredentials | None = Depends(_pat_bearer),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the user row from a Bearer PAT. Used by desktop-client routes."""
    if not creds or not creds.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Missing PAT")
    pat = creds.credentials.strip()
    if not pat.startswith(_PAT_PREFIX):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Invalid PAT format")
    user = db.query(User).filter(User.desktop_pat == pat).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="PAT not recognized")
    return user


# ── Schemas ──────────────────────────────────────────────────────────────────

class PatStatusResponse(BaseModel):
    has_pat: bool
    created_at: Optional[datetime] = None


class PatGenerateResponse(BaseModel):
    pat: str = Field(..., description="The newly minted PAT — show it to the user once.")
    created_at: datetime


class TransferRequest(BaseModel):
    """Frontend POSTs the OutreachEmailsResponse it just received."""
    company_name: str
    target_industry: Optional[str] = ""
    payload: dict


class TransferResponse(BaseModel):
    batch_id: str
    queued_emails: int


class PendingBatchEmail(BaseModel):
    stakeholder_name: str
    stakeholder_role: str
    recipient_email: str
    email_confidence: int
    subject: str
    body: str
    matched_products: list = []
    cited_signals: list = []


class PendingBatchResponse(BaseModel):
    batch_id: str
    company_name: str
    target_industry: str
    user_company: str
    company_understanding: str
    emails: list[PendingBatchEmail]
    created_at: datetime


class StatusReport(BaseModel):
    batch_id: str
    overall_status: str = Field(..., description="sent | failed | discarded")
    per_email: list[dict] = Field(default_factory=list,
                                   description="[{email, status, error?}]")


# ── Web routes (Auth0 / proxy-header auth) ───────────────────────────────────

@router.get("/pat", response_model=PatStatusResponse,
            summary="Has the current user generated a desktop PAT?")
def get_pat_status(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> PatStatusResponse:
    row = db.query(User).filter(User.id == user["user_id"]).first()
    if not row:
        return PatStatusResponse(has_pat=False)
    return PatStatusResponse(
        has_pat=bool(row.desktop_pat),
        created_at=row.desktop_pat_created_at,
    )


@router.post("/pat", response_model=PatGenerateResponse,
             summary="Generate (or regenerate) a desktop PAT for the current user")
def generate_pat(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> PatGenerateResponse:
    pat = _PAT_PREFIX + secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    # Ensure the user row exists (sync-user normally creates it; defensive upsert)
    db.execute(sql_text("""
        UPDATE users
        SET desktop_pat = :pat, desktop_pat_created_at = :now, updated_at = :now
        WHERE id = :uid
    """), {"pat": pat, "now": now, "uid": user["user_id"]})
    db.commit()
    return PatGenerateResponse(pat=pat, created_at=now)


@router.delete("/pat", summary="Revoke the current user's desktop PAT")
def revoke_pat(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    db.execute(sql_text("""
        UPDATE users
        SET desktop_pat = NULL, desktop_pat_created_at = NULL, updated_at = NOW()
        WHERE id = :uid
    """), {"uid": user["user_id"]})
    db.commit()
    return {"revoked": True}


@router.post("/transfer", response_model=TransferResponse,
             summary="Queue an outreach-email batch for the desktop client to pick up")
def transfer_batch(
    body: TransferRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> TransferResponse:
    payload = body.payload or {}
    emails = payload.get("emails") or []
    if not emails:
        raise HTTPException(status_code=400, detail="payload.emails is empty")

    # Drop emails without a recipient address — desktop can't send them
    sendable = [e for e in emails if (e.get("recipient_email") or "").strip()]
    if not sendable:
        raise HTTPException(
            status_code=400,
            detail="None of the generated emails have a recipient address. "
                   "Apollo could not resolve any decision-maker emails for this company.",
        )

    # ── Per-recipient one-touch policy ─────────────────────────────────────
    # Same dedupe as auto-queue: each address gets at most one first-reachout
    # email per user. Already-scheduled or already-sent addresses are dropped.
    from backend.database import OutreachRecord, WarmupScheduleItem
    addrs_lower = {(e.get("recipient_email") or "").strip().lower() for e in sendable}
    addrs_lower.discard("")
    seen_addrs: set[str] = set()
    if addrs_lower:
        seen_addrs.update(
            (r[0] or "").lower()
            for r in db.query(WarmupScheduleItem.contact_email).filter(
                WarmupScheduleItem.user_id == user["user_id"],
                WarmupScheduleItem.contact_email.in_(list(addrs_lower)),
            ).all()
        )
        try:
            seen_addrs.update(
                (r[0] or "").lower()
                for r in db.query(OutreachRecord.contact_email).filter(
                    OutreachRecord.user_id == user["user_id"],
                    OutreachRecord.contact_email.in_(list(addrs_lower)),
                ).all()
            )
        except Exception:
            logger.warning(
                "transfer dedupe: OutreachRecord query failed for %s — "
                "already-sent contacts may slip through",
                body.company_name, exc_info=True,
            )
    in_batch: set[str] = set()
    deduped: list[dict] = []
    for e in sendable:
        addr = (e.get("recipient_email") or "").strip().lower()
        if not addr or addr in seen_addrs or addr in in_batch:
            continue
        in_batch.add(addr)
        deduped.append(e)
    sendable = deduped
    if not sendable:
        raise HTTPException(
            status_code=409,
            detail="Every recipient in this batch has already been contacted (or is queued). "
                   "Use the followup flow to reach them again.",
        )
    payload["emails"] = sendable

    batch = DesktopEmailBatch(
        user_id=user["user_id"],
        company_name=body.company_name,
        target_industry=body.target_industry or "",
        payload=payload,
        status="pending",
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    logger.info(
        "[Queue] %s — queued %d email(s) for desktop send (batch %s, manual transfer)",
        body.company_name, len(sendable), batch.id,
    )
    return TransferResponse(batch_id=str(batch.id), queued_emails=len(sendable))


# ── Desktop routes (PAT auth) ────────────────────────────────────────────────

@router.get("/pending", response_model=list[PendingBatchResponse],
            summary="(Desktop) Pull all pending batches and atomically claim them")
def pull_pending(
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> list[PendingBatchResponse]:
    rows = (
        db.query(DesktopEmailBatch)
        .filter(DesktopEmailBatch.user_id == user.id,
                DesktopEmailBatch.status == "pending")
        .order_by(DesktopEmailBatch.created_at.asc())
        .all()
    )
    if not rows:
        return []
    now = datetime.now(timezone.utc)
    out: list[PendingBatchResponse] = []
    for r in rows:
        r.status = "claimed"
        r.claimed_at = now
        p = r.payload or {}
        emails = []
        for e in (p.get("emails") or []):
            emails.append(PendingBatchEmail(
                stakeholder_name=e.get("stakeholder_name", "") or "",
                stakeholder_role=e.get("stakeholder_role", "") or "",
                recipient_email=e.get("recipient_email", "") or "",
                email_confidence=int(e.get("email_confidence", 0) or 0),
                subject=e.get("subject", "") or "",
                body=e.get("body", "") or "",
                matched_products=e.get("matched_products") or [],
                cited_signals=e.get("cited_signals") or [],
            ))
        out.append(PendingBatchResponse(
            batch_id=str(r.id),
            company_name=r.company_name,
            target_industry=r.target_industry or "",
            user_company=p.get("user_company", "") or "",
            company_understanding=p.get("company_understanding", "") or "",
            emails=emails,
            created_at=r.created_at,
        ))
    db.commit()
    if out:
        logger.info(
            "[Queue] Desktop claimed %d batch(es) for user=%s (companies: %s)",
            len(out), user.id,
            ", ".join(b.company_name for b in out[:5]) + ("…" if len(out) > 5 else ""),
        )
    return out


@router.post("/status", summary="(Desktop) Report send results back to the server")
def report_status(
    body: StatusReport,
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> dict:
    row = (
        db.query(DesktopEmailBatch)
        .filter(DesktopEmailBatch.id == body.batch_id,
                DesktopEmailBatch.user_id == user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="batch not found")
    if body.overall_status not in ("sent", "failed", "discarded"):
        raise HTTPException(status_code=400, detail="invalid overall_status")
    row.status = body.overall_status
    row.completed_at = datetime.now(timezone.utc)
    row.send_report = {"per_email": body.per_email}
    db.commit()

    # Create OutreachRecord rows for every successfully-sent email in the batch so
    # the calendar and followup system can track them.  Skipped for followup batches
    # (they already have a record) and for failed/discarded batches.
    payload = row.payload or {}
    if body.overall_status == "sent" and not payload.get("outreach_record_id"):
        created_count = 0
        company_for_log = payload.get("company_name") or row.company_name or ""
        try:
            from datetime import timedelta
            from backend.database import OutreachRecord, FOLLOWUP_DAYS, get_session as _gs
            sent_emails = {e.get("email") for e in (body.per_email or []) if e.get("status") == "sent"}
            _now = datetime.now(timezone.utc)
            _s2 = _gs()
            try:
                for em in (payload.get("emails") or []):
                    addr = (em.get("recipient_email") or "").strip()
                    if not addr:
                        continue
                    # Only create a record for emails the desktop confirmed as sent
                    if sent_emails and addr not in sent_emails:
                        continue
                    # Capture the trigger signal the brain anchored this email
                    # on. cited_signals is a list of {event_type, verbatim_phrase, ...}
                    # — first entry is the strongest hook. trigger_title doubles as
                    # a one-line "what did this email lead with" for the calendar.
                    trigger_signal_val, trigger_title_val = _extract_trigger_fields(em, payload)
                    _s2.add(OutreachRecord(
                        user_id=user.id,
                        company_name=company_for_log,
                        company_domain=None,
                        contact_email=addr,
                        contact_name=em.get("stakeholder_name") or None,
                        contact_role=em.get("stakeholder_role") or None,
                        lead_id=None,
                        trigger_signal=trigger_signal_val,
                        trigger_title=trigger_title_val,
                        original_subject=em.get("subject") or "",
                        original_body=em.get("body") or "",
                        sent_at=_now,
                        followup_due_at=_now + timedelta(days=FOLLOWUP_DAYS),
                        followup_status="pending",
                    ))
                    created_count += 1
                _s2.commit()
            finally:
                _s2.close()
            if created_count:
                logger.info(
                    "[Calendar] Batch %s: %s — added %d OutreachRecord(s) to calendar + followup queue",
                    body.batch_id, company_for_log, created_count,
                )
            else:
                logger.info(
                    "[Calendar] Batch %s: %s — no OutreachRecords created (no addresses confirmed sent)",
                    body.batch_id, company_for_log,
                )
        except Exception:
            logger.warning(
                "[Calendar] Failed to create OutreachRecords from desktop batch %s (non-fatal)",
                body.batch_id, exc_info=True,
            )

    # If this batch was generated by the followup system, close the loop on OutreachRecord
    outreach_record_id = payload.get("outreach_record_id")
    if outreach_record_id:
        try:
            from backend.database import OutreachRecord, get_session
            _s = get_session()
            try:
                rec = _s.get(OutreachRecord, outreach_record_id)
                if rec and rec.user_id == user.id:
                    now = datetime.now(timezone.utc)
                    if body.overall_status == "sent":
                        rec.followup_status = "sent"
                        rec.followup_sent_at = now
                    elif body.overall_status == "failed":
                        rec.followup_status = "failed"
                    # discard → leave as "queued" so user can retry
                    _s.commit()
            finally:
                _s.close()
        except Exception:
            import logging as _lg
            _lg.getLogger(__name__).warning(
                "Failed to update OutreachRecord %s from desktop status (non-fatal)",
                outreach_record_id, exc_info=True,
            )

    return {"ok": True}


# ── Warmup schedule endpoints (PAT auth) ─────────────────────────────────────

class ScheduleItemResponse(BaseModel):
    id: str
    batch_id: Optional[str]
    company_name: str
    contact_email: str
    contact_name: Optional[str]
    contact_role: Optional[str]
    subject: str
    body: str
    scheduled_for: datetime
    status: str


class ScheduleStatusUpdate(BaseModel):
    status: str = Field(..., description="sent | failed")
    error: Optional[str] = None
    conv_id: Optional[str] = None          # Outlook ConversationID
    internet_msg_id: Optional[str] = None  # Message-ID header for In-Reply-To matching


class ReplyReport(BaseModel):
    item_id: str              # WarmupScheduleItem.id that got a reply
    contact_email: str
    reply_subject: str = ""
    reply_preview: str = ""
    received_at: str = ""     # "YYYY-MM-DD HH:MM"


@router.get("/schedule/next", response_model=Optional[ScheduleItemResponse],
            summary="(Desktop) Get the next email due to send, or null if nothing is due")
def get_next_scheduled(
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> Optional[ScheduleItemResponse]:
    """Returns the single next pending item whose scheduled_for <= now.
    Desktop client calls this every 5–10 seconds; sends via Outlook when an item arrives.
    Atomically marks it 'sending' so concurrent clients don't double-send.
    """
    session = _get_main_session()
    try:
        now = datetime.now(timezone.utc)
        item = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.user_id == user.id,
                WarmupScheduleItem.status == "pending",
                WarmupScheduleItem.scheduled_for <= now,
            )
            .order_by(WarmupScheduleItem.scheduled_for.asc())
            .with_for_update(skip_locked=True)   # skip rows already locked by other workers
            .first()
        )
        if not item:
            return None
        item.status = "sending"
        session.commit()
        return ScheduleItemResponse(
            id=item.id,
            batch_id=item.batch_id,
            company_name=item.company_name,
            contact_email=item.contact_email,
            contact_name=item.contact_name,
            contact_role=item.contact_role,
            subject=item.subject,
            body=item.body,
            scheduled_for=item.scheduled_for,
            status=item.status,
        )
    finally:
        session.close()


@router.post("/schedule/{item_id}/status",
             summary="(Desktop) Report send result for a schedule item")
def update_schedule_status(
    item_id: str,
    body: ScheduleStatusUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> dict:
    """Desktop calls this after each Outlook send attempt."""
    if body.status not in ("sent", "failed"):
        raise HTTPException(400, "status must be 'sent' or 'failed'")

    session = _get_main_session()
    try:
        item = session.get(WarmupScheduleItem, item_id)
        if not item or item.user_id != user.id:
            raise HTTPException(404, "schedule item not found")

        now = datetime.now(timezone.utc)
        item.status = body.status
        item.error = (body.error or "")[:500] if body.status == "failed" else None
        if body.status == "sent":
            item.sent_at = now
            # Insert OutreachRecord so Calendar + followup system track this send.
            # Concurrency: prior code did SELECT-then-INSERT which was TOCTOU —
            # rapid duplicate POSTs from desktop retries produced 6 dup rows in
            # prod (see scripts/migrate_outreach_dedup_unique.sql). Now relies on
            # the partial UNIQUE index uq_outreach_dedup and INSERT ... ON CONFLICT
            # DO NOTHING so the second writer is dropped at the DB layer.
            try:
                from backend.database import OutreachRecord, FOLLOWUP_DAYS
                from datetime import timedelta
                from sqlalchemy.dialects.postgresql import insert as pg_insert
                from sqlalchemy import text as _sa_text
                import uuid as _uuid

                trigger_signal_val = None
                trigger_title_val = None
                if item.batch_id:
                    try:
                        batch_row = session.execute(
                            __import__("sqlalchemy").text(
                                "SELECT payload FROM desktop_email_batches WHERE id = :bid"
                            ),
                            {"bid": item.batch_id},
                        ).first()
                        if batch_row and batch_row[0]:
                            import json as _json
                            payload = batch_row[0] if isinstance(batch_row[0], dict) else _json.loads(batch_row[0])
                            for em in (payload.get("emails") or []):
                                if (em.get("recipient_email") or "").strip().lower() == item.contact_email.lower():
                                    trigger_signal_val, trigger_title_val = _extract_trigger_fields(em, payload)
                                    break
                    except Exception:
                        logger.warning(
                            "[Calendar] Could not extract trigger fields for schedule item %s (non-fatal)",
                            item_id, exc_info=True,
                        )

                stmt = pg_insert(OutreachRecord.__table__).values(
                    id=str(_uuid.uuid4()),
                    user_id=user.id,
                    company_name=item.company_name,
                    contact_email=item.contact_email,
                    contact_name=item.contact_name,
                    contact_role=item.contact_role,
                    trigger_signal=trigger_signal_val,
                    trigger_title=trigger_title_val,
                    original_subject=item.subject,
                    original_body=item.body,
                    sent_at=now,
                    followup_due_at=now + timedelta(days=FOLLOWUP_DAYS),
                    followup_status="pending",
                    conv_id=body.conv_id or None,
                    internet_msg_id=body.internet_msg_id or None,
                ).on_conflict_do_nothing(
                    index_elements=[
                        "user_id",
                        "contact_email",
                        "original_subject",
                        _sa_text("((sent_at AT TIME ZONE 'UTC')::date)"),
                    ],
                )
                result = session.execute(stmt)
                if result.rowcount == 0:
                    logger.info(
                        "[Calendar] Schedule item %s: OutreachRecord already exists for %s — duplicate dropped at DB",
                        item_id, item.contact_email,
                    )
                else:
                    logger.info(
                        "[Calendar] Schedule item %s: %s → %s — added OutreachRecord (trigger=%r)",
                        item_id, item.company_name, item.contact_email, trigger_signal_val,
                    )
            except Exception:
                logger.warning(
                    "[Calendar] Failed to create OutreachRecord for schedule item %s", item_id, exc_info=True
                )
        # Close the parent DesktopEmailBatch when all its schedule items are done
        if item.batch_id:
            try:
                from backend.accounts.models import DesktopEmailBatch
                from backend.accounts.db import get_db as _get_acct_db
                acct_db = next(_get_acct_db())
                try:
                    batch = acct_db.query(DesktopEmailBatch).filter(
                        DesktopEmailBatch.id == item.batch_id,
                        DesktopEmailBatch.user_id == user.id,
                    ).first()
                    if batch and batch.status == "claimed":
                        remaining = session.query(WarmupScheduleItem).filter(
                            WarmupScheduleItem.batch_id == item.batch_id,
                            WarmupScheduleItem.status.in_(["pending", "sending"]),
                        ).count()
                        if remaining == 0:
                            batch.status = "sent"
                            batch.completed_at = now
                            acct_db.commit()
                            logger.info(
                                "[Queue] Batch %s (%s) — all items sent, marked completed",
                                item.batch_id, item.company_name,
                            )
                finally:
                    acct_db.close()
            except Exception:
                logger.warning(
                    "[Queue] Failed to close batch %s after item %s (non-fatal)",
                    item.batch_id, item_id, exc_info=True,
                )

        # Close the FollowupRecord + advance OutreachRecord when this warmup
        # item belongs to a followup batch (batch payload has outreach_record_id).
        if item.batch_id and body.status == "sent":
            try:
                from backend.accounts.models import DesktopEmailBatch
                from backend.accounts.db import get_db as _get_acct_db2
                from backend.database import FollowupRecord, OutreachRecord, FOLLOWUP_GAP_DAYS, MAX_FOLLOWUPS
                from datetime import timedelta
                acct_db2 = next(_get_acct_db2())
                try:
                    batch2 = acct_db2.query(DesktopEmailBatch).filter(
                        DesktopEmailBatch.id == item.batch_id,
                    ).first()
                    if batch2:
                        pl = batch2.payload or {}
                        rec_id = pl.get("outreach_record_id")
                        attempt = pl.get("followup_attempt")
                        if rec_id and attempt:
                            # Mark FollowupRecord as sent
                            fr = (
                                session.query(FollowupRecord)
                                .filter(
                                    FollowupRecord.outreach_record_id == rec_id,
                                    FollowupRecord.attempt == attempt,
                                )
                                .first()
                            )
                            if fr:
                                fr.status  = "sent"
                                fr.sent_at = now
                                if fr.warmup_item_id == item_id:
                                    fr.warmup_item_id = item_id

                            # Advance OutreachRecord — reset to pending for next followup
                            rec2 = session.get(OutreachRecord, rec_id)
                            if rec2 and rec2.user_id == user.id:
                                rec2.followup_status  = "sent"
                                rec2.followup_sent_at = now
                                if not rec2.followup_stopped:
                                    # Re-arm for next followup in sequence
                                    rec2.followup_status  = "pending"
                                    rec2.followup_due_at  = now + timedelta(days=FOLLOWUP_GAP_DAYS)
                                logger.info(
                                    "[Followup] attempt=%d sent for %s → %s (stopped=%s)",
                                    attempt, rec2.company_name, rec2.contact_email, rec2.followup_stopped,
                                )
                finally:
                    acct_db2.close()
            except Exception:
                logger.warning(
                    "[Followup] Failed to close FollowupRecord for item %s (non-fatal)",
                    item_id, exc_info=True,
                )

        session.commit()
        return {"ok": True, "status": body.status}
    finally:
        session.close()


@router.post("/schedule/retry-failed",
             summary="(Desktop) Re-queue all failed schedule items back to pending")
def retry_failed(
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> dict:
    """Resets every failed WarmupScheduleItem for this user to pending,
    scheduled for now, so the desktop picks them up at the end of the queue."""
    session = _get_main_session()
    try:
        now = datetime.now(timezone.utc)
        failed = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.user_id == user.id,
                WarmupScheduleItem.status == "failed",
            )
            .all()
        )
        for item in failed:
            item.status = "pending"
            item.scheduled_for = now
            item.error = None
        session.commit()
        logger.info("[Retry] Reset %d failed item(s) to pending for user %s", len(failed), user.id)
        return {"retried": len(failed)}
    finally:
        session.close()


@router.get("/schedule/pending-count",
            summary="(Desktop) How many emails are still pending in the warmup schedule")
def schedule_pending_count(
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> dict:
    session = _get_main_session()
    try:
        counts = {}
        for status in ("pending", "sending", "sent", "failed"):
            counts[status] = (
                session.query(WarmupScheduleItem)
                .filter(WarmupScheduleItem.user_id == user.id,
                        WarmupScheduleItem.status == status)
                .count()
            )
        return counts
    finally:
        session.close()


# Web-authenticated mirror of the PAT endpoint above. Sidebar widget,
# worklist badge, and individual company page hit this so they all read
# from the SAME WarmupScheduleItem rows the desktop client is processing —
# guarantees the web UI's "Desktop queue: N pending" matches the desktop
# tile's "Pending N" without each surface having to fetch independently.
@router.get("/schedule/pending-count/web",
            summary="(Web) Pending count for the current logged-in user")
def schedule_pending_count_web(
    company_name: str | None = None,
    user: dict = Depends(get_current_user),
) -> dict:
    """Return pending/sending/sent/failed WarmupScheduleItem counts for the
    current user. If `company_name` is provided, scope to that company only —
    used by the per-company detail page so it can show the same numbers as the
    sidebar widget but filtered."""
    user_id = user.get("user_id") if isinstance(user, dict) else None
    if not user_id:
        return {"pending": 0, "sending": 0, "sent": 0, "failed": 0}
    session = _get_main_session()
    try:
        counts = {}
        for status_value in ("pending", "sending", "sent", "failed"):
            q = (
                session.query(WarmupScheduleItem)
                .filter(WarmupScheduleItem.user_id == user_id,
                        WarmupScheduleItem.status == status_value)
            )
            if company_name:
                q = q.filter(WarmupScheduleItem.company_name == company_name)
            counts[status_value] = q.count()
        return counts
    finally:
        session.close()


# ── PAT verification (desktop uses this on first connect) ────────────────────

@router.get("/me", summary="(Desktop) Verify PAT + return associated user info")
def whoami(user: User = Depends(get_user_by_pat)) -> dict:
    return {
        "user_id": user.id,
        "email":   user.email,
        "name":    user.name or "",
    }


# ── Reply detection endpoints ─────────────────────────────────────────────────

@router.get("/tracked",
            summary="(Desktop) Fetch sent OutreachRecords that need inbox monitoring")
def get_tracked(
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> list[dict]:
    """Returns all OutreachRecord rows that have Outlook tracking IDs, haven't
    replied yet, and haven't exhausted the followup sequence. Desktop polls this
    every 5 minutes then scans its Outlook inbox for matching replies."""
    session = _get_main_session()
    try:
        from backend.database import OutreachRecord, WarmupScheduleItem
        records = (
            session.query(OutreachRecord)
            .filter(
                OutreachRecord.user_id == user.id,
                OutreachRecord.replied == False,  # noqa: E712
                OutreachRecord.followup_stopped == False,  # noqa: E712
            )
            .limit(200)
            .all()
        )
        # Also include warmup items whose OutreachRecord may not exist yet
        # (edge case: tracking IDs stored on item before record created)
        warmup_rows = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.user_id == user.id,
                WarmupScheduleItem.status == "sent",
            )
            .limit(200)
            .all()
        )
        # Build result from OutreachRecords (primary source)
        out = []
        seen_emails: set[str] = set()
        for rec in records:
            out.append({
                "item_id":          rec.id,   # we use outreach_record.id as the item_id for reply
                "contact_email":    rec.contact_email,
                "conv_id":          rec.conv_id or "",
                "internet_msg_id":  rec.internet_msg_id or "",
            })
            seen_emails.add((rec.contact_email or "").lower())
        return out
    finally:
        session.close()


@router.post("/reply",
             summary="(Desktop) Report that a contact replied to one of our emails")
def report_reply(
    body: ReplyReport,
    db: Session = Depends(get_db),
    user: User = Depends(get_user_by_pat),
) -> dict:
    """Desktop calls this when poll_inbox() detects a reply.
    Marks OutreachRecord.replied=True, followup_stopped=True so the auto-sender
    stops the followup sequence for this contact immediately.
    item_id is OutreachRecord.id.
    """
    session = _get_main_session()
    try:
        from backend.database import OutreachRecord
        from datetime import datetime, timezone

        # item_id can be either OutreachRecord.id or WarmupScheduleItem.id
        # Try OutreachRecord first
        rec = session.get(OutreachRecord, body.item_id)
        if not rec:
            # Fallback: find by contact_email for this user
            rec = (
                session.query(OutreachRecord)
                .filter(
                    OutreachRecord.user_id == user.id,
                    OutreachRecord.contact_email == body.contact_email,
                )
                .order_by(OutreachRecord.sent_at.desc())
                .first()
            )
        if not rec or rec.user_id != user.id:
            logger.warning("[Reply] No OutreachRecord found for item %s / %s",
                           body.item_id, body.contact_email)
            return {"ok": False, "detail": "record not found"}

        if rec.replied:
            return {"ok": True, "detail": "already marked replied"}

        now = datetime.now(timezone.utc)
        rec.replied           = True
        rec.reply_received_at = now
        rec.reply_subject     = (body.reply_subject or "")[:200]
        rec.reply_preview     = (body.reply_preview or "")[:300]
        rec.followup_stopped  = True   # stop the followup sequence
        rec.followup_status   = "dismissed"
        session.commit()

        logger.info(
            "[Reply] %s → %s replied (stopped followup sequence)",
            rec.company_name, rec.contact_email,
        )
        return {"ok": True}
    finally:
        session.close()
