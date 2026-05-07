"""Autochain — post-pipeline fan-out orchestrator.

Triggered automatically at the tail of a successful pipeline run. Walks every
lead's company, runs deep research → email generation → desktop-batch queueing,
streaming SSE events back to the user's browser as each step completes.

Design guarantees:
- **Zero touch on pipeline runner / email brain.** We call existing helpers.
- **Cache-first.** Re-running on the same company is free unless the cached
  payload is older than ``deep_research_ttl_days``.
- **Bounded concurrency.** Two semaphores (research, email-gen) keep vendor
  RPS under control.
- **Circuit breaker.** 429 storms pause the orchestrator; repeated trips
  degrade gracefully instead of deadlocking.
- **Owner-scoped.** Every DB read/write carries the caller's ``user_id``.
- **Crash-safe.** All state that must survive a restart is on ``SavedCompany``
  / ``DesktopEmailBatch``; the in-memory ``PipelineRun`` is a mirror.
- **Cancellation-aware.** Checks ``run.status`` before each sub-task; a user
  click on the Stop button halts the fan-out cleanly.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.config import get_settings, get_active_country_name, get_active_country_code
from backend.pipeline.runner import PipelineRun, run_manager, _push_event, _sync_log

logger = logging.getLogger(__name__)


async def _push_event_with_log(run: PipelineRun, event: dict, console_msg: str) -> None:
    """Push the structured event (for SSE + frontend) AND mirror a human
    string to the pipeline's console log so autochain phases show up alongside
    the rest of the pipeline output in start_all.bat.
    """
    await _push_event(run, event)
    _sync_log(run, console_msg)


# ── Per-run orchestrator state ────────────────────────────────────────────────
# We keep state keyed on run_id so the SSE stream + /full-state endpoint can
# report progress in real time, and so a user reloading the browser can
# re-synthesize the current UI from DB + this map.

class _AutochainState:
    """Tiny holder — lives for the orchestrator's lifetime on a run."""

    def __init__(self, run_id: str, total: int) -> None:
        self.run_id = run_id
        self.total = total                 # grows as companies stream in
        self.research_done = 0
        self.emails_done = 0
        self.batches_queued = 0
        self.errors: list[str] = []
        self.started_at = time.time()

        # Circuit breaker: deque of rate-limit timestamps in the active window
        self.rate_limit_events: deque[float] = deque(maxlen=50)
        self.trip_count = 0
        self.trip_history: deque[float] = deque(maxlen=10)

        # Stop flag — set by pipeline cancel, checked before each sub-task
        self.stopped = False

        # Per-run cache of trend_context keyed by classified_industry. Companies
        # in the same industry bucket share one classify+synthesize result so
        # we don't pay the LLM cost N times for the same sector.
        self.trend_cache: dict[str, dict] = {}
        self.trend_cache_lock = asyncio.Lock()

        # Streaming-mode plumbing — populated by init_autochain. The runner's
        # event loop is captured so the synchronous CompanyEnrichmentStep
        # (which runs in a thread) can schedule per-company chains via
        # asyncio.run_coroutine_threadsafe.
        self.user_id: str = ""
        self.mode: str = ""
        self.user_profile: dict = {}
        self.research_sem: asyncio.Semaphore | None = None
        self.email_sem: asyncio.Semaphore | None = None
        self.loop: asyncio.AbstractEventLoop | None = None
        # In-flight per-company tasks. finalize_autochain awaits all of them
        # before emitting the autochain_complete event.
        self.tasks: list[asyncio.Task] = []
        self.tasks_lock = asyncio.Lock()
        # Set once the enrichment loop signals "no more companies coming".
        # finalize_autochain uses this to know it can wrap up after draining.
        self.no_more_companies = False
        # Profile-incomplete short-circuit — set in init when profile gate fails
        self.skipped = False

        # Per-run dedupe: same company surfaced under multiple trends (one
        # Lead per trend) would otherwise schedule the helper N times for the
        # same company. We submit each company exactly once per run.
        self.submitted: set[str] = set()


