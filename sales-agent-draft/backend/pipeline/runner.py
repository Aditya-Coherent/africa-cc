"""Pipeline RunManager — orchestrates the 7-step pipeline with SSE events."""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from backend.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class PipelineRun:
    run_id: str
    status: str = "running"           # running | completed | failed | cancelled
    current_step: str = "init"
    progress_pct: int = 0
    started_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None
    result: Optional[dict] = None
    errors: list[str] = field(default_factory=list)
    event_queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=3000))
    articles_count: int = 0
    trends_count: int = 0
    companies_count: int = 0
    leads_count: int = 0
    # Ring buffer of the most recent SSE events — lets a client that reconnects
    # after a browser reload replay the tail instead of starting from scratch.
    event_log: list[dict] = field(default_factory=list)
    # Structural events (industry_scan_start/found, company_enriching) that must
    # survive the 400-event ring buffer eviction so reconnecting clients can
    # rebuild the canvas. Always replayed first before the ring buffer tail.
    structural_events: list[dict] = field(default_factory=list)
    # Soft cancel flag read by the runner loop AND the autochain orchestrator.
    cancel_requested: bool = False


class RunManager:
    """In-memory singleton tracking active pipeline runs."""

    MAX_RUNS = 20

    def __init__(self):
        self._runs: dict[str, PipelineRun] = {}

    def create_run(self, run_id: str) -> PipelineRun:
        run = PipelineRun(run_id=run_id)
        self._runs[run_id] = run
        self._evict_old()
        return run

    def _evict_old(self) -> None:
        """Keep only the most recent MAX_RUNS entries."""
        if len(self._runs) <= self.MAX_RUNS:
            return
        sorted_ids = sorted(
            self._runs,
            key=lambda rid: self._runs[rid].started_at,
        )
        for rid in sorted_ids[: len(self._runs) - self.MAX_RUNS]:
            if self._runs[rid].status != "running":
                del self._runs[rid]

    def get_run(self, run_id: str) -> Optional[PipelineRun]:
        return self._runs.get(run_id)

    def get_all_runs(self) -> list[PipelineRun]:
        return list(self._runs.values())

    def cancel_all(self) -> int:
        cancelled = 0
        for run in self._runs.values():
            if run.status == "running":
                run.status = "cancelled"
                run.cancel_requested = True
                run.errors.append("Cancelled by user")
                cancelled += 1
        return cancelled

    def cancel_run(self, run_id: str) -> bool:
        """Request cancellation of a single run. Returns True if signalled.

        Sets a soft flag AND updates status so in-flight work (pipeline steps,
        autochain tasks) can check and halt cleanly at the next checkpoint.
        """
        run = self._runs.get(run_id)
        if not run or run.status != "running":
            return False
        run.cancel_requested = True
        run.status = "cancelled"
        run.errors.append("Cancelled by user")
        # Also signal the autochain orchestrator if one is running for this id
        try:
            from backend.pipeline.autochain import stop as _autochain_stop
            _autochain_stop(run_id)
        except Exception:
            pass
        return True

    def cancel_runs_for_user(self, run_ids: set[str]) -> int:
        """Cancel only the in-memory runs whose IDs are in the provided set."""
        cancelled = 0
        for run_id, run in list(self._runs.items()):
            if run_id not in run_ids:
                continue
            if run.status == "running":
                run.cancel_requested = True
                run.status = "cancelled"
                run.errors.append("Cancelled by user")
                try:
                    from backend.pipeline.autochain import stop as _autochain_stop
                    _autochain_stop(run_id)
                except Exception:
                    pass
                cancelled += 1
        return cancelled

    def clear_runs_for_user(self, run_ids: set[str]) -> int:
        """Remove from memory only runs whose IDs are in the provided set."""
        to_delete = [rid for rid in self._runs if rid in run_ids]
        for rid in to_delete:
            del self._runs[rid]
        return len(to_delete)

    def clear_all(self) -> int:
        count = len(self._runs)
        self._runs.clear()
        return count


# Global singleton
run_manager = RunManager()


