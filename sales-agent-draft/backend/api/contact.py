"""Public contact-form endpoint — sends inbound messages via Brevo (Sendinblue).

Public (unauthenticated) on purpose so the marketing /contact page can reach it.
Defenses:
 - IP-based rate limit (5/hr) to throttle spam
 - Header-injection guards on every user-supplied field
 - Length caps before any network call
 - Brevo API key never logged or echoed in responses
"""
from __future__ import annotations

import html as _html
import logging
import os
import re
from collections import deque
from time import time
from typing import Deque

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Spam / abuse guards ──────────────────────────────────────────────────────

_RATE_WINDOW_S = 3600
_RATE_MAX = 5
_recent: dict[str, Deque[float]] = {}

# Reject obvious header-injection attempts: CR, LF, NUL.
_HEADER_INJECT_RE = re.compile(r"[\r\n\x00]")


def _client_ip(request: Request) -> str:
    # Trust X-Forwarded-For only if explicitly enabled; otherwise use the peer.
    if os.getenv("TRUST_FORWARDED_FOR", "false").lower() == "true":
        fwd = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
        if fwd:
            return fwd
    return request.client.host if request.client else "unknown"


def _rate_limited(ip: str) -> bool:
    now = time()
    q = _recent.setdefault(ip, deque())
    while q and q[0] < now - _RATE_WINDOW_S:
        q.popleft()
    if len(q) >= _RATE_MAX:
        return True
    q.append(now)
    return False


# ── Schema ───────────────────────────────────────────────────────────────────


_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class ContactRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200)
    subject: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("email")
    @classmethod
    def _email_shape(cls, v: str) -> str:
        v = v.strip()
        if not _EMAIL_RE.match(v):
            raise ValueError("invalid email")
        return v


# ── Brevo client ─────────────────────────────────────────────────────────────


def _brevo_send(
    *,
    to_email: str,
    to_name: str,
    reply_to_email: str,
    reply_to_name: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> None:
    api_key = os.getenv("BREVO_API_KEY", "")
    sender_email = os.getenv("SENDER_EMAIL", "")
    if not api_key or not sender_email:
        raise RuntimeError("Brevo not configured")

    sender_name = os.getenv("SENDER_NAME", "CoherentConnect")

    payload = {
        "sender": {"name": sender_name, "email": sender_email},
        "to": [{"email": to_email, "name": to_name}],
        "replyTo": {"email": reply_to_email, "name": reply_to_name},
        "subject": subject,
        "htmlContent": html_body,
        "textContent": text_body,
    }

    with httpx.Client(timeout=10.0) as client:
        res = client.post(
            "https://api.brevo.com/v3/smtp/email",
            headers={
                "api-key": api_key,
                "content-type": "application/json",
                "accept": "application/json",
            },
            json=payload,
        )
    if res.status_code >= 300:
        # Log the body for diagnostics; don't echo to the caller.
        logger.warning("Brevo send failed: status=%s body=%s", res.status_code, res.text[:500])
        raise RuntimeError("Brevo send failed")


# ── Route ────────────────────────────────────────────────────────────────────


@router.post("")
async def submit_contact(req: ContactRequest, request: Request) -> dict:
    if os.getenv("EMAIL_SENDING_ENABLED", "false").lower() != "true":
        # Don't lie about success — frontend can show "we'll be in touch".
        logger.info("contact form: EMAIL_SENDING_ENABLED is false; skipping send")
        return {"ok": True, "delivered": False}

    ip = _client_ip(request)
    if _rate_limited(ip):
        raise HTTPException(429, detail="Too many messages — please try again later.")

    # Defense in depth: pydantic already trims length, but block header injection
    # in any field we forward to Brevo (subject, name, reply-to).
    for field, val in (("name", req.name), ("subject", req.subject), ("email", str(req.email))):
        if _HEADER_INJECT_RE.search(val):
            raise HTTPException(400, detail=f"Invalid characters in {field}")

    # Compose. The TO address is our own support inbox; the user's email goes
    # only into reply-to so a single click in our inbox replies to them.
    test_mode = os.getenv("EMAIL_TEST_MODE", "false").lower() == "true"
    test_recipient = os.getenv("EMAIL_TEST_RECIPIENT", "")
    support_inbox = os.getenv("SUPPORT_EMAIL") or os.getenv("SENDER_EMAIL", "")
    to_email = test_recipient if test_mode and test_recipient else support_inbox
    if not to_email:
        raise HTTPException(503, detail="Contact endpoint not configured")

    # Plain-text + HTML versions. Escape every user field in HTML.
    safe_name = _html.escape(req.name)
    safe_email = _html.escape(str(req.email))
    safe_subject = _html.escape(req.subject)
    safe_message = _html.escape(req.message).replace("\n", "<br>")

    text_body = (
        f"New contact form submission\n\n"
        f"From: {req.name} <{req.email}>\n"
        f"Subject: {req.subject}\n\n"
        f"{req.message}\n"
    )
    html_body = f"""<!DOCTYPE html>
<html><body style="font-family:'Segoe UI',Roboto,Arial,sans-serif;background:#f5f5f0;padding:20px">
  <div style="max-width:600px;margin:0 auto;background:#fff;border-radius:10px;padding:24px">
    <div style="font-size:11px;font-weight:700;color:#b07030;letter-spacing:.1em;text-transform:uppercase;margin-bottom:8px">New contact form</div>
    <h2 style="margin:0 0 14px;font-size:18px;color:#2c2b23">{safe_subject}</h2>
    <table style="font-size:13px;color:#555;margin-bottom:16px">
      <tr><td style="padding:2px 8px 2px 0;color:#888">From:</td><td>{safe_name} &lt;{safe_email}&gt;</td></tr>
    </table>
    <div style="border-top:1px solid #eee;padding-top:14px;font-size:14px;line-height:1.7;color:#222;white-space:pre-wrap">{safe_message}</div>
  </div>
</body></html>"""

    subject_line = f"[Contact] {req.subject}"

    try:
        _brevo_send(
            to_email=to_email,
            to_name="Support",
            reply_to_email=str(req.email),
            reply_to_name=req.name,
            subject=subject_line,
            html_body=html_body,
            text_body=text_body,
        )
    except RuntimeError as e:
        if str(e) == "Brevo not configured":
            raise HTTPException(503, detail="Contact endpoint not configured")
        raise HTTPException(502, detail="Couldn't deliver your message. Please try again later.")

    return {"ok": True, "delivered": True}
