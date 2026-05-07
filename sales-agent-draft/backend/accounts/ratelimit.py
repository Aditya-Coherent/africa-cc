"""
Shared slowapi rate limiter for all accounts routers.

`configure_ratelimiter(app)` must run once before the routers are mounted —
backend/accounts/wiring.py:wire() handles this automatically. The function is
idempotent so it's safe to call multiple times.

Rate-key strategy: authenticated user_id (set on request.state by the auth
dependency) → X-Forwarded-For first hop → request.client.host.
"""
import os
from fastapi import Request
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

# Use authenticated user_id as key when available, fall back to IP
def _rate_key(request: Request) -> str:
    # JWT middleware sets request.state.user_id if auth succeeded
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return user_id
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


limiter = Limiter(
    key_func=_rate_key,
    default_limits=[os.getenv("RATE_LIMIT_DEFAULT", "200/minute")],
    storage_uri=os.getenv("RATE_LIMIT_STORAGE", "memory://"),
)


def configure_ratelimiter(app) -> None:
    """Attach limiter state + 429 handler to the FastAPI app. Safe to call multiple times."""
    if getattr(app.state, "limiter", None) is not None:
        return  # already configured — avoid double-registering the exception handler
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