_STATE: dict[str, _AutochainState] = {}


def get_state(run_id: str) -> _AutochainState | None:
    """Expose orchestrator state to other modules (e.g. /full-state endpoint)."""
    return _STATE.get(run_id)


def stop(run_id: str) -> bool:
    """Signal the orchestrator for this run to stop at the next checkpoint."""
    st = _STATE.get(run_id)
    if not st:
        return False
    st.stopped = True
    return True


# ── Circuit breaker ───────────────────────────────────────────────────────────

def _is_rate_limit_error(err: BaseException) -> bool:
    """Best-effort detection — covers openai.RateLimitError, HTTP 429 text,
    anthropic rate limits, and generic provider throttle messages.
    """
    msg = str(err).lower()
    if "429" in msg or "rate limit" in msg or "rate_limit" in msg:
        return True
    if "too many requests" in msg or "quota" in msg and "exceed" in msg:
        return True
    return False


async def _check_circuit_breaker(st: _AutochainState, run: PipelineRun) -> bool:
    """Return True if orchestrator should continue; False if exhausted.

    When the error rate over ``window`` seconds crosses ``threshold``, we
    emit a throttled event, sleep ``cooldown``, and resume. If we trip
    ``max_trips`` times within 5 minutes, we give up the remaining queue
    and let the UI surface a "partial" result — preferable to a deadlock
    or silently retrying forever.
    """
    settings = get_settings()
    now = time.time()

    # Purge events outside the rolling window
    window = settings.autochain_rate_limit_window_sec
    while st.rate_limit_events and st.rate_limit_events[0] < now - window:
        st.rate_limit_events.popleft()

    if len(st.rate_limit_events) < settings.autochain_rate_limit_threshold:
        return True

    # Trip the breaker
    st.trip_count += 1
    st.trip_history.append(now)
    # Has the breaker tripped too often recently? (5-min window)
    recent_trips = sum(1 for t in st.trip_history if t > now - 300)
    if recent_trips > settings.autochain_max_trips:
        logger.warning("Autochain %s: giving up after %d trips in 5min", run.run_id, recent_trips)
        await _push_event(run, {
            "event": "autochain_degraded",
            "run_id": run.run_id,
            "message": "Provider rate limits repeatedly hit — remaining work left unfinished.",
        })
        return False

    cooldown = settings.autochain_cooldown_sec
    logger.info("Autochain %s: throttled, cooling down %ds (trip #%d)",
                run.run_id, cooldown, st.trip_count)
    await _push_event(run, {
        "event": "autochain_throttled",
        "run_id": run.run_id,
        "cooldown_sec": cooldown,
        "trip_count": st.trip_count,
        "message": f"Provider rate limit — pausing {cooldown}s, resuming automatically.",
    })
    await asyncio.sleep(cooldown)
    st.rate_limit_events.clear()
    return True


# ── Helpers: cache-first lookups on SavedCompany ─────────────────────────────

def _company_id(company_name: str) -> str:
    """Same hash used by _upsert_research_json — keeps the cache key stable."""
    return hashlib.md5(company_name.lower().encode()).hexdigest()[:16]


def _fresh_research_cache(company_name: str, ttl_days: int) -> dict | None:
    """Return cached deep-research JSON if still within TTL, else None.

    We intentionally look up by the MD5-based id (same as _upsert_research_json)
    so the cache domain matches the write path exactly.
    """
    from backend.database import get_session, SavedCompany
    session = get_session()
    try:
        row = session.get(SavedCompany, _company_id(company_name))
        if not row or not row.deep_research_json:
            return None
        # TTL check — last_searched_at is the authoritative "last cache write" ts
        ref_ts = row.last_searched_at
        if ref_ts is None:
            return None
        # Normalize to aware datetime for comparison
        if ref_ts.tzinfo is None:
            ref_ts = ref_ts.replace(tzinfo=timezone.utc)
        if ref_ts < datetime.now(timezone.utc) - timedelta(days=ttl_days):
            return None
        try:
            data = json.loads(row.deep_research_json)
            # Reject failed synthesis — treat as cache miss so it re-runs
            md = (data.get("report_markdown") or "").strip()
            if not md or "Report generation failed" in md or len(md) < 100:
                return None
            return data
        except (TypeError, json.JSONDecodeError):
            return None
    finally:
        session.close()


