"""Pipeline endpoints — run, stream, status, results, history."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone

logger = logging.getLogger(__name__)

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from backend.accounts.auth import get_current_user
from backend.accounts.db import get_db as get_accounts_db

from backend.api.schemas import (
    PipelineRunRequest, RunPipelineResponse, PipelineRunSummary, PipelineRunResult,
    TrendResponse, LeadResponse, PersonResponse,
)
from backend.api.leads import _lead_to_response
from sqlalchemy.orm import joinedload

from backend.database import get_session, PipelineRun as PipelineRunModel, Trend, Lead, LeadContact
from sqlalchemy import text as _sa_text
from backend.pipeline.runner import run_manager, execute_pipeline

router = APIRouter()

# Public router — mounted without global auth (marketing hero globe only).
globe_public_router = APIRouter()


@router.get("/runs/{run_id}/cost")
async def get_run_cost(run_id: str, user: dict = Depends(get_current_user)):
    """Return per-source / per-company cost breakdown for one pipeline run.

    Reads from the cost_log table populated by backend.cost.meter.record().
    """
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, user)
    finally:
        session.close()
    from backend.cost.meter import summarize_run
    return summarize_run(run_id)


def _normalize_mode(config_json: str | None) -> str:
    """Extract mode from config_json, normalizing legacy 'report_driven' to 'product_first'."""
    if not config_json:
        return ""
    try:
        return json.loads(config_json).get("mode", "").replace("report_driven", "product_first")
    except (json.JSONDecodeError, AttributeError):
        return ""


def _generate_run_name(config_json: str | None) -> str:
    """Generate a human-readable run name from config."""
    if not config_json:
        return "Pipeline Run"
    try:
        config = json.loads(config_json)
    except (json.JSONDecodeError, AttributeError):
        return "Pipeline Run"

    mode = config.get("mode", "industry_first")
    mode_labels = {
        "industry_first": "Industry Scan",
        "company_first": "Company Intel",
        "product_first": "Product Match",
    }
    label = mode_labels.get(mode, "Pipeline Run")

    # Add context from config
    companies = config.get("companies", [])
    if companies:
        names = ", ".join(companies[:3])
        if len(companies) > 3:
            names += f" +{len(companies) - 3}"
        return f"{label}: {names}"

    industry = config.get("industry", "")
    if industry:
        return f"{label}: {industry[:50]}"

    return label


@router.post("/extract-pdf")
async def extract_pdf(file: UploadFile = File(...), _user: dict = Depends(get_current_user)):
    """Extract text only — kept for backward compatibility. Prefer /extract-catalog."""
    import tempfile, os
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    try:
        content = await file.read()
        tmp.write(content)
        tmp.close()

        from backend.product.catalog import extract_text_from_pdf
        text = extract_text_from_pdf(tmp.name)
        return {"text": text, "chars": len(text)}
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        raise HTTPException(500, f"PDF extraction failed: {e}")
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@router.post("/extract-catalog")
async def extract_catalog(
    file: UploadFile = File(...),
    company_name: str = "",
    _user: dict = Depends(get_current_user),
):
    """Single-shot: PDF → text (pdfplumber) → structured catalog (gpt-4o-mini). No DB save.

    Cost per call (gpt-4o-mini, 2025 pricing):
      Input:  ~350 tokens (prompt) + ~3,000 tokens (text chunk, max 12k chars)  = ~3,350 tokens × $0.15/1M = ~$0.0005
      Output: ~100-150 tokens per product × N products                           = ~1,500 tokens × $0.60/1M = ~$0.0009
      Total:  ~$0.0014 per PDF (<0.15 cents). Multi-chunk PDFs multiply per chunk.

    Latency breakdown (observed ~38s for 12-product PDF):
      pdfplumber extraction : ~1–2s
      gpt-4o-mini API call  : ~35–37s (dominated by output token generation)

    Replaces the old two-step: extract-pdf → upload-catalog-file (2 round trips, saved to DB early).
    """
    import tempfile, os, time
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(400, "Only PDF files are supported")

    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".pdf")
    try:
        content = await file.read()
        tmp.write(content)
        tmp.close()

        t0 = time.time()
        import asyncio
        from backend.product.catalog import extract_text_from_pdf, extract_product_catalog
        # Both are sync — run in thread pool so event loop stays free
        text = await asyncio.to_thread(extract_text_from_pdf, tmp.name)
        catalog = await asyncio.to_thread(extract_product_catalog, text, company_name)
        elapsed = int((time.time() - t0) * 1000)

        products = catalog.get("products", [])
        if not products:
            raise HTTPException(422, "No products found in the PDF — try adding them manually.")

        return {
            "products": products,
            "company_overview": catalog.get("company_overview", ""),
            "num_products": len(products),
            "extraction_time_ms": elapsed,
        }
    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        logger.error("Catalog extraction failed: %s", e)
        raise HTTPException(500, f"PDF extraction failed: {e}")
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


@router.post("/run", response_model=RunPipelineResponse)
async def start_pipeline(
    req: PipelineRunRequest,
    bg: BackgroundTasks,
    user: dict = Depends(get_current_user),
):
    run_id = uuid.uuid4().hex
    mode = req.mode or "industry_first"

    # Hard-reject runs that would bypass the per-industry caps. Symptom: profile
    # said SaaS:3 + Fintech:2 (cap=5) but pipeline discovered 189 because no
    # profile_id reached the backend → niche-discovery skipped → generic
    # trend-based path ran uncapped. Refuse instead of silently overshooting.
    if mode in ("industry_first", "product_first") and not req.mock_mode:
        has_profile_id = bool((req.profile_id or "").strip())
        has_industry_override = bool((req.industry or "").strip())
        has_inline_profile = bool(req.user_profile and (
            (req.user_profile.get("target_industries") or [])
            or (req.user_profile.get("account_list") or [])
        ))
        if not (has_profile_id or has_industry_override or has_inline_profile):
            # Fallback: try to auto-pick the user's only profile if exactly one exists.
            from backend.database import UserProfile
            _s = get_session()
            try:
                rows = _s.query(UserProfile).filter(UserProfile.auth_user_id == user["user_id"]).all()
            finally:
                _s.close()
            if len(rows) == 1:
                req.profile_id = rows[0].profile_id
            elif len(rows) == 0:
                raise HTTPException(400, "No profile configured. Set up your profile before running the pipeline.")
            else:
                raise HTTPException(
                    400,
                    "Pipeline requires a profile_id (you have multiple profiles). "
                    "Pick one in settings or pass profile_id explicitly.",
                )
        # If a profile_id was provided, verify it belongs to the caller — otherwise
        # silently ignored backend-side and the cap path skips.
        elif has_profile_id:
            from backend.database import UserProfile
            _s = get_session()
            try:
                up = _s.get(UserProfile, req.profile_id.strip())
                if not up or up.auth_user_id != user["user_id"]:
                    raise HTTPException(404, "Profile not found")
            finally:
                _s.close()

    # Create DB record
    session = get_session()
    try:
        # Enforce per-user concurrent run limit
        active_count = session.execute(
            _sa_text(
                "SELECT COUNT(*) FROM pipeline_runs "
                "WHERE status = 'running' AND config_json::json->>'user_id' = :uid"
            ),
            {"uid": user["user_id"]},
        ).scalar() or 0
        if not req.mock_mode and active_count >= 3:
            raise HTTPException(429, "You already have 3 active pipeline runs. Wait for one to finish before starting another.")

        db_run = PipelineRunModel(
            id=run_id,
            status="running",
            config_json=json.dumps({
                "hours": req.hours or 120,
                "country": req.country or "",
                "mode": req.mode or "industry_first",
                "companies": req.companies or [],
                "report_text": (req.report_text or "")[:500],
                "profile_id": req.profile_id or "",
                "user_id": user["user_id"],
            }),
        )
        session.add(db_run)
        session.commit()
    finally:
        session.close()

    # Create in-memory run
    run = run_manager.create_run(run_id)
    hours = req.hours or 120

    # If user specified a target industry, inject it into user_profile_override
    profile_override = req.user_profile or {}
    if req.industry:
        # Split comma-separated industries and convert to target_industries format
        industries = [i.strip() for i in req.industry.split(",") if i.strip()]
        profile_override["target_industries"] = [
            {"display_name": ind, "name": ind} for ind in industries
        ]

    # Inject target_size if user picked a size filter (startup/sme/mid/large)
    target_size = (req.target_size or "any").lower().strip()
    if target_size and target_size != "any":
        profile_override["target_size"] = target_size

    # Launch background pipeline
    bg.add_task(
        execute_pipeline, run, hours, req.mock_mode,
        mode,
        input_companies=req.companies,
        report_text=req.report_text or "",
        profile_id=req.profile_id or "",
        user_profile_override=profile_override if profile_override else None,
        user_id=user["user_id"],
    )

    mode_messages = {
        "industry_first": f"Pipeline started (collecting {hours}h of news)",
        "company_first": f"Pipeline started (enriching {len(req.companies)} companies)",
        "product_first": "Pipeline started (analyzing product for target industries)",
    }
    return RunPipelineResponse(
        run_id=run_id,
        status="started",
        message=mode_messages.get(mode, "Pipeline started"),
    )


@router.get("/stream/{run_id}")
async def stream_pipeline(run_id: str, _user: dict = Depends(get_current_user)):
    """SSE stream for a pipeline run.

    On connect we replay the tail of the event log first so a client that
    reloaded mid-run doesn't miss context, then we switch to live events
    pulled off the in-memory queue. If the run is already finished by the
    time we're called, replay is still served — that's the full history.
    """
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, _user)
    finally:
        session.close()

    run = run_manager.get_run(run_id)
    if not run:
        raise HTTPException(404, f"Run {run_id} not found")

    # Snapshot the current log so we don't race the producer while draining.
    # Any live events pushed during replay will show up again on the queue,
    # but clients dedupe on their end by (event, run_id, seq) where needed.
    replay_snapshot = list(run.event_log)
    # Structural events (industry_scan_start/found) are stored separately so
    # they survive ring-buffer eviction. Prepend them to the replay so the
    # canvas always receives industry structure even after a browser reload.
    structural_snapshot = list(getattr(run, "structural_events", []))

    async def event_generator():
        # Replay structural events first (canvas skeleton)
        seen_structural = set()
        for event in structural_snapshot:
            key = (event.get("event"), event.get("industry"), event.get("index"))
            if key not in seen_structural:
                seen_structural.add(key)
                yield {"data": json.dumps({**event, "_replay": True})}
        # Replay historical ring-buffer events
        for event in replay_snapshot:
            yield {"data": json.dumps({**event, "_replay": True})}

        # If the run is already terminal and autochain isn't running, close.
        from backend.pipeline.autochain import get_state as _autochain_state
        if run.status in ("completed", "failed", "cancelled") and _autochain_state(run_id) is None:
            return

        while True:
            try:
                event = await asyncio.wait_for(run.event_queue.get(), timeout=30.0)
                yield {"data": json.dumps(event)}

                # Pipeline-level terminal events no longer close the stream —
                # autochain events may still be arriving. Close only when
                # autochain has reported complete/degraded or the run was cancelled.
                if event.get("event") in (
                    "autochain_complete", "autochain_degraded",
                    "autochain_skipped", "cancelled", "error",
                ):
                    break
            except asyncio.TimeoutError:
                # Send heartbeat
                yield {"data": json.dumps({"event": "heartbeat"})}
                # Only close on heartbeat if nothing is ticking anymore
                autochain_live = _autochain_state(run_id) is not None
                if run.status in ("completed", "failed", "cancelled") and not autochain_live:
                    break

    return EventSourceResponse(event_generator())


@router.get("/status/{run_id}", response_model=PipelineRunSummary)
def get_status(run_id: str, _user: dict = Depends(get_current_user)):
    # Check in-memory first
    run = run_manager.get_run(run_id)
    if run:
        elapsed = (datetime.now(timezone.utc) - run.started_at).total_seconds()
        s = get_session()
        try:
            db_r = s.get(PipelineRunModel, run_id)
            if db_r:
                _assert_run_owner(db_r, _user)
            mode = _normalize_mode(db_r.config_json if db_r else None)
        finally:
            s.close()
        return PipelineRunSummary(
            run_id=run_id,
            status=run.status,
            current_step=run.current_step,
            progress_pct=run.progress_pct,
            trends_detected=run.trends_count,
            companies_found=run.companies_count,
            leads_generated=run.leads_count,
            errors=run.errors[:5],
            started_at=run.started_at.isoformat(),
            elapsed_seconds=round(elapsed, 1),
            mode=mode,
        )

    # Fallback to DB
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, _user)
        return PipelineRunSummary(
            run_id=run_id,
            status=db_run.status or "unknown",
            current_step=db_run.current_step or "",
            progress_pct=db_run.progress_pct or 0,
            trends_detected=db_run.trends_detected or 0,
            companies_found=db_run.companies_found or 0,
            leads_generated=db_run.leads_generated or 0,
            errors=json.loads(db_run.errors or "[]"),
            started_at=db_run.started_at.isoformat() if db_run.started_at else "",
            elapsed_seconds=db_run.run_time_seconds or 0.0,
            mode=_normalize_mode(db_run.config_json),
        )
    finally:
        session.close()


@router.get("/result/{run_id}", response_model=PipelineRunResult)
def get_result(run_id: str, _user: dict = Depends(get_current_user)):
    # Always verify ownership via DB before returning any data.
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, _user)

        # Check in-memory first for recent results
        run = run_manager.get_run(run_id)
        if run and run.result:
            return PipelineRunResult(
                run_id=run_id,
                status=run.status,
                trends_detected=run.trends_count,
                companies_found=run.companies_count,
                leads_generated=run.leads_count,
                run_time_seconds=round((datetime.now(timezone.utc) - run.started_at).total_seconds(), 1),
                errors=run.errors[:5],
                trends=[TrendResponse(**t) for t in run.result.get("trends", [])],
                leads=[LeadResponse(**_clean_lead(l)) for l in run.result.get("leads", [])],
            )

        trend_models = session.query(Trend).filter(Trend.run_id == run_id).all()
        lead_models = (session.query(Lead)
                      .options(joinedload(Lead.contacts))
                      .filter(Lead.run_id == run_id)
                      .order_by(Lead.confidence.desc())
                      .all())

        trends = [_trend_to_response(t) for t in trend_models]
        leads = [_lead_to_response(l, session) for l in lead_models]

        return PipelineRunResult(
            run_id=run_id,
            status=db_run.status or "completed",
            trends_detected=db_run.trends_detected or 0,
            companies_found=db_run.companies_found or 0,
            leads_generated=db_run.leads_generated or 0,
            run_time_seconds=db_run.run_time_seconds or 0.0,
            errors=json.loads(db_run.errors or "[]"),
            trends=trends,
            leads=leads,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Error loading pipeline run %s", run_id)
        raise HTTPException(500, f"Error loading run: {type(exc).__name__}")
    finally:
        session.close()


@router.get("/runs")
def list_runs(limit: int = 20, _user: dict = Depends(get_current_user)):
    """List runs owned by the calling user — scoped via config_json.user_id."""
    uid = _user.get("user_id", "")
    summaries: list[dict] = []

    def _is_owned_cfg(cfg_json: str | None) -> bool:
        try:
            return json.loads(cfg_json or "{}").get("user_id") == uid
        except Exception:
            return False

    # In-memory runs — only include those owned by caller (batch-fetch DB rows for mode/name)
    mem_runs = run_manager.get_all_runs()
    session_tmp = get_session()
    try:
        mem_ids = [r.run_id for r in mem_runs]
        db_runs_map: dict[str, PipelineRunModel] = {}
        if mem_ids:
            db_rows = session_tmp.query(PipelineRunModel).filter(
                PipelineRunModel.id.in_(mem_ids)
            ).all()
            db_runs_map = {r.id: r for r in db_rows}

        for run in mem_runs:
            db_run = db_runs_map.get(run.run_id)
            if not db_run or not _is_owned_cfg(db_run.config_json):
                continue
            elapsed = (datetime.now(timezone.utc) - run.started_at).total_seconds()
            mode = _normalize_mode(db_run.config_json)
            summaries.append(PipelineRunSummary(
                run_id=run.run_id,
                status=run.status,
                current_step=run.current_step,
                progress_pct=run.progress_pct,
                trends_detected=run.trends_count,
                companies_found=run.companies_count,
                leads_generated=run.leads_count,
                errors=run.errors[:5],
                started_at=run.started_at.isoformat(),
                elapsed_seconds=round(elapsed, 1),
                mode=mode,
                run_name=_generate_run_name(db_run.config_json),
            ).model_dump())
    finally:
        session_tmp.close()

    # DB runs not already in memory — scoped via JSON user_id filter
    memory_ids = {r.run_id for r in run_manager.get_all_runs()}
    session = get_session()
    try:
        db_runs = (session.query(PipelineRunModel)
                  .filter(_sa_text("config_json::json->>'user_id' = :uid").bindparams(uid=uid))
                  .order_by(PipelineRunModel.started_at.desc())
                  .limit(limit)
                  .all())
        for db_run in db_runs:
            if db_run.id in memory_ids:
                continue
            # A run in DB but not in memory was interrupted by server restart — fix it
            db_status = db_run.status or "unknown"
            if db_status == "running":
                db_status = "failed"
                db_run.status = "failed"
                if not db_run.errors:
                    db_run.errors = '["Interrupted: server restarted"]'
                try:
                    session.commit()
                except Exception:
                    session.rollback()
            summaries.append(PipelineRunSummary(
                run_id=db_run.id,
                status=db_status,
                current_step=db_run.current_step or "",
                progress_pct=db_run.progress_pct or 0,
                trends_detected=db_run.trends_detected or 0,
                companies_found=db_run.companies_found or 0,
                leads_generated=db_run.leads_generated or 0,
                errors=json.loads(db_run.errors or "[]"),
                started_at=db_run.started_at.isoformat() if db_run.started_at else "",
                elapsed_seconds=db_run.run_time_seconds or 0.0,
                mode=_normalize_mode(db_run.config_json),
                run_name=_generate_run_name(db_run.config_json),
            ).model_dump())
    finally:
        session.close()

    # Sort by started_at descending
    summaries.sort(key=lambda s: s.get("started_at", ""), reverse=True)
    return summaries[:limit]


@router.get("/trends/search")
def search_trend_by_title(title: str, _user: dict = Depends(get_current_user)):
    """Get a single trend by exact or fuzzy title match — used by lead detail Brief tab."""
    session = get_session()
    try:
        # Try exact match first
        t = session.query(Trend).filter(Trend.title == title).order_by(Trend.id.desc()).first()
        if not t:
            # Fuzzy: LIKE match
            t = session.query(Trend).filter(Trend.title.like(f"%{title[:40]}%")).order_by(Trend.id.desc()).first()
        if not t:
            raise HTTPException(404, "Trend not found")
        return _trend_to_response(t)
    finally:
        session.close()


def _globe_signals_payload() -> dict:
    """
    Compact signal feed for the hero globe (real DB data from latest run).

    Returns the top 7 cities (by lead count × confidence) from the latest
    completed pipeline run, each enriched with just the trend fields the
    globe needs.  Only city names, trend titles, severity, industries and
    source attribution are exposed — no raw company or contact data.
    """
    session = get_session()
    try:
        latest_run = (
            session.query(PipelineRunModel)
            .filter(PipelineRunModel.status == "completed")
            .order_by(PipelineRunModel.started_at.desc())
            .first()
        )
        if not latest_run:
            return {"run_id": None, "signals": []}

        rows = (
            session.query(
                Lead.company_city, Lead.company_name, Lead.company_domain,
                Lead.trend_title, Lead.confidence,
            )
            .filter(Lead.run_id == latest_run.id)
            .filter(Lead.company_city.isnot(None))
            .filter(Lead.company_city != "")
            .all()
        )

        city: dict[str, dict] = {}
        for company_city, company_name, company_domain, trend_title, confidence in rows:
            c = (company_city or "").strip()
            if not c:
                continue
            conf = confidence or 0
            if c not in city:
                city[c] = {
                    "count": 1, "trend_title": trend_title or "",
                    "max_conf": conf, "companies": [],
                }
            else:
                city[c]["count"] += 1
                if conf > city[c]["max_conf"]:
                    city[c]["max_conf"] = conf
                    city[c]["trend_title"] = trend_title or city[c]["trend_title"]
            name = (company_name or "").strip()
            domain = (company_domain or "").strip()
            if name and len(city[c]["companies"]) < 4:
                city[c]["companies"].append({"name": name, "domain": domain})

        # Top 25 by count × max_confidence
        top = sorted(city.items(), key=lambda x: x[1]["count"] * x[1]["max_conf"], reverse=True)[:25]
        run_started_at = latest_run.started_at.isoformat() if latest_run.started_at else None
        if not top:
            return {"run_id": latest_run.id, "run_started_at": run_started_at, "signals": []}

        # Fetch ALL trends for this run so we can match them to cities.
        # Lead.trend_title is often a generic category (e.g. "Industry Focus: Pharma")
        # that does NOT match Trend.title (e.g. "AI Integration in Pharma R&D").
        # Strategy: exact title match first, then keyword/industry match, then best-effort.
        all_trends = session.query(Trend).filter(Trend.run_id == latest_run.id).all()

        # Build exact-match map (normalised)
        trend_exact: dict[str, Trend] = {}
        for t in all_trends:
            if t.title:
                trend_exact[t.title.strip().lower()] = t

        def _find_trend(lead_title: str) -> Trend | None:
            """Match a Lead.trend_title to the best Trend for enrichment."""
            key = lead_title.strip().lower()

            # 1) Exact match
            if key in trend_exact:
                return trend_exact[key]

            # 2) Keyword overlap: extract keywords from the lead title and
            #    score each trend by how many words overlap with its title.
            stop = {"the","a","an","in","of","on","and","for","to","is","by","at","as","or","&"}
            words = {w for w in key.split() if w not in stop and len(w) > 2}
            if words:
                best_t, best_score = None, 0
                for t in all_trends:
                    t_words = {w.lower() for w in (t.title or "").split() if len(w) > 2}
                    score = len(words & t_words)
                    if score > best_score:
                        best_score = score
                        best_t = t
                if best_t and best_score > 0:
                    return best_t

            # 3) Fallback: return the highest-severity trend
            if all_trends:
                sev_order = {"high": 3, "medium": 2, "low": 1, "negligible": 0}
                return max(all_trends, key=lambda t: sev_order.get(t.severity or "medium", 2))

            return None

        used_trends: set[int] = set()
        signals = []
        for city_name, info in top:
            raw_title = (info["trend_title"] or "").strip()
            t = _find_trend(raw_title)

            # Avoid showing the same trend headline for every city
            if t and t.id in used_trends:
                alt = next(
                    (tr for tr in all_trends if tr.id not in used_trends),
                    t,
                )
                if alt:
                    t = alt
            if t:
                used_trends.add(t.id)

            trend_title = (t.title or "").strip() if t else raw_title
            headline = trend_title or "Market intelligence"

            try:
                industries: list = json.loads(t.industries or "[]") if t else []
            except Exception:
                industries = []
            try:
                source_links: list = json.loads(t.source_links or "[]") if t else []
            except Exception:
                source_links = []

            signals.append({
                "city":         city_name,
                "count":        info["count"],
                "companies":    info.get("companies", []),
                "trend_title":  trend_title,
                "headline":     headline,
                "severity":     (t.severity or "medium") if t else "medium",
                "articles":     t.article_count if t else 0,
                "industries":   industries,
                "source_links": source_links,
                "status":       "researched",
            })

        return {"run_id": latest_run.id, "run_started_at": run_started_at, "signals": signals}
    finally:
        session.close()


@globe_public_router.get("/globe-signals")
def get_globe_signals_public():
    """Public endpoint for landing-page globe — same aggregates as authenticated call."""
    return _globe_signals_payload()


@globe_public_router.get("/public-trends")
def get_public_trends(limit: int = 25):
    """Public endpoint — latest completed run's trends for the marketing site.

    Returns up to `limit` trends (capped at 50) sorted by article_count desc.
    Only non-sensitive fields — no affected_companies, no citations.
    """
    limit = max(1, min(int(limit or 25), 50))
    session = get_session()
    try:
        latest_run = (
            session.query(PipelineRunModel)
            .filter(PipelineRunModel.status == "completed")
            .order_by(PipelineRunModel.started_at.desc())
            .first()
        )
        if not latest_run:
            return {"run_id": None, "trends": []}

        rows = (
            session.query(Trend)
            .filter(Trend.run_id == latest_run.id)
            .order_by(Trend.article_count.desc(), Trend.id.desc())
            .limit(limit)
            .all()
        )

        def _j(s, fb):
            try:
                return json.loads(s) if s else fb
            except Exception:
                return fb

        trends = [{
            "id": t.id,
            "title": t.title or "",
            "summary": (t.summary or "")[:280],
            "severity": t.severity or "medium",
            "industries": _j(t.industries, []),
            "keywords": _j(t.keywords, [])[:6],
            "articles": t.article_count or 0,
            "source_links": _j(t.source_links, [])[:5],
            "created_at": t.created_at.isoformat() if t.created_at else None,
        } for t in rows]

        return {
            "run_id": latest_run.id,
            "run_started_at": latest_run.started_at.isoformat() if latest_run.started_at else None,
            "trends": trends,
        }
    finally:
        session.close()


@globe_public_router.get("/public-latest-run")
def get_public_latest_run():
    """Public snapshot of the most recent pipeline run — powers the hero live panel.

    Returns sanitized run state + aggregate counters. No company, contact, or
    email content is exposed. Prefers an in-memory running run so the hero
    shows true live progress; falls back to latest completed DB row.
    """
    # Prefer a live in-memory run (shows real-time progress)
    live_run = None
    try:
        runs_map = getattr(run_manager, "_runs", {}) or {}
        running = [r for r in runs_map.values() if getattr(r, "status", None) == "running"]
        if running:
            running.sort(key=lambda r: getattr(r, "started_at", datetime.min), reverse=True)
            live_run = running[0]
    except Exception:
        live_run = None

    if live_run is not None:
        try:
            elapsed = (datetime.now(timezone.utc) - live_run.started_at).total_seconds()
        except Exception:
            elapsed = 0.0

        # Tail the event log (sanitized — only event name + optional short message)
        log_tail: list[dict] = []
        try:
            raw = list(getattr(live_run, "event_log", []) or [])[-8:]
            for ev in raw:
                if not isinstance(ev, dict):
                    continue
                log_tail.append({
                    "event": str(ev.get("event", ""))[:60],
                    "message": str(ev.get("message", ""))[:120],
                    "ts": ev.get("ts") or ev.get("timestamp"),
                })
        except Exception:
            log_tail = []

        return {
            "run_id": live_run.run_id,
            "status": "running",
            "current_step": getattr(live_run, "current_step", "") or "",
            "progress_pct": int(getattr(live_run, "progress_pct", 0) or 0),
            "elapsed_seconds": round(elapsed, 1),
            "trends_detected": int(getattr(live_run, "trends_count", 0) or 0),
            "companies_found": int(getattr(live_run, "companies_count", 0) or 0),
            "leads_generated": int(getattr(live_run, "leads_count", 0) or 0),
            "log_tail": log_tail,
            "is_live": True,
        }

    # Fallback: latest completed run from DB
    session = get_session()
    try:
        db_run = (
            session.query(PipelineRunModel)
            .order_by(PipelineRunModel.started_at.desc())
            .first()
        )
        if not db_run:
            return {
                "run_id": None, "status": "idle", "current_step": "", "progress_pct": 0,
                "elapsed_seconds": 0.0, "trends_detected": 0, "companies_found": 0,
                "leads_generated": 0, "log_tail": [], "is_live": False,
            }
        return {
            "run_id": db_run.id,
            "status": db_run.status or "completed",
            "current_step": db_run.current_step or "",
            "progress_pct": int(db_run.progress_pct or 0),
            "elapsed_seconds": float(db_run.run_time_seconds or 0.0),
            "trends_detected": int(db_run.trends_detected or 0),
            "companies_found": int(db_run.companies_found or 0),
            "leads_generated": int(db_run.leads_generated or 0),
            "log_tail": [],
            "is_live": False,
        }
    finally:
        session.close()


@router.post("/cancel")
async def cancel_pipeline(_user: dict = Depends(get_current_user)):
    """Cancel all active runs belonging to the calling user."""
    session = get_session()
    try:
        # Find run IDs owned by this user that are currently running
        rows = session.execute(
            _sa_text(
                "SELECT id FROM pipeline_runs "
                "WHERE status = 'running' AND config_json::json->>'user_id' = :uid"
            ),
            {"uid": _user["user_id"]},
        ).fetchall()
        owned_run_ids = {r[0] for r in rows}
    finally:
        session.close()

    cancelled = run_manager.cancel_runs_for_user(owned_run_ids)
    return {"cancelled": cancelled, "message": f"Cancelled {cancelled} active runs"}


def _assert_run_owner(db_run: PipelineRunModel, user: dict) -> None:
    """Raise 404 if the authenticated caller doesn't own this run.

    Ownership lives in config_json.user_id (written at start_pipeline).
    Runs without a user_id are treated as unowned — denied to everyone.
    Uses 404 (not 403) so cross-tenant probes can't confirm run existence.
    """
    try:
        cfg = json.loads(db_run.config_json or "{}")
    except Exception:
        cfg = {}
    owner = cfg.get("user_id")
    if not owner or owner != user.get("user_id"):
        raise HTTPException(404, f"Run {db_run.id} not found")


@router.post("/{run_id}/stop")
async def stop_single_run(run_id: str, user: dict = Depends(get_current_user)):
    """Cancel a single pipeline run (and its autochain fan-out if active).

    Verifies the run belongs to the caller before signalling — so one user
    can't halt another user's run by guessing an id. Persists the cancelled
    status to the DB so a refresh after stopping shows the right state.
    """
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, user)
        was_running = db_run.status == "running"
        signalled = run_manager.cancel_run(run_id)
        if was_running:
            db_run.status = "cancelled"
            if not db_run.errors:
                db_run.errors = '["Cancelled by user"]'
            session.commit()
        return {
            "run_id": run_id,
            "signalled": signalled,
            "status": db_run.status,
        }
    finally:
        session.close()


@router.get("/{run_id}/full-state")
def get_full_state(run_id: str, user: dict = Depends(get_current_user)):
    """Aggregate everything the UI needs to re-synthesize a run's state.

    Designed for the browser-reload case: the client opens this endpoint,
    gets the full picture (pipeline progress + autochain stats + per-
    company research/emails/batch status), and THEN re-subscribes to the
    SSE stream which replays the event log. This combo means a user can
    reload at any point without losing their place.

    All reads are owner-scoped: SavedCompany + DesktopEmailBatch rows are
    filtered by the caller so a user can't peek at another user's run.
    """
    run = run_manager.get_run(run_id)
    session = get_session()
    try:
        db_run = session.get(PipelineRunModel, run_id)
        if not db_run:
            raise HTTPException(404, f"Run {run_id} not found")
        _assert_run_owner(db_run, user)

        # Pipeline snapshot — prefer live in-memory state, fall back to DB
        if run:
            pipeline = {
                "run_id": run.run_id,
                "status": run.status,
                "current_step": run.current_step,
                "progress_pct": run.progress_pct,
                "trends": run.trends_count,
                "companies": run.companies_count,
                "leads": run.leads_count,
                "errors": run.errors[:10],
                "started_at": run.started_at.isoformat(),
                "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            }
            # Tail of the event log — enough to redraw the terminal panel.
            # Prepend structural events so canvas can rebuild industry nodes on resume.
            structural = list(getattr(run, "structural_events", []))
            log_tail = structural + run.event_log[-200:]
        else:
            pipeline = {
                "run_id": db_run.id,
                "status": db_run.status or "unknown",
                "current_step": db_run.current_step or "",
                "progress_pct": db_run.progress_pct or 0,
                "trends": db_run.trends_detected or 0,
                "companies": db_run.companies_found or 0,
                "leads": db_run.leads_generated or 0,
                "errors": json.loads(db_run.errors or "[]"),
                "started_at": db_run.started_at.isoformat() if db_run.started_at else None,
                "completed_at": db_run.completed_at.isoformat() if db_run.completed_at else None,
            }
            log_tail = []

        # Autochain stats — live counters when available, else derive from DB
        from backend.pipeline.autochain import get_state as _autochain_state
        ac_state = _autochain_state(run_id)
        if ac_state:
            autochain = {
                "active": True,
                "total": ac_state.total,
                "researched": ac_state.research_done,
                "emails_generated": ac_state.emails_done,
                "batches_queued": ac_state.batches_queued,
                "stopped": ac_state.stopped,
                "trip_count": ac_state.trip_count,
                "errors": ac_state.errors[:10],
            }
        else:
            autochain = {"active": False}

        # Per-company status — join Lead + SavedCompany + DesktopEmailBatch
        # Read the lead/company list for this run:
        lead_rows = (
            session.query(Lead.company_name, Lead.trend_title)
            .filter(Lead.run_id == run_id)
            .all()
        )
        companies: dict[str, dict] = {}
        for name, trend_title in lead_rows:
            n = (name or "").strip()
            if not n or n in companies:
                continue
            companies[n] = {
                "company_name": n,
                "target_industry": (trend_title or "").strip(),
                "research_status": "pending",
                "emails_status": "pending",
                "batch_status": "pending",
                "email_count": 0,
                "batch_id": None,
            }

        if companies:
            import hashlib as _h
            from backend.database import SavedCompany as _SC
            name_to_id = {
                n: _h.md5(n.lower().encode()).hexdigest()[:16]
                for n in companies.keys()
            }
            saved_rows = (
                session.query(_SC)
                .filter(_SC.id.in_(list(name_to_id.values())))
                .all()
            )
            saved_by_id = {r.id: r for r in saved_rows}
            for name, cid in name_to_id.items():
                row = saved_by_id.get(cid)
                if row and row.deep_research_json:
                    companies[name]["research_status"] = "done"
                if row and row.generated_emails_json:
                    companies[name]["emails_status"] = "done"
                    try:
                        emails_obj = json.loads(row.generated_emails_json)
                        companies[name]["email_count"] = len(emails_obj.get("emails") or [])
                    except (TypeError, json.JSONDecodeError):
                        pass

            # Desktop batches (owner-scoped)
            from backend.accounts.db import get_db as _get_accounts_db
            from backend.accounts.models import DesktopEmailBatch as _DEB
            adb = next(_get_accounts_db())
            try:
                batch_rows = (
                    adb.query(_DEB)
                    .filter(
                        _DEB.user_id == user["user_id"],
                        _DEB.company_name.in_(list(companies.keys())),
                    )
                    .all()
                )
                # Pick the most recent batch per company
                latest: dict[str, _DEB] = {}
                for b in batch_rows:
                    prev = latest.get(b.company_name)
                    if prev is None or (b.created_at and prev.created_at and b.created_at > prev.created_at):
                        latest[b.company_name] = b
                for name, b in latest.items():
                    if name in companies:
                        companies[name]["batch_status"] = b.status
                        companies[name]["batch_id"] = str(b.id)
            finally:
                adb.close()

        return {
            "pipeline": pipeline,
            "autochain": autochain,
            "companies": list(companies.values()),
            "event_log_tail": log_tail,
        }
    finally:
        session.close()


@router.post("/reset-memory")
async def reset_memory(_user: dict = Depends(get_current_user)):
    """Clear in-memory run state for the calling user's runs only."""
    session = get_session()
    try:
        rows = session.execute(
            _sa_text(
                "SELECT id FROM pipeline_runs WHERE config_json::json->>'user_id' = :uid"
            ),
            {"uid": _user["user_id"]},
        ).fetchall()
        owned_run_ids = {r[0] for r in rows}
    finally:
        session.close()

    cleared = run_manager.clear_runs_for_user(owned_run_ids)
    return {"cleared": cleared, "message": f"Cleared {cleared} runs from memory"}


