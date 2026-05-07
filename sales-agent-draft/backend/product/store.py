"""Product Block — CRUD wrapper around the products table.

This is the canonical source of truth for user-owned product data. Replaces
direct reads of UserProfile.profile_json["own_products"]. The legacy JSON blob
is still written by api/profiles.py for backward compatibility, but new code
should always go through product_store.

Migration helper: ensure_products_migrated(profile_id) is idempotent — call it
on first read to backfill the products table from the legacy JSON.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any

from backend.database import get_session, Product, UserProfile

logger = logging.getLogger(__name__)


# ── Helpers ──────────────────────────────────────────────────────────────

def _make_product_id(profile_id: str, name: str) -> str:
    """Stable, deterministic ID so re-running migration is idempotent."""
    raw = f"{profile_id}::{name.strip().lower()}"
    return f"prod_{hashlib.sha256(raw.encode()).hexdigest()[:16]}"


def _coerce_list(v: Any) -> list:
    if v is None:
        return []
    if isinstance(v, list):
        return v
    if isinstance(v, str):
        return [v] if v else []
    return []


def _row_to_dict(p: Product) -> dict:
    return {
        "id": p.id,
        "profile_id": p.profile_id,
        "name": p.name,
        "category": p.category or "",
        "description": p.description or "",
        "target_industries": p.target_industries or [],
        "pain_points_solved": p.pain_points_solved or [],
        "use_cases": p.use_cases or [],
        "differentiators": p.differentiators or [],
        "proof_points": p.proof_points or [],
        "target_size_band": p.target_size_band or "",
        "target_regions": p.target_regions or [],
        "created_at": p.created_at.isoformat() if p.created_at else "",
        "updated_at": p.updated_at.isoformat() if p.updated_at else "",
    }


# ── Public CRUD ──────────────────────────────────────────────────────────

def list_products(profile_id: str) -> list[dict]:
    """Return all products belonging to a profile, oldest first.

    Auto-runs migration on first call so existing UserProfile JSON blobs are
    pulled into the products table without requiring manual intervention.
    """
    ensure_products_migrated(profile_id)
    sess = get_session()
    try:
        rows = (
            sess.query(Product)
            .filter(Product.profile_id == profile_id)
            .order_by(Product.created_at.asc())
            .all()
        )
        return [_row_to_dict(r) for r in rows]
    finally:
        sess.close()


def get_product(product_id: str) -> dict | None:
    sess = get_session()
    try:
        p = sess.query(Product).filter(Product.id == product_id).first()
        return _row_to_dict(p) if p else None
    finally:
        sess.close()


def upsert_product(profile_id: str, data: dict) -> dict:
    """Insert or update a product. Idempotent on (profile_id, name).

    `data` accepts any of the legacy own_products keys plus the new ones.
    """
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("product name required")

    pid = data.get("id") or _make_product_id(profile_id, name)
    sess = get_session()
    try:
        p = sess.query(Product).filter(Product.id == pid).first()
        now = datetime.now(timezone.utc)
        if p is None:
            p = Product(
                id=pid,
                profile_id=profile_id,
                name=name,
                category=data.get("category", ""),
                description=data.get("description", ""),
                target_industries=_coerce_list(data.get("target_industries")),
                pain_points_solved=_coerce_list(data.get("pain_points_solved")),
                use_cases=_coerce_list(data.get("use_cases")),
                differentiators=_coerce_list(data.get("differentiators")),
                proof_points=_coerce_list(data.get("proof_points")),
                target_size_band=data.get("target_size_band", ""),
                target_regions=_coerce_list(data.get("target_regions")),
                created_at=now,
                updated_at=now,
            )
            sess.add(p)
        else:
            p.name = name
            if "category" in data: p.category = data["category"]
            if "description" in data: p.description = data["description"]
            if "target_industries" in data: p.target_industries = _coerce_list(data["target_industries"])
            if "pain_points_solved" in data: p.pain_points_solved = _coerce_list(data["pain_points_solved"])
            if "use_cases" in data: p.use_cases = _coerce_list(data["use_cases"])
            if "differentiators" in data: p.differentiators = _coerce_list(data["differentiators"])
            if "proof_points" in data: p.proof_points = _coerce_list(data["proof_points"])
            if "target_size_band" in data: p.target_size_band = data["target_size_band"]
            if "target_regions" in data: p.target_regions = _coerce_list(data["target_regions"])
            p.updated_at = now
        sess.commit()
        return _row_to_dict(p)
    finally:
        sess.close()


def delete_product(product_id: str) -> bool:
    sess = get_session()
    try:
        p = sess.query(Product).filter(Product.id == product_id).first()
        if not p:
            return False
        sess.delete(p)
        sess.commit()
        return True
    finally:
        sess.close()


# ── Migration ────────────────────────────────────────────────────────────

def ensure_products_migrated(profile_id: str) -> int:
    """Backfill the products table from UserProfile.profile_json['own_products'].

    Idempotent: if a product with the same deterministic ID already exists,
    skip it. Returns the number of products inserted.
    """
    sess = get_session()
    try:
        prof = sess.query(UserProfile).filter(UserProfile.profile_id == profile_id).first()
        if not prof:
            return 0
        raw = prof.profile_json or "{}"
        try:
            data = raw if isinstance(raw, dict) else json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            return 0
        own = data.get("own_products") or []
        if not isinstance(own, list) or not own:
            return 0

        inserted = 0
        for entry in own:
            if not isinstance(entry, dict):
                continue
            name = (entry.get("name") or "").strip()
            if not name:
                continue
            pid = _make_product_id(profile_id, name)
            if sess.query(Product).filter(Product.id == pid).first():
                continue  # already migrated
            now = datetime.now(timezone.utc)
            sess.add(Product(
                id=pid,
                profile_id=profile_id,
                name=name,
                category=entry.get("category", ""),
                description=entry.get("description", ""),
                target_industries=_coerce_list(entry.get("target_industries")),
                pain_points_solved=_coerce_list(entry.get("pain_points_solved")),
                use_cases=_coerce_list(entry.get("use_cases")),
                differentiators=_coerce_list(entry.get("differentiators")),
                proof_points=_coerce_list(entry.get("proof_points")),
                target_size_band=entry.get("target_size_band", ""),
                target_regions=_coerce_list(entry.get("target_regions")),
                created_at=now,
                updated_at=now,
            ))
            inserted += 1
        if inserted:
            sess.commit()
            logger.info("Migrated %d products to table for profile %s", inserted, profile_id)
        return inserted
    finally:
        sess.close()


def get_products_summary(profile_id: str, max_chars: int = 600) -> str:
    """One-paragraph summary of the user's products. Used by the prequalifier
    and other LLM gates that need product context without the full catalog."""
    products = list_products(profile_id)
    if not products:
        return "(no products configured)"
    bits = []
    for p in products[:8]:
        line = f"{p['name']}"
        if p.get("description"):
            line += f": {p['description'][:120]}"
        bits.append(line)
    summary = " | ".join(bits)
    return summary[:max_chars]
