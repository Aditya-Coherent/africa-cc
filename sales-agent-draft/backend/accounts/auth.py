"""
Auth module — JWT verification (Auth0 RS256 / JWKS) + sync-user endpoint.

Exports:
    get_current_user  — FastAPI dependency, returns {user_id, email, name}
    router            — APIRouter, prefix="/auth", tag="Auth"
"""
from __future__ import annotations

import hmac
import json
import os
import time
from urllib.request import urlopen

from dotenv import load_dotenv
load_dotenv(override=False)  # load .env into os.environ early (no-op if already set)

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from jose.exceptions import ExpiredSignatureError, JWTClaimsError
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.accounts.db import get_db
from backend.accounts.ratelimit import limiter
from backend.accounts.schemas import SyncUserResponse

# ── Config ────────────────────────────────────────────────────────────────────

AUTH0_DOMAIN   = os.environ["AUTH0_DOMAIN"]
AUTH0_AUDIENCE = os.getenv("AUTH0_AUDIENCE", "")  # empty = proxy-header mode
ALGORITHMS     = ["RS256"]
JWKS_TTL       = int(os.getenv("JWKS_CACHE_TTL_SECONDS", "43200"))  # 12h default

# Custom claim namespace (set in Auth0 Post Login Action)
_CLAIM_NS = os.getenv("AUTH0_CLAIM_NAMESPACE", "https://coherentconnect.ai")

# Shared secret between Next.js proxy and backend — validates X-User-* headers
_PROXY_SECRET = os.environ.get("PROXY_SECRET", "")
if not _PROXY_SECRET:
    raise RuntimeError(
        "PROXY_SECRET must always be set — required to secure X-User-* header trust. "
        "Set PROXY_SECRET in your .env file."
    )

# Table name constants — validated against allowlist to prevent env-var SQL injection
import re as _re

def _safe_table(name: str, default: str) -> str:
    value = os.environ.get(name, default)
    if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise RuntimeError(f"Invalid table name '{value}' for env var {name!r}.")
    return value

T_USERS = _safe_table("USERS_TABLE", "users")

# ── JWKS cache ────────────────────────────────────────────────────────────────

_jwks_cache: dict | None = None
_jwks_fetched_at: float = 0.0


import logging as _log

def _fetch_jwks() -> dict:
    global _jwks_cache, _jwks_fetched_at
    url = f"https://{AUTH0_DOMAIN}/.well-known/jwks.json"
    try:
        data = json.loads(urlopen(url, timeout=5).read())
    except Exception as e:
        _log.getLogger(__name__).error("Failed to fetch JWKS from Auth0: %s", e)
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable. Please try again.",
        ) from e
    _jwks_cache = data
    _jwks_fetched_at = time.monotonic()
    return _jwks_cache


def _get_jwks(force: bool = False) -> dict:
    if force or _jwks_cache is None or (time.monotonic() - _jwks_fetched_at) > JWKS_TTL:
        return _fetch_jwks()
    return _jwks_cache


def _get_public_key(token: str, retry: bool = True):
    """Find RSA key matching token's kid. Auto-retries once on miss (handles key rotation)."""
    kid = jwt.get_unverified_header(token).get("kid")
    for key in _get_jwks()["keys"]:
        if key["kid"] == kid:
            return key
    if retry:
        for key in _get_jwks(force=True)["keys"]:
            if key["kid"] == kid:
                return key
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Unknown signing key — token may be from wrong Auth0 tenant",
    )


# ── Dependency ────────────────────────────────────────────────────────────────

_bearer = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """
    Identifies the authenticated user. Supports two modes:

    1. **JWT mode** (production): Bearer token is an Auth0 RS256 JWT — verified via JWKS.
       Active when AUTH0_AUDIENCE is set and a valid Bearer token is present.

    2. **Proxy-header mode** (when Auth0 API resource server not yet created):
       Next.js proxy forwards X-User-Id / X-User-Email / X-User-Name headers
       with a shared X-Proxy-Secret. Only trusted server-to-server — headers
       are never sent from the browser.
    """
    # ── Try JWT first ────────────────────────────────────────────────────────
    if creds and AUTH0_AUDIENCE:
        token = creds.credentials
        try:
            public_key = _get_public_key(token)
            payload = jwt.decode(
                token,
                public_key,
                algorithms=ALGORITHMS,
                audience=AUTH0_AUDIENCE,
                issuer=f"https://{AUTH0_DOMAIN}/",
            )
        except ExpiredSignatureError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
        except JWTClaimsError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token claims")
        except JWTError:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")

        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No sub in token")

        request.state.user_id = user_id
        return {
            "user_id": user_id,
            "email":   payload.get(f"{_CLAIM_NS}/email", ""),
            "name":    payload.get(f"{_CLAIM_NS}/name",  ""),
        }

    # ── Proxy-header fallback ────────────────────────────────────────────────
    proxy_secret = request.headers.get("X-Proxy-Secret", "")
    user_id      = request.headers.get("X-User-Id", "")

    if _PROXY_SECRET and proxy_secret and hmac.compare_digest(proxy_secret, _PROXY_SECRET) and user_id:
        request.state.user_id = user_id
        return {
            "user_id": user_id,
            "email":   request.headers.get("X-User-Email", ""),
            "name":    request.headers.get("X-User-Name", ""),
        }

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Missing or invalid authorization",
    )


# ── Router ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/sync-user",
    response_model=SyncUserResponse,
    summary="Sync authenticated user to DB",
    responses={
        200: {"description": "User upserted, free credits granted if due"},
        401: {"description": "Missing or invalid Bearer token"},
        429: {"description": "Rate limit exceeded"},
    },
)
@limiter.limit("20/minute")
def sync_user(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> SyncUserResponse:
    """
    Called server-side from Next.js dashboard layout immediately after sign-in.

    - Upserts the users row (id, email, name, updated_at)
    - Calls grant_free_monthly — grants 500 credits once per 30 days (atomic, race-safe)
    - Calls assign_free_plan — ensures user has a plan row

    All writes share one transaction — single commit, no partial state.
    """
    # Upsert user — detect insert vs update via xmax
    result = db.execute(
        text(f"""INSERT INTO {T_USERS}(id, email, name)
                VALUES(:uid, :email, :name)
                ON CONFLICT(id) DO UPDATE
                  SET email      = :email,
                      name       = :name,
                      updated_at = now()
                RETURNING (xmax = 0) AS inserted"""),
        {"uid": user["user_id"], "email": user["email"], "name": user["name"]},
    )
    is_new = result.fetchone()[0]

    # Import here to avoid circular imports at module load time
    from backend.accounts.credits import grant_free_monthly
    grant_free_monthly(db, user["user_id"])

    from backend.accounts.billing import assign_free_plan
    assign_free_plan(db, user["user_id"])

    db.commit()
    return SyncUserResponse(ok=True, is_new_user=is_new)
