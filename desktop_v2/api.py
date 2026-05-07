"""Backend API calls — all HTTP, no extra deps."""
from __future__ import annotations
import json
import logging
import urllib.error
import urllib.request
from config import load_config

log = logging.getLogger("desktop_v2.api")


def _cfg():
    c = load_config()
    return c.get("backend_url", "").rstrip("/"), c.get("pat", "")


def _req(method: str, path: str, body: dict | None = None, timeout: float = 15.0):
    url_base, pat = _cfg()
    if not url_base or not pat:
        raise RuntimeError("Backend URL / PAT not configured")
    url = f"{url_base}{path}"
    headers = {"Authorization": f"Bearer {pat}", "Accept": "application/json"}
    data_bytes = None
    if body is not None:
        data_bytes = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("detail", str(e))
        except Exception:
            detail = str(e)
        raise RuntimeError(f"HTTP {e.code}: {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Cannot reach backend: {e.reason}")


def verify_pat(backend_url: str, pat: str) -> dict:
    req = urllib.request.Request(
        f"{backend_url.rstrip('/')}/api/desktop/me",
        headers={"Authorization": f"Bearer {pat}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read())


def get_next_scheduled() -> dict | None:
    url_base, pat = _cfg()
    if not url_base or not pat:
        return None
    url = f"{url_base}/api/desktop/schedule/next"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {pat}", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            body = resp.read()
            if not body or body.strip() == b"null":
                return None
            return json.loads(body)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        log.warning("schedule/next HTTP %d", e.code)
        return None
    except Exception as e:
        log.warning("schedule/next error: %s", e)
        return None


def report_status(
    item_id: str,
    status: str,
    error: str = "",
    conv_id: str = "",
    internet_msg_id: str = "",
) -> None:
    """POST /api/desktop/schedule/{id}/status — status must be 'sent' or 'failed'."""
    try:
        _req("POST", f"/api/desktop/schedule/{item_id}/status", {
            "status":          status,
            "error":           error[:500] if error else None,
            "conv_id":         conv_id or None,
            "internet_msg_id": internet_msg_id or None,
        })
    except Exception as e:
        log.warning("report_status failed for %s: %s", item_id, e)


def report_reply(
    item_id: str,
    contact_email: str,
    reply_subject: str,
    reply_preview: str,
    received_at: str,
) -> None:
    """POST /api/desktop/reply — tell backend a reply was detected."""
    try:
        _req("POST", "/api/desktop/reply", {
            "item_id":       item_id,
            "contact_email": contact_email,
            "reply_subject": reply_subject,
            "reply_preview": reply_preview,
            "received_at":   received_at,
        })
    except Exception as e:
        log.warning("report_reply failed for %s: %s", item_id, e)


def get_tracked_items() -> list[dict]:
    """GET /api/desktop/tracked — fetch sent items that need inbox monitoring."""
    try:
        r = _req("GET", "/api/desktop/tracked")
        return r if isinstance(r, list) else []
    except Exception as e:
        log.warning("get_tracked_items failed: %s", e)
        return []


def get_pending_counts() -> dict:
    try:
        r = _req("GET", "/api/desktop/schedule/pending-count", timeout=5)
        return r or {}
    except Exception:
        return {}


def retry_failed() -> int:
    """POST /api/desktop/schedule/retry-failed — re-queues all failed items.
    Returns the number of items retried, or 0 on error."""
    try:
        r = _req("POST", "/api/desktop/schedule/retry-failed", timeout=10)
        return (r or {}).get("retried", 0)
    except Exception as e:
        log.warning("retry_failed error: %s", e)
        return 0
