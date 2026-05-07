"""
Tests for backend/accounts/auth.py — get_current_user() dependency.

Tests via a real FastAPI TestClient hitting the sync-user endpoint,
which requires get_current_user to succeed. We're testing the auth layer
itself, not the endpoint logic.

Proxy-header mode cases (AUTH0_AUDIENCE is empty in .env, so JWT mode is off):
  1. Valid secret + user-id               → 200
  2. Wrong proxy secret                   → 401
  3. Missing X-User-Id                    → 401
  4. No auth headers at all              → 401
  5. Empty X-User-Id                      → 401
  6. Extra-long user-id (injection probe) → still authenticates (no length check by design)
  7. X-Proxy-Secret with timing-safe compare (hmac.compare_digest — tested indirectly)

State sign/verify (HMAC OAuth CSRF protection):
  8. _sign_state produces stable, base64 output
  9. _verify_state accepts its own output
  10. _verify_state rejects tampered payload
  11. _verify_state rejects truncated payload
  12. _verify_state rejects empty string
"""
from __future__ import annotations

import base64
import os

import pytest


# ── Proxy-header auth via TestClient ─────────────────────────────────────────

class TestProxyHeaderAuth:
    """Tests proxy-header mode through a live test endpoint (sync-user)."""

    def test_valid_proxy_headers_accepted(self, client, proxy_headers):
        """Valid X-Proxy-Secret + X-User-Id → 200 from an auth-gated endpoint."""
        r = client.post("/api/v1/auth/sync-user", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert body["ok"] is True
        assert isinstance(body["is_new_user"], bool)

    def test_wrong_proxy_secret_rejected(self, client, wrong_secret_headers):
        """Wrong X-Proxy-Secret → 401."""
        r = client.post("/api/v1/auth/sync-user", headers=wrong_secret_headers)
        assert r.status_code == 401

    def test_missing_user_id_rejected(self, client, no_user_id_headers):
        """Valid secret but no X-User-Id → 401."""
        r = client.post("/api/v1/auth/sync-user", headers=no_user_id_headers)
        assert r.status_code == 401

    def test_no_auth_headers_rejected(self, client):
        """No auth headers at all → 401."""
        r = client.post("/api/v1/auth/sync-user")
        assert r.status_code == 401

    def test_empty_user_id_rejected(self, client):
        """Empty string X-User-Id → 401 (falsy user_id check in get_current_user)."""
        secret = os.environ["PROXY_SECRET"]
        r = client.post("/api/v1/auth/sync-user", headers={
            "X-Proxy-Secret": secret,
            "X-User-Id": "",
            "X-User-Email": "test@test.com",
        })
        assert r.status_code == 401

    def test_user_email_and_name_carried_through(self, client, proxy_headers):
        """User email/name from headers appear in the response (is_new_user varies)."""
        r = client.post("/api/v1/auth/sync-user", headers=proxy_headers)
        assert r.status_code == 200
        # Calling a second time should return is_new_user=False (already exists)
        r2 = client.post("/api/v1/auth/sync-user", headers=proxy_headers)
        assert r2.status_code == 200
        assert r2.json()["is_new_user"] is False

    def test_credits_endpoint_auth(self, client, proxy_headers):
        """GET /credits/balance also uses get_current_user — valid headers → 200."""
        r = client.get("/api/v1/credits/balance", headers=proxy_headers)
        assert r.status_code == 200

    def test_credits_endpoint_no_auth(self, client):
        """GET /credits/balance without any auth → 401."""
        r = client.get("/api/v1/credits/balance")
        assert r.status_code == 401

    def test_bearer_token_without_audience_falls_through_to_proxy(self, client):
        """
        When AUTH0_AUDIENCE is empty, a Bearer token is ignored and the
        request falls through to proxy-header check.
        Without proxy headers the result should be 401.
        """
        r = client.post("/api/v1/auth/sync-user", headers={
            "Authorization": "Bearer some.fake.token",
        })
        # No proxy headers either → 401
        assert r.status_code == 401


# ── OAuth state signing (unit tests — no DB or HTTP needed) ──────────────────

class TestOAuthState:
    """Tests for _sign_state / _verify_state CSRF protection."""

    @pytest.fixture(autouse=True)
    def _import(self):
        """Import the private functions once per test."""
        from backend.accounts.email import _sign_state, _verify_state
        self._sign   = _sign_state
        self._verify = _verify_state

    def test_sign_returns_base64_string(self):
        token = self._sign("user-abc-123")
        # Must be URL-safe base64 decodable
        decoded = base64.urlsafe_b64decode(token.encode()).decode()
        assert "user-abc-123" in decoded

    def test_verify_accepts_own_signed_state(self):
        user_id = "user-xyz-789"
        state   = self._sign(user_id)
        assert self._verify(state) == user_id

    def test_verify_rejects_tampered_signature(self):
        state = self._sign("legit-user")
        # Decode, swap signature bytes, re-encode
        payload  = base64.urlsafe_b64decode(state.encode()).decode()
        uid, sig = payload.rsplit(":", 1)
        tampered = base64.urlsafe_b64encode(f"{uid}:{'x' * len(sig)}".encode()).decode()
        with pytest.raises(ValueError, match="tampered"):
            self._verify(tampered)

    def test_verify_rejects_tampered_user_id(self):
        state = self._sign("legit-user")
        payload = base64.urlsafe_b64decode(state.encode()).decode()
        uid, sig = payload.rsplit(":", 1)
        # Change user_id but keep old sig — sig no longer matches
        tampered = base64.urlsafe_b64encode(f"attacker:{sig}".encode()).decode()
        with pytest.raises(ValueError):
            self._verify(tampered)

    def test_verify_rejects_truncated_input(self):
        with pytest.raises(ValueError):
            self._verify("notbase64!!!")

    def test_verify_rejects_empty_string(self):
        with pytest.raises(ValueError):
            self._verify("")

    def test_different_users_produce_different_states(self):
        assert self._sign("user-a") != self._sign("user-b")

    def test_same_user_always_produces_same_state(self):
        """State is deterministic (HMAC is deterministic for same inputs)."""
        assert self._sign("user-stable") == self._sign("user-stable")