def _build_steps(mode: str, has_target_industries: bool = False) -> list:
    """Build the step list for the given pipeline mode.

    When user specifies target industries, skip the full RSS→trend pipeline
    and go directly to niche company discovery + lead generation.
    """
    from backend.trends.collector import CollectorStep
    from backend.trends.scraper import ScraperStep
    from backend.trends.embedder import EmbedderStep
    from backend.trends.clusterer import ClustererStep
    from backend.trends.trend_discoverer import TrendDiscovererStep
    from backend.trends.impact_mapper import ImpactMapperStep
    from backend.enrichment.company_finder import CompanyFinderStep
    from backend.enrichment.company_enricher import CompanyEnrichmentStep
    from backend.synthesis.lead_generator import LeadGeneratorStep
    from backend.enrichment.product_first import ProductDiscoveryStep

    class CompanyIntelligenceStep:
        """Company First mode — enrich named companies with the unified enricher.

        Runs enrich_single_company sequentially per company with include_brief=False
        (cheap path, ~15s/company). The full deep-research brief is produced on-demand
        via the email-modal endpoint, not here. This lets the user submit 50 companies
        at once without blowing the budget.
        """
        name = "gathering_intelligence"
        progress_start = 0
        progress_end = 90

        def run(self, context: dict, on_progress) -> dict:
            from backend.enrichment.company_enricher import enrich_single_company
            from backend.synthesis.lead_generator import build_leads_from_enrichments
            from backend.enrichment.common import log
            from backend.cost.meter import cost_context

            companies = context.get("input_companies", [])
            if not companies:
                log(on_progress, "No companies specified")
                return {**context, "lead_dicts": [], "trend_dicts": [], "leads_count": 0}

            # Extract focus areas from report_text (comma-separated)
            focus_text = context.get("report_text", "")
            focus_areas = [f.strip() for f in focus_text.split(",") if f.strip()] if focus_text else []
            target_industry = focus_areas[0] if focus_areas else ""
            run_id = context["run_id"]

            log(on_progress, f"Enriching {len(companies)} companies (sequential, brief on-demand)...")

            enrichments: list[dict] = []
            for idx, name in enumerate(companies, start=1):
                log(on_progress, f"[{idx}/{len(companies)}] {name}")
                try:
                    # cost_context tags every Tavily/OpenAI/Apollo call inside
                    # this block with run_id + company_name automatically
                    with cost_context(run_id=run_id, company_name=name):
                        result = enrich_single_company(
                            company_name=name,
                            on_progress=on_progress,
                            target_industry=target_industry,
                            include_brief=False,  # cheap path; modal fetches brief on click
                        )
                    enrichments.append(result)
                except Exception as e:
                    logger.warning("Enrichment failed for %s: %s", name, e)
                    log(on_progress, f"  ! {name}: enrichment failed ({e})")

            lead_dicts, trend_dicts = build_leads_from_enrichments(
                enrichments=enrichments,
                companies=companies,
                focus_areas=focus_areas,
                user_profile=context.get("user_profile", {}),
                run_id=context["run_id"],
                profile_id=context.get("profile_id", ""),
                on_progress=on_progress,
            )

            return {
                **context,
                "lead_dicts": lead_dicts,
                "trend_dicts": trend_dicts,
                "leads_count": len(lead_dicts),
                "companies_count": len(companies),
                "num_trends": len(trend_dicts),
                "_skip_remaining_steps": True,
                "_step_summary": f"Analyzed {len(companies)} companies, {len(lead_dicts)} leads",
            }

    MODE_STEPS = {
        "industry_first": [
            CollectorStep, ScraperStep, EmbedderStep,
            ClustererStep, TrendDiscovererStep, ImpactMapperStep,
            CompanyFinderStep, CompanyEnrichmentStep, LeadGeneratorStep,
        ],
        "industry_targeted": [
            CompanyFinderStep, CompanyEnrichmentStep, LeadGeneratorStep,
        ],
        "company_first": [CompanyIntelligenceStep],
        "product_first": [ProductDiscoveryStep, CompanyFinderStep, CompanyEnrichmentStep, LeadGeneratorStep],
    }

    # Only use the niche shortcut when mode is explicitly "industry_targeted".
    # If the user chose "industry_first", run the full RSS pipeline regardless of
    # whether profile industries are set — profile industries guide filtering, not mode.
    if mode == "industry_targeted" and has_target_industries:
        classes = MODE_STEPS["industry_targeted"]
    else:
        classes = MODE_STEPS.get(mode, MODE_STEPS["industry_first"])
    return [cls() for cls in classes]


