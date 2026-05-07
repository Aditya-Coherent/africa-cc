"""
Credits module — balance tracking, atomic reserve/deduct, free grants, HTTP 402 gate.

Service functions (import directly for pipeline integration):
    get_balance(db, user_id) -> int
    check_and_reserve(db, user_id, mode) -> (can_run: bool, required: int)
    reserve(db, user_id, run_id, mode) -> int        # hold credits at run start
    release(db, user_id, run_id, mode) -> int        # return on failure/cancel
    deduct(db, user_id, run_id, mode, ...) -> int    # final deduct on completion
    add_credits(db, user_id, amount, type_) -> int
    grant_free_monthly(db, user_id) -> None
    credit_gate(db, user_id, mode) -> int            # raises HTTP 402 if insufficient

Router: prefix="/credits", tag="Credits"
    GET /balance | /usage | /summary
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.accounts.db import get_db
from backend.accounts.auth import get_current_user
from backend.accounts.ratelimit import limiter
from backend.accounts.schemas import BalanceResponse, CreditSummary, CreditTransaction

# ── Table names ────────────────────────────────────────────────────────────────
import re as _re

def _safe_table(name: str, default: str) -> str:
    """Load table name from env, validate it is alphanumeric+underscore only (prevents env-var SQL injection)."""
    value = os.getenv(name, default)
    if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise RuntimeError(
            f"Invalid table name '{value}' for env var {name!r}. "
            "Only letters, digits, and underscores are allowed."
        )
    return value

T_CREDITS = _safe_table("CREDITS_TABLE",     "user_credits")
T_TXNS    = _safe_table("CREDITS_TXN_TABLE", "credit_transactions")

# ── Pipeline costs — reads from credit_pricing table, falls back to env ────────
_ENV_DEFAULTS = {"industry_first": 100, "company_first": 50, "product_first": 75}
_pipeline_costs: dict[str, int] | None = None


def get_pipeline_costs() -> dict[str, int]:
    """Lazy-load costs: DB table first, then env vars, then hardcoded defaults."""
    global _pipeline_costs
    if _pipeline_costs is not None:
        return _pipeline_costs
    try:
        from backend.accounts.db import get_db
        db_gen = get_db()
        db = next(db_gen)
        try:
            rows = db.execute(
                text("SELECT feature, cost FROM credit_pricing WHERE is_active = true")
            ).fetchall()
            if rows:
                _pipeline_costs = {r.feature: r.cost for r in rows}
                return _pipeline_costs
        finally:
            next(db_gen, None)
    except Exception:
        import logging as _log
        _log.getLogger(__name__).error(
            "Failed to load pipeline costs from credit_pricing table — falling back to env/hardcoded defaults. "
            "Check DB connectivity and credit_pricing table schema.",
            exc_info=True,
        )
    _pipeline_costs = {k: int(os.getenv(f"CREDIT_COST_{k.upper()}", str(v))) for k, v in _ENV_DEFAULTS.items()}
    return _pipeline_costs


ENRICHMENT_COST          = int(os.getenv("ENRICHMENT_COST",            "5"))
FREE_GRANT_AMOUNT        = int(os.getenv("FREE_CREDITS_AMOUNT",       "500"))
FREE_GRANT_INTERVAL_DAYS = int(os.getenv("FREE_CREDITS_INTERVAL_DAYS", "30"))
LOW_BALANCE_THRESHOLD    = int(os.getenv("LOW_BALANCE_THRESHOLD",      "100"))


# ── Read ───────────────────────────────────────────────────────────────────────

def get_balance(db: Session, user_id: str) -> int:
    row = db.execute(
        text(f"SELECT balance FROM {T_CREDITS} WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    return row.balance if row else 0


def check_and_reserve(db: Session, user_id: str, mode: str) -> tuple[bool, int]:
    """Returns (can_run, required). Checks available = balance − reserved."""
    costs = get_pipeline_costs()
    required = costs.get(mode, costs["industry_first"])
    row = db.execute(
        text(f"SELECT balance, reserved FROM {T_CREDITS} WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    if not row:
        return False, required
    return (row.balance - row.reserved) >= required, required


# ── Mutations (callers must commit unless noted) ───────────────────────────────

def reserve(db: Session, user_id: str, run_id: str, mode: str) -> int:
    """
    Hold credits at run start. Prevents double-spend on concurrent runs.
    Returns new reserved amount. Raises ValueError if insufficient. Commits internally.
    """
    costs = get_pipeline_costs()
    amount = costs.get(mode, costs["industry_first"])
    result = db.execute(
        text(f"""UPDATE {T_CREDITS}
                SET reserved = reserved + :amt, updated_at = now()
                WHERE user_id = :uid AND (balance - reserved) >= :amt
                RETURNING balance, reserved"""),
        {"amt": amount, "uid": user_id},
    ).fetchone()
    if not result:
        raise ValueError(f"Insufficient available balance to reserve {amount} for mode={mode}")
    db.execute(
        text(f"""INSERT INTO {T_TXNS}
                (user_id, amount, balance_after, type, mode, run_id)
                VALUES(:uid, 0, :bal, 'reserve', :mode, :rid)"""),
        {"uid": user_id, "bal": result.balance, "mode": mode, "rid": run_id},
    )
    db.commit()
    return result.reserved


def release(db: Session, user_id: str, run_id: str, mode: str) -> int:
    """Return reserved credits when a run fails or is cancelled. Commits internally."""
    costs = get_pipeline_costs()
    amount = costs.get(mode, costs["industry_first"])
    result = db.execute(
        text(f"""UPDATE {T_CREDITS}
                SET reserved = GREATEST(0, reserved - :amt), updated_at = now()
                WHERE user_id = :uid
                RETURNING balance, reserved"""),
        {"amt": amount, "uid": user_id},
    ).fetchone()
    if not result:
        return 0
    db.execute(
        text(f"""INSERT INTO {T_TXNS}
                (user_id, amount, balance_after, type, mode, run_id)
                VALUES(:uid, 0, :bal, 'release', :mode, :rid)"""),
        {"uid": user_id, "bal": result.balance, "mode": mode, "rid": run_id},
    )
    db.commit()
    return result.reserved


def deduct(
    db: Session,
    user_id: str,
    run_id: str,
    mode: str,
    actual: int | None = None,
) -> int:
    """
    Atomically deduct credits and release the reserved hold.
    Returns new balance. Raises ValueError if insufficient. Commits internally.
    """
    costs = get_pipeline_costs()
    amount = actual if actual is not None else costs.get(mode, costs["industry_first"])

    # Single atomic UPDATE: deducts balance + releases reserved in one round-trip
    result = db.execute(
        text(f"""UPDATE {T_CREDITS}
                SET balance    = balance - :amt,
                    reserved   = GREATEST(0, reserved - :amt),
                    updated_at = now()
                WHERE user_id = :uid AND balance >= :amt
                RETURNING balance"""),
        {"amt": amount, "uid": user_id},
    ).fetchone()
    if not result:
        raise ValueError(f"Insufficient credits for user {user_id} (mode={mode})")

    db.execute(
        text(f"""INSERT INTO {T_TXNS}
                (user_id, amount, balance_after, type, mode, run_id)
                VALUES(:uid, :amt, :aft, 'run_debit', :mode, :rid)"""),
        {"uid": user_id, "amt": amount, "aft": result.balance, "mode": mode, "rid": run_id},
    )
    db.commit()
    return result.balance


def add_credits(
    db: Session,
    user_id: str,
    amount: int,
    type_: str,
) -> int:
    """Add credits atomically (upserts user_credits row). Caller must commit."""
    result = db.execute(
        text(f"""INSERT INTO {T_CREDITS}(user_id, balance)
                VALUES(:uid, :amt)
                ON CONFLICT(user_id) DO UPDATE
                  SET balance    = {T_CREDITS}.balance + :amt,
                      updated_at = now()
                RETURNING balance"""),
        {"uid": user_id, "amt": amount},
    ).fetchone()
    db.execute(
        text(f"""INSERT INTO {T_TXNS}
                (user_id, amount, balance_after, type)
                VALUES(:uid, :amt, :aft, :type)"""),
        {"uid": user_id, "amt": amount, "aft": result.balance, "type": type_},
    )
    return result.balance


def grant_free_monthly(db: Session, user_id: str) -> None:
    """
    Grant free monthly credits — atomic, race-safe (no SELECT FOR UPDATE needed).
    Uses conditional upsert: only updates if grant window has expired.
    Caller must commit.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=FREE_GRANT_INTERVAL_DAYS)
    result = db.execute(
        text(f"""INSERT INTO {T_CREDITS}(user_id, balance, free_credits_reset_at)
                VALUES(:uid, :amt, now())
                ON CONFLICT(user_id) DO UPDATE
                  SET balance               = {T_CREDITS}.balance + :amt,
                      free_credits_reset_at = now(),
                      updated_at            = now()
                  WHERE {T_CREDITS}.free_credits_reset_at IS NULL
                     OR {T_CREDITS}.free_credits_reset_at <= :cutoff
                RETURNING balance"""),
        {"uid": user_id, "amt": FREE_GRANT_AMOUNT, "cutoff": cutoff},
    ).fetchone()

    if not result:
        # Already granted this period — nothing to do
        return

    db.execute(
        text(f"""INSERT INTO {T_TXNS}
                (user_id, amount, balance_after, type)
                VALUES(:uid, :amt, :aft, 'free_grant')"""),
        {"uid": user_id, "amt": FREE_GRANT_AMOUNT, "aft": result.balance},
    )


