"""Tests for backend/utils/domain.py — normalize, validate, and SSRF-safe fetch.

safe_fetch is the SSRF guard for the onboarding endpoint: each redirect hop
must re-pass validate_domain (DNS-resolves + private-range check) before the
request is actually made. A redirect to 169.254.169.254 or 127.0.0.1 must
raise ValueError before a second network call is issued.
"""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.utils.domain import (
    _is_private_ip,
    normalize_domain,
    safe_fetch,
    validate_domain,
)


# ── normalize_domain ──────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "raw, expected",
    [
        ("acme.com", "acme.com"),
        ("https://acme.com", "acme.com"),
        ("http://acme.com/products", "acme.com"),
        ("https://www.acme.com:443/x", "www.acme.com"),
        ("  ACME.COM  ", "acme.com"),
    ],
)
def test_normalize_domain(raw: str, expected: str) -> None:
    assert normalize_domain(raw) == expected


# ── validate_domain ───────────────────────────────────────────────────────────

def test_validate_domain_rejects_localhost() -> None:
    with pytest.raises(ValueError):
        validate_domain("localhost")


def test_validate_domain_rejects_dotinternal() -> None:
    with pytest.raises(ValueError):
        validate_domain("svc.internal")
    with pytest.raises(ValueError):
        validate_domain("foo.local")


def test_validate_domain_rejects_literal_private_ip() -> None:
    for ip in ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1"]:
        with pytest.raises(ValueError):
            validate_domain(ip)


def test_validate_domain_rejects_domain_resolving_to_private() -> None:
    # Simulate a public-looking domain whose DNS resolves to a private IP
    # (classic DNS-rebinding / sneaky-A-record attack).
    with patch("backend.utils.domain.socket.getaddrinfo") as gai:
        gai.return_value = [(0, 0, 0, "", ("10.0.0.1", 0))]
        with pytest.raises(ValueError, match="private address"):
            validate_domain("evil.example")


def test_validate_domain_accepts_public() -> None:
    with patch("backend.utils.domain.socket.getaddrinfo") as gai:
        gai.return_value = [(0, 0, 0, "", ("93.184.216.34", 0))]
        validate_domain("example.com")  # should not raise


# ── _is_private_ip ────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "ip, expected",
    [
        ("127.0.0.1", True),
        ("10.0.0.1", True),
        ("169.254.169.254", True),
        ("192.168.0.1", True),
        ("172.16.0.1", True),
        ("::1", True),
        ("93.184.216.34", False),
        ("8.8.8.8", False),
        ("not-an-ip", False),
    ],
)
def test_is_private_ip(ip: str, expected: bool) -> None:
    assert _is_private_ip(ip) is expected


# ── safe_fetch SSRF redirect guard ────────────────────────────────────────────

def _mock_response(status_code: int, headers: dict | None = None) -> MagicMock:
    resp = MagicMock(spec=httpx.Response)
    resp.status_code = status_code
    resp.headers = headers or {}
    resp.text = ""
    return resp


def _make_client_ctx(get_mock: AsyncMock) -> MagicMock:
    client_instance = MagicMock()
    client_instance.get = get_mock
    ctx = MagicMock()
    ctx.__aenter__ = AsyncMock(return_value=client_instance)
    ctx.__aexit__ = AsyncMock(return_value=False)
    return ctx


def test_safe_fetch_blocks_redirect_to_metadata_ip() -> None:
    """A 302 pointing at 169.254.169.254 (AWS metadata) must be rejected
    before a second network call is made."""
    public_addr = [(0, 0, 0, "", ("93.184.216.34", 0))]
    private_addr = [(0, 0, 0, "", ("169.254.169.254", 0))]

    def fake_getaddrinfo(host, *a, **kw):
        if host == "evil.example":
            return public_addr
        if host == "169.254.169.254":
            return private_addr
        raise AssertionError(f"unexpected host resolved: {host}")

    get_mock = AsyncMock(return_value=_mock_response(
        302, headers={"location": "http://169.254.169.254/latest/meta-data/"}
    ))

    with patch("backend.utils.domain.socket.getaddrinfo", side_effect=fake_getaddrinfo), \
         patch("backend.utils.domain.httpx.AsyncClient", return_value=_make_client_ctx(get_mock)):
        with pytest.raises(ValueError):
            asyncio.run(safe_fetch("https://evil.example"))

    # First hop issued a real GET; second hop (to private IP) must be blocked
    # by validate_domain before reaching httpx.
    assert get_mock.await_count == 1


def test_safe_fetch_blocks_disallowed_scheme() -> None:
    with pytest.raises(ValueError, match="scheme"):
        asyncio.run(safe_fetch("file:///etc/passwd"))
    with pytest.raises(ValueError, match="scheme"):
        asyncio.run(safe_fetch("gopher://internal-thing/"))


def test_safe_fetch_follows_clean_redirect_chain() -> None:
    """http://example.com → https://example.com should succeed (both resolve public)."""
    public_addr = [(0, 0, 0, "", ("93.184.216.34", 0))]
    responses = [
        _mock_response(301, headers={"location": "https://example.com/"}),
        _mock_response(200),
    ]
    get_mock = AsyncMock(side_effect=responses)

    with patch("backend.utils.domain.socket.getaddrinfo", return_value=public_addr), \
         patch("backend.utils.domain.httpx.AsyncClient", return_value=_make_client_ctx(get_mock)):
        resp = asyncio.run(safe_fetch("http://example.com"))

    assert resp.status_code == 200
    assert get_mock.await_count == 2
