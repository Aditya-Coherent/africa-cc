"""Per-user company score — freshness (0-50) + product-relevance (0-50) = 0-100.

Computed lazily on read. A SavedCompany row is considered fresh for 24h after
`score_updated_at`; beyond that the next read triggers a recompute.

Relevance uses cached `Product.embedding` vectors (text-embedding-3-small, 1536d)
and a fresh embedding of the company's text. Max cosine similarity across the
user's products is scaled to 0-50.

Freshness decays from the most recent event date: 0d=50, 7d=40, 30d=25, 90d=10,
>180d=0. Falls back to `last_searched_at` when `most_recent_event_date` is empty.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone, timedelta
from typing import Optional

from openai import OpenAI
from sqlalchemy.orm import Session

from backend.config import get_settings
from backend.database import SavedCompany, Product, UserProfile

EMBED_MODEL = "text-embedding-3-small"
SCORE_TTL = timedelta(hours=24)
MAX_COMPANY_CHARS = 4000


def _client() -> Optional[OpenAI]:
    key = get_settings().openai_api_key
    if not key:
        return None
    return OpenAI(api_key=key)


def _build_company_text(c: SavedCompany) -> str:
    parts = [
        c.company_name or "",
        c.industry or "",
        c.description or "",
    ]
    for field in ("sub_industries", "products_services", "recent_articles", "live_news"):
        raw = getattr(c, field, None)
        if not raw:
            continue
        try:
            items = json.loads(raw)
        except Exception:
            continue
        for it in items[:6]:
            if isinstance(it, str):
                parts.append(it)
            elif isinstance(it, dict):
                # article-shaped: pull title/summary
                for k in ("title", "headline", "summary", "name"):
                    v = it.get(k)
                    if v:
                        parts.append(str(v))
                        break
    text = "\n".join(p for p in parts if p).strip()
    return text[:MAX_COMPANY_CHARS]


def _build_product_text(p: Product) -> str:
    parts = [p.name or "", p.category or "", p.description or ""]
    for field in ("target_industries", "use_cases"):
        val = getattr(p, field, None) or []
        if isinstance(val, list):
            parts.extend(str(x) for x in val)
    return "\n".join(p for p in parts if p).strip()[:MAX_COMPANY_CHARS]


def _embed(client: OpenAI, text: str) -> Optional[list[float]]:
    if not text:
        return None
    try:
        resp = client.embeddings.create(model=EMBED_MODEL, input=text[:8000])
        return resp.data[0].embedding
    except Exception:
        return None


def _embed_batch(client: OpenAI, texts: list[str]) -> list[Optional[list[float]]]:
    """Batch-embed a list of texts; preserves order. Empty strings → None."""
    out: list[Optional[list[float]]] = [None] * len(texts)
    idx_nonempty = [i for i, t in enumerate(texts) if t]
    if not idx_nonempty:
        return out
    try:
        resp = client.embeddings.create(
            model=EMBED_MODEL,
            input=[texts[i][:8000] for i in idx_nonempty],
        )
        for k, i in enumerate(idx_nonempty):
            out[i] = resp.data[k].embedding
    except Exception:
        pass
    return out


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def _most_recent_event_date(c: SavedCompany) -> Optional[datetime]:
    # Prefer the explicit field, fall back to parsing recent_articles dates.
    raw = (c.most_recent_event_date or "").strip()
    if raw:
        try:
            return datetime.strptime(raw[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except Exception:
            pass
    try:
        arts = json.loads(c.recent_articles or "[]")
    except Exception:
        arts = []
    best: Optional[datetime] = None
    for a in arts:
        if not isinstance(a, dict):
            continue
        for k in ("published_at", "date", "published_date"):
            v = a.get(k)
            if not v:
                continue
            try:
                dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if best is None or dt > best:
                    best = dt
            except Exception:
                continue
    return best


def freshness_score(c: SavedCompany) -> int:
    """0-50 based on days since the most recent event."""
    dt = _most_recent_event_date(c)
    if dt is None:
        # Fall back to last_searched_at as a weak signal.
        dt = c.last_searched_at
        if dt is None:
            return 0
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
    days = (datetime.now(timezone.utc) - dt).days
    # Piecewise-linear decay.
    if days <= 0:
        return 50
    if days <= 7:
        return int(50 - (days / 7) * 10)        # 50 → 40
    if days <= 30:
        return int(40 - ((days - 7) / 23) * 15) # 40 → 25
    if days <= 90:
        return int(25 - ((days - 30) / 60) * 15) # 25 → 10
    if days <= 180:
        return int(10 - ((days - 90) / 90) * 10) # 10 → 0
    return 0


def _ensure_product_vectors(session: Session, products: list[Product], client: OpenAI) -> list[list[float]]:
    """Read cached Product.embedding; compute and persist any that are missing."""
    vecs: list[list[float]] = []
    dirty = False
    for p in products:
        emb = p.embedding
        if isinstance(emb, list) and len(emb) > 0:
            vecs.append(emb)
            continue
        text = _build_product_text(p)
        v = _embed(client, text)
        if v:
            p.embedding = v
            p.updated_at = datetime.now(timezone.utc)
            vecs.append(v)
            dirty = True
    if dirty:
        try:
            session.commit()
        except Exception:
            session.rollback()
    return vecs


def _relevance_score(company_vec: list[float], product_vecs: list[list[float]]) -> int:
    if not company_vec or not product_vecs:
        return 0
    best = max((_cosine(company_vec, v) for v in product_vecs), default=0.0)
    # text-embedding-3-small sims for semantically related business text
    # typically land in 0.15 – 0.55. Stretch that range to 0–50 so the
    # score actually discriminates.
    stretched = (best - 0.15) / (0.55 - 0.15)
    stretched = max(0.0, min(1.0, stretched))
    return int(round(stretched * 50))


def _is_fresh(c: SavedCompany) -> bool:
    if c.score_updated_at is None or c.score is None:
        return False
    updated = c.score_updated_at
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - updated) < SCORE_TTL


def score_saved_companies(
    session: Session,
    auth_user_id: str,
    companies: list[SavedCompany],
) -> None:
    """Lazily compute + persist score for each company. Skips fresh rows.

    Safe to call with no auth_user_id / no products / no API key — in those
    cases scoring is skipped and existing scores remain untouched.
    """
    stale = [c for c in companies if not _is_fresh(c)]
    if not stale:
        return

    if not auth_user_id:
        return

    client = _client()
    if client is None:
        return

    # Resolve the legacy UserProfile.profile_id that owns Product rows.
    # `auth_user_id` is the Auth0 `sub`; Products are keyed by profile_id.
    profile = (
        session.query(UserProfile)
        .filter(UserProfile.auth_user_id == auth_user_id)
        .first()
    )
    if profile is None:
        profile = (
            session.query(UserProfile)
            .filter(UserProfile.profile_id == auth_user_id)
            .first()
        )
    if profile is None:
        return

    products = (
        session.query(Product)
        .filter(Product.profile_id == profile.profile_id)
        .all()
    )
    if not products:
        return

    product_vecs = _ensure_product_vectors(session, products, client)
    if not product_vecs:
        return

    # Batch-embed stale companies in chunks of 2.
    BATCH = 2
    now = datetime.now(timezone.utc)
    dirty = False
    for start in range(0, len(stale), BATCH):
        batch = stale[start:start + BATCH]
        texts = [_build_company_text(c) for c in batch]
        vecs = _embed_batch(client, texts)
        for c, cvec in zip(batch, vecs):
            if not cvec:
                continue
            fresh = freshness_score(c)
            rel = _relevance_score(cvec, product_vecs)
            c.score_freshness = fresh
            c.score_relevance = rel
            c.score = fresh + rel
            c.score_updated_at = now
            dirty = True
    if dirty:
        try:
            session.commit()
        except Exception:
            session.rollback()