def _cached_emails(company_name: str) -> dict | None:
    """Return cached generated_emails_json if present, else None.

    Email cache has no TTL — re-generating emails is rarely desirable without
    an explicit user action (it costs credits and the content is persona-
    specific, not time-sensitive the way research is).
    """
    from backend.database import get_session, SavedCompany
    session = get_session()
    try:
        row = session.get(SavedCompany, _company_id(company_name))
        if not row or not row.generated_emails_json:
            return None
        try:
            return json.loads(row.generated_emails_json)
        except (TypeError, json.JSONDecodeError):
            return None
    finally:
        session.close()


def _persist_emails(company_name: str, emails_payload: dict, auth_user_id: str = "") -> None:
    """Save the OutreachEmailsResponse alongside the SavedCompany row.

    Also updates last_searched_at so the company bubbles to the top of the
    worklist immediately after emails are generated.
    """
    from backend.database import get_session, SavedCompany
    session = get_session()
    try:
        now = datetime.now(timezone.utc)
        row = session.get(SavedCompany, _company_id(company_name))
        if not row:
            row = SavedCompany(
                id=_company_id(company_name),
                company_name=company_name,
                search_type="autochain",
                last_searched_at=now,
                auth_user_id=auth_user_id or None,
            )
            session.add(row)
        else:
            if auth_user_id and not row.auth_user_id:
                row.auth_user_id = auth_user_id
            # Don't overwrite emails that already have real recipient addresses —
            # those came from Hunter/Apollo and are more valuable than autochain re-runs.
            if row.generated_emails_json:
                try:
                    existing = json.loads(row.generated_emails_json)
                    existing_with_addr = sum(
                        1 for e in (existing.get("emails") or [])
                        if (e.get("recipient_email") or "").strip()
                    )
                    new_with_addr = sum(
                        1 for e in (emails_payload.get("emails") or [])
                        if (e.get("recipient_email") or "").strip()
                    )
                    if existing_with_addr > 0 and new_with_addr <= existing_with_addr:
                        logger.info(
                            "Skipping overwrite for %s — existing has %d addresses, new has %d",
                            company_name, existing_with_addr, new_with_addr,
                        )
                        row.last_searched_at = now
                        session.commit()
                        return
                except Exception:
                    pass
        row.generated_emails_json = json.dumps(emails_payload)
        row.last_searched_at = now   # always bump so worklist order stays current
        session.commit()
        logger.info("Persisted generated emails for %s (%d personas)",
                    company_name, len((emails_payload.get("emails") or [])))
    except Exception:
        session.rollback()
        logger.exception("Failed to persist generated_emails for %s — "
                         "emails were returned to client but won't be cached in DB", company_name)
    finally:
        session.close()


# ── Helpers: load user profile + run companies ────────────────────────────────

def _load_user_profile(user_id: str) -> dict:
    """Fetch the caller's profile JSON — we need own_products + own_company
    to pass into the email brain. Returns {} if missing (brain will skip).
    """
    from backend.database import get_session, UserProfile
    session = get_session()
    try:
        row = (
            session.query(UserProfile)
            .filter(UserProfile.auth_user_id == user_id)
            .first()
        )
        if not row:
            return {}
        raw = row.profile_json or "{}"
        return raw if isinstance(raw, dict) else json.loads(raw)
    finally:
        session.close()





# ── Per-company worker (delegates to companies.generate_per_persona_emails) ──



