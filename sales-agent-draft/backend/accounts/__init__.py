"""
Accounts package — per-user product layer.

Contains:
  auth     — Auth0 JWT verification + sync-user
  credits  — balance, reserve/deduct, free grants, HTTP 402 gate
  email    — Nylas OAuth, send, tracking webhook
  billing  — subscription plans, user plan, credit packs
  models   — SQLAlchemy tables for all of the above
  schemas  — Pydantic response models
  seed     — idempotent reference data (plans, packs, pricing)
  wiring   — single entry point that mounts all routers + rate limiter

Integration — the top-level app.py does this (backend/main.py is left untouched):
    from backend.main import app
    from backend.accounts.wiring import wire
    wire(app)
"""
