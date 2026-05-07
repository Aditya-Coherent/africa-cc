"""Shared Pydantic response models for all account routers."""
from __future__ import annotations
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, Field


# ── Auth ──────────────────────────────────────────────────────────────────────

class SyncUserResponse(BaseModel):
    ok: bool
    is_new_user: bool

    model_config = {
        "json_schema_extra": {
            "examples": [{"ok": True, "is_new_user": False}]
        }
    }


# ── Credits ───────────────────────────────────────────────────────────────────

class PipelineCosts(BaseModel):
    industry_first: int
    company_first: int
    product_first: int


class BalanceResponse(BaseModel):
    balance: int
    pipeline_costs: PipelineCosts
    low_balance_threshold: int
    enrichment_cost: int = 5

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "balance": 500,
                "low_balance_threshold": 100,
                "enrichment_cost": 5,
                "pipeline_costs": {
                    "industry_first": 100,
                    "company_first": 50,
                    "product_first": 75,
                }
            }]
        }
    }


class CreditTransaction(BaseModel):
    id: str
    amount: int
    balance_after: int | None
    type: str
    mode: str | None
    run_id: str | None
    created_at: datetime


class CreditSummary(BaseModel):
    balance: int
    reserved: int
    low_balance_threshold: int = 100  # included so billing page doesn't hardcode it

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "balance": 450,
                "reserved": 50,
                "low_balance_threshold": 100,
            }]
        }
    }


# ── Email ─────────────────────────────────────────────────────────────────────

class EmailStatusResponse(BaseModel):
    connected: bool
    email: str | None = None
    provider: str | None = None

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"connected": False},
                {
                    "connected": True,
                    "email": "user@gmail.com",
                    "provider": "google",
                },
            ]
        }
    }


class EmailEvent(BaseModel):
    id: str
    lead_id: int | None
    to_email: str | None
    subject: str | None
    event_type: str
    message_id: str | None
    error_message: str | None = None
    created_at: datetime


class ConnectResponse(BaseModel):
    oauth_url: str

    model_config = {
        "json_schema_extra": {
            "examples": [{"oauth_url": "https://api.us.nylas.com/v3/connect/auth?..."}]
        }
    }


class OkResponse(BaseModel):
    ok: bool = True


class SendResponse(BaseModel):
    message_id: str

    model_config = {
        "json_schema_extra": {
            "examples": [{"message_id": "nylas-msg-abc123"}]
        }
    }


# ── Billing / Plans ──────────────────────────────────────────────────────────

class PlanResponse(BaseModel):
    slug: str
    name: str
    price_monthly: int   # cents
    price_yearly: int    # cents per month when billed yearly
    companies_per_month: int = 0  # 0 = unlimited (enterprise)
    features: list[str]
    is_popular: bool = False

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "slug": "starter",
                "name": "Starter",
                "price_monthly": 4900,
                "price_yearly": 3900,
                "features": ["60 companies/month", "Core pipeline modes", "Email support"],
                "is_popular": False,
            }]
        }
    }


class UserPlanResponse(BaseModel):
    plan_slug: str
    plan_name: str
    status: str
    billing_cycle: str
    price_monthly: int
    price_yearly: int
    companies_per_month: int = 0  # 0 = unlimited
    current_period_end: datetime | None = None

    model_config = {
        "json_schema_extra": {
            "examples": [{
                "plan_slug": "free",
                "plan_name": "Free",
                "status": "active",
                "billing_cycle": "monthly",
                "price_monthly": 0,
                "price_yearly": 0,
            }]
        }
    }


# ── Profiles ─────────────────────────────────────────────────────────────────

class ProfileRequest(BaseModel):
    """Validated profile create/update payload. Limits total size via field constraints."""
    user_name: str = Field(default="", max_length=200)
    own_company: str = Field(default="", max_length=200)
    region: str = Field(default="", max_length=50)
    own_products: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    target_industries: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    account_list: list[str] = Field(default_factory=list, max_length=200)
    report_title: str = Field(default="", max_length=500)
    report_summary: str = Field(default="", max_length=5000)
    contact_hierarchy: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    min_lead_score: float = 0.0
    email_config: dict[str, str] = Field(default_factory=lambda: {"from_name": "", "from_email": ""})
    path_preference: str = Field(default="auto", max_length=50)
    target_company_sizes: list[str] = Field(default_factory=lambda: ["any"], max_length=10)
    target_method: Literal["industry_first", "company_first"] = "industry_first"