async def execute_pipeline(
    run: PipelineRun,
    hours: int = 120,
    mock_mode: bool = False,
    mode: str = "industry_first",
    input_companies: list[str] | None = None,
    report_text: str = "",
    profile_id: str = "",
    user_profile_override: dict | None = None,
    user_id: str = "",
):
    """Execute the pipeline as a background task.

    Step list varies by mode:
      industry_first — full 8-step article→trend→company→lead pipeline
      company_first  — enrich named companies → generate leads (2 steps)
      product_first  — LLM identifies target industries → find companies → leads (3 steps)
    """
    settings = get_settings()
    run_dir = Path(settings.data_dir) / run.run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    # Load user profile for email personalization
    from backend.database import get_session as _get_session, UserProfile
    profile_data: dict = {}
    _sess = _get_session()
    try:
        _profile = None
        if profile_id:
            _profile = _sess.query(UserProfile).filter(UserProfile.profile_id == profile_id).first()
            # Reject profiles belonging to other users — fall back to caller's own profile
            if _profile and user_id and _profile.auth_user_id != user_id:
                logger.warning("profile_id %s rejected: belongs to %s, not %s", profile_id, _profile.auth_user_id, user_id)
                _profile = None
        if not _profile and user_id:
            _profile = _sess.query(UserProfile).filter(UserProfile.auth_user_id == user_id).first()
        if _profile:
            raw = _profile.profile_json or "{}"
            profile_data = raw if isinstance(raw, dict) else json.loads(raw)
    finally:
        _sess.close()

    # Merge DB profile with any request-level override (override wins for each key)
    ov = user_profile_override or {}

    # In company_first mode: if no companies were provided in the request, fall back
    # to the profile's saved account_list so the user's saved targets are respected.
    effective_companies = list(input_companies or [])
    if not effective_companies and mode == "company_first":
        account_list = profile_data.get("account_list") or []
        for entry in account_list:
            name = entry if isinstance(entry, str) else entry.get("name", "")
            if name:
                effective_companies.append(name)
        if effective_companies:
            logger.info("company_first: seeded %d companies from profile account_list", len(effective_companies))

    # Resolve country from pipeline run config (country code) → profile → settings
    # The frontend sends country as an ISO code (e.g. "ZA") in config_json;
    # map it to a human name for use in queries and prompts.
    _CODE_TO_NAME = {
        "ZA": "South Africa", "NG": "Nigeria", "KE": "Kenya", "GH": "Ghana",
        "EG": "Egypt", "ET": "Ethiopia", "TZ": "Tanzania", "UG": "Uganda",
        "RW": "Rwanda", "ZW": "Zimbabwe", "ZM": "Zambia", "MZ": "Mozambique",
        "BW": "Botswana", "MU": "Mauritius", "MA": "Morocco", "TN": "Tunisia",
        "DZ": "Algeria", "SN": "Senegal", "CI": "Côte d'Ivoire", "CM": "Cameroon",
        "AO": "Angola", "CD": "DRC", "SD": "Sudan", "ML": "Mali", "LY": "Libya",
        "IN": "India", "US": "United States", "GB": "United Kingdom",
    }
    # Read country code from run config (set by frontend when starting the pipeline)
    _run_country_code = run.config_json_dict.get("country", "") if hasattr(run, "config_json_dict") else ""
    if not _run_country_code:
        try:
            import json as _json
            _rc = _json.loads(getattr(run, "config_json", "") or "{}") if not isinstance(getattr(run, "config_json", None), dict) else getattr(run, "config_json", {})
            _run_country_code = _rc.get("country", "")
        except Exception:
            _run_country_code = ""

    profile_region = (
        ov.get("region")
        or profile_data.get("region")
        or _CODE_TO_NAME.get(_run_country_code.upper(), "")
        or settings.country_name
        or "Africa"
    )
    # country_code: derive from known mappings or fall back to settings
    _COUNTRY_CODES = {
        # ── Top 25 African economies ──
        "Nigeria": "NG", "South Africa": "ZA", "Egypt": "EG",
        "Algeria": "DZ", "Ethiopia": "ET", "Morocco": "MA",
        "Kenya": "KE", "Angola": "AO", "Tanzania": "TZ",
        "Ghana": "GH", "Côte d'Ivoire": "CI", "Ivory Coast": "CI",
        "Cameroon": "CM", "DRC": "CD", "Democratic Republic of Congo": "CD",
        "Tunisia": "TN", "Senegal": "SN", "Libya": "LY",
        "Sudan": "SD", "Uganda": "UG", "Zimbabwe": "ZW",
        "Zambia": "ZM", "Mozambique": "MZ", "Rwanda": "RW",
        "Botswana": "BW", "Mali": "ML", "Mauritius": "MU",
        # ── Other markets ──
        "India": "IN", "United States": "US", "United Kingdom": "GB",
        "Africa": "ZA",  # fallback to ZA for pan-Africa Google News
    }
    profile_country_code = _COUNTRY_CODES.get(profile_region, settings.country or "US")

    # Set thread-local so all downstream functions pick up the right country
    # without needing context passed through every call stack
    from backend.config import set_run_country
    set_run_country(profile_region, profile_country_code)
    logger.info("Pipeline %s: country=%s (%s) from profile", run.run_id, profile_region, profile_country_code)

    context: dict = {
        "db_path": "",  # legacy — now using PostgreSQL via get_connection()
        "run_dir": str(run_dir),
        "hours": hours,
        "settings": settings,
        "run_id": run.run_id,
        "mode": mode,
        "input_companies": effective_companies,
        "report_text": report_text or "",
        "profile_id": profile_id or "",
        "user_profile": {
            "own_company": ov.get("company", ov.get("own_company", profile_data.get("own_company", ""))),
            "own_products": ov.get("own_products", profile_data.get("own_products", [])),
            "user_name": ov.get("name", ov.get("user_name", profile_data.get("user_name", ""))),
            "target_industries": ov.get("target_industries", profile_data.get("target_industries", [])),
            "email_config": ov.get("email_config", profile_data.get("email_config", {})),
            "min_lead_score": ov.get("min_lead_score", profile_data.get("min_lead_score", 0.0)),
            "contact_hierarchy": ov.get("contact_hierarchy", profile_data.get("contact_hierarchy", [])),
            "target_roles": ov.get("target_roles", profile_data.get("target_roles", [])),
            "target_company_sizes": ov.get("target_company_sizes", profile_data.get("target_company_sizes", [])),
            "region": profile_region,
        },
        # Run-time size targeting (startup/sme/mid/large) — biases discovery + extraction
        "target_size": (ov.get("target_size") or "any").lower(),
        # Country context — readable by any step via context dict
        "country_name": profile_region,
        "country_code": profile_country_code,
    }

    # Build step list — niche shortcut triggers when target_industries is set in the request
    # override OR in the saved profile. Profile industries are the primary source.
    override_industries = (user_profile_override or {}).get("target_industries", [])
    profile_industries = profile_data.get("target_industries", [])
    # Request override wins if provided; otherwise fall back to profile
    explicit_industries = override_industries or profile_industries
    has_target = bool(explicit_industries)
    STEPS = _build_steps(mode, has_target_industries=has_target)
    if has_target:
        logger.info("Pipeline %s: target industries set (%d), using niche discovery shortcut",
                    run.run_id, len(explicit_industries))
        # Ensure the resolved industry list is in context so company_finder sees caps + names
        context["user_profile"]["target_industries"] = explicit_industries
    else:
        context["user_profile"]["target_industries"] = []  # clear for full pipeline

    # Expose run object so steps (e.g. CompanyEnrichmentStep) can push SSE events directly
    context["_run_obj"] = run
    # Seed user_id + mode so the enrichment step can submit per-company autochain
    # tasks the moment a company finishes basic enrichment (streaming, not batched).
    context["_user_id"] = user_id
    context["_mode"] = mode

    # Initialize streaming autochain BEFORE any step runs so CompanyEnrichmentStep
    # can stream per-company chains as enrichment finishes. This replaces the
    # old end-of-pipeline run_autochain trigger.
    if user_id and not mock_mode and settings.autochain_enabled:
        try:
            from backend.pipeline.autochain import init_autochain
            await init_autochain(run.run_id, user_id, mode)
        except Exception:
            logger.exception("Failed to init streaming autochain for run %s", run.run_id)

    if mock_mode or settings.mock_mode:
        from backend.data.mock_loader import MockDataLoader
        context["_mock"] = MockDataLoader(mode=mode)
    start_time = time.time()

    try:
        for step in STEPS:
            # Niche mode: skip lead generator (leads already built), but still run enrichment
            if context.get("_skip_lead_generator") and step.name == "generating_leads":
                logger.info("Niche mode: skipping LeadGeneratorStep (leads already built)")
                continue

            label = step.name.replace("_", " ")
            await _update_step(run, step.name, step.progress_start, f"Starting {label}...")

            context = await asyncio.to_thread(
                step.run, context, lambda msg: _sync_log(run, msg)
            )

            # Sync counts so SSE events carry current totals
            run.articles_count = context.get("articles_collected", run.articles_count)
            run.trends_count = context.get("num_trends", run.trends_count)
            run.companies_count = context.get("companies_count", run.companies_count)
            run.leads_count = context.get("leads_count", run.leads_count)

            # Niche mode builds leads directly — skip remaining steps
            if context.get("_skip_remaining_steps"):
                logger.info("Niche mode: skipping remaining steps, leads already built")
                break

            # Forward step-level errors (non-fatal)
            for err in context.get("_errors", []):
                run.errors.append(err)

            await _update_step(run, step.name, step.progress_end,
                               context.get("_step_summary", f"Completed {label}"))

            if run.status != "running" or run.cancel_requested:
                run.status = "cancelled" if run.cancel_requested else run.status
                run.completed_at = datetime.now(timezone.utc)
                await _push_event(run, {"event": "cancelled", "run_id": run.run_id})
                return

        # ── Enrich ALL leads ──
        lead_dicts = context.get("lead_dicts", [])

        if lead_dicts and settings.openai_api_key:
            lead_dicts.sort(key=lambda x: -x.get("confidence", 0))

            await _update_step(run, "enriching_leads", 90,
                               f"Enriching {len(lead_dicts)} leads...")
            try:
                from backend.synthesis.lead_enricher import enrich_leads_with_connections
                lead_dicts = await enrich_leads_with_connections(
                    leads=lead_dicts,
                    trends=context.get("trend_dicts", []),
                    api_key=settings.openai_api_key,
                    on_progress=lambda msg: _sync_log(run, msg),
                )
                context["lead_dicts"] = lead_dicts
            except Exception as e:
                logger.exception("Lead enrichment failed")
                run.errors.append(f"Lead enrichment failed: {type(e).__name__}: {e}")

        # ── Profile-enforced post-filters ──
        lead_dicts = context.get("lead_dicts", [])
        user_profile = context.get("user_profile", {})

        # Filter by target_company_sizes if the profile specifies size bands
        target_company_sizes: list[str] = user_profile.get("target_company_sizes", [])
        if target_company_sizes:
            _size_bands = {s.lower().strip() for s in target_company_sizes}
            before_size = len(lead_dicts)
            lead_dicts = [
                ld for ld in lead_dicts
                if not ld.get("company_size_band")  # keep if size unknown
                or ld.get("company_size_band", "").lower() in _size_bands
            ]
            if len(lead_dicts) != before_size:
                logger.info("target_company_sizes %s: %d → %d leads", _size_bands, before_size, len(lead_dicts))

        # Filter _people contacts by target_roles (case-insensitive substring match)
        target_roles: list[str] = user_profile.get("target_roles", [])
        if target_roles:
            _roles_lower = [r.lower() for r in target_roles if r]
            for ld in lead_dicts:
                people = ld.get("_people", [])
                if people:
                    filtered = [
                        p for p in people
                        if any(r in (p.get("role") or p.get("title") or "").lower() for r in _roles_lower)
                    ]
                    # Keep unfiltered list if zero contacts would remain (no matching role found)
                    ld["_people"] = filtered if filtered else people

        context["lead_dicts"] = lead_dicts

        # ── Email generation is on-demand (triggered from frontend per lead) ──

        # ── Persist to database ──
        await _update_step(run, "saving_results", 95, "Saving results to database...")
        await asyncio.to_thread(
            _persist_results,
            run_id=run.run_id,
            trend_dicts=context.get("trend_dicts", []),
            lead_dicts=context.get("lead_dicts", []),
            articles_count=run.articles_count,
            trends_count=run.trends_count,
            companies_count=run.companies_count,
            run_time=time.time() - start_time,
        )

        # ── Complete ──
        run.status = "completed"
        run.completed_at = datetime.now(timezone.utc)
        run.progress_pct = 100
        run.result = {
            "trends": context.get("trend_dicts", []),
            "leads": context.get("lead_dicts", []),
        }

        elapsed = time.time() - start_time
        await _push_event(run, {
            "event": "complete",
            "summary": {
                "trends": run.trends_count,
                "companies": run.companies_count,
                "leads": run.leads_count,
                "runtime": round(elapsed, 1),
            },
        })

        logger.info(f"Pipeline {run.run_id} completed in {elapsed:.1f}s: "
                    f"{run.trends_count} trends, {run.companies_count} companies, {run.leads_count} leads")

        # Deduct credits on successful completion (skip if no user context or mock)
        if user_id and not mock_mode:
            try:
                from backend.accounts.db import get_db as _get_accounts_db
                from backend.accounts.credits import deduct as _deduct
                _db = next(_get_accounts_db())
                try:
                    _deduct(_db, user_id, run.run_id, mode)
                finally:
                    _db.close()
            except Exception:
                logger.exception("Failed to deduct credits for run %s user %s", run.run_id, user_id)

        # Drain any in-flight streaming-autochain tasks scheduled during
        # CompanyEnrichmentStep, then emit autochain_complete. The chains
        # themselves were already submitted as enrichment finished — this
        # just waits for them to finish and emits the wrap-up event.
        if user_id and not mock_mode and get_settings().autochain_enabled:
            try:
                from backend.pipeline.autochain import finalize_autochain
                asyncio.create_task(finalize_autochain(run.run_id))
            except Exception:
                logger.exception("Failed to finalize autochain for run %s", run.run_id)

    except Exception as e:
        logger.exception(f"Pipeline {run.run_id} failed")
        run.status = "failed"
        run.errors.append(str(e))
        run.completed_at = datetime.now(timezone.utc)

        # Release reserved credits on failure
        if user_id and not mock_mode:
            try:
                from backend.accounts.db import get_db as _get_accounts_db
                from backend.accounts.credits import release as _release
                _db = next(_get_accounts_db())
                try:
                    _release(_db, user_id, run.run_id, mode)
                finally:
                    _db.close()
            except Exception:
                logger.exception("Failed to release credits for run %s user %s", run.run_id, user_id)
        # Write failure to DB so that clients reconnecting after a page reload
        # see "failed" instead of the run being stuck as "running" forever.
        try:
            from backend.database import get_session, PipelineRun as DBRun
            _db = get_session()
            try:
                db_run = _db.get(DBRun, run.run_id)
                if db_run:
                    db_run.status = "failed"
                    db_run.errors = json.dumps(run.errors[:10])
                    _db.commit()
            finally:
                _db.close()
        except Exception:
            logger.exception("Failed to persist pipeline failure state to DB for run %s", run.run_id)
        await _push_event(run, {
            "event": "error",
            "message": str(e),
        })


