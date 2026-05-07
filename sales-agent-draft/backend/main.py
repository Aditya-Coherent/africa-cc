"""FastAPI application factory for CoherentConnect backend."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.config import get_settings
from backend.database import create_tables

_log = logging.getLogger(__name__)

# ── Auth dependency for legacy pipeline routes ────────────────────────────────
# get_current_user handles both JWT mode and proxy-header mode (same as accounts routes)
from backend.accounts.auth import get_current_user  # noqa: E402


def _fix_stale_runs() -> None:
    """Mark any DB runs stuck as 'running' as failed — happens after server restarts."""
    from backend.database import get_session, PipelineRun as PipelineRunModel
    session = get_session()
    try:
        stale = session.query(PipelineRunModel).filter(PipelineRunModel.status == "running").all()
        for run in stale:
            run.status = "failed"
            if not run.errors:
                run.errors = '["Interrupted: server restarted"]'
        if stale:
            session.commit()
    except Exception:
        session.rollback()
    finally:
        session.close()


def _cleanup_expired_trends() -> None:
    """Purge industry trend cache entries older than 2 days."""
    try:
        from backend.trends.industry_trend_synthesizer import cleanup_expired_trends
        deleted = cleanup_expired_trends()
        if deleted:
            _log.info("Cleaned up %d expired industry trend cache entries", deleted)
    except Exception:
        _log.exception("Industry trend cleanup failed (non-fatal)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown hooks."""
    import asyncio
    create_tables()
    _fix_stale_runs()
    _cleanup_expired_trends()

    # Start automated followup sender — runs every 10 min in the background
    from backend.followup.auto_sender import run_forever as _followup_loop
    _followup_task = asyncio.create_task(_followup_loop())

    yield

    _followup_task.cancel()
    try:
        await _followup_task
    except asyncio.CancelledError:
        pass


def create_app() -> FastAPI:
    settings = get_settings()
    _is_prod = os.getenv("ENV", "").lower() in ("production", "prod")

    app = FastAPI(
        title="Coherent Connect API",
        description="B2B sales intelligence — news trend analysis pipeline",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if _is_prod else "/docs",
        redoc_url=None if _is_prod else "/redoc",
        openapi_url=None if _is_prod else "/openapi.json",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        import logging
        logging.getLogger(__name__).exception("Unhandled error: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    # ── Mount routers ──
    from backend.api.health import router as health_router
    from backend.api.pipeline import globe_public_router, router as pipeline_router
    from backend.api.leads import router as leads_router
    from backend.api.companies import router as companies_router
    from backend.api.profiles import (
        feedback_router, profiles_router,
    )
    from backend.api.desktop import router as desktop_router
    from backend.api.onboarding import router as onboarding_router
    from backend.followup.router import router as followup_router
    from backend.api.calendar import router as calendar_router
    _auth_dep = [Depends(get_current_user)]
    app.include_router(health_router)
    # Globe signals: public (aggregate intel only) so the marketing page can show real pipeline data.
    app.include_router(globe_public_router, prefix="/api/v1/pipeline")
    app.include_router(pipeline_router, prefix="/api/v1/pipeline", dependencies=_auth_dep)
    app.include_router(leads_router,    prefix="/api/v1/leads",    dependencies=_auth_dep)
    app.include_router(companies_router,prefix="/api/v1/companies",dependencies=_auth_dep)
    app.include_router(feedback_router, prefix="/api/v1/feedback", dependencies=_auth_dep)
    app.include_router(profiles_router,   prefix="/api/v1/profiles",   dependencies=_auth_dep)
    app.include_router(onboarding_router, prefix="/api/v1/onboarding", dependencies=_auth_dep)
    app.include_router(followup_router,   prefix="/api/v1",            dependencies=_auth_dep)
    app.include_router(calendar_router,   prefix="/api/v1",            dependencies=_auth_dep)
    # Desktop router has mixed auth (Auth0 for management routes, PAT for client routes)
    # so each route declares its own dependency — do NOT wrap in _auth_dep.
    app.include_router(desktop_router,  prefix="/api/desktop")

    # ── Mount accounts layer (auth / credits / email / billing) ──
    from backend.accounts.wiring import wire
    wire(app)

    return app


app = create_app()
