"""
Shared pytest fixtures for CoherentConnect backend tests.

Loading order matters:
  1. load_dotenv() must run BEFORE any backend.accounts.* import
     (those modules read AUTH0_DOMAIN, NYLAS_*, PROXY_SECRET etc. at import time)
  2. TestClient is created once per session — reuses real Postgres connection
"""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from dotenv import load_dotenv

# Step 1 — populate os.environ before any backend import
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from fastapi.testclient import TestClient  # noqa: E402  (must be after load_dotenv)


# ── App fixture (session-scoped — import app once) ───────────────────────────

@pytest.fixture(scope="session")
def app():
    """Full FastAPI app with all routes, real Postgres, wired accounts layer."""
    # Import here so load_dotenv already ran before backend.accounts.* are imported
    from backend.main import app as _app  # noqa: PLC0415
    return _app


@pytest.fixture(scope="session")
def client(app):
    """Persistent TestClient for integration tests. Reuses the real DB."""
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


# ── Auth fixtures ────────────────────────────────────────────────────────────

TEST_USER_ID    = "tdd-test-user-00001"
TEST_USER_EMAIL = "tdd@test.coherentconnect.local"
TEST_USER_NAME  = "TDD Test User"


@pytest.fixture
def proxy_headers() -> dict[str, str]:
    """Valid proxy-header auth for TEST_USER_ID. Mirrors what Next.js proxy sends."""
    secret = os.environ.get("PROXY_SECRET", "")
    assert secret, "PROXY_SECRET must be in .env for tests to run"
    return {
        "X-User-Id":     TEST_USER_ID,
        "X-User-Email":  TEST_USER_EMAIL,
        "X-User-Name":   TEST_USER_NAME,
        "X-Proxy-Secret": secret,
    }


@pytest.fixture
def wrong_secret_headers() -> dict[str, str]:
    return {
        "X-User-Id":      TEST_USER_ID,
        "X-User-Email":   TEST_USER_EMAIL,
        "X-Proxy-Secret": "wrong-secret-0000000000000000000000000000000000000000000000000000000000000",
    }


@pytest.fixture
def no_user_id_headers() -> dict[str, str]:
    """Valid secret but missing X-User-Id — should be rejected."""
    secret = os.environ["PROXY_SECRET"]
    return {
        "X-Proxy-Secret": secret,
        "X-User-Email":   TEST_USER_EMAIL,
    }


# ── Mock DB fixture for unit tests ────────────────────────────────────────────

@pytest.fixture
def mock_db():
    """
    A MagicMock that mimics sqlalchemy.orm.Session.
    Configure execute().fetchone() / fetchall() return values per test.
    """
    db = MagicMock()
    # execute() returns a result object; chain fetchone()/fetchall() on it
    db.execute.return_value.fetchone.return_value = None
    db.execute.return_value.fetchall.return_value = []
    return db