async def credit_gate(
    db: Session,
    user_id: str,
    mode: str,
) -> int:
    """
    Raises HTTP 402 if user cannot afford the pipeline mode.
    Returns required credit amount on success.

    Usage in pipeline router:
        await credit_gate(db, user["user_id"], req.mode)
    """
    can_run, required = check_and_reserve(db, user_id, mode)
    if not can_run:
        actual = get_balance(db, user_id)
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "message": "Monthly quota exceeded",
                "required": required,
                "balance": actual,
                "upgrade_url": "/pricing",
            },
        )
    return required


# ── Router ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/credits", tags=["Credits"])

_AUTH_ERR = {401: {"description": "Missing or invalid Bearer token"}}


@router.get("/balance", response_model=BalanceResponse,
            summary="Current credit balance + pipeline costs", responses=_AUTH_ERR)
@limiter.limit("60/minute")
def balance_route(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> BalanceResponse:
    """Returns current balance and per-mode costs so UI can show affordability."""
    return BalanceResponse(
        balance=get_balance(db, user["user_id"]),
        pipeline_costs=get_pipeline_costs(),  # type: ignore[arg-type]
        low_balance_threshold=LOW_BALANCE_THRESHOLD,
        enrichment_cost=ENRICHMENT_COST,
    )


@router.get("/usage", response_model=list[CreditTransaction],
            summary="Last 50 credit transactions", responses=_AUTH_ERR)
@limiter.limit("30/minute")
def usage_route(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> list[CreditTransaction]:
    """Ordered newest-first."""
    rows = db.execute(
        text(f"""SELECT id::text, amount, balance_after, type, mode, run_id, created_at
                FROM {T_TXNS}
                WHERE user_id = :uid
                ORDER BY created_at DESC LIMIT 50"""),
        {"uid": user["user_id"]},
    ).fetchall()
    return [dict(r._mapping) for r in rows]  # type: ignore[return-value]


@router.get("/summary", response_model=CreditSummary,
            summary="Lifetime credit stats", responses=_AUTH_ERR)
@limiter.limit("30/minute")
def summary_route(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> CreditSummary:
    """Returns current balance, reserved amount, and low-balance threshold."""
    row = db.execute(
        text(f"SELECT balance, reserved FROM {T_CREDITS} WHERE user_id = :uid"),
        {"uid": user["user_id"]},
    ).fetchone()
    if not row:
        return CreditSummary(balance=0, reserved=0,
                             low_balance_threshold=LOW_BALANCE_THRESHOLD)
    return CreditSummary(
        balance=row.balance,
        reserved=row.reserved,
        low_balance_threshold=LOW_BALANCE_THRESHOLD,
    )


def _get_feature_cost(db: Session, feature: str) -> int:
    """Look up cost for any feature in credit_pricing table, with fallback defaults."""
    row = db.execute(
        text("SELECT cost FROM credit_pricing WHERE feature = :f"),
        {"f": feature},
    ).fetchone()
    if row:
        return row.cost
    # Fallback defaults
    defaults = {**_ENV_DEFAULTS, "enrich": int(os.getenv("ENRICHMENT_COST", "5"))}
    return defaults.get(feature, 5)


@router.post("/charge",
             summary="Deduct credits for any feature", responses=_AUTH_ERR)
@limiter.limit("30/minute")
def charge_route(
    request: Request,
    feature: str = Body(..., embed=True),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    """Deduct credits for pipeline modes or enrichment. Raises 402 if insufficient."""
    pipeline_modes = {"industry_first", "company_first", "product_first"}
    run_ref = f"{feature}_{uuid.uuid4().hex[:8]}"
    if feature in pipeline_modes:
        cost = get_pipeline_costs().get(feature, get_pipeline_costs()["industry_first"])
    else:
        cost = _get_feature_cost(db, feature)
    # Use deduct() directly — its UPDATE ... WHERE balance >= :amt is atomic,
    # eliminating the TOCTOU window of the old check_and_reserve + deduct two-step.
    try:
        new_balance = deduct(db, user["user_id"], run_ref, feature, actual=cost)
    except ValueError:
        balance = get_balance(db, user["user_id"])
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={"message": "Insufficient credits", "required": cost, "balance": balance},
        )
    return {"balance": new_balance, "charged": cost, "feature": feature}
