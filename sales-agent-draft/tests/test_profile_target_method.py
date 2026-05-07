"""Unit tests for target_method resolution in _profile_to_response."""
from __future__ import annotations

import json

from backend.api.profiles import _profile_to_response
from backend.database import UserProfile


def _make(profile_json: dict) -> UserProfile:
    return UserProfile(
        profile_id="test",
        auth_user_id="u1",
        user_name="t",
        profile_json=json.dumps(profile_json),
    )


def test_target_method_explicit_company_first():
    r = _profile_to_response(_make({"target_method": "company_first"}))
    assert r.target_method == "company_first"


def test_target_method_explicit_industry_first():
    r = _profile_to_response(_make({"target_method": "industry_first"}))
    assert r.target_method == "industry_first"


def test_target_method_legacy_accounts_only():
    r = _profile_to_response(_make({
        "account_list": ["Acme"],
        "target_industries": [],
    }))
    assert r.target_method == "company_first"


def test_target_method_legacy_empty_defaults_to_industry_first():
    r = _profile_to_response(_make({}))
    assert r.target_method == "industry_first"


def test_target_method_legacy_both_populated_defaults_to_industry_first():
    r = _profile_to_response(_make({
        "account_list": ["Acme"],
        "target_industries": [{"display_name": "Tech"}],
    }))
    assert r.target_method == "industry_first"
