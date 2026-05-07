"""
Email module — Nylas v3 OAuth, send, open/click/bounce webhook tracking.

Nylas client functions (import for direct use):
    get_oauth_url(user_id, redirect_uri) -> str
    exchange_code_for_grant(code, redirect_uri, state) -> ({grant_id}, user_id)
    send_email(grant_id, to_email, to_name, subject, body) -> message_id
    verify_webhook_signature(body, secret, signature) -> bool

Router: prefix="/email", tag="Email"
    GET    /status | /connect | /callback | /events | /webhook
    DELETE /disconnect
    POST   /send/{lead_id} | /webhook
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as _html
import json as _json
import os
import re as _re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.accounts.db import get_db
from backend.accounts.auth import get_current_user
from backend.accounts.ratelimit import limiter
from backend.accounts.schemas import (
    ConnectResponse, EmailEvent, EmailStatusResponse,
    OkResponse, SendResponse,
)

# ── Config ────────────────────────────────────────────────────────────────────

FRONTEND_URL        = os.environ["FRONTEND_URL"]
NYLAS_STATE_SECRET  = os.environ["NYLAS_STATE_SECRET"]
# redirect_uri must be identical in both /connect (OAuth URL generation) and
# /callback (code exchange) — set NYLAS_REDIRECT_URI to match Nylas app config
NYLAS_REDIRECT_URI  = os.environ.get("NYLAS_REDIRECT_URI", f"{FRONTEND_URL}/api/email/callback")

def _safe_table(env_name: str, default: str) -> str:
    import re as _re
    value = os.environ.get(env_name, default)
    if not _re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise RuntimeError(f"Invalid table name '{value}' for env var {env_name!r}.")
    return value

T_GRANTS      = _safe_table("NYLAS_GRANTS_TABLE",   "nylas_grants")
T_EVENTS      = _safe_table("EMAIL_EVENTS_TABLE",   "email_events")
T_EMAIL_BAL   = _safe_table("EMAIL_BALANCE_TABLE",  "user_email_balance")
T_CREDITS     = _safe_table("CREDITS_TABLE",        "user_credits")
T_TXNS        = _safe_table("CREDITS_TXN_TABLE",    "credit_transactions")

EMAIL_SEND_CREDIT_COST = int(os.getenv("EMAIL_SEND_CREDIT_COST", "1"))

# Test-mode: all sends route to a single test inbox instead of the real lead email
_TEST_MODE      = os.getenv("EMAIL_TEST_MODE", "false").lower() == "true"
_TEST_RECIPIENT = os.getenv("EMAIL_TEST_RECIPIENT", "coherent2026@gmail.com")

# ── Nylas client (lazy-init to avoid import error when Nylas creds not set) ───

_nylas = None


def _get_nylas():
    global _nylas
    if _nylas is None:
        from nylas import Client
        _nylas = Client(
            api_key=os.environ["NYLAS_API_KEY"],
            api_uri=os.environ.get("NYLAS_API_URI", "https://api.us.nylas.com"),
        )
    return _nylas


# ── CSRF-safe OAuth state ─────────────────────────────────────────────────────

def _sign_state(user_id: str) -> str:
    """HMAC-sign state parameter to prevent user_id spoofing in OAuth callback."""
    sig = hmac.new(
        NYLAS_STATE_SECRET.encode(), user_id.encode(), hashlib.sha256
    ).hexdigest()[:16]
    return base64.urlsafe_b64encode(f"{user_id}:{sig}".encode()).decode()


def _verify_state(state: str) -> str:
    """Returns user_id if state is valid. Raises ValueError if tampered."""
    try:
        payload = base64.urlsafe_b64decode(state.encode()).decode()
        user_id, sig = payload.rsplit(":", 1)
        expected = hmac.new(
            NYLAS_STATE_SECRET.encode(), user_id.encode(), hashlib.sha256
        ).hexdigest()[:16]
        if not hmac.compare_digest(sig, expected):
            raise ValueError
        return user_id
    except Exception:
        raise ValueError("Invalid or tampered state parameter")


# ── Public client functions ───────────────────────────────────────────────────

def get_oauth_url(user_id: str, redirect_uri: str, provider: str | None = None) -> str:
    from nylas.models.auth import URLForAuthenticationConfig
    cfg: dict = {
        "client_id": os.environ["NYLAS_CLIENT_ID"],
        "redirect_uri": redirect_uri,
        "state": _sign_state(user_id),
        "access_type": "offline",
    }
    # Pass provider so Nylas skips its own picker and goes straight to the
    # selected OAuth provider (google, microsoft, icloud, imap, etc.)
    if provider:
        cfg["provider"] = provider
    config = URLForAuthenticationConfig(cfg)
    return _get_nylas().auth.url_for_oauth2(config)


def exchange_code_for_grant(code: str, redirect_uri: str, state: str) -> tuple[dict, str]:
    """Returns ({grant_id, email, provider}, verified_user_id). Raises ValueError if state is tampered."""
    from nylas.models.auth import CodeExchangeRequest
    user_id = _verify_state(state)
    exchange = _get_nylas().auth.exchange_code_for_token(
        CodeExchangeRequest({
            "client_id": os.environ["NYLAS_CLIENT_ID"],
            "redirect_uri": redirect_uri,
            "code": code,
        })
    )
    email = getattr(exchange, "email", "") or ""
    # Fetch grant details from Nylas to get the provider
    provider = "unknown"
    try:
        grant_obj = _get_nylas().grants.find(exchange.grant_id)
        provider = getattr(grant_obj.data, "provider", "unknown") or "unknown"
    except Exception:
        import logging as _log
        _log.getLogger(__name__).warning(
            "Failed to fetch Nylas grant provider for grant %s — storing 'unknown'",
            exchange.grant_id, exc_info=True,
        )
    return {"grant_id": exchange.grant_id, "email": email, "provider": provider}, user_id


def send_email(grant_id: str, to_email: str, to_name: str,
               subject: str, body: str) -> str:
    """Send email from user's connected account. Returns Nylas message_id."""
    message = _get_nylas().messages.send(
        grant_id,
        request_body={
            "subject": subject,
            "body": body,
            "to": [{"name": to_name, "email": to_email}],
        },
    ).data
    return message.id