# ── Helpers ──

def _impact_names(items: list) -> list[str]:
    """Extract industry names from impact items (may be strings or {name, reasoning} dicts)."""
    out = []
    for item in items:
        if isinstance(item, dict):
            out.append(item.get("name", ""))
        else:
            out.append(str(item))
    return out


def _clean_lead(ld: dict) -> dict:
    """Remove internal keys not in the schema."""
    out = {k: v for k, v in ld.items() if not k.startswith("_")}
    # Convert _people to people with new fields
    people_data = ld.get("_people", [])
    people = []
    for p in people_data:
        person = {k: v for k, v in p.items() if not k.startswith("_")}
        # Map new contact fields
        person.setdefault("has_email", p.get("has_email", False))
        person.setdefault("apollo_id", p.get("apollo_id", ""))
        people.append(PersonResponse(**{k: v for k, v in person.items() if k in PersonResponse.model_fields}))
    out["people"] = people
    return out


def _trend_to_response(t: Trend) -> TrendResponse:
    # trend_score may be None (non-clustering modes)
    trend_score = t.trend_score if t.trend_score is not None and t.trend_score > 0 else None
    severity_source = "clustering" if trend_score is not None else "heuristic"

    return TrendResponse(
        id=str(t.id),
        title=t.title or "",
        summary=t.summary or "",
        severity=t.severity or "medium",
        severity_source=severity_source,
        trend_type=t.trend_type or "",
        industries=json.loads(t.industries or "[]"),
        keywords=json.loads(t.keywords or "[]"),
        trend_score=trend_score,
        trend_level=t.trend_level or "major",
        article_count=t.article_count or 0,
        event_5w1h=json.loads(t.event_5w1h or "{}"),
        causal_chain=json.loads(t.causal_chain or "[]"),
        buying_intent=json.loads(t.buying_intent or "{}"),
        affected_companies=json.loads(t.affected_companies or "[]"),
        actionable_insight=t.actionable_insight or "",
        article_snippets=json.loads(t.article_snippets or "[]"),
        source_links=json.loads(t.source_links or "[]"),
        direct_impact=_impact_names(json.loads(t.direct_impact or "[]")),
        indirect_impact=_impact_names(json.loads(t.indirect_impact or "[]")),
        midsize_pain_points=json.loads(t.midsize_pain_points or "[]"),
        target_roles=json.loads(t.target_roles or "[]"),
        pitch_angle=t.pitch_angle or "",
        evidence_citations=json.loads(t.evidence_citations or "[]"),
        who_needs_help=t.who_needs_help or "",
    )



# _lead_to_response imported from backend.api.leads
