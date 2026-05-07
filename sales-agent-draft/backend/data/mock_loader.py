from __future__ import annotations
import json
from pathlib import Path
from typing import Any


class MockDataLoader:
    def __init__(self, mock_dir: str = "backend/data/mock", mode: str = "industry_first"):
        import logging
        logger = logging.getLogger(__name__)

        # Map mode to appropriate mock directory
        mode_dir_map = {
            "industry_first": "MOCK_industry_first",
            "company_first": "MOCK_company_first",
            "product_first": "MOCK_product_first",
            "report_driven": "MOCK_product_first",  # backward compat
        }
        mode_dir = mode_dir_map.get(mode, "MOCK_industry_first")

        # Resolve to absolute path, starting from this file's directory
        base_dir = Path(__file__).parent
        self._dir = base_dir / mode_dir

        if not self._dir.exists():
            # Fallback to generic mock dir if mode-specific doesn't exist
            self._dir = base_dir / "mock"

        logger.info(f"[MockDataLoader] Mode={mode}, Loading from: {self._dir}")
        self._cache: dict[str, Any] = {}

    def load(self, name: str) -> Any:
        if name not in self._cache:
            with open(self._dir / f"{name}.json", encoding="utf-8") as f:
                self._cache[name] = json.load(f)
        return self._cache[name]

    def exists(self, name: str) -> bool:
        return (self._dir / f"{name}.json").exists()
