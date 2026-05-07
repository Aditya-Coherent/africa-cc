"""Companies endpoints — search, saved, news, generate-leads."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time

logger = logging.getLogger(__name__)

# Per-user mutex for _auto_queue_to_desktop — prevents the race where two
# concurrent autochain tasks both see an empty pending queue and both insert
# duplicate batches + schedule items for the same recipient.
_auto_queue_locks: dict[str, threading.Lock] = {}
_auto_queue_locks_mu = threading.Lock()
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sse_starlette.sse import EventSourceResponse

from backend.accounts.auth import get_current_user
from backend.api.schemas import (
    CompanySearchResponse, CompanySearchResult, CompanyNewsResponse, CompanyNewsArticle,
    SavedCompanyResponse, SavedCompanyListResponse, GenerateLeadsResponse, PersonResponse,
)
from backend.config import get_settings
from backend.database import get_session, SavedCompany, Article, Lead, LeadContact

router = APIRouter()


# ─── In-memory cache for deep research results ──────────────────────────────
_DEEP_RESEARCH_CACHE: dict[str, dict] = {}


# (ctx_key, anchor_key, transform). Drives _build_anchors declaratively.
# Flagging-context fields (flagging_*, known_products, upstream_summary) capture
# WHY a company was originally surfaced — used by the synthesizer as a fallback
# Trigger Signal when no recent news is found in the 12-month window.
_ANCHOR_FIELDS: list[tuple[str, str, callable]] = [
    ("ceo_name",          "ceo_hint",             str),
    ("headquarters",      "headquarters_hint",    str),
    ("revenue",           "revenue_hint",         str),
    ("employee_count",    "employee_hint",        str),
    ("most_recent_event", "flagging_event",       lambda v: str(v)[:500]),
    ("company_summary",   "upstream_summary",     lambda v: str(v)[:600]),
    ("hot_signals",       "flagging_signals",     lambda v: list(v)[:5]),
    ("pain_points",       "flagging_pain_points", lambda v: list(v)[:5]),
    ("key_products",      "known_products",       lambda v: list(v)[:8]),
]


def _build_anchors(existing_context: dict | None, target_industry: str = "") -> dict:
    """Convert frontend `existing_context` (enriched company card) into the
    `anchors` dict used by deep research fetchers to disambiguate name
    collisions and preserve upstream flagging context.
    """
    ctx = existing_context or {}
    anchors: dict = {"country": get_settings().country_name or "India"}  # default from settings
    if target_industry:
        anchors["industry"] = target_industry
    for ctx_key, anchor_key, transform in _ANCHOR_FIELDS:
        if ctx.get(ctx_key):
            anchors[anchor_key] = transform(ctx[ctx_key])
    if ctx.get("founded"):
        try:
            anchors["founded_year"] = int(str(ctx["founded"])[:4])
        except (TypeError, ValueError):
            pass
    return anchors


def _check_company_quota(user_id: str, db) -> None:
    """Raise HTTP 402 if the user has hit their plan's monthly company limit.

    Counts distinct companies processed (OutreachRecord rows created) in the
    current calendar month. Enterprise plans (companies_per_month = 0) are
    unlimited and bypass the check entirely.
    """
    from sqlalchemy import text as _t
    from datetime import datetime, timezone
    from fastapi import HTTPException

    row = db.execute(_t("""
        SELECT p.companies_per_month
        FROM user_subscriptions s
        JOIN subscription_plans p ON p.slug = s.plan_slug
        WHERE s.user_id = :uid AND s.status = 'active'
        LIMIT 1
    """), {"uid": user_id}).fetchone()

    # No subscription row — treat as starter (60 companies/month)
    limit = row[0] if row else 60

    # 0 = unlimited (enterprise)
    if limit == 0:
        return

    # Billing period: rolling 30 days from the user's first ever sent email
    from datetime import timedelta
    now = datetime.now(timezone.utc)
    first_row = db.execute(_t(
        "SELECT MIN(sent_at) FROM outreach_records WHERE user_id = :uid"
    ), {"uid": user_id}).fetchone()
    first_sent = first_row[0] if first_row and first_row[0] else now
    period_start = first_sent
    while period_start + timedelta(days=30) <= now:
        period_start = period_start + timedelta(days=30)
    period_end = period_start + timedelta(days=30)

    count_row = db.execute(_t("""
        SELECT COUNT(DISTINCT company_name)
        FROM outreach_records
        WHERE user_id = :uid AND sent_at >= :start AND sent_at < :end
    """), {"uid": user_id, "start": period_start, "end": period_end}).fetchone()
    used = count_row[0] if count_row else 0

    if used >= limit:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "monthly_company_limit_reached",
                "message": f"You've processed {used}/{limit} companies this month. Upgrade your plan to continue.",
                "used": used,
                "limit": limit,
                "upgrade_url": "/pricing",
            },
        )


@router.post("/generate-emails")
async def generate_outreach_emails(body: dict, _user: dict = Depends(get_current_user)):
    """Generate personalised outreach emails for all stakeholders at a company.

    Body: company_name (req), target_industry, ticker, profile_id, existing_context.
    Cost ~$0.005-0.007/company; 30-60s. Reuses cached deep-research when present.
    """
    company_name = (body.get("company_name") or "").strip()
    if not company_name:
        raise HTTPException(400, "company_name required")

    target_industry = (body.get("target_industry") or "").strip()
    ticker = (body.get("ticker") or "").strip()
    profile_id = (body.get("profile_id") or "").strip()
    existing_context = body.get("existing_context") or {}

    # Cache hit on full email generation — memory first, then DB (no quota consumed)
    cache_key = f"emails::{company_name.lower()}::{target_industry.lower()}"
    if cache_key in _DEEP_RESEARCH_CACHE:
        return {**_DEEP_RESEARCH_CACHE[cache_key], "cached": True}
    try:
        from backend.pipeline.autochain import _cached_emails
        db_cached = _cached_emails(company_name)
        if db_cached is not None:
            _DEEP_RESEARCH_CACHE[cache_key] = db_cached
            return {**db_cached, "cached": True}
    except Exception:
        logger.exception("DB emails cache lookup failed for %s (non-fatal)", company_name)

    # Not cached — check monthly company quota before running the brain
    from backend.accounts.db import get_db as _get_acct_db
    _acct_db = next(_get_acct_db())
    try:
        _check_company_quota(_user.get("user_id", ""), _acct_db)
    finally:
        _acct_db.close()

    anchors = _build_anchors(existing_context, target_industry)

    # Load user profile (for products + own_company) — always prefer the logged-in user's profile
    session = get_session()
    try:
        from backend.database import UserProfile
        profile = None
        auth_user_id = _user.get("user_id", "")
        if auth_user_id:
            profile = session.query(UserProfile).filter(UserProfile.auth_user_id == auth_user_id).first()
        # Fallback for legacy rows where auth_user_id was never backfilled — only
        # accept the caller-supplied profile_id when ownership matches the auth user.
        if not profile and profile_id:
            candidate = session.query(UserProfile).filter(UserProfile.profile_id == profile_id).first()
            if candidate and (candidate.auth_user_id == auth_user_id or candidate.profile_id == auth_user_id):
                profile = candidate
        if not profile:
            raise HTTPException(400, (
                "Your profile isn't set up yet. "
                "Go to Profile in the sidebar, add your products and services, then try again."
            ))
        raw_pj = profile.profile_json or "{}"
        user_profile_data = raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)
        logger.info(
            "generate-emails profile: id=%s auth_uid=%s pj_type=%s pj_len=%s products=%s",
            profile.profile_id, auth_user_id, type(raw_pj).__name__,
            len(str(raw_pj)), len(user_profile_data.get("own_products", []))
        )
    finally:
        session.close()

    user_company = user_profile_data.get("own_company", "") or "your company"
    user_products = user_profile_data.get("own_products", [])
    email_cfg = user_profile_data.get("email_config", {}) or {}
    user_sender_name = email_cfg.get("from_name", "") or user_profile_data.get("user_name", "") or ""

    # Flatten all persona titles from icp_personas into one list — the email brain
    # uses this as a ranking boost when scoring stakeholders so the user's declared
    # ICP actually influences which contacts get the top pitch. Handles both the
    # unified-storage path (everything in `title`) and legacy split (`alt_title`).
    icp_persona_titles: list[str] = []
    _seen_titles: set[str] = set()
    for _persona in (user_profile_data.get("icp_personas") or []):
        if not isinstance(_persona, dict):
            continue
        for _field in ("title", "alt_title"):
            _raw = (_persona.get(_field) or "")
            for _t in str(_raw).split(","):
                _clean = _t.strip()
                if _clean and _clean.lower() not in _seen_titles:
                    _seen_titles.add(_clean.lower())
                    icp_persona_titles.append(_clean)
    # Fallback to profile-level target_roles if persona list is empty
    if not icp_persona_titles:
        for _r in (user_profile_data.get("target_roles") or []):
            _clean = str(_r).strip()
            if _clean and _clean.lower() not in _seen_titles:
                _seen_titles.add(_clean.lower())
                icp_persona_titles.append(_clean)

    if not user_products:
        raise HTTPException(400, (
            f"No products or services found in your profile. "
            f"Go to Profile → Products & Services, add what {user_company} sells, then come back to generate emails."
        ))

    # Reuse cached deep research if available; otherwise gather fresh (with anchors)
    research_cache_key = f"{company_name.lower()}::{target_industry.lower()}"
    deep_research_data = None
    cached_report_markdown = ""
    if research_cache_key in _DEEP_RESEARCH_CACHE:
        cached = _DEEP_RESEARCH_CACHE[research_cache_key]
        deep_research_data = cached.get("sources_data")  # full data preserved by /deep-research
        cached_report_markdown = cached.get("report_markdown", "")
    if deep_research_data is None:
        # Before a fresh fetch, check DB for a saved deep-research report — its
        # report_markdown is a rich stakeholder source even without structured data.
        try:
            from backend.database import SavedCompany
            db_sess = get_session()
            try:
                saved = db_sess.query(SavedCompany).filter(
                    SavedCompany.company_name.ilike(company_name)
                ).first()
                if saved and saved.deep_research_json:
                    dr_raw = saved.deep_research_json
                    dr_obj = dr_raw if isinstance(dr_raw, dict) else json.loads(dr_raw)
                    cached_report_markdown = dr_obj.get("report_markdown", "") or cached_report_markdown
            finally:
                db_sess.close()
        except Exception:
            pass
        from backend.enrichment.free_deep_research import gather_all_sources
        deep_research_data, _ = await gather_all_sources(company_name, target_industry, ticker, anchors)

    # ── Industry classification + trend analysis ───────────────────────
    import asyncio
    from backend.enrichment.industry_classifier import classify_company_industry
    from backend.trends.industry_trend_synthesizer import get_industry_trends

    settings = get_settings()
    try:
        industry_info = await classify_company_industry(
            company_name, deep_research_data, target_industry,
            api_key=settings.openai_api_key,
        )
    except Exception as exc:
        logger.warning("Industry classification failed for %s: %s", company_name, exc)
        industry_info = {"parent_industry": target_industry, "sub_industry": "", "confidence": 0}

    classified_industry = industry_info.get("parent_industry") or target_industry
    classified_sub = industry_info.get("sub_industry", "")

    try:
        industry_trends = await asyncio.to_thread(
            get_industry_trends, classified_industry, classified_sub, company_name,
        )
    except Exception as exc:
        logger.warning("Industry trend synthesis failed for %s: %s", classified_industry, exc)
        industry_trends = []

    trend_context = {
        "classified_industry": classified_industry,
        "classified_sub_industry": classified_sub,
        "classification_confidence": industry_info.get("confidence", 0),
        "macro_trends": industry_trends,
    }

    try:
        from backend.email.brain import run_email_brain
        result = await run_email_brain(
            company_name=company_name,
            target_industry=target_industry,
            user_products=user_products,
            user_company=user_company,
            user_sender_name=user_sender_name,
            deep_research_data=deep_research_data,
            report_markdown=cached_report_markdown,
            trend_context=trend_context,
            icp_persona_titles=icp_persona_titles,
        )
        result["cached"] = False

        # ── Auto-transfer to desktop queue ────────────────────────────────────
        # The manual "Transfer to Desktop" button still works, but we also fire
        # automatically here so the desktop client picks up the batch the moment
        # per-persona emails are ready. Only runs when the user has provisioned a
        # PAT — otherwise it's a no-op (user hasn't set up desktop yet).
        auto_transfer_info = _auto_queue_to_desktop(
            user_id=_user.get("user_id", ""),
            company_name=company_name,
            target_industry=target_industry,
            email_result=result,
        )
        if auto_transfer_info:
            result["desktop_batch"] = auto_transfer_info

        _DEEP_RESEARCH_CACHE[cache_key] = result
        # Persist to DB so reopening the modal skips re-generation.
        try:
            from backend.pipeline.autochain import _persist_emails
            _persist_emails(company_name, result, auth_user_id=auth_user_id)
        except Exception:
            logger.exception("DB persist failed for %s emails (non-fatal)", company_name)
        return result
    except Exception as e:
        logger.exception("Email generation failed for %s", company_name)
        raise HTTPException(500, f"Email generation failed: {type(e).__name__}: {e}")


def _create_warmup_schedule(
    user_id: str,
    batch_id: str,
    company_name: str,
    sendable: list[dict],
    db,
) -> None:
    """Explode a batch into individual WarmupScheduleItem rows with staggered send times.

    Uses ``backend.email.send_schedule_plan.plan_send_schedule`` to build a
    human-mimicking schedule:
      • Mon–Fri only.
      • 9 AM – 9 PM IST send window with lunch + tea breaks.
      • Cold-start ramp Week 1 (Mon→Fri): 100, 150, 200, 250, 300/day.
      • Warm plateau Week 2+: 500/day (HARD CAP).
      • Cold start triggered when the user has < 50 successful sends in the
        last 7 days.

    The desktop client polls GET /api/desktop/schedule/next and sends each item
    as it becomes due — no data.json involved.
    """
    import random as _random
    from datetime import timedelta
    from backend.database import (
        OutreachRecord,
        WarmupScheduleItem,
        get_session as _gs,
    )
    from backend.email.send_schedule_plan import plan_send_schedule

    rng = _random.SystemRandom()

    s = _gs()
    try:
        now = datetime.now(timezone.utc)

        # Filter sendables once so the planner counts match what we persist.
        items: list[dict] = []
        for em in sendable:
            addr = (em.get("recipient_email") or "").strip().lower()
            subj = (em.get("subject") or "").strip()
            body = (em.get("body") or "").strip()
            if not addr or not subj or not body:
                continue
            items.append({
                "recipient_email": addr,
                "subject": subj,
                "body": body,
                "stakeholder_name": em.get("stakeholder_name") or None,
                "stakeholder_role": em.get("stakeholder_role") or None,
            })
        if not items:
            return

        # Dedupe: never schedule the same recipient twice for this user, no
        # matter the batch/company. Covers the case where a company surfaces
        # under multiple trends (one Lead per trend → one helper call per
        # Lead → one batch per Lead) and the same stakeholder appears in
        # each batch.
        addrs_lower = {it["recipient_email"].lower() for it in items}
        already_scheduled = set()
        if addrs_lower:
            existing_rows = (
                s.query(WarmupScheduleItem.contact_email)
                .filter(
                    WarmupScheduleItem.user_id == user_id,
                    WarmupScheduleItem.contact_email.in_(list(addrs_lower)),
                )
                .all()
            )
            already_scheduled = {(r[0] or "").lower() for r in existing_rows}

        # Also dedupe against OutreachRecord (anyone we've ever sent to)
        try:
            from backend.database import OutreachRecord
            existing_sent = (
                s.query(OutreachRecord.contact_email)
                .filter(
                    OutreachRecord.user_id == user_id,
                    OutreachRecord.contact_email.in_(list(addrs_lower)),
                )
                .all()
            )
            already_scheduled.update((r[0] or "").lower() for r in existing_sent)
        except Exception:
            logger.warning(
                "warmup_schedule: OutreachRecord dedupe query failed for %s — "
                "already-sent contacts may slip through (batch %s)",
                company_name, batch_id, exc_info=True,
            )

        if already_scheduled:
            before = len(items)
            items = [it for it in items if it["recipient_email"].lower() not in already_scheduled]
            dropped = before - len(items)
            if dropped:
                logger.info(
                    "warmup_schedule: %s — dropped %d recipient(s) already in schedule/history (batch %s)",
                    company_name, dropped, batch_id,
                )

        if not items:
            logger.info(
                "warmup_schedule: %s — every recipient already scheduled or sent; nothing to add (batch %s)",
                company_name, batch_id,
            )
            return

        # Shuffle so different companies/personas interleave when multiple
        # batches arrive together.
        rng.shuffle(items)

        # Anchor: append after the user's existing pending queue (don't
        # double-book today). If queue is empty, anchor = now.
        last = (
            s.query(WarmupScheduleItem)
            .filter(
                WarmupScheduleItem.user_id == user_id,
                WarmupScheduleItem.status.in_(["pending", "sending"]),
            )
            .order_by(WarmupScheduleItem.scheduled_for.desc())
            .first()
        )
        anchor = max(now, last.scheduled_for + timedelta(seconds=60)) if last else now

        # Cold-start detection: < 50 successful sends in last 7 days AND no
        # pending queue (otherwise we're already mid-warm).
        is_cold_start = True
        if last is not None:
            is_cold_start = False
        else:
            recent_sent = (
                s.query(OutreachRecord)
                .filter(
                    OutreachRecord.user_id == user_id,
                    OutreachRecord.sent_at >= now - timedelta(days=7),
                )
                .count()
            )
            if recent_sent >= 50:
                is_cold_start = False

        plan = plan_send_schedule(
            total_messages=len(items),
            anchor_utc=anchor,
            is_cold_start=is_cold_start,
            rng=rng,
        )

        inserted = 0
        skipped = 0
        for em, slot in zip(items, plan):
            # Use a savepoint so a unique-constraint violation on this row
            # only rolls back this one insert, not the whole transaction.
            s.execute(__import__("sqlalchemy").text("SAVEPOINT sp_warmup_insert"))
            try:
                s.add(WarmupScheduleItem(
                    user_id      = user_id,
                    batch_id     = batch_id,
                    company_name = company_name,
                    contact_email= em["recipient_email"],
                    contact_name = em.get("stakeholder_name"),
                    contact_role = em.get("stakeholder_role"),
                    subject      = em["subject"],
                    body         = em["body"],
                    status       = "pending",
                    scheduled_for= slot.send_at_utc,
                ))
                s.flush()
                s.execute(__import__("sqlalchemy").text("RELEASE SAVEPOINT sp_warmup_insert"))
                inserted += 1
            except Exception as e:
                s.execute(__import__("sqlalchemy").text("ROLLBACK TO SAVEPOINT sp_warmup_insert"))
                if "uq_warmup_user_email_active" in str(e):
                    skipped += 1
                    logger.info(
                        "warmup_schedule: %s — skipping %s (already active, concurrent batch)",
                        company_name, em["recipient_email"],
                    )
                else:
                    raise

        s.commit()
        logger.info(
            "Created %d warmup schedule items for %s (%d skipped — already active)",
            inserted, company_name, skipped,
        )
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def _auto_queue_to_desktop(
    user_id: str,
    company_name: str,
    target_industry: str,
    email_result: dict,
) -> dict | None:
    """Push a freshly-generated email batch into the desktop queue automatically.

    Mirrors the logic of POST /api/desktop/transfer but fires server-side right
    after run_email_brain succeeds — so the desktop client receives the batch
    without the user having to click "Transfer to Desktop" in the web UI.

    Returns {"batch_id": str, "queued_emails": int, "auto": True} on success, or
    None when the user has no PAT provisioned (desktop client not connected) or
    when no emails have a resolvable recipient_email. Never raises — auto-queue
    is best-effort; the primary /generate-emails response is what matters.

    Each stakeholder's row is preserved distinctly in payload.emails — different
    subject, different body, different recipient_email per persona — so the
    desktop client lists them as separate drafts, not one bulk message.
    """
    if not user_id:
        return None
    emails = (email_result or {}).get("emails") or []
    sendable = [e for e in emails if (e.get("recipient_email") or "").strip()]
    if not sendable:
        logger.info(
            "auto-queue skipped for %s: no stakeholder has a resolvable recipient_email",
            company_name,
        )
        return None

    from backend.database import get_session, OutreachRecord, WarmupScheduleItem
    from backend.accounts.models import User, DesktopEmailBatch

    # Serialize concurrent calls for the same user so two autochain tasks racing
    # on the same company can't both pass the duplicate-batch check simultaneously.
    with _auto_queue_locks_mu:
        if user_id not in _auto_queue_locks:
            _auto_queue_locks[user_id] = threading.Lock()
        _user_lock = _auto_queue_locks[user_id]

    with _user_lock:
        return _auto_queue_to_desktop_locked(
            user_id, company_name, target_industry, email_result,
            sendable, get_session, OutreachRecord, WarmupScheduleItem,
            User, DesktopEmailBatch,
        )


def _auto_queue_to_desktop_locked(
    user_id: str,
    company_name: str,
    target_industry: str,
    email_result: dict,
    sendable: list[dict],
    get_session,
    OutreachRecord,
    WarmupScheduleItem,
    User,
    DesktopEmailBatch,
) -> dict | None:
    db = get_session()
    try:
        # ── Per-recipient one-touch policy ────────────────────────────────────
        # An address can only ever receive ONE first-reach-out email from this
        # user. If the address already appears in:
        #   • warmup_schedule (any status — pending/sending/sent/failed/discarded)
        #   • outreach_records (already sent at some point)
        # …drop it from this batch. Follow-ups will be handled by the followup
        # system separately and tagged accordingly — they don't go through
        # _auto_queue_to_desktop.
        addrs_lower = {(e.get("recipient_email") or "").strip().lower() for e in sendable}
        addrs_lower.discard("")
        seen_addrs: set[str] = set()
        if addrs_lower:
            sched_rows = (
                db.query(WarmupScheduleItem.contact_email)
                .filter(
                    WarmupScheduleItem.user_id == user_id,
                    WarmupScheduleItem.contact_email.in_(list(addrs_lower)),
                )
                .all()
            )
            seen_addrs.update((r[0] or "").lower() for r in sched_rows)
            try:
                rec_rows = (
                    db.query(OutreachRecord.contact_email)
                    .filter(
                        OutreachRecord.user_id == user_id,
                        OutreachRecord.contact_email.in_(list(addrs_lower)),
                    )
                    .all()
                )
                seen_addrs.update((r[0] or "").lower() for r in rec_rows)
            except Exception:
                logger.warning(
                    "auto-queue: OutreachRecord dedupe query failed for %s — "
                    "already-sent contacts may slip through",
                    company_name, exc_info=True,
                )

        # Also dedupe within this single batch payload — same address shouldn't
        # appear twice in a single batch (defensive against brain output that
        # repeats a stakeholder under multiple personas).
        in_batch: set[str] = set()
        deduped: list[dict] = []
        dropped_history = 0
        dropped_intra = 0
        for e in sendable:
            addr = (e.get("recipient_email") or "").strip().lower()
            if not addr:
                continue
            if addr in seen_addrs:
                dropped_history += 1
                continue
            if addr in in_batch:
                dropped_intra += 1
                continue
            in_batch.add(addr)
            deduped.append(e)

        if dropped_history or dropped_intra:
            logger.info(
                "auto-queue dedupe: %s — dropped %d already-contacted, %d intra-batch dupes",
                company_name, dropped_history, dropped_intra,
            )
        sendable = deduped
        if not sendable:
            logger.info(
                "auto-queue: %s — every recipient already contacted; nothing new to queue",
                company_name,
            )
            return None

        # Only auto-queue when the user has actually provisioned a PAT — otherwise
        # the batch would sit in the queue with no desktop client to claim it.
        # User can still fire the manual "Transfer to Desktop" button later once
        # they set up the desktop app.
        user_row = db.query(User).filter(User.id == user_id).first()
        if not user_row or not user_row.desktop_pat:
            logger.info(
                "auto-queue skipped for %s: user %s has no desktop PAT",
                company_name, user_id,
            )
            return None

        # Per-company dedupe: if a batch already exists for (user, company)
        # in any non-terminal state, reuse it rather than creating a duplicate.
        # Covers the case where autochain and a manual modal click both fire
        # for the same company in the same session, or where a user clicks
        # "Generate emails" twice in quick succession.
        existing = (
            db.query(DesktopEmailBatch)
            .filter(
                DesktopEmailBatch.user_id == user_id,
                DesktopEmailBatch.company_name == company_name,
                DesktopEmailBatch.status.in_(["pending", "claimed"]),
            )
            .order_by(DesktopEmailBatch.created_at.desc())
            .first()
        )
        if existing:
            logger.info(
                "auto-queue: %s — existing batch %s (status=%s) found; skipping duplicate",
                company_name, existing.id, existing.status,
            )
            return {
                "batch_id":      str(existing.id),
                "queued_emails": len((existing.payload or {}).get("emails") or []),
                "auto":          True,
                "reused":        True,
            }

        # Build the payload in the exact shape TransferRequest.payload accepts,
        # with per-stakeholder fields preserved so the desktop client renders
        # each draft as its own distinct record — different subject/body/email.
        payload = {
            "company_name":          email_result.get("company_name") or company_name,
            "target_industry":       email_result.get("target_industry") or target_industry or "",
            "user_company":          email_result.get("user_company", ""),
            "company_understanding": email_result.get("company_understanding", ""),
            "emails": [
                {
                    "stakeholder_name":  e.get("stakeholder_name", ""),
                    "stakeholder_role":  e.get("stakeholder_role", ""),
                    "recipient_email":   e.get("recipient_email", ""),
                    "email_confidence":  int(e.get("email_confidence", 0) or 0),
                    "subject":           e.get("subject", ""),
                    "body":              e.get("body", ""),
                    "matched_products":  e.get("matched_products", []) or [],
                    "cited_signals":     e.get("cited_signals", []) or [],
                    "persona_tags":      e.get("persona_tags", []) or [],
                    "apollo_verified":   bool(e.get("apollo_verified", False)),
                }
                for e in sendable
            ],
        }

        batch = DesktopEmailBatch(
            user_id=user_id,
            company_name=company_name,
            target_industry=target_industry or "",
            payload=payload,
            status="pending",
        )
        db.add(batch)
        db.commit()
        db.refresh(batch)
        logger.info(
            "auto-queued %d emails to desktop (batch_id=%s) for %s",
            len(sendable), batch.id, company_name,
        )

        # Create WarmupScheduleItem rows so the desktop client can poll the DB
        # directly — no data.json sync needed.
        try:
            _create_warmup_schedule(user_id, str(batch.id), company_name, sendable, db)
        except Exception:
            logger.warning("Failed to create warmup schedule items for %s (non-fatal)", company_name, exc_info=True)

        return {
            "batch_id":      str(batch.id),
            "queued_emails": len(sendable),
            "auto":          True,
        }
    except Exception:
        # Never let a queue-write failure break the /generate-emails response.
        try:
            db.rollback()
        except Exception:
            pass
        logger.exception("auto-queue to desktop failed for %s (non-fatal)", company_name)
        return None
    finally:
        db.close()


async def generate_per_persona_emails(
    *,
    company_name: str,
    target_industry: str,
    ticker: str,
    anchors: dict,
    user_id: str,
    user_company: str,
    user_products: list[dict],
    user_sender_name: str,
    icp_persona_titles: list[str],
    phase_callback=None,
    scraped_contact_emails: list[str] | None = None,
) -> dict:
    """Run the full per-persona email generation pipeline for a single company.

    This is the *authoritative* path that produces high-quality emails — the
    same code that the modal's /generate-emails/stream endpoint runs:
      • Reuse cached deep-research from /deep-research if present
      • Pull report_markdown from in-memory cache + SavedCompany row
      • Classify industry → fetch macro trends → build trend_context
      • Run run_email_brain_stream for per-persona drafting
      • Auto-queue to desktop + warmup schedule (calendar)
      • Persist to DB for cache reuse

    Used by:
      • POST /generate-emails/stream  — the SSE endpoint (modal click)
      • Autochain streaming pipeline  — per-company chain after enrichment

    phase_callback (optional) is awaitable: ``await phase_callback(event_dict)``.
    The SSE endpoint passes one to relay phase/email/strategy events to the
    browser; autochain passes None so events are dropped.

    Returns the final OutreachEmailsResponse dict (with ``desktop_batch`` field
    attached when auto-queue succeeds), or ``{"emails": [], "error": "..."}``
    on failure.
    """
    import asyncio
    from backend.enrichment.industry_classifier import classify_company_industry
    from backend.trends.industry_trend_synthesizer import get_industry_trends
    from backend.enrichment.free_deep_research import gather_all_sources
    from backend.email.brain import run_email_brain_stream

    settings = get_settings()

    async def _emit(evt: dict) -> None:
        if phase_callback is None:
            return
        try:
            await phase_callback(evt)
        except Exception:
            pass  # callback errors must never break the pipeline

    # Cache lookup: reuse gathered sources if /deep-research already ran
    research_cache_key = f"{company_name.lower()}::{target_industry.lower()}"
    deep_research_data = None
    cached_report_markdown = ""
    if research_cache_key in _DEEP_RESEARCH_CACHE:
        cached = _DEEP_RESEARCH_CACHE[research_cache_key]
        deep_research_data = cached.get("sources_data")
        cached_report_markdown = cached.get("report_markdown", "")

    # Mirror the non-streaming path: pull report_markdown AND sources_data from
    # SavedCompany when the in-memory cache doesn't have them. Without rehydrating
    # sources_data, the next block triggers a fresh run_free_deep_research even
    # though the DB has everything we need — which is what made autochain re-run
    # research on every modal open after a process restart.
    if deep_research_data is None or not cached_report_markdown:
        try:
            from backend.database import SavedCompany
            db_sess = get_session()
            try:
                saved = db_sess.query(SavedCompany).filter(
                    SavedCompany.company_name.ilike(company_name)
                ).first()
                if saved and saved.deep_research_json:
                    dr_raw = saved.deep_research_json
                    dr_obj = dr_raw if isinstance(dr_raw, dict) else json.loads(dr_raw)
                    if not cached_report_markdown:
                        cached_report_markdown = dr_obj.get("report_markdown", "") or cached_report_markdown
                    if deep_research_data is None and dr_obj.get("sources_data"):
                        deep_research_data = dr_obj.get("sources_data")
                    # Rehydrate in-memory cache for subsequent calls in this process
                    _DEEP_RESEARCH_CACHE[research_cache_key] = dr_obj
            finally:
                db_sess.close()
        except Exception:
            pass

    # Pre-fetch deep research if we don't already have a populated cache. We
    # call ``run_free_deep_research`` (NOT ``gather_all_sources``) because the
    # former includes the LLM-powered synthesizer that produces
    # ``report_markdown`` — the curated Trigger Signals table the brain
    # anchors on for high-quality, signal-specific email openers.
    #
    # Without this, autochain (which is always the first caller for a company)
    # falls through to raw-scrape-only data and the brain has nothing concrete
    # to lead with → emails default to generic macro-trend openers.
    if deep_research_data is None or not cached_report_markdown:
        await _emit({"event": "phase", "phase": "deep_research", "message": "Gathering company intelligence…"})
        from backend.enrichment.free_deep_research import run_free_deep_research
        try:
            full_research = await run_free_deep_research(
                company_name=company_name,
                target_industry=target_industry,
                ticker=ticker,
                anchors=anchors,
                user_company_name=user_company,
                user_products=user_products,
            )
        except Exception:
            logger.exception("run_free_deep_research failed for %s — falling back to raw gather", company_name)
            full_research = None

        if full_research:
            deep_research_data = full_research.get("sources_data") or {}
            cached_report_markdown = full_research.get("report_markdown") or cached_report_markdown
            _DEEP_RESEARCH_CACHE[research_cache_key] = full_research
            try:
                _upsert_research_json(company_name, target_industry, full_research, auth_user_id=user_id)
            except Exception:
                logger.warning("Could not upsert research for %s during streaming (non-fatal)", company_name)
        else:
            # Defensive fallback: raw scrapes only. Email quality will degrade.
            deep_research_data, _ = await gather_all_sources(
                company_name, target_industry, ticker, anchors,
            )
            _DEEP_RESEARCH_CACHE[research_cache_key] = {"sources_data": deep_research_data}
            try:
                _upsert_research_json(company_name, target_industry, {"sources_data": deep_research_data}, auth_user_id=user_id)
            except Exception:
                logger.warning("Could not upsert research for %s during streaming (non-fatal)", company_name)

    # Classify + trends
    await _emit({"event": "phase", "phase": "trends", "message": "Classifying industry + synthesising macro trends…"})
    try:
        industry_info = await classify_company_industry(
            company_name, deep_research_data, target_industry,
            api_key=settings.openai_api_key,
        )
    except Exception:
        industry_info = {"parent_industry": target_industry, "sub_industry": "", "confidence": 0}
    classified_industry = industry_info.get("parent_industry") or target_industry
    classified_sub = industry_info.get("sub_industry", "")
    try:
        industry_trends = await asyncio.to_thread(
            get_industry_trends, classified_industry, classified_sub, company_name,
        )
    except Exception:
        industry_trends = []
    trend_context = {
        "classified_industry": classified_industry,
        "classified_sub_industry": classified_sub,
        "classification_confidence": industry_info.get("confidence", 0),
        "macro_trends": industry_trends,
    }

    # Stream the brain — collect the final result, relay every event
    final_result: dict | None = None
    async for evt in run_email_brain_stream(
        company_name=company_name,
        target_industry=target_industry,
        user_products=user_products,
        user_company=user_company,
        user_sender_name=user_sender_name,
        deep_research_data=deep_research_data,
        report_markdown=cached_report_markdown,
        trend_context=trend_context,
        icp_persona_titles=icp_persona_titles,
        scraped_contact_emails=scraped_contact_emails,
    ):
        if evt.get("event") == "complete":
            final_result = evt.get("result") or {}
            if final_result:
                # Auto-queue to desktop + create warmup schedule (calendar)
                auto_info = _auto_queue_to_desktop(
                    user_id=user_id,
                    company_name=company_name,
                    target_industry=target_industry,
                    email_result=final_result,
                )
                if auto_info:
                    final_result["desktop_batch"] = auto_info
                # Cache + persist for the next modal open
                _DEEP_RESEARCH_CACHE[f"emails::{company_name.lower()}::{target_industry.lower()}"] = final_result
                try:
                    from backend.pipeline.autochain import _persist_emails
                    _persist_emails(company_name, final_result, auth_user_id=user_id)
                except Exception:
                    logger.exception("DB persist failed for %s emails (non-fatal)", company_name)
                evt = {"event": "complete", "result": final_result}
        await _emit(evt)

    return final_result or {"emails": [], "error": "no_result"}


@router.post("/generate-emails/stream")
async def generate_outreach_emails_stream(body: dict, _user: dict = Depends(get_current_user)):
    """Streaming variant of /generate-emails — emits SSE events as each stakeholder
    email completes. Client receives emails one-by-one instead of waiting for the
    full batch, so a 14-stakeholder company feels responsive from the first
    successful draft (~15-20s) instead of a silent 2-minute wait.

    Event stream shape (one JSON object per `data:` line):
      {event:"phase", phase:"preparing|stakeholders|apollo|signals|strategy|drafting", message}
      {event:"progress", phase, done, total}
      {event:"strategy", initiatives:[...]}
      {event:"email", data:{...OutreachEmail}}
      {event:"complete", result:{...full OutreachEmailsResponse shape + desktop_batch?}}
      {event:"error", message}

    The `complete` event is authoritative — UIs should replace their incrementally-
    built list with result.emails on arrival to capture the canonical stakeholder
    order + any post-hoc retries applied.
    """
    # Read the body up front (synchronous, can't fail mid-stream). Everything
    # else — quota check, profile load, helper kickoff — runs INSIDE the SSE
    # generator so any exception surfaces as a structured `{event:"error"}`
    # frame the UI can render, instead of a top-level HTTP 500 that the modal
    # has no useful way to display ("stream failed: 500").
    company_name = (body.get("company_name") or "").strip()
    if not company_name:
        raise HTTPException(400, "company_name required")

    target_industry = (body.get("target_industry") or "").strip()
    ticker = (body.get("ticker") or "").strip()
    profile_id = (body.get("profile_id") or "").strip()
    existing_context = body.get("existing_context") or {}
    anchors = _build_anchors(existing_context, target_industry)
    user_id = _user.get("user_id", "")

    import asyncio
    _events: asyncio.Queue = asyncio.Queue()

    async def _phase_callback(evt: dict) -> None:
        await _events.put(evt)

    async def event_generator():
        try:
            # Quota check
            from backend.accounts.db import get_db as _get_acct_db
            _acct_db2 = next(_get_acct_db())
            try:
                _check_company_quota(user_id, _acct_db2)
            finally:
                _acct_db2.close()

            # Profile load
            session = get_session()
            try:
                from backend.database import UserProfile
                profile = None
                if user_id:
                    profile = session.query(UserProfile).filter(UserProfile.auth_user_id == user_id).first()
                if not profile and profile_id:
                    candidate = session.query(UserProfile).filter(UserProfile.profile_id == profile_id).first()
                    if candidate and (candidate.auth_user_id == user_id or candidate.profile_id == user_id):
                        profile = candidate
                if not profile:
                    yield {"event": "error", "message": "Your profile isn't set up yet. Finish onboarding first."}
                    return
                raw_pj = profile.profile_json or "{}"
                user_profile_data = raw_pj if isinstance(raw_pj, dict) else json.loads(raw_pj)
            finally:
                session.close()

            user_company = user_profile_data.get("own_company", "") or "your company"
            user_products = user_profile_data.get("own_products", [])
            if not user_products:
                yield {"event": "error", "message": f"No products in {user_company}'s profile. Add them in Profile → Products first."}
                return
            email_cfg = user_profile_data.get("email_config", {}) or {}
            user_sender_name = email_cfg.get("from_name", "") or user_profile_data.get("user_name", "") or ""

            icp_persona_titles: list[str] = []
            _seen_titles: set[str] = set()
            for _persona in (user_profile_data.get("icp_personas") or []):
                if not isinstance(_persona, dict):
                    continue
                for _field in ("title", "alt_title"):
                    for _t in str(_persona.get(_field) or "").split(","):
                        _clean = _t.strip()
                        if _clean and _clean.lower() not in _seen_titles:
                            _seen_titles.add(_clean.lower())
                            icp_persona_titles.append(_clean)
            if not icp_persona_titles:
                for _r in (user_profile_data.get("target_roles") or []):
                    _clean = str(_r).strip()
                    if _clean and _clean.lower() not in _seen_titles:
                        _seen_titles.add(_clean.lower())
                        icp_persona_titles.append(_clean)

            # Cache short-circuit: autochain writes the full OutreachEmailsResponse
            # to SavedCompany.generated_emails_json after each company chain completes.
            # Without this check, reopening the modal kicks off a fresh Apollo reveal
            # + LLM redraft even though the emails were already generated and queued
            # to the desktop client. Replay cached emails as SSE events so the modal
            # populates instantly.
            from backend.pipeline.autochain import _cached_emails
            _cached = _cached_emails(company_name)
            if _cached and _cached.get("emails"):
                yield {"event": "phase", "phase": "cache_hit", "message": "Emails already generated — loading from cache"}
                for _em in _cached["emails"]:
                    yield {"event": "email", "data": _em}
                yield {"event": "complete", "result": _cached}
                return

            task = asyncio.create_task(generate_per_persona_emails(
                company_name=company_name,
                target_industry=target_industry,
                ticker=ticker,
                anchors=anchors,
                user_id=user_id,
                user_company=user_company,
                user_products=user_products,
                user_sender_name=user_sender_name,
                icp_persona_titles=icp_persona_titles,
                phase_callback=_phase_callback,
            ))

            # Drain events as the helper produces them; stop when helper is done
            # AND the queue has been fully drained.
            while True:
                if task.done() and _events.empty():
                    break
                try:
                    evt = await asyncio.wait_for(_events.get(), timeout=0.25)
                    yield evt
                except asyncio.TimeoutError:
                    continue

            # Surface any exception the helper raised
            exc = task.exception()
            if exc is not None:
                raise exc
        except Exception as e:
            logger.exception("Streaming email generation failed for %s", company_name)
            yield {"event": "error", "message": f"{type(e).__name__}: {e}"}

    # sse-starlette serializes dicts via json.dumps and prepends "data: " per event.
    async def sse_stream():
        async for evt in event_generator():
            yield {"data": json.dumps(evt, default=str)}

    return EventSourceResponse(sse_stream())


@router.post("/deep-research")
async def deep_research_company(body: dict, _user: dict = Depends(get_current_user)):
    """Free deep research with anchor-based entity disambiguation.

    Body: company_name (req), target_industry, ticker, existing_context.
    `existing_context` becomes anchors so short/ambiguous names (e.g. 'Mitra')
    don't collide with unrelated entities. Cost ~$0.002/company; 8-15s.
    """
    company_name = (body.get("company_name") or "").strip()
    if not company_name:
        raise HTTPException(400, "company_name required")

    target_industry = (body.get("target_industry") or "").strip()
    ticker = (body.get("ticker") or "").strip()
    existing_context = body.get("existing_context") or {}

    # Pull the user's company name + product catalog so the synthesizer can tie
    # Key Reasons and Weakness Analysis to concrete offerings. Falls back
    # gracefully when no profile is configured (report is still generated,
    # just without product-specific reasoning).
    user_company_name = ""
    user_products: list[dict] = []
    try:
        auth_user_id = _user.get("user_id", "") if isinstance(_user, dict) else ""
        if auth_user_id:
            from backend.database import UserProfile
            _sess = get_session()
            try:
                _profile = (
                    _sess.query(UserProfile)
                    .filter(UserProfile.auth_user_id == auth_user_id)
                    .first()
                )
                if _profile is None:
                    _profile = (
                        _sess.query(UserProfile)
                        .filter(UserProfile.profile_id == auth_user_id)
                        .first()
                    )
                if _profile is not None:
                    _raw = _profile.profile_json or "{}"
                    _pj = _raw if isinstance(_raw, dict) else json.loads(_raw)
                    user_company_name = (_pj.get("own_company") or "").strip()
                    _own = _pj.get("own_products") or []
                    if isinstance(_own, list):
                        user_products = [p for p in _own if isinstance(p, dict)]
            finally:
                _sess.close()
    except Exception:
        logger.exception("deep-research: failed to load user products (non-fatal)")

    # Include a hash of the user's products in the cache key — different users
    # with different catalogs must get different Key Reasons / Weakness bullets.
    _prod_sig = hashlib.md5(
        json.dumps([p.get("name", "") for p in user_products], sort_keys=True).encode()
    ).hexdigest()[:8] if user_products else "nouser"
    cache_key = f"{company_name.lower()}::{target_industry.lower()}::{_prod_sig}"
    if cache_key in _DEEP_RESEARCH_CACHE:
        cached = _DEEP_RESEARCH_CACHE[cache_key]
        hit = {k: v for k, v in cached.items() if k != "sources_data"}
        hit["cached"] = True
        sc = (cached.get("sources_data") or {}).get("scrapegraph_website") or {}
        p = sc.get("profile") or {}
        if p.get("key_products"):   hit.setdefault("key_products", p["key_products"])
        if p.get("leadership"):     hit.setdefault("leadership", p["leadership"])
        if p.get("products_detail"):hit.setdefault("products_detail", p["products_detail"])
        if p.get("services_detail"):hit.setdefault("services_detail", p["services_detail"])
        return hit

    # DB cache check — autochain (or a prior tab/session) may have already
    # persisted research for this company. Without this, every fresh process
    # re-runs deep research from scratch even when the data is already on disk.
    try:
        from backend.database import SavedCompany
        _sess = get_session()
        try:
            saved = _sess.query(SavedCompany).filter(
                SavedCompany.company_name.ilike(company_name)
            ).first()
            if saved and saved.deep_research_json:
                dr_raw = saved.deep_research_json
                dr_obj = dr_raw if isinstance(dr_raw, dict) else json.loads(dr_raw)
                # Rehydrate in-memory cache so subsequent calls in this process
                # short-circuit at the dict check above.
                _DEEP_RESEARCH_CACHE[cache_key] = dr_obj
                simple_key = f"{company_name.lower()}::{target_industry.lower()}"
                _DEEP_RESEARCH_CACHE[simple_key] = dr_obj
                hit = {k: v for k, v in dr_obj.items() if k != "sources_data"}
                hit["cached"] = True
                sc = (dr_obj.get("sources_data") or {}).get("scrapegraph_website") or {}
                p = sc.get("profile") or {}
                if p.get("key_products"):   hit.setdefault("key_products", p["key_products"])
                if p.get("leadership"):     hit.setdefault("leadership", p["leadership"])
                if p.get("products_detail"):hit.setdefault("products_detail", p["products_detail"])
                if p.get("services_detail"):hit.setdefault("services_detail", p["services_detail"])
                return hit
        finally:
            _sess.close()
    except Exception:
        logger.exception("deep-research: DB cache lookup failed for %s (falling through to fresh fetch)", company_name)

    anchors = _build_anchors(existing_context, target_industry)

    try:
        from backend.enrichment.free_deep_research import run_free_deep_research
        result = await run_free_deep_research(
            company_name=company_name,
            target_industry=target_industry,
            ticker=ticker,
            anchors=anchors,
            user_company_name=user_company_name,
            user_products=user_products,
        )
        # Cache under both the product-specific key AND the simple key.
        # The streaming email endpoint looks up the simple key (name::industry) to
        # find sources_data from a prior deep-research call.  Without this second
        # store the two endpoints always have a cache-miss and gather_all_sources
        # runs twice (slow) and _upsert_research_json is never called from the
        # email path (company row not created → not visible in worklist).
        _DEEP_RESEARCH_CACHE[cache_key] = result
        simple_key = f"{company_name.lower()}::{target_industry.lower()}"
        _DEEP_RESEARCH_CACHE[simple_key] = result
        # Persist to DB immediately so the company appears in the worklist
        # even if the user closes the tab before generating emails.
        try:
            _caller_uid = _user.get("user_id", "") if isinstance(_user, dict) else ""
            _upsert_research_json(company_name, target_industry, result, auth_user_id=_caller_uid)
        except Exception:
            logger.exception("DB persist failed for %s (non-fatal)", company_name)

        # Extract structured smart_crawl data before stripping sources_data
        resp = {k: v for k, v in result.items() if k != "sources_data"}
        sc = (result.get("sources_data") or {}).get("scrapegraph_website") or {}
        profile = sc.get("profile") or {}
        if profile.get("key_products"):
            resp["key_products"] = profile["key_products"]
        if profile.get("leadership"):
            resp["leadership"] = profile["leadership"]
        if profile.get("products_detail"):
            resp["products_detail"] = profile["products_detail"]
        if profile.get("services_detail"):
            resp["services_detail"] = profile["services_detail"]
        return resp
    except Exception as e:
        logger.exception("Free deep research failed for %s", company_name)
        raise HTTPException(500, f"Deep research failed: {type(e).__name__}: {e}")


# ─── On-demand brief cache (per company+industry) ──────────────────────────
# Holds the full enrich_single_company(include_brief=True) output. Survives
# for the process lifetime; the frontend modal only fires this once per
# (company, profile) so the cache hit rate is high.
_BRIEF_CACHE: dict[str, dict] = {}


@router.post("/enrich-brief")
async def enrich_company_brief(body: dict):
    """On-demand full enrichment with deep-research brief.

    Body: {company_name: str, target_industry?: str}
    Returns the full enrich_single_company(include_brief=True) result, including
    _report_markdown / _sources_data for the email modal to render.

    Cached per (company, industry) for the process lifetime so repeated modal
    opens are free. Use this from the frontend when the user clicks "view full
    brief" on a lead — the batch company_first run does NOT call this.
    """
    company_name = (body.get("company_name") or "").strip()
    if not company_name:
        raise HTTPException(400, "company_name required")
    target_industry = (body.get("target_industry") or "").strip()

    cache_key = f"{company_name.lower()}::{target_industry.lower()}"
    if cache_key in _BRIEF_CACHE:
        return {**_BRIEF_CACHE[cache_key], "cached": True}

    try:
        # enrich_single_company is sync — run in a thread so we don't block the loop
        import asyncio
        from backend.enrichment.company_enricher import enrich_single_company
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: enrich_single_company(
                company_name=company_name,
                target_industry=target_industry,
                include_brief=True,
            ),
        )
        _BRIEF_CACHE[cache_key] = result
        return {**result, "cached": False}
    except Exception as e:
        logger.exception("Enrich brief failed for %s", company_name)
        raise HTTPException(500, f"enrich-brief failed: {e}")


@router.post("/search", response_model=CompanySearchResponse)
async def search_companies(body: dict, _user: dict = Depends(get_current_user)):
    query = body.get("query", "")
    if not query:
        return CompanySearchResponse(query=query)

    start_ms = time.time()

    try:
        from backend.cache import cached_tavily

        results = cached_tavily(
            f"{query} company overview",
            max_results=8,
            exclude_domains=["glassdoor.com", "ambitionbox.com", "facebook.com", "twitter.com"],
            include_raw_content=True,
        )
        companies: list[CompanySearchResult] = []

        for r in results[:5]:
            title = r.get("title", "").split(" - ")[0].split(" | ")[0].strip()
            if len(title) < 3:
                continue
            url = r.get("url", "")
            domain = ""
            try:
                if "://" in url:
                    domain = url.split("/")[2].replace("www.", "")
            except (IndexError, AttributeError):
                pass
            companies.append(CompanySearchResult(
                id=hashlib.md5(title.lower().encode()).hexdigest()[:16],
                company_name=title,
                domain=domain,
                website=url,
                description=(r.get("raw_content") or r.get("content", ""))[:500],
                industry=query,
                reason_relevant=f"Found via search: {query}",
            ))

        # Save to DB — upsert so last_searched_at is always fresh
        # (companies that already exist must still bubble to the top of the worklist)
        caller_uid = _user.get("user_id", "") if isinstance(_user, dict) else ""
        session = get_session()
        try:
            now = datetime.now(timezone.utc)
            for comp in companies:
                existing = session.get(SavedCompany, comp.id)
                if existing:
                    existing.last_searched_at = now
                    if caller_uid and not existing.auth_user_id:
                        existing.auth_user_id = caller_uid
                    # Back-fill any previously empty fields
                    if not existing.domain and comp.domain:
                        existing.domain = comp.domain
                    if not existing.website and comp.website:
                        existing.website = comp.website
                    if not existing.description and comp.description:
                        existing.description = comp.description
                else:
                    session.add(SavedCompany(
                        id=comp.id,
                        company_name=comp.company_name,
                        domain=comp.domain,
                        website=comp.website,
                        industry=comp.industry,
                        description=comp.description,
                        reason_relevant=comp.reason_relevant,
                        search_query=query,
                        search_type="web",
                        last_searched_at=now,
                        created_by=_user.get("user_id", ""),
                        auth_user_id=caller_uid or None,
                    ))
            session.commit()
        except Exception:
            session.rollback()
            logger.exception("Failed to upsert SavedCompany rows for search query %r", query)
        finally:
            session.close()

        elapsed = int((time.time() - start_ms) * 1000)
        return CompanySearchResponse(
            companies=companies,
            search_type="web",
            query=query,
            search_duration_ms=elapsed,
        )

    except Exception as e:
        logger.exception("Company search failed for query=%s", query)
        return CompanySearchResponse(query=query)


@router.get("/saved", response_model=SavedCompanyListResponse)
async def list_saved_companies(
    limit: int = Query(default=200, le=500),
    _user: dict = Depends(get_current_user),
):
    """Return saved companies (worklist) — SavedCompany rows ordered by last_searched_at.

    Back-fills domain / headquarters / description from leads when the
    SavedCompany row has them empty, so cards are always fully populated.
    """
    from sqlalchemy import desc

    session = get_session()
    try:
        auth_user_id = _user.get("user_id", "") if isinstance(_user, dict) else ""
        q = session.query(SavedCompany)
        if auth_user_id:
            q = q.filter(SavedCompany.auth_user_id == auth_user_id)
        saved = (
            q.order_by(desc(SavedCompany.last_searched_at))
            .limit(limit)
            .all()
        )

        # Build a quick lookup of lead data for gap-filling
        names = [c.company_name for c in saved if not c.domain or not c.headquarters]
        lead_map: dict[str, Lead] = {}
        if names:
            leads = (
                session.query(Lead)
                .filter(Lead.company_name.in_(names))
                .all()
            )
            for ld in leads:
                lead_map[ld.company_name] = ld

        dirty = False
        for c in saved:
            lead = lead_map.get(c.company_name)
            if not lead:
                continue
            if not c.domain:
                d = lead.company_domain or (
                    lead.company_website.replace("https://", "").replace("http://", "").split("/")[0]
                    if lead.company_website else ""
                )
                if d:
                    c.domain = d
                    dirty = True
            if not c.website and lead.company_website:
                c.website = lead.company_website
                dirty = True
            if not c.headquarters:
                hq = ", ".join(p for p in [lead.company_city, lead.company_state] if p)
                if hq:
                    c.headquarters = hq
                    dirty = True
            if not c.description:
                desc_text = lead.company_description or lead.reason_relevant or ""
                if desc_text:
                    c.description = desc_text
                    dirty = True

        if dirty:
            try:
                session.commit()
            except Exception:
                session.rollback()

        # Lazy per-user score recompute (freshness + product-relevance).
        # Skips rows scored in the last 24h; no-ops if user has no products.
        try:
            from backend.scoring.company_score import score_saved_companies
            score_saved_companies(session, _user.get("user_id", ""), saved)
        except Exception as e:
            # Scoring is best-effort — never block the worklist on it.
            print(f"[score] skipped: {e}")

        companies = [_saved_to_response(c) for c in saved]
        return SavedCompanyListResponse(companies=companies, total=len(companies))
    finally:
        session.close()


def _lead_contacts(session, lead: "Lead", prefetched: list | None = None) -> list[PersonResponse]:
    """Build PersonResponse list from a Lead's LeadContact rows."""
    rows = prefetched if prefetched is not None else session.query(LeadContact).filter(LeadContact.lead_id == lead.id).all()
    out = []
    for r in rows:
        out.append(PersonResponse(
            person_name=r.person_name or "",
            role=r.role or "",
            seniority_tier=r.seniority_tier or "influencer",
            linkedin_url=r.linkedin_url or "",
            email=r.email or "",
            email_confidence=r.email_confidence or 0,
            verified=False,
        ))
    # Fallback: inline contact fields on the lead itself
    if not out and lead.contact_name:
        out.append(PersonResponse(
            person_name=lead.contact_name,
            role=lead.contact_role or "",
            email=lead.contact_email or "",
            email_confidence=lead.email_confidence or 0,
        ))
    return out