def _persist_results(
    run_id: str,
    trend_dicts: list[dict],
    lead_dicts: list[dict],
    articles_count: int,
    trends_count: int,
    companies_count: int,
    run_time: float,
):
    """Save pipeline results to the database (called from thread)."""
    from backend.database import get_session, PipelineRun as PipelineRunModel, Trend, Lead, LeadContact

    session = get_session()
    try:
        # Update pipeline run record
        db_run = session.get(PipelineRunModel, run_id)
        if db_run:
            db_run.status = "completed"
            db_run.articles_collected = articles_count
            db_run.trends_detected = trends_count
            db_run.companies_found = companies_count
            db_run.leads_generated = len(lead_dicts)
            db_run.run_time_seconds = round(run_time, 1)
            db_run.completed_at = datetime.now(timezone.utc)

        # Save trends
        for td in trend_dicts:
            trend = Trend(
                run_id=run_id,
                title=td.get("title", ""),
                summary=td.get("summary", ""),
                severity=td.get("severity", "medium"),
                trend_type=td.get("trend_type", ""),
                trend_level=td.get("trend_level", "major"),
                article_count=td.get("article_count", 0),
                keywords=json.dumps(td.get("keywords", [])),
                industries=json.dumps(td.get("industries", [])),
                direct_impact=json.dumps(td.get("direct_impact", [])),
                indirect_impact=json.dumps(td.get("indirect_impact", [])),
                trend_score=td.get("trend_score") or 0.0,  # None → 0.0 for DB
                article_snippets=json.dumps(td.get("article_snippets", [])),
                source_links=json.dumps(td.get("source_links", [])),
                event_5w1h=json.dumps(td.get("event_5w1h", {})),
                causal_chain=json.dumps(td.get("causal_chain", [])),
                buying_intent=json.dumps(td.get("buying_intent", {})),
                affected_companies=json.dumps(td.get("affected_companies", [])),
                actionable_insight=td.get("actionable_insight", ""),
                midsize_pain_points=json.dumps(td.get("midsize_pain_points", [])),
                target_roles=json.dumps(td.get("target_roles", [])),
                pitch_angle=td.get("pitch_angle", ""),
                evidence_citations=json.dumps(td.get("evidence_citations", [])),
                who_needs_help=td.get("who_needs_help", ""),
            )
            session.add(trend)

        # Save leads (batch add, single flush to get IDs)
        lead_models: list[Lead] = []
        lead_people: list[list[dict]] = []
        for ld in lead_dicts:
            lead = Lead(
                run_id=run_id,
                company_name=ld.get("company_name", ""),
                company_cin=ld.get("company_cin", ""),
                company_state=ld.get("company_state", ""),
                company_city=ld.get("company_city", ""),
                company_size_band=ld.get("company_size_band", ""),
                company_website=ld.get("company_website", ""),
                company_domain=ld.get("company_domain", ""),
                company_description=ld.get("company_description", ""),
                hop=ld.get("hop", 1),
                lead_type=ld.get("lead_type", "opportunity"),
                trend_title=ld.get("trend_title", ""),
                event_type=ld.get("event_type", ""),
                reason_relevant=ld.get("reason_relevant", ""),
                contact_name=ld.get("contact_name", ""),
                contact_role=ld.get("contact_role", ""),
                contact_email=ld.get("contact_email", ""),
                contact_linkedin=ld.get("contact_linkedin", ""),
                email_confidence=ld.get("email_confidence", 0),
                email_subject=ld.get("email_subject", ""),
                email_body=ld.get("email_body", ""),
                trigger_event=ld.get("trigger_event", ""),
                pain_point=ld.get("pain_point", ""),
                service_pitch=ld.get("service_pitch", ""),
                opening_line=ld.get("opening_line", ""),
                confidence=ld.get("confidence", 0.0),
                company_news=json.dumps(ld.get("company_news", [])),
                enrichment_json=ld.get("_enrichment_json"),
            )
            session.add(lead)
            lead_models.append(lead)
            lead_people.append(ld.get("_people", []))

        session.flush()  # Single flush — all leads get IDs at once

        # Update lead_dicts with generated IDs + save contacts
        for lead, ld, people_data in zip(lead_models, lead_dicts, lead_people):
            ld["id"] = lead.id
            for p in people_data:
                contact = LeadContact(
                    lead_id=lead.id,
                    run_id=run_id,
                    person_name=p.get("person_name", ""),
                    role=p.get("role", ""),
                    seniority_tier=p.get("seniority_tier", "influencer"),
                    linkedin_url=p.get("linkedin_url", ""),
                    twitter=p.get("twitter", ""),
                    phone_number=p.get("phone_number", ""),
                    email=p.get("email", ""),
                    email_confidence=p.get("email_confidence", 0),
                    verified=p.get("verified", False),
                    has_email=p.get("has_email", False),
                    apollo_id=p.get("apollo_id", ""),
                    reach_score=p.get("reach_score", 0),
                    outreach_tone=p.get("outreach_tone", "consultative"),
                    outreach_subject=p.get("outreach_subject", ""),
                    outreach_body=p.get("outreach_body", ""),
                )
                session.add(contact)

        session.commit()
        logger.info(f"Persisted {len(trend_dicts)} trends, {len(lead_dicts)} leads for run {run_id}")

    except Exception as e:
        session.rollback()
        logger.exception(f"Failed to persist results for run {run_id}")
        raise
    finally:
        session.close()