def verify_webhook_signature(body: bytes, secret: str, signature: str) -> bool:
    digest = hmac.new(secret.encode("utf8"), msg=body, digestmod=hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, signature)


# ── Branded HTML email template ───────────────────────────────────────────────
# Extracted from backend/api/leads.py — tone-aware, responsive, with footer.

_TONE_STYLES = {
    "executive":    {"accent": "#B07030", "accent_light": "#F5EDE4"},
    "consultative": {"accent": "#2A5A8A", "accent_light": "#E8EFF6"},
    "professional": {"accent": "#2D6A4F", "accent_light": "#E6F0EB"},
}


def build_branded_email(
    body: str,
    to_name: str = "",
    subject: str = "",
    tone: str = "consultative",
    trend_title: str = "",
    company_name: str = "",
    sender_name: str = "",
    sender_email: str = "",
    sender_company: str = "",
) -> str:
    """Wrap plain-text email body in a branded HTML template with logo + website link."""
    style = _TONE_STYLES.get(tone, _TONE_STYLES["consultative"])
    accent = style["accent"]

    # Logo & website URLs (configurable via env, fallback to CMI defaults)
    logo_url = os.environ.get(
        "EMAIL_LOGO_URL",
        "https://www.coherentmarketinsights.com/images/logo.png",
    )
    website_url = os.environ.get(
        "EMAIL_WEBSITE_URL",
        "https://www.coherentmarketinsights.com",
    )
    company_display = sender_company or os.environ.get("EMAIL_COMPANY_NAME", "Coherent Market Insights")

    # Clean placeholder artifacts left by LLM
    body = _re.sub(r'\[Your Name\]', sender_name, body, flags=_re.IGNORECASE)
    body = _re.sub(r'\[Your (?:Title|Position|Role)\]', '', body, flags=_re.IGNORECASE)
    body = _re.sub(r'\[Your (?:Contact Information|Phone|Email|Company)\]', '', body, flags=_re.IGNORECASE)
    body = _re.sub(r'\[(?:Company Name|Your Company|Our Company)\]', company_display, body, flags=_re.IGNORECASE)
    body = _re.sub(r'\n{3,}', '\n\n', body).strip()

    escaped = _html.escape(body)
    paragraphs = escaped.split("\n\n")
    html_paragraphs = "".join(
        f"<p style='margin:0 0 16px 0;line-height:1.75;color:#2C2B23;font-size:14px'>"
        f"{p.replace(chr(10), '<br>')}</p>"
        for p in paragraphs if p.strip()
    )

    context_line = ""
    if to_name and company_name:
        context_line = (
            f"<div style='font-size:11px;color:#8A8878;margin-top:6px;letter-spacing:0.01em'>"
            f"{_html.escape(to_name)} &middot; {_html.escape(company_name)}</div>"
        )

    safe_sender = _html.escape(sender_name) if sender_name else "Our Team"
    safe_company = _html.escape(company_display)
    safe_email = _html.escape(sender_email) if sender_email else ""
    safe_logo = _html.escape(logo_url)
    safe_website = _html.escape(website_url)

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:0;background:#F0EFE8;font-family:'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif">
<div style="height:28px"></div>
<div style="max-width:560px;margin:0 auto;background:#FFFFFF;border-radius:12px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.06),0 4px 16px rgba(0,0,0,0.04)">
  <div style="padding:28px 36px 22px">
    <a href="{safe_website}" style="text-decoration:none" target="_blank">
      <img src="{safe_logo}" alt="{safe_company}" height="36" style="height:36px;width:auto;display:block" />
    </a>
    {context_line}
  </div>
  <div style="margin:0 36px;height:1px;background:#E8E6DC"></div>
  <div style="padding:24px 36px 28px">{html_paragraphs}</div>
  <div style="padding:18px 36px;background:#FAFAF6;border-top:1px solid #EDEBE2">
    <table cellpadding="0" cellspacing="0" border="0" style="width:100%"><tr>
      <td style="vertical-align:middle">
        <a href="{safe_website}" style="text-decoration:none" target="_blank">
          <img src="{safe_logo}" alt="{safe_company}" height="24" style="height:24px;width:auto;display:inline-block;vertical-align:middle" />
        </a>
      </td>
      <td style="vertical-align:middle;text-align:right">
        <a href="{safe_website}" style="display:inline-block;font-size:11px;font-weight:600;color:{accent};text-decoration:none;padding:6px 14px;border:1px solid {accent}33;border-radius:6px">Visit Website &rarr;</a>
      </td>
    </tr></table>
  </div>
