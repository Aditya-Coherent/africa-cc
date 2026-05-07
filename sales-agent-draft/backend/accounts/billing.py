"""
Billing module — plan management and subscription tracking.

Service functions (import directly):
    get_plans(db, public_only=True) -> list[dict]
    get_user_plan(db, user_id) -> dict
    assign_free_plan(db, user_id) -> None

HTTP endpoints (mounted by backend.accounts.wiring):
    GET  /billing/plans      — list visible plans (public, no auth)
    GET  /billing/current    — authenticated user's current plan
"""
from __future__ import annotations

import hashlib
import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.accounts.db import get_db
from backend.accounts.auth import get_current_user
from backend.accounts.schemas import PlanResponse, UserPlanResponse

router = APIRouter(prefix="/billing", tags=["Billing"])

T_PLANS = "subscription_plans"
T_SUBS = "user_subscriptions"
T_PENDING = "pending_orders"


# ── Service functions ────────────────────────────────────────────────────────

def get_plans(db: Session, *, public_only: bool = True) -> list[dict]:
    """Return plans ordered by sort_order. Optionally filter to public-only."""
    clause = "WHERE is_public = true" if public_only else ""
    rows = db.execute(
        text(f"SELECT * FROM {T_PLANS} {clause} ORDER BY sort_order")
    ).mappings().all()
    return [dict(r) for r in rows]


def get_user_plan(db: Session, user_id: str) -> dict:
    """
    Return authenticated user's current plan including companies_per_month.
    Falls back to starter defaults if no subscription row exists.
    """
    row = db.execute(
        text(f"""
            SELECT s.plan_slug, s.status, s.billing_cycle,
                   s.current_period_end,
                   p.name AS plan_name,
                   p.price_monthly, p.price_yearly,
                   p.companies_per_month
            FROM {T_SUBS} s
            JOIN {T_PLANS} p ON p.slug = s.plan_slug
            WHERE s.user_id = :uid AND s.status = 'active'
            LIMIT 1
        """),
        {"uid": user_id},
    ).mappings().first()

    if row:
        return dict(row)

    return {
        "plan_slug": "starter",
        "plan_name": "Starter",
        "status": "active",
        "billing_cycle": "monthly",
        "price_monthly": 4900,
        "price_yearly": 4410,
        "companies_per_month": 60,
        "current_period_end": None,
    }


def assign_free_plan(db: Session, user_id: str) -> None:
    """
    Assign a starter row if user has no subscription yet.
    Idempotent — ON CONFLICT DO NOTHING. Caller must commit.
    """
    db.execute(
        text(f"""
            INSERT INTO {T_SUBS} (user_id, plan_slug, status, billing_cycle)
            VALUES (:uid, 'starter', 'active', 'monthly')
            ON CONFLICT (user_id) DO NOTHING
        """),
        {"uid": user_id},
    )


# ── HTTP endpoints ───────────────────────────────────────────────────────────

@router.get(
    "/plans",
    response_model=list[PlanResponse],
    summary="List available plans",
    responses={200: {"description": "All public plans for pricing page"}},
)
def list_plans(db: Session = Depends(get_db)) -> list[PlanResponse]:
    """Public endpoint — no auth required. Returns visible plans."""
    plans = get_plans(db, public_only=True)
    return [
        PlanResponse(
            slug=p["slug"],
            name=p["name"],
            price_monthly=p["price_monthly"],
            price_yearly=p["price_yearly"],
            companies_per_month=p.get("companies_per_month", 0),
            features=p["features"],
            is_popular=bool(p.get("is_popular", False)),
        )
        for p in plans
    ]