@router.get("/saved/{company_id}", response_model=SavedCompanyResponse)
async def get_saved_company(company_id: str, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        # Lead-derived company (id = "lead_{lead_id}")
        if company_id.startswith("lead_"):
            try:
                lead_id = int(company_id[5:])
            except ValueError:
                raise HTTPException(404, f"Company {company_id} not found")
            lead = session.get(Lead, lead_id)
            if not lead:
                raise HTTPException(404, f"Lead {lead_id} not found")
            from backend.api.leads import _assert_lead_owner
            _assert_lead_owner(lead, _user, session)
            return _lead_to_response(lead, session, company_id)

        company = session.get(SavedCompany, company_id)
        if not company:
            raise HTTPException(404, f"Company {company_id} not found")
        return _saved_to_response(company)
    finally:
        session.close()


@router.delete("/saved/{company_id}", status_code=204)
async def delete_saved_company(company_id: str, _user: dict = Depends(get_current_user)):
    session = get_session()
    try:
        company = session.get(SavedCompany, company_id)
        if not company:
            raise HTTPException(404, f"Company {company_id} not found")
        uid = _user.get("user_id", "")
        if company.created_by and company.created_by != uid:
            raise HTTPException(404, f"Company {company_id} not found")
        session.delete(company)
        session.commit()
    finally:
        session.close()


@router.get("/{company_id}/news", response_model=CompanyNewsResponse)
async def get_company_news(
    company_id: str,
    page: int = 1,
    per_page: int = 20,
    _user: dict = Depends(get_current_user),
):
    """Get news articles matching a company name."""
    session = get_session()
    try:
        # Look up company name
        company = session.get(SavedCompany, company_id)
        company_name = company.company_name if company else company_id

        # Search articles by company name in title or content
        offset = (page - 1) * per_page
        articles = (session.query(Article)
                   .filter(Article.title.contains(company_name))
                   .order_by(Article.published_at.desc())
                   .offset(offset)
                   .limit(per_page)
                   .all())

        total = (session.query(Article)
                .filter(Article.title.contains(company_name))
                .count())

        return CompanyNewsResponse(
            articles=[
                CompanyNewsArticle(
                    title=a.title or "",
                    summary=a.summary or "",
                    url=a.url or "",
                    source_name=a.source or "",
                    published_at=a.published_at or "",
                    source_type="cached",
                )
                for a in articles
            ],
            total=total,
            page=page,
            per_page=per_page,
            company_name=company_name,
        )
    finally:
        session.close()


@router.post("/{company_id}/generate-leads", response_model=GenerateLeadsResponse)
async def generate_leads(company_id: str, body: dict, _user: dict = Depends(get_current_user)):
    """Generate contacts for a specific company using Tavily search."""
    company_name = body.get("company_name", "")
    if not company_name:
        raise HTTPException(400, "company_name required")

    start_ms = time.time()

    try:
        from backend.enrichment.company_finder import find_people_for_company

        domain = body.get("domain", "")
        dms = find_people_for_company(company_name, domain, 5)

        contacts = [
            PersonResponse(
                person_name=dm.get("name", ""),
                role=dm.get("title", ""),
                seniority_tier="decision_maker" if i == 0 else "influencer",
                linkedin_url=dm.get("linkedin_url", dm.get("source_url", "")),
                email=dm.get("email", ""),
                email_confidence=dm.get("email_confidence", 0),
                verified=dm.get("verified", False),
            )
            for i, dm in enumerate(dms)
        ]

        # Persist contacts to the SavedCompany record
        session = get_session()
        try:
            company = session.get(SavedCompany, company_id)
            if company:
                company.contacts = json.dumps([
                    {
                        "person_name": c.person_name, "role": c.role,
                        "seniority_tier": c.seniority_tier, "linkedin_url": c.linkedin_url,
                        "email": c.email or "", "email_confidence": c.email_confidence or 0,
                    } for c in contacts
                ])
                company.contacts_reasoning = f"Found {len(contacts)} contacts via web search"
                company.contacts_generated_at = datetime.now(timezone.utc)
                session.commit()
        finally:
            session.close()

        elapsed = int((time.time() - start_ms) * 1000)
        return GenerateLeadsResponse(
            company_name=company_name,
            contacts=contacts,
            outreach_count=0,
            reasoning=f"Found {len(contacts)} contacts via web search",
            duration_ms=elapsed,
        )
    except Exception as e:
        return GenerateLeadsResponse(
            company_name=company_name,
            reasoning=f"Error: {e}",
            duration_ms=int((time.time() - start_ms) * 1000),
        )


# Fields on SavedCompany that are JSON-serialized list columns.
_SAVED_JSON_LIST_FIELDS = (
    "recent_articles", "live_news", "sub_industries", "key_people",
    "products_services", "competitors", "investors", "tech_stack",
)
# Plain string fields that should default to "" when null.
_SAVED_STR_FIELDS = (
    "id", "company_name", "domain", "website", "industry", "description",
    "headquarters", "employee_count", "stock_ticker", "ceo", "funding_stage",
    "wikidata_id", "reason_relevant", "revenue", "total_funding",
    "validation_source", "search_query", "search_type", "contacts_reasoning",
)


def _saved_to_response(c: SavedCompany) -> SavedCompanyResponse:
    payload: dict = {f: getattr(c, f) or "" for f in _SAVED_STR_FIELDS}
    payload.update({f: json.loads(getattr(c, f) or "[]") for f in _SAVED_JSON_LIST_FIELDS})
    payload["founded_year"] = c.founded_year
    payload["article_count"] = c.article_count or 0
    payload["contacts"] = [PersonResponse(**p) for p in json.loads(c.contacts or "[]")]
    for ts in ("contacts_generated_at", "last_searched_at", "created_at"):
        val = getattr(c, ts)
        payload[ts] = val.isoformat() if val else None
    payload["deep_research_json"]    = c.deep_research_json or None
    payload["generated_emails_json"] = c.generated_emails_json or None
    payload["score"]            = c.score
    payload["score_freshness"]  = c.score_freshness
    payload["score_relevance"]  = c.score_relevance
    payload["score_updated_at"] = c.score_updated_at.isoformat() if c.score_updated_at else None
    return SavedCompanyResponse(**payload)


def _upsert_research_json(company_name: str, target_industry: str, result: dict, auth_user_id: str = "") -> None:
    """Persist deep_research_json and fill missing identity fields on SavedCompany.

    Also back-fills domain / headquarters / description from the leads table
    when the SavedCompany row has them empty — this is the fundamental fix
    ensuring the worklist cards look identical to the leads cards.
    """
    comp_id = hashlib.md5(company_name.lower().encode()).hexdigest()[:16]
    # Build the JSON blob: strip bulky sources_data but preserve structured fields
    slim = {k: v for k, v in result.items() if k != "sources_data"}
    sc = (result.get("sources_data") or {}).get("scrapegraph_website") or {}
    profile = sc.get("profile") or {}
    if profile.get("key_products"):   slim["key_products"]   = profile["key_products"]
    if profile.get("products_detail"):slim["products_detail"] = profile["products_detail"]
    if profile.get("services_detail"):slim["services_detail"] = profile["services_detail"]
    if profile.get("leadership"):     slim["leadership"]     = profile["leadership"]
    report_json = json.dumps(slim)
    session = get_session()
    try:
        now = datetime.now(timezone.utc)

        # Grab the best lead for this company — source of domain / HQ / description
        lead = (
            session.query(Lead)
            .filter(Lead.company_name == company_name)
            .order_by(Lead.id.desc())
            .first()
        )
        lead_domain = ""
        lead_hq = ""
        lead_desc = ""
        if lead:
            lead_domain = lead.company_domain or (
                lead.company_website.replace("https://", "").replace("http://", "").split("/")[0]
                if lead.company_website else ""
            )
            lead_hq = ", ".join(p for p in [lead.company_city, lead.company_state] if p)
            lead_desc = lead.company_description or lead.reason_relevant or ""

        existing = session.get(SavedCompany, comp_id)
        if existing:
            # Don't overwrite real research with an empty/near-empty payload.
            # The fallback path at companies.py:899 calls us with only
            # {"sources_data": ...} which gets stripped to {} — without this
            # guard we'd erase a previously-good report_markdown.
            slim_has_content = any(k in slim for k in ("report_markdown", "key_products", "leadership", "products_detail"))
            existing_has_content = False
            if existing.deep_research_json:
                try:
                    ex_raw = existing.deep_research_json
                    ex_obj = ex_raw if isinstance(ex_raw, dict) else json.loads(ex_raw)
                    existing_has_content = bool(
                        ex_obj.get("report_markdown") or ex_obj.get("key_products") or ex_obj.get("leadership")
                    )
                except Exception:
                    existing_has_content = False
            if slim_has_content or not existing_has_content:
                existing.deep_research_json = report_json
            else:
                logger.info(
                    "_upsert_research_json: skipping overwrite for %s — incoming payload empty, existing has content",
                    company_name,
                )
            existing.last_searched_at   = now
            if auth_user_id and not existing.auth_user_id:
                existing.auth_user_id = auth_user_id
            if not existing.domain and lead_domain:
                existing.domain = lead_domain
            if not existing.website and lead and lead.company_website:
                existing.website = lead.company_website
            if not existing.headquarters and lead_hq:
                existing.headquarters = lead_hq
            if not existing.description and lead_desc:
                existing.description = lead_desc
        else:
            session.add(SavedCompany(
                id=comp_id,
                company_name=company_name,
                industry=target_industry,
                domain=lead_domain,
                website=(lead.company_website or "") if lead else "",
                headquarters=lead_hq,
                description=lead_desc,
                deep_research_json=report_json,
                search_type="deep_research",
                last_searched_at=now,
                auth_user_id=auth_user_id or None,
            ))
        session.commit()
    except Exception:
        logger.exception("Failed to persist deep_research_json for %s", company_name)
        session.rollback()
    finally:
        session.close()


def _lead_to_response(lead: "Lead", session, company_id: str | None = None, contacts: list | None = None) -> SavedCompanyResponse:
    hq = ", ".join(p for p in [lead.company_city, lead.company_state] if p)
    return SavedCompanyResponse(
        id=company_id or f"lead_{lead.id}",
        company_name=lead.company_name,
        domain=lead.company_domain or "",
        website=lead.company_website or "",
        description=lead.company_description or "",
        headquarters=hq,
        employee_count=lead.company_size_band or "",
        reason_relevant=lead.reason_relevant or "",
        contacts=_lead_contacts(session, lead, prefetched=contacts),
        article_count=len(json.loads(lead.company_news or "[]")),
    )