async def _process_company(
    company_name: str,
    target_industry: str,
    user_id: str,
    user_profile: dict,
    run: PipelineRun,
    st: _AutochainState,
    research_sem: asyncio.Semaphore,
    email_sem: asyncio.Semaphore,
    scraped_contact_emails: list[str] | None = None,
) -> None:
    """End-to-end pipeline for a single company.

    Delegates to ``backend.api.companies.generate_per_persona_emails`` — the
    SAME function the modal's /generate-emails/stream endpoint runs. This
    guarantees autochain emails are byte-identical in quality to the modal
    output (rich, signal-anchored, per-persona). The helper internally
    handles deep research + classification + trends + brain + auto-queue +
    warmup schedule (calendar) + DB persistence.

    Both semaphores gate parallelism: ``research_sem`` for the gather/synth
    phase, ``email_sem`` for the brain phase. Since the helper combines them
    into one call, we hold ``research_sem`` for the whole call (it's the
    coarser guard — synthesis is the most expensive step).
    """
    if st.stopped:
        return
    if not await _check_circuit_breaker(st, run):
        return

    # Skeleton-card / "starting" event so the UI shows the company moving
    await _push_event_with_log(run, {
        "event": "autochain_company_started",
        "run_id": run.run_id,
        "company_name": company_name,
    }, f"  {company_name}: autochain started (research → emails → queue)")

    user_company = user_profile.get("own_company") or ""
    user_products = user_profile.get("own_products") or []
    email_cfg = user_profile.get("email_config") or {}
    user_sender_name = email_cfg.get("from_name") or user_profile.get("user_name") or ""

    # Extract ICP persona titles (mirror the SSE endpoint's logic)
    icp_persona_titles: list[str] = []
    _seen: set[str] = set()
    for _persona in (user_profile.get("icp_personas") or []):
        if not isinstance(_persona, dict):
            continue
        for _field in ("title", "alt_title"):
            for _t in str(_persona.get(_field) or "").split(","):
                _clean = _t.strip()
                if _clean and _clean.lower() not in _seen:
                    _seen.add(_clean.lower())
                    icp_persona_titles.append(_clean)
    if not icp_persona_titles:
        for _r in (user_profile.get("target_roles") or []):
            _clean = str(_r).strip()
            if _clean and _clean.lower() not in _seen:
                _seen.add(_clean.lower())
                icp_persona_titles.append(_clean)

    settings = get_settings()
    _country = get_active_country_name() or "India"
    anchors = {"country": _country, "industry": target_industry} if target_industry else {"country": _country}

    async with research_sem:
        if st.stopped:
            return
        try:
            from backend.api.companies import generate_per_persona_emails
            result = await generate_per_persona_emails(
                company_name=company_name,
                target_industry=target_industry,
                ticker="",
                anchors=anchors,
                user_id=user_id,
                user_company=user_company,
                user_products=user_products,
                user_sender_name=user_sender_name,
                icp_persona_titles=icp_persona_titles,
                phase_callback=None,  # autochain doesn't need SSE phase events
                scraped_contact_emails=scraped_contact_emails,
            )
        except Exception as exc:
            if _is_rate_limit_error(exc):
                st.rate_limit_events.append(time.time())
            logger.warning("Autochain: per-persona pipeline failed for %s: %s", company_name, exc)
            st.errors.append(f"chain:{company_name}:{type(exc).__name__}")
            # Surface failure to the UI so the company card can show a Retry
            # button instead of staying stuck on "Click for deep research".
            await _push_event_with_log(run, {
                "event": "autochain_company_failed",
                "run_id": run.run_id,
                "company_name": company_name,
                "error": type(exc).__name__,
                "stage": "email_generation",
            }, f"  ⚠ {company_name}: email generation failed ({type(exc).__name__}) — retry from card")
            return

    emails = (result or {}).get("emails") or []
    desktop_batch = (result or {}).get("desktop_batch") or {}

    if not emails:
        # No usable per-persona email — skip the queue. NEVER fall back to a
        # generic email. The user can re-trigger via the modal manually.
        err = (result or {}).get("error") or "no_emails"
        logger.info("Autochain: %s produced no per-persona emails (%s) — skipping queue", company_name, err)
        st.errors.append(f"chain:{company_name}:{err}")
        # Surface to UI — same contract as the exception path so the card can
        # show Retry instead of looking like it's still working.
        await _push_event_with_log(run, {
            "event": "autochain_company_failed",
            "run_id": run.run_id,
            "company_name": company_name,
            "error": str(err),
            "stage": "no_emails_produced",
        }, f"  ⚠ {company_name}: no per-persona email produced ({err}) — retry from card")
        return

    # Update counters: helper already did research + email gen + queue; we only
    # need to mirror the success counts so finalize_autochain reports correctly.
    st.research_done += 1
    st.emails_done += 1
    if desktop_batch.get("batch_id"):
        st.batches_queued += 1

    queued_count = desktop_batch.get("queued_emails") or len(emails)
    await _push_event_with_log(run, {
        "event": "autochain_company_complete",
        "run_id": run.run_id,
        "company_name": company_name,
        "email_count": len(emails),
        "queued_count": queued_count,
        "batch_id": desktop_batch.get("batch_id"),
        "done": st.batches_queued,
        "total": st.total,
    }, f"  [{st.batches_queued}/{st.total}] {company_name}: {len(emails)} per-persona email(s) generated, {queued_count} queued for desktop + calendar")

    # Per-company progress: smoothly interpolate 94 -> 99 over `st.total` so
    # the bar advances as each chain finishes instead of jumping at the end.
    try:
        if st.total > 0:
            pct = 94 + int(5 * st.batches_queued / st.total)
            if pct > 99:
                pct = 99
            await run.event_queue.put({
                "event": "progress",
                "step": "autochain",
                "progress_pct": pct,
                "companies": st.batches_queued,
                "total_companies": st.total,
                "message": f"Autochain {st.batches_queued}/{st.total}: {company_name}",
            })
    except Exception:
        pass