async def _update_step(run: PipelineRun, step: str, pct: int, message: str):
    """Update run state, push a progress event, and persist live counters to DB.

    Writing counters on every step means the dashboard shows real numbers even
    if the run is cancelled or fails before _persist_results is called.
    """
    run.current_step = step
    run.progress_pct = pct
    await _push_event(run, {
        "event": "progress",
        "step": step,
        "progress_pct": pct,
        "message": message,
        "trends": run.trends_count,
        "companies": run.companies_count,
        "leads": run.leads_count,
    })
    # Persist live counters so dashboard shows real numbers even on cancel/fail
    try:
        from backend.database import get_session, PipelineRun as _PRM
        _sess = get_session()
        try:
            _db_run = _sess.get(_PRM, run.run_id)
            if _db_run:
                _db_run.current_step = step
                _db_run.progress_pct = pct
                if run.trends_count:
                    _db_run.trends_detected = run.trends_count
                if run.companies_count:
                    _db_run.companies_found = run.companies_count
                if run.leads_count:
                    _db_run.leads_generated = run.leads_count
                if run.articles_count:
                    _db_run.articles_collected = run.articles_count
                _sess.commit()
        finally:
            _sess.close()
    except Exception:
        pass  # never block pipeline progress for a stats write


# Keep the ring buffer small — enough to reconstruct the current UI on reload
# without blowing up memory for long-running pipelines. 400 events ≈ a couple
# of minutes of busy log output, which is plenty.
_EVENT_LOG_MAX = 400


