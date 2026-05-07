"""Calendar API — scheduled outreach events for the frontend calendar view.

Returns OutreachRecord rows shaped as CalendarEvent objects so the frontend
can render a month grid showing when each company/contact is being targeted
and when followups are due.

GET /api/v1/calendar/events
  ?start=YYYY-MM-DD   (default: first day of current month)
  ?end=YYYY-MM-DD     (default: 60 days from start)

Each event carries the full email subject + body so the UI can show the
per-persona pitch when the user clicks on a name in the calendar.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from backend.accounts.auth import get_current_user
from backend.accounts.models import DesktopEmailBatch
from backend.database import OutreachRecord, WarmupScheduleItem, get_session

router = APIRouter(prefix="/calendar", tags=["Calendar"])


# ── Response schema ───────────────────────────────────────────────────────────

class CalendarEvent(BaseModel):
    id: str
    type: str           # "outreach" | "followup"
    date: str           # YYYY-MM-DD — the day this event falls on
    status: str         # "scheduled"|"queued"|"sent"|"failed"|"dismissed"|"pending"
    company_name: str
    contact_name: str
    contact_role: str
    contact_email: str
    trigger_title: str
    trigger_signal: str
    # original outreach
    original_subject: str
    original_body: str
    original_sent_at: str | None
    # followup (populated when type == "followup")
    followup_subject: str | None
    followup_body: str | None
    followup_mode: str | None
    followup_due_at: str | None
    followup_sent_at: str | None


# ── Endpoint ──────────────────────────────────────────────────────────────────

@router.get("/events", response_model=list[CalendarEvent])
def get_calendar_events(
    start: str | None = Query(None, description="YYYY-MM-DD, defaults to start of current month"),
    end:   str | None = Query(None, description="YYYY-MM-DD, defaults to 60 days from start"),
    user: dict = Depends(get_current_user),
) -> list[CalendarEvent]:
    """Return all outreach and followup events in the requested window."""
    today = date.today()

    try:
        start_date = date.fromisoformat(start) if start else today.replace(day=1)
    except ValueError:
        start_date = today.replace(day=1)

    try:
        end_date = date.fromisoformat(end) if end else start_date + timedelta(days=60)
    except ValueError:
        end_date = start_date + timedelta(days=60)

    start_dt = datetime(start_date.year, start_date.month, start_date.day, tzinfo=timezone.utc)
    end_dt   = datetime(end_date.year,   end_date.month,   end_date.day, 23, 59, 59, tzinfo=timezone.utc)

    from backend.accounts.db import get_db as _get_accounts_db
    session = get_session()
    try:
        events: list[CalendarEvent] = []

        # ── 1. Pending warmup schedule items — the real per-day staggered schedule.
        # We prefer this over raw DesktopEmailBatch because each schedule item
        # has its own scheduled_for (the day-cap-aware send time), so the
        # calendar reflects the actual day the email will go out, not the day
        # the batch was queued. Only batches WITHOUT a schedule fall back to
        # batch-level rendering below.
        # All batch_ids that have ANY warmup schedule row — used to suppress
        # the DesktopEmailBatch fallback for batches the scheduler owns.
        all_warmup_batch_ids: set[str] = {
            str(r[0]) for r in session.query(WarmupScheduleItem.batch_id)
            .filter(
                WarmupScheduleItem.user_id == user["user_id"],
                WarmupScheduleItem.batch_id.isnot(None),
            ).all()
        }

        scheduled_batch_ids: set[str] = set()
        try:
            sched_items: list[WarmupScheduleItem] = (
                session.query(WarmupScheduleItem)
                .filter(
                    WarmupScheduleItem.user_id == user["user_id"],
                    WarmupScheduleItem.status.in_(["pending", "sending"]),
                    WarmupScheduleItem.scheduled_for >= start_dt,
                    WarmupScheduleItem.scheduled_for <= end_dt,
                )
                .order_by(WarmupScheduleItem.scheduled_for.asc())
                .all()
            )
            # Index batch payloads by batch_id so we can pull cited_signals
            # for the trigger fields without one query per item.
            batch_payloads: dict[str, dict] = {}
            batch_ids = {it.batch_id for it in sched_items if it.batch_id}
            if batch_ids:
                for b in (
                    session.query(DesktopEmailBatch)
                    .filter(DesktopEmailBatch.id.in_(list(batch_ids)))
                    .all()
                ):
                    batch_payloads[str(b.id)] = b.payload or {}
                    scheduled_batch_ids.add(str(b.id))

            for it in sched_items:
                # Find this item's email entry in the batch payload (match by
                # contact_email) so we can recover its cited_signals.
                payload = batch_payloads.get(str(it.batch_id) if it.batch_id else "", {})
                em_match = next(
                    (
                        e for e in (payload.get("emails") or [])
                        if (e.get("recipient_email") or "").strip().lower()
                        == (it.contact_email or "").strip().lower()
                    ),
                    {},
                )
                cited = em_match.get("cited_signals") or []
                first_signal = cited[0] if cited and isinstance(cited[0], dict) else {}
                trigger_signal_val = (
                    first_signal.get("event_type") or first_signal.get("type") or ""
                )
                trigger_title_val = (
                    first_signal.get("verbatim_phrase")
                    or first_signal.get("signal_summary")
                    or first_signal.get("phrase")
                    or payload.get("company_understanding")
                    or ""
                )
                events.append(CalendarEvent(
                    id=f"sched_{it.id}",
                    type="outreach",
                    date=it.scheduled_for.date().isoformat(),
                    status="scheduled",
                    company_name=it.company_name or "",
                    contact_name=it.contact_name or em_match.get("stakeholder_name") or "",
                    contact_role=it.contact_role or em_match.get("stakeholder_role") or "",
                    contact_email=it.contact_email or "",
                    trigger_title=trigger_title_val,
                    trigger_signal=trigger_signal_val,
                    original_subject=it.subject or "",
                    original_body=it.body or "",
                    original_sent_at=None,
                    followup_subject=None,
                    followup_body=None,
                    followup_mode=None,
                    followup_due_at=None,
                    followup_sent_at=None,
                ))
        except Exception:
            pass  # never block calendar on schedule query failure

        # ── 1b. Fallback: batches with NO warmup schedule rows at all ──
        # Only fires for batches where _create_warmup_schedule failed entirely.
        # Batches that have ANY warmup rows (any status) are excluded — the
        # warmup_schedule rows are the source of truth for those.
        try:
            batches = (
                session.query(DesktopEmailBatch)
                .filter(
                    DesktopEmailBatch.user_id == user["user_id"],
                    DesktopEmailBatch.status == "pending",
                    DesktopEmailBatch.created_at >= start_dt,
                    DesktopEmailBatch.created_at <= end_dt,
                )
                .order_by(DesktopEmailBatch.created_at.asc())
                .all()
            )
            for batch in batches:
                if str(batch.id) in all_warmup_batch_ids:
                    continue  # warmup scheduler owns this batch — source of truth is warmup_schedule
                payload = batch.payload or {}
                batch_date = (
                    batch.created_at.date().isoformat()
                    if batch.created_at else today.isoformat()
                )
                for i, em in enumerate(payload.get("emails") or []):
                    addr = (em.get("recipient_email") or "").strip()
                    subj = (em.get("subject") or "").strip()
                    if not addr:
                        continue
                    cited = em.get("cited_signals") or []
                    first_signal = cited[0] if cited and isinstance(cited[0], dict) else {}
                    trigger_signal_val = (
                        first_signal.get("event_type") or first_signal.get("type") or ""
                    )
                    trigger_title_val = (
                        first_signal.get("verbatim_phrase")
                        or first_signal.get("signal_summary")
                        or first_signal.get("phrase")
                        or payload.get("company_understanding")
                        or ""
                    )
                    events.append(CalendarEvent(
                        id=f"batch_{batch.id}_{i}",
                        type="outreach",
                        date=batch_date,
                        status="scheduled",
                        company_name=batch.company_name or "",
                        contact_name=em.get("stakeholder_name") or "",
                        contact_role=em.get("stakeholder_role") or "",
                        contact_email=addr,
                        trigger_title=trigger_title_val,
                        trigger_signal=trigger_signal_val,
                        original_subject=subj,
                        original_body=em.get("body") or "",
                        original_sent_at=None,
                        followup_subject=None,
                        followup_body=None,
                        followup_mode=None,
                        followup_due_at=None,
                        followup_sent_at=None,
                    ))
        except Exception:
            pass  # never block calendar on batch query failure

        # ── 2. Sent outreach records with followup schedule ───────────────────
        records: list[OutreachRecord] = (
            session.query(OutreachRecord)
            .filter(
                OutreachRecord.user_id == user["user_id"],
                (
                    (OutreachRecord.sent_at >= start_dt) & (OutreachRecord.sent_at <= end_dt)
                ) | (
                    (OutreachRecord.followup_due_at >= start_dt) &
                    (OutreachRecord.followup_due_at <= end_dt)
                ),
            )
            .order_by(OutreachRecord.sent_at.asc())
            .limit(500)
            .all()
        )

        for rec in records:
            # Original outreach event
            sent_at   = rec.sent_at
            sent_date = (
                sent_at.date().isoformat()
                if sent_at and hasattr(sent_at, "date")
                else str(sent_at)[:10] if sent_at else today.isoformat()
            )
            if start_date.isoformat() <= sent_date <= end_date.isoformat():
                events.append(CalendarEvent(
                    id=f"{rec.id}_outreach",
                    type="outreach",
                    date=sent_date,
                    status=_outreach_status(rec),
                    company_name=rec.company_name or "",
                    contact_name=rec.contact_name or "",
                    contact_role=rec.contact_role or "",
                    contact_email=rec.contact_email or "",
                    trigger_title=rec.trigger_title or "",
                    trigger_signal=rec.trigger_signal or "",
                    original_subject=rec.original_subject or "",
                    original_body=rec.original_body or "",
                    original_sent_at=sent_at.isoformat() if sent_at else None,
                    followup_subject=None,
                    followup_body=None,
                    followup_mode=None,
                    followup_due_at=None,
                    followup_sent_at=None,
                ))

            # Followup event (only if one is scheduled / sent)
            fdue = rec.followup_due_at
            if fdue and rec.followup_status not in ("dismissed",):
                fdue_date = (
                    fdue.date().isoformat()
                    if hasattr(fdue, "date")
                    else str(fdue)[:10]
                )
                if start_date.isoformat() <= fdue_date <= end_date.isoformat():
                    fsent = rec.followup_sent_at
                    events.append(CalendarEvent(
                        id=f"{rec.id}_followup",
                        type="followup",
                        date=fdue_date,
                        status=rec.followup_status or "pending",
                        company_name=rec.company_name or "",
                        contact_name=rec.contact_name or "",
                        contact_role=rec.contact_role or "",
                        contact_email=rec.contact_email or "",
                        trigger_title=rec.trigger_title or "",
                        trigger_signal=rec.trigger_signal or "",
                        original_subject=rec.original_subject or "",
                        original_body=rec.original_body or "",
                        original_sent_at=sent_at.isoformat() if sent_at else None,
                        followup_subject=rec.followup_subject,
                        followup_body=rec.followup_body,
                        followup_mode=rec.followup_mode,
                        followup_due_at=fdue.isoformat() if fdue else None,
                        followup_sent_at=fsent.isoformat() if fsent else None,
                    ))

        return events
    finally:
        session.close()


@router.get("/tracker", summary="Outreach tracker — companies, contacts, followup counts")
def get_tracker(
    user: dict = Depends(get_current_user),
) -> list[dict]:
    """Returns one row per company the user has contacted, with:
      - company_name, first_contacted date
      - contacts: list of {name, role, email, sent_at, followup_status, followup_count, followup_due_at}
      - total_contacts, total_followups_sent, next_followup_due

    Frontend uses this for the Outreach Tracker tab in the calendar section.
    """
    from backend.database import FollowupRecord

    session = get_session()
    try:
        user_id = user["user_id"]
        recs = (
            session.query(OutreachRecord)
            .filter(OutreachRecord.user_id == user_id)
            .order_by(OutreachRecord.sent_at.asc())
            .all()
        )

        # Pre-fetch all followup records in one query, group by outreach_record_id
        rec_ids = [r.id for r in recs]
        followups_by_rec: dict[str, list] = {}
        if rec_ids:
            all_followups = (
                session.query(FollowupRecord)
                .filter(FollowupRecord.outreach_record_id.in_(rec_ids))
                .all()
            )
            for f in all_followups:
                followups_by_rec.setdefault(f.outreach_record_id, []).append(f)

        # Group by company
        companies: dict[str, dict] = {}
        for rec in recs:
            cn = rec.company_name
            if cn not in companies:
                companies[cn] = {
                    "company_name":        cn,
                    "first_contacted":     rec.sent_at.date().isoformat() if rec.sent_at else None,
                    "contacts":            [],
                    "total_contacts":      0,
                    "total_followups_sent": 0,
                    "next_followup_due":   None,
                }

            followup_recs = followups_by_rec.get(rec.id, [])
            followups_sent = sum(1 for f in followup_recs if f.status == "sent")

            due = None
            if rec.followup_status == "pending" and rec.followup_due_at:
                due = rec.followup_due_at.date().isoformat()
                # Track earliest next due per company
                if companies[cn]["next_followup_due"] is None or due < companies[cn]["next_followup_due"]:
                    companies[cn]["next_followup_due"] = due

            companies[cn]["contacts"].append({
                "outreach_record_id": rec.id,
                "name":               rec.contact_name or "",
                "role":               rec.contact_role or "",
                "email":              rec.contact_email or "",
                "sent_at":            rec.sent_at.date().isoformat() if rec.sent_at else None,
                "original_subject":   rec.original_subject or "",
                "followup_status":    rec.followup_status or "pending",
                "followup_count":     rec.followup_count or 0,
                "followups_sent":     followups_sent,
                "followup_due_at":    due,
                "replied":            bool(getattr(rec, "replied", False)),
            })
            companies[cn]["total_contacts"] += 1
            companies[cn]["total_followups_sent"] += followups_sent

        # Sort companies by first_contacted desc (most recent first)
        result = sorted(companies.values(), key=lambda c: c["first_contacted"] or "", reverse=True)
        return result
    finally:
        session.close()


def _outreach_status(rec: OutreachRecord) -> str:
    """Derive a display status for the original outreach from the record."""
    fs = rec.followup_status or "pending"
    # If the followup has been sent/queued/failed the original was clearly delivered
    if fs in ("sent", "queued", "failed"):
        return "sent"
    return "sent"   # OutreachRecord is only created on a successful send