@router.get(
    "/current",
    response_model=UserPlanResponse,
    summary="Get current user's plan",
    responses={
        200: {"description": "Active subscription or free defaults"},
        401: {"description": "Missing or invalid Bearer token"},
    },
)
def current_plan(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> UserPlanResponse:
    """Returns the authenticated user's current subscription."""
    plan = get_user_plan(db, user["user_id"])
    return UserPlanResponse(**plan)


@router.get("/status", summary="Check if current user has an active paid plan")
def plan_status(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    """Lightweight endpoint used by the frontend gate.
    Returns {active: bool, plan_slug: str}.
    active=True means the user has a paid active subscription.
    """
    row = db.execute(
        text(f"SELECT plan_slug, status FROM {T_SUBS} WHERE user_id = :uid LIMIT 1"),
        {"uid": user["user_id"]},
    ).fetchone()
    if not row:
        return {"active": False, "plan_slug": None}
    return {"active": row[1] == "active", "plan_slug": row[0]}


@router.get(
    "/usage",
    summary="Get current user's company usage for this month",
    responses={200: {"description": "companies_used and companies_limit for the current billing month"}},
)
def get_usage(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    """Returns how many distinct companies the user has processed this calendar month
    and their plan limit. Frontend uses this to render the usage widget.

    Response shape:
      {
        companies_used:  int,   -- distinct companies with sent outreach this month
        companies_limit: int,   -- 0 = unlimited (enterprise)
        plan_slug:       str,
        plan_name:       str,
        month:           str    -- "YYYY-MM" for cache-busting / display
      }
    """
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import text

    user_id = user["user_id"]
    now = datetime.now(timezone.utc)

    # Plan limit
    plan = get_user_plan(db, user_id)
    limit = plan.get("companies_per_month", 60)

    # Billing period starts from the day the user sent their very first email.
    # Each period is 30 days rolling from that anchor date.
    first_row = db.execute(text("""
        SELECT MIN(sent_at) FROM outreach_records WHERE user_id = :uid
    """), {"uid": user_id}).fetchone()
    first_sent = first_row[0] if first_row and first_row[0] else now

    # Advance the anchor in 30-day increments until it covers today
    period_start = first_sent
    while period_start + timedelta(days=30) <= now:
        period_start = period_start + timedelta(days=30)
    period_end = period_start + timedelta(days=30)

    # Count distinct companies contacted in the current billing period
    row = db.execute(text("""
        SELECT COUNT(DISTINCT company_name)
        FROM outreach_records
        WHERE user_id = :uid AND sent_at >= :start AND sent_at < :end
    """), {"uid": user_id, "start": period_start, "end": period_end}).fetchone()
    used = row[0] if row else 0

    return {
        "companies_used":  used,
        "companies_limit": limit,
        "plan_slug":       plan["plan_slug"],
        "plan_name":       plan["plan_name"],
        "period_start":    period_start.strftime("%Y-%m-%d"),
        "period_end":      period_end.strftime("%Y-%m-%d"),
    }


# ── Razorpay payment endpoints ────────────────────────────────────────────────

class CreateOrderRequest(BaseModel):
    plan_slug: str
    billing_cycle: str = "monthly"

    @field_validator("billing_cycle")
    @classmethod
    def _check_cycle(cls, v: str) -> str:
        if v not in ("monthly", "yearly"):
            raise ValueError("billing_cycle must be 'monthly' or 'yearly'")
        return v


@router.post("/create-order", summary="Create a Razorpay order for a plan upgrade")
def create_order(
    body: CreateOrderRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    """Creates a Razorpay order and returns the order_id + key_id for the frontend
    to open the Razorpay checkout modal.

    Amount is derived from subscription_plans.price_monthly / price_yearly (USD cents)
    converted to INR paise (1 USD = 84 INR, 1 INR = 100 paise).
    """
    from backend.config import get_settings
    import razorpay

    settings = get_settings()
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise HTTPException(500, detail="Payment gateway not configured")

    # Fetch plan
    plan = db.execute(
        text(f"SELECT name, price_monthly, price_yearly FROM {T_PLANS} WHERE slug = :slug"),
        {"slug": body.plan_slug},
    ).mappings().first()
    if not plan:
        raise HTTPException(404, detail="Plan not found")

    # Enterprise is contact-sales only — no self-serve payment
    if body.plan_slug == "enterprise":
        raise HTTPException(400, detail="Enterprise plans require contacting sales")

    # Price in USD cents → INR paise (1 USD = 92.5 INR, 1 INR = 100 paise)
    # cents × 92.5 = paise  (e.g. $75 = 7500 cents × 92.5 = 693750 paise = ₹6937.50)
    USD_TO_INR = 92.5
    price_usd_cents = plan["price_yearly"] if body.billing_cycle == "yearly" else plan["price_monthly"]
    amount_inr_paise = int(price_usd_cents * USD_TO_INR)

    client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))
    order = client.order.create({
        "amount":   amount_inr_paise,
        "currency": "INR",
        "receipt":  f"{user['user_id'][:16]}_{body.plan_slug}_{uuid.uuid4().hex[:8]}",
        "notes": {
            "user_id":       user["user_id"],
            "plan_slug":     body.plan_slug,
            "billing_cycle": body.billing_cycle,
        },
    })

    # Persist order→plan mapping so verify_payment reads plan from DB, not request body.
    db.execute(text(f"""
        INSERT INTO {T_PENDING} (order_id, user_id, plan_slug, billing_cycle)
        VALUES (:oid, :uid, :slug, :cycle)
        ON CONFLICT (order_id) DO NOTHING
    """), {
        "oid":   order["id"],
        "uid":   user["user_id"],
        "slug":  body.plan_slug,
        "cycle": body.billing_cycle,
    })
    db.commit()

    return {
        "order_id":      order["id"],
        "amount":        order["amount"],
        "currency":      order["currency"],
        "key_id":        settings.razorpay_key_id,
        "plan_name":     plan["name"],
        "plan_slug":     body.plan_slug,
        "billing_cycle": body.billing_cycle,
    }


@router.post("/verify-payment", summary="Verify Razorpay payment and activate plan")
async def verify_payment(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> dict:
    """Called by the frontend after Razorpay payment succeeds.

    Verifies the HMAC-SHA256 signature, then upserts user_subscriptions with
    the new plan. Returns the updated plan info.

    Payload: { razorpay_order_id, razorpay_payment_id, razorpay_signature, plan_slug, billing_cycle }
    """
    from backend.config import get_settings
    settings = get_settings()

    data = await request.json()
    order_id   = data.get("razorpay_order_id", "")
    payment_id = data.get("razorpay_payment_id", "")
    signature  = data.get("razorpay_signature", "")

    if not all([order_id, payment_id, signature]):
        raise HTTPException(400, detail="Missing required payment fields")

    # Verify HMAC-SHA256 signature
    expected = hmac.new(
        key=settings.razorpay_key_secret.encode(),
        msg=f"{order_id}|{payment_id}".encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(expected, signature):
        raise HTTPException(400, detail="Payment signature verification failed")

    # Read + delete atomically to prevent TOCTOU replay — FOR UPDATE locks the row,
    # then RETURNING on DELETE ensures only one concurrent request wins.
    pending = db.execute(
        text(f"""
            DELETE FROM {T_PENDING}
            WHERE order_id = :oid AND user_id = :uid
            RETURNING plan_slug, billing_cycle
        """),
        {"oid": order_id, "uid": user["user_id"]},
    ).fetchone()
    if not pending:
        raise HTTPException(400, detail="Order not found or already processed")
    plan_slug     = pending[0]
    billing_cycle = pending[1]

    # Activate the plan — upsert user_subscriptions
    db.execute(text(f"""
        INSERT INTO {T_SUBS} (user_id, plan_slug, status, billing_cycle)
        VALUES (:uid, :slug, 'active', :cycle)
        ON CONFLICT (user_id) DO UPDATE SET
            plan_slug     = EXCLUDED.plan_slug,
            status        = 'active',
            billing_cycle = EXCLUDED.billing_cycle,
            updated_at    = NOW()
    """), {"uid": user["user_id"], "slug": plan_slug, "cycle": billing_cycle})
    db.commit()

    return {"ok": True, "plan_slug": plan_slug, "billing_cycle": billing_cycle}
