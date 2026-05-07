"""
Single function `wire(app)` that attaches the accounts layer to a FastAPI app.

Called from the top-level app.py:

    from backend.main import app
    from backend.accounts.wiring import wire
    wire(app)

What wire() does, in order:

    1. Via the module-level side-effect import below, backend.accounts.models
       is loaded — this registers all 11 accounts tables on
       backend.database.Base.metadata so a single create_tables() call in the
       existing lifespan creates pipeline + accounts tables together.
    2. Configures the shared slowapi rate limiter (idempotent).
    3. Mounts the auth / credits / email / billing routers under /api/v1.
    4. Wraps the FastAPI app's existing lifespan so seed_all() runs once after
       the original lifespan's create_tables() finishes.

wire(app) is itself idempotent — a second call is a no-op, guarded by a flag
on app.state.
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

# Side-effect import: loading backend.accounts.models defines 11 ORM classes
# that inherit from backend.database.Base, which registers them on
# Base.metadata. This must run at Python import time (before uvicorn invokes
# the lifespan) so that create_tables() in the existing lifespan sees every
# accounts table and creates them in the same CREATE TABLE pass as the
# pipeline tables.
from backend.accounts import models as _models  # noqa: F401


_WIRED_FLAG = "_accounts_wired"


def wire(app: FastAPI, prefix: str = "/api/v1") -> None:
    """
    Mount accounts routers + rate limiter + lifespan-wrapped seed on the given app.
    Safe to call multiple times — second call is a no-op.
    """
    if getattr(app.state, _WIRED_FLAG, False):
        return

    from backend.accounts.ratelimit import configure_ratelimiter
    configure_ratelimiter(app)

    # Lazy router imports avoid circular deps and keep import-time work small
    from backend.accounts.auth import router as auth_router
    from backend.accounts.credits import router as credits_router
    from backend.accounts.email import router as email_router
    from backend.accounts.billing import router as billing_router

    app.include_router(auth_router,    prefix=prefix)
    app.include_router(credits_router, prefix=prefix)
    app.include_router(email_router,   prefix=prefix)
    app.include_router(billing_router, prefix=prefix)

    # ── Wrap host lifespan so seed_all runs after create_tables() ──
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def wrapped_lifespan(_app: FastAPI):
        # Run the host's existing lifespan first — that calls create_tables()
        async with original_lifespan(_app):
            # Tables now exist; safe to seed reference data
            from backend.accounts.db import get_db
            from backend.accounts.seed import seed_all

            db_gen = get_db()
            db = next(db_gen)
            try:
                seed_all(db)
                db.commit()
            finally:
                next(db_gen, None)
            yield

    app.router.lifespan_context = wrapped_lifespan

    setattr(app.state, _WIRED_FLAG, True)
