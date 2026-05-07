"""Health check and settings endpoints."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends

from backend.api.schemas import MockModeResponse
from backend.accounts.auth import get_current_user
from backend.config import get_settings, get_runtime_setting, update_runtime_settings, reload_settings, _runtime_overrides

router = APIRouter()


@router.get("/health")
def health():
    settings = get_settings()
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "region": settings.region,
        "country_name": settings.country_name,
        "country": settings.country,
    }


@router.post("/settings/reload")
def reload_settings_endpoint(_user: dict = Depends(get_current_user)):
    """Reload settings from .env without restarting the server."""
    s = reload_settings()
    return {"reloaded": True, "region": s.region, "country_name": s.country_name, "country": s.country}


_ALLOWED_SETTINGS = {
    "country", "max_trends", "deep_enrichment_enabled", "max_contacts_per_company",
    "mock_mode", "target_article_count", "lookback_days", "news_lookback_days",
}


@router.post("/settings")
def update_settings(body: dict, _user: dict = Depends(get_current_user)):
    filtered = {k: v for k, v in body.items() if k in _ALLOWED_SETTINGS}
    if not filtered:
        return {"updated": {}, "current": {}, "rejected": list(body.keys())}
    applied = update_runtime_settings(filtered)
    settings = get_settings()
    current = {
        "country": settings.country,
        "max_trends": settings.max_trends,
        "deep_enrichment_enabled": settings.deep_enrichment_enabled,
        "max_contacts_per_company": settings.max_contacts_per_company,
    }
    current.update(_runtime_overrides)
    return {"updated": applied, "current": current}


@router.get("/api/v1/settings/mock-mode", response_model=MockModeResponse)
def get_mock_mode():
    settings = get_settings()
    mock_enabled = get_runtime_setting("mock_mode")
    if mock_enabled is None:
        mock_enabled = settings.mock_mode
    return MockModeResponse(
        enabled=bool(mock_enabled),
        selected_recording="",
        available_recordings=[],
        recommendation="Toggle mock mode to use pre-recorded pipeline data.",
    )


@router.post("/api/v1/settings/mock-mode", response_model=MockModeResponse)
def set_mock_mode(body: dict, _user: dict = Depends(get_current_user)):
    enabled = body.get("enabled", False)
    update_runtime_settings({"mock_mode": enabled})
    return MockModeResponse(
        enabled=bool(enabled),
        selected_recording=body.get("recording", ""),
        available_recordings=[],
        recommendation="Mock mode " + ("enabled" if enabled else "disabled") + ".",
    )