def _append_log(run: PipelineRun, event: dict) -> None:
    """Append to the replayable event log, evicting oldest if over cap."""
    run.event_log.append(event)
    if len(run.event_log) > _EVENT_LOG_MAX:
        # Drop the oldest 10% in one slice — amortised O(1) eviction
        drop = max(1, _EVENT_LOG_MAX // 10)
        del run.event_log[:drop]


def _sync_log(run: PipelineRun, message: str):
    """Push a log event synchronously (from a thread). Non-blocking."""
    event = {"event": "log", "message": message, "level": "info"}
    _append_log(run, event)
    try:
        run.event_queue.put_nowait(event)
    except asyncio.QueueFull:
        pass  # Drop event if queue is full


def _sync_push_event(run: PipelineRun, event: dict) -> None:
    """Push a structured SSE event synchronously (from a thread). Non-blocking.

    Industry scan + company events are stored in structural_events so they survive
    ring-buffer eviction and are always replayed first when a client reconnects,
    allowing the canvas to rebuild industry nodes and company cards after reload.
    """
    _append_log(run, event)
    event_type = event.get("event", "")
    if event_type in ("industry_scan_start", "industry_scan_found", "company_enriching", "company_enriched"):
        run.structural_events.append(event)
        # Cap structural events to avoid unbounded memory (14 industries × ~200 companies × 2 events ≈ 5600)
        if len(run.structural_events) > 6000:
            run.structural_events = run.structural_events[-6000:]
    try:
        run.event_queue.put_nowait(event)
    except asyncio.QueueFull:
        pass


async def _push_event(run: PipelineRun, event: dict):
    """Push an event to the SSE queue and the replay log."""
    _append_log(run, event)
    try:
        run.event_queue.put_nowait(event)
    except asyncio.QueueFull:
        pass