# ── Public entrypoint ─────────────────────────────────────────────────────────

async def init_autochain(run_id: str, user_id: str, mode: str) -> _AutochainState | None:
    """Initialize streaming autochain state at pipeline start.

    Called from the runner's main event loop BEFORE the enrichment step runs.
    Captures the running loop so the enrichment step (which executes inside
    a worker thread) can submit per-company chains via run_coroutine_threadsafe.

    Returns the state on success, None if autochain should be skipped (disabled,
    no user_id, or profile incomplete). Even when None, the run still completes
    normally — the SSE stream just won't carry autochain events.
    """
    settings = get_settings()
    if not settings.autochain_enabled:
        return None

    run = run_manager.get_run(run_id)
    if not run:
        logger.warning("Autochain: no in-memory run for %s", run_id)
        return None

    if not user_id:
        logger.info("Autochain: skipping %s — no user_id (anonymous/mock run)", run_id)
        return None

    user_profile = _load_user_profile(user_id)

    st = _AutochainState(run_id, total=0)
    st.user_id = user_id
    st.mode = mode
    st.user_profile = user_profile
    st.research_sem = asyncio.Semaphore(settings.deep_research_concurrency)
    st.email_sem = asyncio.Semaphore(settings.email_brain_concurrency)
    st.loop = asyncio.get_running_loop()
    _STATE[run_id] = st

    if not user_profile.get("own_products") or not user_profile.get("own_company"):
        st.skipped = True
        await _push_event_with_log(run, {
            "event": "autochain_skipped",
            "run_id": run_id,
            "reason": "profile_incomplete",
            "message": "Finish your profile (products + company) to auto-generate emails.",
        }, "Autochain skipped: profile incomplete (set own_company + own_products to enable auto email generation)")
        return st

    await _push_event_with_log(run, {
        "event": "autochain_started",
        "run_id": run_id,
        "mode": mode,
    }, f"Autochain streaming on — companies will start research → emails → desktop queue as enrichment finishes")

    return st


