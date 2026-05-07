"""Region registry — load keyword/feed/industry config by region slug."""
from __future__ import annotations

from typing import Any


def load_region(region: str) -> Any:
    """Return the region module for the given slug (e.g. 'india', 'africa').

    Falls back to India if the slug is unrecognised.
    """
    slug = (region or "india").lower().strip()
    if slug == "africa":
        from backend.regions import africa
        return africa
    # default
    from backend.regions import india
    return india
