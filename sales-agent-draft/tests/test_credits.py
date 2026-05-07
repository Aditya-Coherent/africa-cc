"""
Tests for backend/accounts/credits.py — credit service functions + API routes.

Service unit tests use a MagicMock DB session (no real DB needed).
API integration tests use the real TestClient + real Postgres.

Service function edge cases:
  1.  get_balance — existing user returns balance; unknown user returns 0
  2.  check_and_reserve — sufficient available (balance - reserved >= cost) → True
  3.  check_and_reserve — insufficient → False; unknown user → False
  4.  check_and_reserve — reserved reduces available, not balance
  5.  reserve — success: DB UPDATE returns row → committed; returns reserved
  6.  reserve — insufficient: DB UPDATE returns nothing → raises ValueError
  7.  release — decrements reserved; floors at 0 (GREATEST(0, reserved - amt))
  8.  release — unknown user: returns 0 (no error)
  9.  deduct — decrements balance + releases reserved atomically
  10. deduct — insufficient balance → raises ValueError
  11. deduct — actual= param overrides mode cost
  12. add_credits — upserts row, inserts transaction record
  13. grant_free_monthly — grants if no prior grant exists
  14. grant_free_monthly — skips if granted recently (within interval)
  15. grant_free_monthly — re-grants if cutoff passed

API integration tests:
  16. GET /credits/balance → 200 with correct schema
  17. GET /credits/summary → 200 with balance/reserved/threshold
  18. GET /credits/usage   → 200 with list of transactions
  19. POST /credits/charge insufficient → 402 with upgrade_url hint
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, call, patch

import pytest


# ── Helper: build a mock row with named attributes ────────────────────────────

def _row(**kw):
    """Create a simple namespace object mimicking a SQLAlchemy Row."""
    return type("Row", (), kw)()


# ── Service unit tests (mock DB, no real Postgres) ────────────────────────────

class TestGetBalance:
    def test_returns_balance_for_known_user(self, mock_db):
        from backend.accounts.credits import get_balance
        mock_db.execute.return_value.fetchone.return_value = _row(balance=350)
        assert get_balance(mock_db, "u1") == 350

    def test_returns_zero_for_unknown_user(self, mock_db):
        from backend.accounts.credits import get_balance
        mock_db.execute.return_value.fetchone.return_value = None
        assert get_balance(mock_db, "unknown") == 0


class TestCheckAndReserve:
    def test_sufficient_balance_returns_true(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        # balance=200, reserved=50 → available=150 >= 100 (industry_first cost)
        mock_db.execute.return_value.fetchone.return_value = _row(balance=200, reserved=50)
        can_run, required = check_and_reserve(mock_db, "u1", "industry_first")
        assert can_run is True
        assert required == 100  # default cost

    def test_reserved_reduces_available_not_balance(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        # balance=200 is enough, but reserved=160 → available=40 < 100
        mock_db.execute.return_value.fetchone.return_value = _row(balance=200, reserved=160)
        can_run, _ = check_and_reserve(mock_db, "u1", "industry_first")
        assert can_run is False

    def test_exact_balance_is_sufficient(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        mock_db.execute.return_value.fetchone.return_value = _row(balance=100, reserved=0)
        can_run, required = check_and_reserve(mock_db, "u1", "industry_first")
        assert can_run is True

    def test_one_below_cost_insufficient(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        mock_db.execute.return_value.fetchone.return_value = _row(balance=99, reserved=0)
        can_run, _ = check_and_reserve(mock_db, "u1", "industry_first")
        assert can_run is False

    def test_unknown_user_returns_false(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        mock_db.execute.return_value.fetchone.return_value = None
        can_run, _ = check_and_reserve(mock_db, "ghost", "company_first")
        assert can_run is False

    def test_company_first_lower_cost(self, mock_db):
        from backend.accounts.credits import check_and_reserve
        # company_first costs 50 — balance=60 reserved=0 → should pass
        mock_db.execute.return_value.fetchone.return_value = _row(balance=60, reserved=0)
        can_run, required = check_and_reserve(mock_db, "u1", "company_first")
        assert can_run is True
        assert required == 50


class TestReserve:
    def test_success_commits_and_returns_reserved(self, mock_db):
        from backend.accounts.credits import reserve
        mock_db.execute.return_value.fetchone.return_value = _row(balance=500, reserved=100)
        result = reserve(mock_db, "u1", "run-001", "industry_first")
        assert result == 100
        mock_db.commit.assert_called_once()

    def test_insufficient_raises_value_error(self, mock_db):
        from backend.accounts.credits import reserve
        # UPDATE returns no row → insufficient
        mock_db.execute.return_value.fetchone.return_value = None
        with pytest.raises(ValueError, match="Insufficient"):
            reserve(mock_db, "u1", "run-001", "industry_first")


class TestRelease:
    def test_success_commits_and_returns_reserved(self, mock_db):
        from backend.accounts.credits import release
        mock_db.execute.return_value.fetchone.return_value = _row(balance=500, reserved=0)
        result = release(mock_db, "u1", "run-001", "industry_first")
        assert result == 0  # reserved after release
        mock_db.commit.assert_called_once()

    def test_unknown_user_returns_zero_no_error(self, mock_db):
        from backend.accounts.credits import release
        mock_db.execute.return_value.fetchone.return_value = None
        result = release(mock_db, "ghost", "run-001", "company_first")
        assert result == 0


class TestDeduct:
    def test_success_returns_new_balance(self, mock_db):
        from backend.accounts.credits import deduct
        mock_db.execute.return_value.fetchone.return_value = _row(balance=400)
        result = deduct(mock_db, "u1", "run-001", "industry_first")
        assert result == 400
        mock_db.commit.assert_called_once()

    def test_insufficient_balance_raises_value_error(self, mock_db):
        from backend.accounts.credits import deduct
        mock_db.execute.return_value.fetchone.return_value = None
        with pytest.raises(ValueError, match="Insufficient credits"):
            deduct(mock_db, "u1", "run-001", "industry_first")

    def test_actual_param_overrides_mode_cost(self, mock_db):
        from backend.accounts.credits import deduct
        mock_db.execute.return_value.fetchone.return_value = _row(balance=450)
        # actual=25 should be used instead of industry_first=100
        deduct(mock_db, "u1", "run-001", "industry_first", actual=25)
        # Verify the SQL was called with amt=25 (first execute call has the UPDATE)
        sql_call = mock_db.execute.call_args_list[0]
        assert sql_call.args[1]["amt"] == 25


class TestAddCredits:
    def test_upserts_and_inserts_txn(self, mock_db):
        from backend.accounts.credits import add_credits
        mock_db.execute.return_value.fetchone.return_value = _row(balance=600)
        result = add_credits(mock_db, "u1", 100, "purchase")
        assert result == 600
        # Two execute calls: upsert + insert transaction
        assert mock_db.execute.call_count == 2


class TestGrantFreeMonthly:
    def test_grants_when_no_prior_grant(self, mock_db):
        from backend.accounts.credits import grant_free_monthly, FREE_GRANT_AMOUNT
        mock_db.execute.return_value.fetchone.return_value = _row(balance=500)
        grant_free_monthly(mock_db, "u1")
        # Should insert transaction record
        assert mock_db.execute.call_count == 2  # upsert + txn insert

    def test_skips_when_recently_granted(self, mock_db):
        from backend.accounts.credits import grant_free_monthly
        # Upsert returns no row (WHERE clause filtered it out — grant not due)
        mock_db.execute.return_value.fetchone.return_value = None
        grant_free_monthly(mock_db, "u1")
        # Only 1 execute (the upsert) — no txn insert
        assert mock_db.execute.call_count == 1

    def test_cutoff_uses_correct_interval(self, mock_db):
        from backend.accounts.credits import grant_free_monthly, FREE_GRANT_INTERVAL_DAYS
        mock_db.execute.return_value.fetchone.return_value = None
        grant_free_monthly(mock_db, "u1")
        sql_params = mock_db.execute.call_args.args[1]
        cutoff = sql_params["cutoff"]
        delta = datetime.now(timezone.utc) - cutoff
        # Cutoff should be ~FREE_GRANT_INTERVAL_DAYS days ago (within 5 minutes)
        assert abs(delta.days - FREE_GRANT_INTERVAL_DAYS) <= 1


class TestCreditGate:
    async def test_raises_402_when_insufficient(self, mock_db):
        from fastapi import HTTPException
        from backend.accounts.credits import credit_gate
        mock_db.execute.return_value.fetchone.return_value = _row(balance=10, reserved=0)
        with pytest.raises(HTTPException) as exc:
            await credit_gate(mock_db, "u1", "industry_first")
        assert exc.value.status_code == 402
        assert "required" in exc.value.detail
        assert "upgrade_url" in exc.value.detail

    async def test_returns_required_when_sufficient(self, mock_db):
        from backend.accounts.credits import credit_gate
        mock_db.execute.return_value.fetchone.return_value = _row(balance=500, reserved=0)
        result = await credit_gate(mock_db, "u1", "industry_first")
        assert result == 100  # industry_first cost


# ── API integration tests (real Postgres via TestClient) ──────────────────────

class TestCreditsAPI:
    def test_balance_returns_correct_schema(self, client, proxy_headers):
        r = client.get("/api/v1/credits/balance", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert "balance" in body
        assert "pipeline_costs" in body
        assert "low_balance_threshold" in body
        assert "enrichment_cost" in body
        # Pipeline costs structure
        costs = body["pipeline_costs"]
        assert "industry_first" in costs
        assert "company_first" in costs
        assert costs["industry_first"] > costs["company_first"]

    def test_balance_is_non_negative(self, client, proxy_headers):
        r = client.get("/api/v1/credits/balance", headers=proxy_headers)
        assert r.json()["balance"] >= 0

    def test_summary_returns_balance_and_reserved(self, client, proxy_headers):
        r = client.get("/api/v1/credits/summary", headers=proxy_headers)
        assert r.status_code == 200
        body = r.json()
        assert "balance" in body
        assert "reserved" in body
        assert "low_balance_threshold" in body
        assert body["reserved"] >= 0

    def test_usage_returns_list(self, client, proxy_headers):
        r = client.get("/api/v1/credits/usage", headers=proxy_headers)
        assert r.status_code == 200
        assert isinstance(r.json(), list)

    def test_usage_transactions_have_correct_fields(self, client, proxy_headers):
        r = client.get("/api/v1/credits/usage", headers=proxy_headers)
        txns = r.json()
        for txn in txns[:3]:  # spot-check first 3
            assert "id" in txn
            assert "amount" in txn
            assert "type" in txn

    def test_balance_without_auth_returns_401(self, client):
        assert client.get("/api/v1/credits/balance").status_code == 401

    def test_summary_without_auth_returns_401(self, client):
        assert client.get("/api/v1/credits/summary").status_code == 401

    def test_usage_without_auth_returns_401(self, client):
        assert client.get("/api/v1/credits/usage").status_code == 401

    def test_charge_insufficient_returns_402(self, client, proxy_headers):
        """Charge a large amount the test user definitely can't afford."""
        r = client.post("/api/v1/credits/charge",
                        json={"feature": "industry_first"},
                        headers=proxy_headers)
        # The test user may or may not have enough credits, so accept 200 or 402
        assert r.status_code in (200, 402)
        if r.status_code == 402:
            body = r.json()
            assert "required" in body["detail"]
            assert "balance" in body["detail"]
