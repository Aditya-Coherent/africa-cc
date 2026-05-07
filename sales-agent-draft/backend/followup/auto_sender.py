"""Automated followup sender — runs as a background loop on the FastAPI server.

Sequence per contact (MAX_FOLLOWUPS = 5, gap = FOLLOWUP_GAP_DAYS = 5):
  Day 0:  Original email sent → OutreachRecord created
  Day 5:  Followup 1 — aware of original signal + body
  Day 10: Followup 2 — aware of followup 1's subject/body + any new signal
  Day 15: Followup 3 — aware of followup 2's subject/body + any new signal
  Day 20: Followup 4
  Day 25: Followup 5 → sequence ends, OutreachRecord.followup_stopped = True

Stop conditions (either stops the sequence):
  • MAX_FOLLOWUPS reached
  • OutreachRecord.followup_stopped = True (set externally when reply detected)

Every POLL_INTERVAL_SECONDS the loop:
  1. Finds OutreachRecord rows where followup_due_at <= now AND
     followup_status='pending' AND followup_stopped=False AND followup_count < MAX_FOLLOWUPS
  2. For each: generates followup content, creates WarmupScheduleItem + DesktopEmailBatch,
     creates FollowupRecord, bumps followup_count, advances followup_due_at by FOLLOWUP_GAP_DAYS
  3. If followup_count reaches MAX_FOLLOWUPS, sets followup_stopped=True
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)

POLL_INTERVAL_SECONDS = 600   # 10 minutes

# If a WarmupScheduleItem stays pending for longer than this without the
# desktop picking it up, reschedule it to the next clean 9 AM IST window.
# 15 hours: generous enough to survive overnight gaps (desktop closed at
# 6 PM, reopened before 9 AM next day = fine). Any gap beyond 15h means
# the send window has clearly passed and we should pick a fresh slot.
STALE_PENDING_HOURS = 15

IST_OFFSET = timedelta(hours=5, minutes=30)
SEND_WINDOW_START_IST_HOUR = 9


def _next_9am_ist_utc(after_utc: datetime) -> datetime:
    """Return the UTC time for 9:00 AM IST on the next calendar day after after_utc."""
    ist_now = after_utc + IST_OFFSET
    # Move to next day at 9 AM IST
    next_day = (ist_now + timedelta(days=1)).replace(
        hour=SEND_WINDOW_START_IST_HOUR, minute=0, second=0, microsecond=0, tzinfo=None
    )
    # Convert back to UTC (subtract IST offset; result is timezone-aware)
    return (next_day - IST_OFFSET).replace(tzinfo=timezone.utc)


def _reset_stale_pending() -> None:
    """Find WarmupScheduleItems that have been pending for >STALE_PENDING_HOURS
    and reschedule them to the next 9 AM IST window.

    Also resets items stuck in 'sending' state for >1 hour back to 'pending'
    (handles desktop crash mid-send).
    """
    from backend.database import WarmupScheduleItem, get_session

    session = get_session()
    try:
        now = datetime.now(timezone.utc)
        stale_cutoff  = now - timedelta(hours=STALE_PENDING_HOURS)
        sending_cutoff = now - timedelta(hours=1)
        next_window   = _next_9am_ist_utc(now)

        # 1. Stale pending — queued too long ago, desktop was offline
        stale = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.status == "pending",
                WarmupScheduleItem.scheduled_for <= stale_cutoff,
            )
            .all()
        )
        if stale:
            for item in stale:
                item.scheduled_for = next_window
            session.commit()
            logger.info(
                "[Followup] Reset %d stale pending item(s) → next window %s",
                len(stale), next_window.isoformat(),
            )

        # 2. Stuck in 'sending' — desktop claimed but never reported back
        stuck = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.status == "sending",
                WarmupScheduleItem.scheduled_for <= sending_cutoff,
            )
            .all()
        )
        if stuck:
            for item in stuck:
                item.status = "pending"
                item.scheduled_for = next_window
            session.commit()
            logger.info(
                "[Followup] Reset %d stuck-sending item(s) → pending, next window %s",
                len(stuck), next_window.isoformat(),
            )
    except Exception:
        logger.exception("[Followup] Stale-reset failed (non-fatal)")
        session.rollback()
    finally:
        session.close()


async def run_forever() -> None:
    logger.info("[Followup] Auto-sender started (interval=%ds)", POLL_INTERVAL_SECONDS)
    first = True
    while True:
        try:
            if first:
                first = False
            else:
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
            await asyncio.get_event_loop().run_in_executor(None, _reset_stale_pending)
            await asyncio.get_event_loop().run_in_executor(None, _process_due)
        except asyncio.CancelledError:
            logger.info("[Followup] Auto-sender shutting down")
            break
        except Exception:
            logger.exception("[Followup] Loop error (will retry next cycle)")


def _process_due() -> None:
    from backend.database import (
        OutreachRecord, FollowupRecord, MAX_FOLLOWUPS, FOLLOWUP_GAP_DAYS, get_session,
    )
    from sqlalchemy import text as sql_text

    session = get_session()
    try:
        now = datetime.now(timezone.utc)

        # Concurrency: two FastAPI workers running this loop would each grab the
        # same 50 'pending' rows and queue duplicate followups. SKIP LOCKED makes
        # each worker's SELECT skip rows the other has locked. The lock is only
        # held until the next commit (which the per-record path triggers), so we
        # ALSO immediately flip status pending→processing in this same txn — once
        # committed, the WHERE filter (status='pending') excludes them for any
        # other worker even after the row lock is released.
        due = (
            session.query(OutreachRecord)
            .filter(
                OutreachRecord.followup_status == "pending",
                OutreachRecord.followup_due_at <= now,
                OutreachRecord.followup_stopped == False,  # noqa: E712
                OutreachRecord.followup_count < MAX_FOLLOWUPS,
            )
            .order_by(OutreachRecord.followup_due_at.asc())
            .limit(50)
            .with_for_update(skip_locked=True)
            .all()
        )
        if not due:
            return

        for rec in due:
            rec.followup_status = "processing"
        session.commit()

        logger.info("[Followup] %d record(s) due (claimed via SKIP LOCKED)", len(due))

        # Only process users who have a desktop PAT
        user_ids = list({r.user_id for r in due})
        pat_rows = session.execute(
            sql_text("SELECT id FROM users WHERE id = ANY(:ids) AND desktop_pat IS NOT NULL"),
            {"ids": user_ids},
        ).fetchall()
        users_with_pat = {r[0] for r in pat_rows}

        queued = skipped = 0
        for rec in due:
            if rec.user_id not in users_with_pat:
                skipped += 1
                continue
            try:
                _queue_next_followup(rec, session, now)
                queued += 1
            except Exception:
                logger.exception(
                    "[Followup] Failed for record %s (%s → %s)",
                    rec.id, rec.company_name, rec.contact_email,
                )
                # Reset to 'pending' so the next loop iteration retries —
                # otherwise the record stays in 'processing' forever and is
                # silently skipped by the WHERE filter.
                try:
                    session.query(OutreachRecord).filter_by(id=rec.id).update(
                        {"followup_status": "pending"}
                    )
                    session.commit()
                except Exception:
                    logger.exception("[Followup] Could not reset processing→pending for %s", rec.id)
                    session.rollback()

        logger.info("[Followup] Done — queued=%d skipped_no_pat=%d", queued, skipped)
    finally:
        session.close()


def _queue_next_followup(rec: "OutreachRecord", session, now: datetime) -> None:
    from backend.database import (
        FollowupRecord, WarmupScheduleItem, SavedCompany, Lead,
        MAX_FOLLOWUPS, FOLLOWUP_GAP_DAYS,
    )
    from backend.accounts.models import DesktopEmailBatch
    from backend.database import get_session as _get_acct_session
    from backend.config import get_settings
    from backend.email.brain import generate_followup_script
    from sqlalchemy import text as sql_text

    attempt = rec.followup_count + 1  # next attempt number (1-based)

    # ── Load sender info ──────────────────────────────────────────────────────
    sender_name = sender_company = ""
    products: list[dict] = []
    try:
        row = session.execute(
            sql_text("SELECT user_name, profile_json FROM user_profiles WHERE auth_user_id = :uid"),
            {"uid": rec.user_id},
        ).fetchone()
        if row:
            pj = row.profile_json
            if isinstance(pj, str):
                pj = json.loads(pj) if pj else {}
            sender_name    = row.user_name or ""
            sender_company = (pj or {}).get("own_company", "")
            products       = (pj or {}).get("own_products") or []
    except Exception:
        logger.warning("[Followup] Could not load sender info for user %s", rec.user_id)

    # ── Determine previous email context ─────────────────────────────────────
    # Followup 1: use original outreach as context
    # Followup 2+: use the most recent sent FollowupRecord as context
    prev_subject = rec.original_subject
    prev_body    = rec.original_body

    if attempt > 1:
        prev_fr = (
            session.query(FollowupRecord)
            .filter(
                FollowupRecord.outreach_record_id == rec.id,
                FollowupRecord.status == "sent",
            )
            .order_by(FollowupRecord.attempt.desc())
            .first()
        )
        if prev_fr and prev_fr.subject and prev_fr.body:
            prev_subject = prev_fr.subject
            prev_body    = prev_fr.body

    # ── Load cached company signals (primary source) ─────────────────────────
    tagged_signals: list[dict] = []
    company_understanding = ""
    saved = session.query(SavedCompany).filter_by(company_name=rec.company_name).first()
    if saved and saved.generated_emails_json:
        try:
            cached = (
                saved.generated_emails_json
                if isinstance(saved.generated_emails_json, dict)
                else json.loads(saved.generated_emails_json)
            )
            tagged_signals        = cached.get("tagged_signals") or []
            company_understanding = cached.get("company_understanding") or ""
        except Exception:
            pass

    # ── New signal detection ──────────────────────────────────────────────────
    # Compare the event_types present in the latest SavedCompany tagged_signals
    # against the trigger_signal stored on the OutreachRecord.
    # If a new event_type has appeared (e.g. company got acquired after the first
    # email was sent about a funding round), switch to new_signal mode.
    latest_lead = (
        session.query(Lead)
        .filter(Lead.company_name.ilike(f"%{rec.company_name}%"))
        .order_by(Lead.created_at.desc())
        .first()
    )

    # Collect all event_types currently tagged on this company
    current_event_types: set[str] = set()
    for ts in tagged_signals:
        for et in (ts.get("event_types") or []):
            if et:
                current_event_types.add(et)
    # Also include the latest lead's event_type if present
    if latest_lead and latest_lead.event_type:
        current_event_types.add(latest_lead.event_type)

    # new_signal = a fresh event_type exists that wasn't the original trigger
    original_trigger = rec.trigger_signal or ""
    new_event_types = current_event_types - {original_trigger} if original_trigger else set()
    new_signal = bool(new_event_types)

    # Pick the best new trigger to headline the followup
    new_trigger_title = ""
    new_trigger_signal = ""
    if new_signal:
        # Prefer a tagged_signal whose event_type matches a new event
        for ts in tagged_signals:
            for et in (ts.get("event_types") or []):
                if et in new_event_types:
                    new_trigger_title  = ts.get("signal_summary") or ts.get("verbatim_phrase") or ""
                    new_trigger_signal = et
                    break
            if new_trigger_signal:
                break
        # Fallback to latest lead
        if not new_trigger_signal and latest_lead:
            new_trigger_title  = latest_lead.trend_title or latest_lead.event_type or ""
            new_trigger_signal = latest_lead.event_type or ""

    # ── Generate followup content ─────────────────────────────────────────────
    api_key = get_settings().openai_api_key or ""
    result = generate_followup_script(
        company_name=rec.company_name,
        target_industry="",
        contact_name=rec.contact_name or "",
        contact_role=rec.contact_role or "",
        original_subject=prev_subject,   # previous email in the chain
        original_body=prev_body,
        trigger_title=rec.trigger_title or rec.trigger_signal or "",
        trigger_signal=rec.trigger_signal or "",
        tagged_signals=tagged_signals,
        company_understanding=company_understanding,
        user_company=sender_company,
        user_sender_name=sender_name,
        products=products,
        api_key=api_key,
        new_trigger_title=new_trigger_title,
        new_trigger_signal=new_trigger_signal,
        attempt=attempt,
    )

    if "error" in result and not result.get("subject"):
        raise RuntimeError(f"Brain error: {result['error']}")

    subject = result.get("subject") or f"Re: {rec.original_subject}"
    body    = result.get("body") or ""
    mode    = result.get("followup_mode") or ("new_signal" if new_signal else "same_signal")

    # ── Persist: DesktopEmailBatch + WarmupScheduleItem + FollowupRecord ─────
    acct_db = _get_acct_session()
    try:
        # 1. DesktopEmailBatch
        batch = DesktopEmailBatch(
            user_id=rec.user_id,
            company_name=rec.company_name,
            target_industry="",
            payload={
                "user_company":          sender_company,
                "company_understanding": f"Follow-up {attempt}/{MAX_FOLLOWUPS} ({mode.replace('_', ' ')})",
                "outreach_record_id":    rec.id,
                "followup_attempt":      attempt,
                "emails": [{
                    "stakeholder_name": rec.contact_name or "",
                    "stakeholder_role": rec.contact_role or "",
                    "recipient_email":  rec.contact_email,
                    "email_confidence": 80,
                    "subject":          subject,
                    "body":             body,
                    "matched_products": result.get("matched_products") or [],
                    "cited_signals":    result.get("cited_signals") or [],
                }],
            },
            status="pending",
        )
        acct_db.add(batch)
        acct_db.flush()
        batch_id = str(batch.id)

        # 2. WarmupScheduleItem — schedule via the same warmup planner used for
        # first outreach so followups respect the send window, break blocks,
        # daily caps, and human-mimicking gaps instead of firing all at once.
        import random as _random
        from backend.email.send_schedule_plan import plan_send_schedule

        rng = _random.SystemRandom()

        # Anchor: append after the user's last pending item so followups join
        # the back of the existing queue rather than jumping to the front.
        last_pending = (
            session.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.user_id == rec.user_id,
                WarmupScheduleItem.status.in_(["pending", "sending"]),
            )
            .order_by(WarmupScheduleItem.scheduled_for.desc())
            .first()
        )
        anchor = (
            max(now, last_pending.scheduled_for + timedelta(seconds=60))
            if last_pending else now
        )

        # Always treat followups as warm — the account has already sent emails.
        plan = plan_send_schedule(
            total_messages=1,
            anchor_utc=anchor,
            is_cold_start=False,
            rng=rng,
        )
        scheduled_for = plan[0].send_at_utc if plan else anchor

        warmup_id = str(uuid.uuid4())
        session.add(WarmupScheduleItem(
            id           = warmup_id,
            user_id      = rec.user_id,
            batch_id     = batch_id,
            company_name = rec.company_name,
            contact_email= rec.contact_email,
            contact_name = rec.contact_name,
            contact_role = rec.contact_role,
            subject      = subject,
            body         = body,
            status       = "pending",
            scheduled_for= scheduled_for,
        ))

        # 3. FollowupRecord
        fr = FollowupRecord(
            id                 = str(uuid.uuid4()),
            outreach_record_id = rec.id,
            user_id            = rec.user_id,
            attempt            = attempt,
            status             = "queued",
            scheduled_for      = scheduled_for,
            subject            = subject,
            body               = body,
            mode               = mode,
            batch_id           = batch_id,
            warmup_item_id     = warmup_id,
        )
        session.add(fr)

        # 4. Advance OutreachRecord state
        next_count = attempt
        is_last    = next_count >= MAX_FOLLOWUPS
        rec.followup_count   = next_count
        rec.followup_stopped = is_last
        rec.followup_status  = "queued"
        # Advance due_at for the next followup (won't be used if stopped)
        rec.followup_due_at  = now + timedelta(days=FOLLOWUP_GAP_DAYS)
        # Store latest followup content on the record for calendar display
        rec.followup_subject = subject
        rec.followup_body    = body
        rec.followup_mode    = mode
        rec.followup_batch_id = batch_id

        acct_db.commit()
        session.commit()

        logger.info(
            "[Followup] attempt=%d/%d queued for %s → %s (batch=%s mode=%s%s)",
            attempt, MAX_FOLLOWUPS,
            rec.company_name, rec.contact_email,
            batch_id, mode,
            " [FINAL]" if is_last else "",
        )
    except Exception:
        acct_db.rollback()
        session.rollback()
        raise
    finally:
        acct_db.close()