</div>
<div style="max-width:560px;margin:28px auto;padding:0 36px;text-align:center;font-size:10px;color:#BBB;line-height:1.8">
  {safe_company}<br>
  {f'<a href="mailto:{safe_email}?subject=Unsubscribe" style="color:#BBB;text-decoration:underline">Unsubscribe</a>' if safe_email else ''}
</div>
</body></html>"""


# ── Router ────────────────────────────────────────────────────────────────────

router = APIRouter(prefix="/email", tags=["Email"])

_AUTH_ERR = {401: {"description": "Not authenticated"}}


@router.get("/status", response_model=EmailStatusResponse,
            summary="Check connected email provider", responses=_AUTH_ERR)
@limiter.limit("60/minute")
def email_status(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> EmailStatusResponse:
    """Returns whether the user has an active Nylas grant and which provider."""
    row = db.execute(
        text(f"""SELECT email, provider, is_active
                FROM {T_GRANTS}
                WHERE user_id = :uid AND is_active = true
                ORDER BY connected_at DESC LIMIT 1"""),
        {"uid": user["user_id"]},
    ).fetchone()
    if not row:
        return EmailStatusResponse(connected=False)
    return EmailStatusResponse(
        connected=True,
        email=row.email,
        provider=row.provider,
    )


@router.get("/events", response_model=list[EmailEvent],
            summary="Recent email tracking events", responses=_AUTH_ERR)
@limiter.limit("60/minute")
def email_events_route(
    request: Request,
    limit: int = 5,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> list[EmailEvent]:
    """Returns up to 50 tracking events (sent/opened/clicked/bounced/replied/failed), newest first."""
    rows = db.execute(
        text(f"""SELECT id::text, lead_id, to_email, subject, event_type,
                        message_id, error_message, created_at
                FROM {T_EVENTS}
                WHERE user_id = :uid
                  AND event_type IN ('sent','opened','clicked','bounced','replied','failed')
                ORDER BY created_at DESC LIMIT :lim"""),
        {"uid": user["user_id"], "lim": max(1, min(limit, 50))},
    ).fetchall()
    return [dict(r._mapping) for r in rows]  # type: ignore[return-value]


@router.get(
    "/connect", response_model=ConnectResponse,
    summary="Start Nylas OAuth flow",
    responses={**_AUTH_ERR, 429: {"description": "Rate limit exceeded"}},
)
@limiter.limit("10/minute")
def connect_email(
    request: Request,
    provider: str | None = None,
    user: dict = Depends(get_current_user),
) -> ConnectResponse:
    """Returns the Nylas OAuth URL.
    
    Pass ?provider=google|microsoft|icloud|imap to skip Nylas's own provider
    picker and go straight to the selected provider's OAuth page.
    State is HMAC-signed — CSRF-safe.
    """
    return ConnectResponse(oauth_url=get_oauth_url(user["user_id"], NYLAS_REDIRECT_URI, provider))


@router.get(
    "/callback",
    summary="Nylas OAuth callback",
    response_class=RedirectResponse,
    responses={
        302: {"description": "Redirects to /email/settings?connected=1"},
        400: {"description": "Invalid or tampered state parameter"},
    },
)
@limiter.limit("10/minute")
def email_callback(
    request: Request,
    code: str,
    state: str,
    db: Session = Depends(get_db),
):
    """
    Nylas OAuth callback — state is HMAC-verified before any DB writes.
    Attacker cannot spoof user_id in the state parameter.
    """
    try:
        grant, user_id = exchange_code_for_grant(code, NYLAS_REDIRECT_URI, state)
    except ValueError:
        raise HTTPException(400, detail="Invalid or tampered state parameter")

    db.execute(
        text(f"""INSERT INTO {T_GRANTS}(user_id, grant_id, email, provider)
                VALUES(:uid, :gid, :email, :provider)
                ON CONFLICT(grant_id) DO UPDATE
                  SET is_active       = true,
                      email           = EXCLUDED.email,
                      provider        = EXCLUDED.provider,
                      disconnected_at = null"""),
        {"uid": user_id, "gid": grant["grant_id"],
         "email": grant["email"], "provider": grant["provider"]},
    )
    db.commit()
    return RedirectResponse(f"{FRONTEND_URL}/email/settings?connected=1")


@router.delete("/disconnect", response_model=OkResponse,
               summary="Disconnect email provider", responses=_AUTH_ERR)
@limiter.limit("10/minute")
def disconnect_email(
    request: Request,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> OkResponse:
    db.execute(
        text(f"""UPDATE {T_GRANTS}
                SET is_active       = false,
                    disconnected_at = now()
                WHERE user_id = :uid AND is_active = true"""),
        {"uid": user["user_id"]},
    )
    db.commit()
    return OkResponse()


@router.post(
    "/send/{lead_id}", response_model=SendResponse,
    summary="Send personalized email to a lead",
    responses={
        **_AUTH_ERR,
        400: {"description": "No email connected"},
        404: {"description": "Lead not found"},
        429: {"description": "Daily send limit reached or rate limit exceeded"},
        500: {"description": "Nylas send failed"},
    },
)
@limiter.limit("30/minute")
def send_to_lead(
    request: Request,
    lead_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
) -> SendResponse:
    user_id = user["user_id"]

    grant = db.execute(
        text(f"""SELECT grant_id, email
                FROM {T_GRANTS} WHERE user_id = :uid AND is_active = true LIMIT 1"""),
        {"uid": user_id},
    ).fetchone()
    if not grant:
        raise HTTPException(400, detail="No email connected. Go to Settings → Email.")

    # Lead row is owned by the pipeline (backend/database.py:Lead) — same Postgres
    # engine as accounts, so we reuse the injected `db` session.
    from backend.database import Lead
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404, detail="Lead not found")

    # email_subject/email_body are direct columns on Lead; enrichment_json carries extras
    subject   = lead.email_subject or ""
    body_text = lead.email_body or ""
    enrichment = _json.loads(lead.enrichment_json) if lead.enrichment_json else {}
    if not subject:
        subject = enrichment.get("email_subject", "")
    if not body_text:
        body_text = enrichment.get("email_body", "")

    # Look up sender info from user profile
    profile_row = db.execute(
        text("SELECT user_name, profile_json FROM user_profiles WHERE user_id = :uid"),
        {"uid": user_id},
    ).fetchone()
    sender_name = ""
    sender_email = grant.email or ""
    sender_company = ""
    if profile_row:
        sender_name = profile_row.user_name or ""
        raw_pj = profile_row.profile_json
        pj = (raw_pj if isinstance(raw_pj, dict) else _json.loads(raw_pj)) if raw_pj else {}
        sender_email = sender_email or pj.get("email_config", {}).get("from_email", "")
        sender_company = pj.get("own_company", "")

    # Determine tone from lead type (derived from enrichment, not a DB column)
    lead_type = enrichment.get("lead_type", "opportunity")
    tone_map = {"pain": "executive", "risk": "professional",
                "opportunity": "consultative", "intelligence": "consultative"}
    tone = tone_map.get(lead_type, "consultative")

    # Wrap in branded HTML template
    html_body = build_branded_email(
        body=body_text,
        to_name=lead.contact_name or "",
        subject=subject,
        tone=tone,
        trend_title=lead.trend_title or "",
        company_name=lead.company_name or "",
        sender_name=sender_name,
        sender_email=sender_email,
        sender_company=sender_company,
    )

    # Test-mode: redirect all sends to the test inbox
    to_address = _TEST_RECIPIENT if _TEST_MODE else lead.contact_email
    if not to_address:
        raise HTTPException(400, detail="Lead has no contact email address.")

    # Deduct email balance (no commit yet — stays in txn until Nylas succeeds)
    bal_result = db.execute(
        text(f"""UPDATE {T_EMAIL_BAL}
                SET remaining  = remaining - 1,
                    total_sent = total_sent + 1,
                    updated_at = now()
                WHERE user_id = :uid AND remaining > 0
                RETURNING remaining"""),
        {"uid": user_id},
    ).fetchone()
    if not bal_result:
        raise HTTPException(
            402,
            detail="No email sends remaining. Purchase a bundle in Billing → Email.",
        )

    # Deduct pipeline credits for email send (no commit yet — same atomic transaction)
    credit_result = db.execute(
        text(f"""UPDATE {T_CREDITS}
                SET balance = balance - :cost, updated_at = now()
                WHERE user_id = :uid AND balance >= :cost
                RETURNING balance"""),
        {"uid": user_id, "cost": EMAIL_SEND_CREDIT_COST},
    ).fetchone()
    if not credit_result:
        db.rollback()
        raise HTTPException(402, detail="Monthly quota exceeded for email sending.")
    db.execute(
        text(f"""INSERT INTO {T_TXNS}(user_id, amount, balance_after, type, mode)
                VALUES(:uid, :cost, :bal, 'run_debit', 'email_send')"""),
        {"uid": user_id, "cost": EMAIL_SEND_CREDIT_COST, "bal": credit_result.balance},
    )

    try:
        msg_id = send_email(
            grant.grant_id,
            to_address,
            lead.contact_name or "",
            subject,
            html_body,
        )
    except Exception as e:
        # Rollback un-commits the balance deduction — user is not charged for a failed send
        db.rollback()
        err = str(e)
        import re as _re
        # Check Nylas exception status_code attribute first (precise), then fall back
        # to a whole-word regex match to avoid substring false positives (e.g. "4011")
        is_auth_error = (
            getattr(e, "status_code", None) in (401, 403) or
            bool(_re.search(r'\b(401|403)\b', err))
        )
        if is_auth_error:
            db.execute(
                text(f"""UPDATE {T_GRANTS}
                        SET is_active       = false,
                            disconnected_at = now()
                        WHERE grant_id = :gid"""),
                {"gid": grant.grant_id},
            )
        db.execute(
            text(f"""INSERT INTO {T_EVENTS}
                    (user_id, lead_id, event_type, to_email, nylas_grant_id,
                     error_message)
                    VALUES(:uid, :lid, 'failed', :email, :gid, :err)"""),
            {
                "uid": user_id, "lid": lead_id,
                "email": to_address, "gid": grant.grant_id,
                "err": err[:500],
            },
        )
        db.commit()
        if "401" in err or "403" in err:
            raise HTTPException(401, detail="Email session expired. Reconnect in Settings → Email.")
        raise HTTPException(500, detail="Failed to send email")

    # Success — log event
    db.execute(
        text(f"""INSERT INTO {T_EVENTS}
                (user_id, lead_id, message_id, event_type, to_email, subject,
                 nylas_grant_id)
                VALUES(:uid, :lid, :mid, 'sent', :email, :subj, :gid)"""),
        {
            "uid": user_id, "lid": lead_id, "mid": msg_id,
            "email": to_address, "subj": subject, "gid": grant.grant_id,
        },
    )
    db.commit()

    # Record outreach so a follow-up can be scheduled after FOLLOWUP_DAYS days
    try:
        from datetime import timedelta, timezone as _tz
        from backend.database import OutreachRecord, FOLLOWUP_DAYS, get_session
        _now = __import__("datetime").datetime.now(_tz.utc)
        _rec = OutreachRecord(
            user_id=user_id,
            company_name=lead.company_name or "",
            company_domain=lead.company_domain or None,
            # Always store the real contact email, not the test-mode redirect address.
            # Followup delivery uses this to reach the same person as the original send.
            contact_email=lead.contact_email or to_address,
            contact_name=lead.contact_name or None,
            contact_role=lead.contact_role or None,
            lead_id=lead_id,
            trigger_signal=lead.event_type or None,
            trigger_title=lead.trend_title or None,
            original_subject=subject,
            original_body=body_text,
            sent_at=_now,
            followup_due_at=_now + timedelta(days=FOLLOWUP_DAYS),
            followup_status="pending",
        )
        _s = get_session()
        try:
            _s.add(_rec)
            _s.commit()
        finally:
            _s.close()
    except Exception:
        import logging as _lg
        _lg.getLogger(__name__).warning("Failed to create OutreachRecord (non-fatal)", exc_info=True)

    return SendResponse(message_id=msg_id)


@router.get(
    "/webhook",
    summary="Nylas challenge verification",
    response_class=PlainTextResponse,
    responses={200: {"description": "Returns challenge param as plain text (Nylas handshake)"}},
)
async def webhook_challenge(request: Request) -> PlainTextResponse:
    challenge = request.query_params.get("challenge", "")
    if len(challenge) > 256:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="challenge parameter too long")
    return PlainTextResponse(challenge)


@router.post(
    "/webhook", response_model=OkResponse,
    summary="Nylas event notifications",
    responses={
        400: {"description": "Invalid JSON payload"},
        401: {"description": "Invalid HMAC signature"},
    },
)
async def webhook_events(
    request: Request,
    db: Session = Depends(get_db),
) -> OkResponse:
    """
    Receives Nylas v3 CloudEvents (opened, clicked, bounced, replied, out_of_office).
    Verifies HMAC-SHA256 when NYLAS_WEBHOOK_SECRET is set.
    Inserts a new row for each event.
    """
    body = await request.body()
    secret = os.environ.get("NYLAS_WEBHOOK_SECRET", "")
    if not secret:
        raise HTTPException(503, detail="Webhook not configured — NYLAS_WEBHOOK_SECRET is required")
    sig = request.headers.get("X-Nylas-Signature", "")
    if not verify_webhook_signature(body, secret, sig):
        raise HTTPException(401, detail="Invalid webhook signature")

    try:
        payload = _json.loads(body)
    except Exception:
        raise HTTPException(400, detail="Invalid JSON payload")

    # Nylas v3 CloudEvents: data may be object or list
    raw = payload.get("data", {})
    notifs = raw if isinstance(raw, list) else [raw]

    for notif in notifs:
        raw_type  = payload.get("type", notif.get("type", ""))
        event_type = raw_type.split(".")[-1] if "." in raw_type else raw_type
        obj        = notif.get("object", notif)
        grant_id   = obj.get("grant_id", "")

        if not grant_id:
            continue

        grant_row = db.execute(
            text(f"SELECT user_id FROM {T_GRANTS} WHERE grant_id = :gid"),
            {"gid": grant_id},
        ).fetchone()

        if not grant_row:
            continue

        if event_type not in (
            "opened", "clicked", "bounced", "replied",
            "out_of_office", "delivery_delayed", "forwarded",
        ):
            continue

        message_id = obj.get("message_id")

        # Resolve lead_id from the original 'sent' event that shares this message_id
        resolved_lead_id = None
        if message_id:
            sent_row = db.execute(
                text(f"SELECT lead_id FROM {T_EVENTS} WHERE message_id = :mid AND lead_id IS NOT NULL LIMIT 1"),
                {"mid": message_id},
            ).fetchone()
            if sent_row:
                resolved_lead_id = sent_row.lead_id

        db.execute(
            text(f"""INSERT INTO {T_EVENTS}
                    (user_id, lead_id, message_id, event_type, nylas_grant_id)
                    VALUES(:uid, :lid, :mid, :evt, :gid)"""),
            {
                "uid": grant_row.user_id,
                "lid": resolved_lead_id,
                "mid": message_id,
                "evt": event_type,
                "gid": grant_id,
            },
        )

    db.commit()
    return OkResponse()