def submit_company(run_id: str, company_name: str, target_industry: str,
                   scraped_contact_emails: list[str] | None = None) -> bool:
    """Schedule the per-company chain (deep research → emails → desktop batch)
    on the runner's event loop. Returns True if scheduled, False if autochain
    isn't initialized for this run or the profile gate skipped it.

    Safe to call from a worker thread (uses run_coroutine_threadsafe).
    scraped_contact_emails: regex-extracted emails from DDG text — used as
    fallback when Apollo has no Africa SMB coverage.
    """
    st = _STATE.get(run_id)
    if not st or st.skipped or st.loop is None:
        return False
    if st.stopped:
        return False
    run = run_manager.get_run(run_id)
    if not run:
        return False

    # Per-run dedupe: same company under multiple trends would otherwise be
    # submitted multiple times. Quietly ignore subsequent calls.
    key = (company_name or "").strip().lower()
    if not key:
        return False
    if key in st.submitted:
        logger.info("Autochain: %s already submitted in this run — skipping duplicate", company_name)
        return False
    st.submitted.add(key)

    st.total += 1

    async def _wrapped():
        # Hold a reference inside the loop so finalize_autochain can await it
        async with st.tasks_lock:
            current = asyncio.current_task()
            if current is not None:
                st.tasks.append(current)
        try:
            await _process_company(
                company_name, target_industry,
                st.user_id, st.user_profile,
                run, st, st.research_sem, st.email_sem,
                scraped_contact_emails=scraped_contact_emails,
            )
        except Exception:
            logger.exception("Autochain: streaming chain crashed for %s", company_name)
            st.errors.append(f"chain:{company_name}")

    try:
        asyncio.run_coroutine_threadsafe(_wrapped(), st.loop)
        return True
    except Exception:
        logger.exception("Autochain: failed to schedule chain for %s", company_name)
        return False


async def finalize_autochain(run_id: str) -> None:
    """Drain in-flight per-company tasks and emit the autochain_complete event.
    Called from the runner's main loop AFTER the enrichment step finishes,
    so all `submit_company` calls have already been issued.
    """
    st = _STATE.get(run_id)
    if not st:
        return
    run = run_manager.get_run(run_id)
    if not run:
        return

    st.no_more_companies = True

    if st.skipped:
        # Profile gate already emitted autochain_skipped; nothing more to drain.
        asyncio.create_task(_cleanup_state_later(run_id, 600))
        return

    # Snapshot the tasks list and wait for all to complete. New tasks may
    # arrive while we're awaiting — loop until the snapshot stops growing.
    while True:
        async with st.tasks_lock:
            pending = [t for t in st.tasks if not t.done()]
        if not pending:
            break
        await asyncio.gather(*pending, return_exceptions=True)

    elapsed = round(time.time() - st.started_at, 1)
    await _push_event_with_log(run, {
        "event": "autochain_complete",
        "run_id": run_id,
        "total": st.total,
        "researched": st.research_done,
        "emails_generated": st.emails_done,
        "batches_queued": st.batches_queued,
        "errors": st.errors[:10],
        "elapsed_sec": elapsed,
        "stopped": st.stopped,
    }, f"Autochain complete: {st.research_done}/{st.total} researched, {st.emails_done} email sets generated, {st.batches_queued} batches queued in {elapsed}s")
    logger.info(
        "Autochain %s complete: %d/%d research, %d emails, %d batches in %.1fs",
        run_id, st.research_done, st.total, st.emails_done, st.batches_queued, elapsed,
    )

    asyncio.create_task(_cleanup_state_later(run_id, 600))


async def _cleanup_state_later(run_id: str, delay_sec: int) -> None:
    try:
        await asyncio.sleep(delay_sec)
    except asyncio.CancelledError:
        return
    _STATE.pop(run_id, None)
