"""Microsoft Graph API — send email and poll inbox for replies.

Works on Windows, Mac, Linux — no Outlook app required.
Uses MSAL device-code flow: user logs in once via browser, token cached locally.

Permissions required (delegated):
  Mail.Send   — send emails as the signed-in user
  Mail.Read   — read inbox to detect replies
  User.Read   — get user profile (display name, email)
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

import msal
import requests

log = logging.getLogger("desktop_v2.graph")

# ── Azure app registration ────────────────────────────────────────────────────
CLIENT_ID = "3aa02df6-5f4d-4d63-a833-63137db5d36e"
TENANT_ID = "cf69500c-180e-4857-91d5-0fe9909dac68"
AUTHORITY = f"https://login.microsoftonline.com/{TENANT_ID}"
SCOPES    = ["Mail.Send", "Mail.Read", "User.Read"]

GRAPH_BASE = "https://graph.microsoft.com/v1.0"

# Token cache file — stored next to this file
_TOKEN_CACHE_PATH = os.path.join(os.path.dirname(__file__), ".graph_token_cache.json")

_PROP_IN_REPLY_TO = "internetMessageHeaders"   # Graph message property


# ── Token management ──────────────────────────────────────────────────────────

def _load_cache() -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    if os.path.exists(_TOKEN_CACHE_PATH):
        try:
            with open(_TOKEN_CACHE_PATH, "r", encoding="utf-8") as f:
                cache.deserialize(f.read())
        except Exception:
            pass
    return cache


def _save_cache(cache: msal.SerializableTokenCache) -> None:
    if cache.has_state_changed:
        try:
            with open(_TOKEN_CACHE_PATH, "w", encoding="utf-8") as f:
                f.write(cache.serialize())
        except Exception as e:
            log.warning("Could not save token cache: %s", e)


def _get_app(cache: msal.SerializableTokenCache) -> msal.PublicClientApplication:
    return msal.PublicClientApplication(
        CLIENT_ID,
        authority=AUTHORITY,
        token_cache=cache,
    )


def get_token() -> str | None:
    """Return a valid access token, refreshing silently if possible.
    Returns None if not authenticated yet (caller should run login_interactive).
    """
    cache = _load_cache()
    app   = _get_app(cache)
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
        _save_cache(cache)
        if result and "access_token" in result:
            return result["access_token"]
    return None


def login_device_code(on_message: callable) -> tuple[bool, str]:
    """Initiate device-code login flow.

    on_message(text) is called with the URL + code to show the user.
    Returns (ok, error_message).
    """
    cache = _load_cache()
    app   = _get_app(cache)
    flow  = app.initiate_device_flow(scopes=SCOPES)
    if "user_code" not in flow:
        return False, f"Could not start login: {flow.get('error_description', 'unknown error')}"

    on_message(flow["message"])   # e.g. "Go to https://microsoft.com/devicelogin and enter code XXXXX"

    result = app.acquire_token_by_device_flow(flow)
    _save_cache(cache)
    if "access_token" in result:
        log.info("graph: login successful")
        return True, ""
    return False, result.get("error_description", "Login failed")


def logout() -> None:
    """Clear cached token."""
    if os.path.exists(_TOKEN_CACHE_PATH):
        os.remove(_TOKEN_CACHE_PATH)
    log.info("graph: logged out, token cache cleared")


def get_user_info() -> dict:
    """Return {displayName, mail} for the signed-in user."""
    token = get_token()
    if not token:
        return {}
    try:
        r = requests.get(
            f"{GRAPH_BASE}/me",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        r.raise_for_status()
        data = r.json()
        return {
            "name":  data.get("displayName", ""),
            "email": data.get("mail") or data.get("userPrincipalName", ""),
        }
    except Exception as e:
        log.warning("graph: get_user_info failed: %s", e)
        return {}


# ── Send ──────────────────────────────────────────────────────────────────────

def send_email(
    to: str,
    subject: str,
    body: str,
) -> tuple[bool, str, str, str]:
    """Send an email via Microsoft Graph.

    Returns (ok, error, internet_message_id, conversation_id).
    internet_message_id and conversation_id are empty on failure.
    """
    token = get_token()
    if not token:
        return False, "Not signed in to Microsoft account", "", ""

    payload = {
        "message": {
            "subject": subject,
            "body":    {"contentType": "Text", "content": body},
            "toRecipients": [{"emailAddress": {"address": to.strip()}}],
        },
        "saveToSentItems": True,
    }

    try:
        r = requests.post(
            f"{GRAPH_BASE}/me/sendMail",
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type":  "application/json",
            },
            json=payload,
            timeout=30,
        )
        if r.status_code == 202:
            # Accepted — fetch internet message ID from Sent Items
            internet_message_id, conv_id = _get_sent_tracking(token, subject, to)
            log.info("graph: sent to %s", to)
            return True, "", internet_message_id, conv_id
        else:
            err = r.json().get("error", {}).get("message", r.text[:300])
            log.warning("graph: sendMail failed %d: %s", r.status_code, err)
            return False, err, "", ""
    except Exception as e:
        log.warning("graph: send_email exception: %s", e)
        return False, str(e)[:300], "", ""


def _get_sent_tracking(token: str, subject: str, to: str) -> tuple[str, str]:
    """Fetch internet message ID + conversation ID from the most recent sent item."""
    try:
        r = requests.get(
            f"{GRAPH_BASE}/me/mailFolders/sentItems/messages",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "$top":     "5",
                "$orderby": "sentDateTime desc",
                "$select":  "id,subject,conversationId,internetMessageId,toRecipients",
            },
            timeout=10,
        )
        r.raise_for_status()
        for msg in r.json().get("value", []):
            recipients = [
                (r2.get("emailAddress") or {}).get("address", "").lower()
                for r2 in (msg.get("toRecipients") or [])
            ]
            if to.lower() in recipients and subject[:40] in (msg.get("subject") or ""):
                return (
                    msg.get("internetMessageId", ""),
                    msg.get("conversationId", ""),
                )
    except Exception as e:
        log.warning("graph: _get_sent_tracking failed: %s", e)
    return "", ""


# ── Reply detection ───────────────────────────────────────────────────────────

def poll_inbox(known: list[dict]) -> list[dict]:
    """Scan inbox for replies to our sent emails.

    known: list of dicts with keys:
        item_id, contact_email, conv_id, internet_msg_id

    Returns list of reply dicts:
        {item_id, contact_email, reply_subject, reply_preview, received_at}
    """
    if not known:
        return []

    token = get_token()
    if not token:
        log.warning("graph: poll_inbox — not signed in")
        return []

    # Build lookups
    by_conv:   dict[str, dict] = {}
    by_msgid:  dict[str, dict] = {}
    by_email:  dict[str, dict] = {}
    for k in known:
        if k.get("conv_id"):
            by_conv[k["conv_id"]] = k
        if k.get("internet_msg_id"):
            by_msgid[k["internet_msg_id"]] = k
        email = (k.get("contact_email") or "").lower()
        if email:
            by_email[email] = k

    replies: list[dict] = []

    try:
        # Fetch last 100 inbox messages
        r = requests.get(
            f"{GRAPH_BASE}/me/mailFolders/inbox/messages",
            headers={"Authorization": f"Bearer {token}"},
            params={
                "$top":     "100",
                "$orderby": "receivedDateTime desc",
                "$select":  "id,subject,from,conversationId,internetMessageHeaders,receivedDateTime,bodyPreview",
            },
            timeout=15,
        )
        r.raise_for_status()
        messages = r.json().get("value", [])
        log.info("graph: poll_inbox — %d inbox messages fetched", len(messages))

        for msg in messages:
            matched = None

            # 1. Match by conversationId
            cid = msg.get("conversationId", "")
            if cid and cid in by_conv:
                matched = by_conv[cid]

            # 2. Match by In-Reply-To header
            if not matched:
                headers = msg.get("internetMessageHeaders") or []
                for h in headers:
                    if (h.get("name") or "").lower() == "in-reply-to":
                        val = (h.get("value") or "").strip()
                        if val in by_msgid:
                            matched = by_msgid[val]
                            break

            # 3. Fallback: sender email matches a known contact
            if not matched:
                sender = (
                    (msg.get("from") or {})
                    .get("emailAddress", {})
                    .get("address", "")
                    .lower()
                )
                if sender in by_email:
                    matched = by_email[sender]

            if not matched:
                continue

            received_str = ""
            raw_received = msg.get("receivedDateTime", "")
            if raw_received:
                try:
                    dt = datetime.fromisoformat(raw_received.replace("Z", "+00:00"))
                    received_str = dt.strftime("%Y-%m-%d %H:%M")
                except Exception:
                    received_str = raw_received[:16]

            replies.append({
                "item_id":       matched.get("item_id", ""),
                "contact_email": matched.get("contact_email", ""),
                "reply_subject": (msg.get("subject") or "")[:200],
                "reply_preview": (msg.get("bodyPreview") or "")[:300],
                "received_at":   received_str,
            })
            log.info("graph: reply detected from %s", matched.get("contact_email"))

    except Exception as e:
        log.warning("graph: poll_inbox exception: %s", e)

    return replies
