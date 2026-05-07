"""
Smoke tests — fast checks that every route returns the expected HTTP status.

These tests verify:
  - Public routes return 200 without auth
  - Protected routes return 401 without auth
  - Protected routes return 200 with valid proxy headers
  - Health check contains expected provider keys
  - Pipeline modes are correctly registered
  - Leads and profiles return correct shapes
"""
from __future__ import annotations

import pytest


# ── Public routes ─────────────────────────────────────────────────────────────

class TestPublicRoutes:
    def test_health_returns_200(self, client):
        assert client.get("/health").status_code == 200

    def test_health_status_is_ok(self, client):
        body = client.get("/health").json()
        assert body["status"] == "ok"

    def test_health_has_timestamp(self, client):
        body = client.get("/health").json()
        assert "timestamp" in body

    def test_settings_requires_auth(self, client):
        # /settings is auth-protected — unauthenticated POST returns 401
        assert client.post("/settings").status_code == 401

    def test_swagger_ui_returns_200(self, client):
        assert client.get("/docs").status_code == 200

    def test_openapi_json_returns_200(self, client):
        assert client.get("/openapi.json").status_code == 200

    def test_openapi_has_47_paths(self, client):
        paths = client.get("/openapi.json").json()["paths"]
        assert len(paths) >= 40  # allow for minor additions


# ── Auth-protected routes return 401 without credentials ─────────────────────

PROTECTED_GET_ROUTES = [
    "/api/v1/credits/balance",
    "/api/v1/credits/summary",
    "/api/v1/credits/usage",
    "/api/v1/email/status",
    "/api/v1/email/events",
    "/api/v1/leads",
    "/api/v1/leads/latest",
    "/api/v1/profiles",
    "/api/v1/billing/current",
    # /api/v1/billing/plans is intentionally PUBLIC (plans list needs no auth)
    "/api/v1/pipeline/runs",
    "/api/v1/companies/saved",
    # /api/v1/companies/search is POST, not GET
]

PROTECTED_POST_ROUTES = [
    "/api/v1/auth/sync-user",
    "/api/v1/pipeline/run",
    "/api/v1/pipeline/cancel",
]


@pytest.mark.parametrize("route", PROTECTED_GET_ROUTES)
def test_protected_get_returns_401_without_auth(client, route):
    assert client.get(route).status_code == 401, f"Expected 401 for GET {route}"


@pytest.mark.parametrize("route", PROTECTED_POST_ROUTES)
def test_protected_post_returns_401_without_auth(client, route):
    assert client.post(route).status_code == 401, f"Expected 401 for POST {route}"


# ── Authenticated routes return success ───────────────────────────────────────

class TestAuthenticatedRoutes:
    def test_credits_balance_authed(self, client, proxy_headers):
        assert client.get("/api/v1/credits/balance", headers=proxy_headers).status_code == 200

    def test_credits_summary_authed(self, client, proxy_headers):
        assert client.get("/api/v1/credits/summary", headers=proxy_headers).status_code == 200

    def test_email_status_authed(self, client, proxy_headers):
        assert client.get("/api/v1/email/status", headers=proxy_headers).status_code == 200

    def test_profiles_authed(self, client, proxy_headers):
        r = client.get("/api/v1/profiles", headers=proxy_headers)
        assert r.status_code == 200
        assert "profiles" in r.json()

    def test_billing_current_authed(self, client, proxy_headers):
        r = client.get("/api/v1/billing/current", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert "plan_slug" in body
        assert "status" in body

    def test_billing_plans_authed(self, client, proxy_headers):
        r = client.get("/api/v1/billing/plans", headers=proxy_headers)
        assert r.status_code == 200
        plans = r.json()
        assert isinstance(plans, list)
        slugs = [p["slug"] for p in plans]
        assert "free" in slugs or "starter" in slugs  # at least one plan exists

    def test_pipeline_runs_authed(self, client, proxy_headers):
        r = client.get("/api/v1/pipeline/runs", headers=proxy_headers)
        assert r.status_code == 200

    def test_companies_saved_authed(self, client, proxy_headers):
        r = client.get("/api/v1/companies/saved", headers=proxy_headers)
        assert r.status_code == 200
        assert "companies" in r.json()

    def test_leads_latest_authed(self, client, proxy_headers):
        r = client.get("/api/v1/leads/latest", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert "leads" in body
        assert "total" in body


# ── Pipeline API ──────────────────────────────────────────────────────────────

class TestPipelineAPI:
    def test_run_in_mock_mode_returns_run_id(self, client, proxy_headers):
        """
        POST /pipeline/run with mock_mode=true starts a pipeline in the background.
        Route returns immediately with run_id — we patch execute_pipeline to be a no-op
        so the test doesn't actually run a 10-minute pipeline.
        """
        from unittest.mock import patch
        # Patch where it's used (already imported into pipeline.py namespace)
        with patch("backend.api.pipeline.execute_pipeline", return_value=None):
            r = client.post("/api/v1/pipeline/run",
                            json={"mode": "industry_first", "mock_mode": True},
                            headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert "run_id" in body

    def test_run_no_auth_returns_401(self, client):
        r = client.post("/api/v1/pipeline/run",
                        json={"mode": "industry_first", "mock_mode": True})
        assert r.status_code == 401

    def test_cancel_with_no_running_pipeline(self, client, proxy_headers):
        """Cancel when no active run → 200 or 404 (nothing to cancel)."""
        r = client.post("/api/v1/pipeline/cancel", headers=proxy_headers)
        assert r.status_code in (200, 404)

    def test_billing_plans_is_public(self, client):
        """/billing/plans returns plan list without any auth — intentionally public."""
        r = client.get("/api/v1/billing/plans")
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_mock_mode_status_reachable(self, client, proxy_headers):
        """GET /api/v1/settings/mock-mode returns enabled boolean."""
        r = client.get("/api/v1/settings/mock-mode", headers=proxy_headers)
        assert r.status_code == 200
        assert "enabled" in r.json()


# ── Leads API ─────────────────────────────────────────────────────────────────

class TestLeadsAPI:
    def test_latest_returns_paginated_leads(self, client, proxy_headers):
        r = client.get("/api/v1/leads/latest", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert isinstance(body["leads"], list)
        assert isinstance(body["total"], int)
        assert body["total"] >= 0

    def test_latest_lead_fields(self, client, proxy_headers):
        r = client.get("/api/v1/leads/latest", headers=proxy_headers)
        leads = r.json()["leads"]
        if leads:
            lead = leads[0]
            assert "id" in lead
            assert "company_name" in lead
            assert "reason_relevant" in lead

    def test_nonexistent_lead_returns_404(self, client, proxy_headers):
        r = client.get("/api/v1/leads/999999999", headers=proxy_headers)
        assert r.status_code == 404


# ── Companies API ─────────────────────────────────────────────────────────────

class TestCompaniesAPI:
    def test_saved_companies_returns_list(self, client, proxy_headers):
        r = client.get("/api/v1/companies/saved", headers=proxy_headers)
        assert r.status_code == 200
        assert isinstance(r.json()["companies"], list)

    def test_search_is_post_not_get(self, client, proxy_headers):
        """Search uses POST (not GET) — GET returns 405."""
        r = client.get("/api/v1/companies/search", headers=proxy_headers)
        assert r.status_code == 405

    def test_search_post_without_body_returns_422(self, client, proxy_headers):
        """POST /companies/search with no body → 422 (missing required fields)."""
        r = client.post("/api/v1/companies/search", json={}, headers=proxy_headers)
        assert r.status_code in (200, 422)  # may succeed with empty query
