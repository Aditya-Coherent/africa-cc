"""
Idempotent reference-data seed for accounts tables.

Populates constant/lookup tables on first boot (and no-ops on subsequent boots via
ON CONFLICT DO NOTHING). Called from wire(app) → FastAPI startup hook.

Tables seeded:
    credit_pricing         — per-feature cost
    email_bundles          — purchasable email packs
    subscription_plans     — free / starter / growth / enterprise
    credit_packs           — one-time credit top-ups
"""
from __future__ import annotations

import json

from sqlalchemy import text
from sqlalchemy.orm import Session


_CREDIT_PRICING = [
    ("industry_first", 100, "Full industry scan"),
    ("company_first",   50, "Company-targeted scan"),
    ("product_first",   75, "Product-fit scan"),
    ("email_send",       1, "Send personalized email to a lead"),
]

_EMAIL_BUNDLES = [
    ("Starter",  10,   49,   1),
    ("Basic",    50,   199,  2),
    ("Pro",      100,  349,  3),
    ("Business", 500,  1499, 4),
]

_SUBSCRIPTION_PLANS = [
    # (slug, name, price_monthly, price_yearly, companies_per_month, features_json, is_public, is_popular, sort_order)
    # Slug is stable (FK target for user_subscriptions.plan_slug). Display name, price,
    # companies_per_month, features, is_popular are upserted on every boot via `seed_all`.
    # Prices in USD cents. price_yearly is per-month equivalent when billed annually.
    # Yearly discounts: Starter 10%, Professional 15%, Growth 20% — enforced in frontend/lib/pricing.ts.
    # is_popular: marks the "Popular" badge on the pricing page.
    # companies_per_month: 0 = unlimited (enterprise/custom).
    ("starter",      "Starter",        4900,   4410,   60,
     ["60 companies/month", "Core pipeline modes", "Email support"],
     True,  False, 1),
    ("professional", "Professional",   7500,   6375,  100,
     ["100 companies/month", "Gmail & Outlook", "Priority email support"],
     True,  True,  2),
    ("growth",       "Growth",        11000,   8800,  150,
     ["150 companies/month", "Unlimited scans", "API access", "Priority support"],
     True,  False, 3),
    ("enterprise",   "Enterprise",        0,      0,  1000,
     ["Custom volume", "SSO", "Dedicated manager", "SLA", "Custom integrations"],
     True,  False, 4),
]

# Credit packs retained in schema + API for future; no rows seeded (top-up UI retired).
_CREDIT_PACKS: list[tuple[str, str, int, int, str, bool, int]] = []


def seed_all(db: Session) -> None:
    """Run all idempotent seeds. Caller commits."""
    # credit_pricing
    for feature, cost, desc in _CREDIT_PRICING:
        db.execute(
            text("""INSERT INTO credit_pricing (feature, cost, description)
                    VALUES (:f, :c, :d)
                    ON CONFLICT (feature) DO NOTHING"""),
            {"f": feature, "c": cost, "d": desc},
        )

    # email_bundles — per_email is a Postgres GENERATED ALWAYS column; omit it from the insert.
    # Only insert if the bundle name doesn't already exist (name isn't UNIQUE in schema,
    # so we check before insert to stay idempotent).
    for name, emails, price, order in _EMAIL_BUNDLES:
        exists = db.execute(
            text("SELECT 1 FROM email_bundles WHERE name = :n LIMIT 1"),
            {"n": name},
        ).fetchone()
        if not exists:
            db.execute(
                text("""INSERT INTO email_bundles (name, emails, price_inr, sort_order)
                        VALUES (:n, :e, :p, :o)"""),
                {"n": name, "e": emails, "p": price, "o": order},
            )

    # subscription_plans — upsert so name/price/features edits in this file reach
    # an already-provisioned DB on the next boot. Slug is the stable key.
    for slug, name, pm, py, cpm, features, public, popular, order in _SUBSCRIPTION_PLANS:
        db.execute(
            text("""INSERT INTO subscription_plans
                        (slug, name, price_monthly, price_yearly, credits_per_month,
                         companies_per_month, features, is_public, is_popular, sort_order)
                    VALUES (:slug, :name, :pm, :py, 0,
                            :cpm, CAST(:features AS JSONB), :public, :popular, :order)
                    ON CONFLICT (slug) DO UPDATE SET
                        name                = EXCLUDED.name,
                        price_monthly       = EXCLUDED.price_monthly,
                        price_yearly        = EXCLUDED.price_yearly,
                        companies_per_month = EXCLUDED.companies_per_month,
                        features            = EXCLUDED.features,
                        is_public           = EXCLUDED.is_public,
                        is_popular          = EXCLUDED.is_popular,
                        sort_order          = EXCLUDED.sort_order"""),
            {
                "slug": slug, "name": name,
                "pm": pm, "py": py, "cpm": cpm,
                "features": json.dumps(features),
                "public": public, "popular": popular, "order": order,
            },
        )

    # credit_packs
    for pack_id, name, credits, price, desc, popular, order in _CREDIT_PACKS:
        db.execute(
            text("""INSERT INTO credit_packs
                        (id, name, credits, price, description, is_popular, sort_order)
                    VALUES (:id, :name, :credits, :price, :desc, :pop, :order)
                    ON CONFLICT (id) DO NOTHING"""),
            {
                "id": pack_id, "name": name, "credits": credits,
                "price": price, "desc": desc, "pop": popular, "order": order,
            },
        )
