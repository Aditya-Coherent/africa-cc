"""Warmup scheduler — polls backend every 5 s, sends via Outlook, reports back.
Also runs inbox polling every 5 minutes to detect replies.
"""
from __future__ import annotations
import logging
import threading
import time
from typing import Callable
import api
import outlook

log = logging.getLogger("desktop_v2.scheduler")

_busy = False
_busy_lock = threading.Lock()

_last_inbox_poll: float = 0.0
INBOX_POLL_INTERVAL = 300   # 5 minutes


def tick(from_smtp: str, on_result: Callable[[dict, bool, str], None] | None = None) -> None:
    """Called every 5 s from the main thread. Non-blocking."""
    global _busy
    with _busy_lock:
        if _busy:
            _maybe_poll_inbox()
            return
        item = api.get_next_scheduled()
        if item is None:
            _maybe_poll_inbox()
            return
        _busy = True

    threading.Thread(target=_send_worker, args=(item, from_smtp, on_result), daemon=True).start()


def _send_worker(
    item: dict,
    from_smtp: str,
    on_result: Callable[[dict, bool, str], None] | None,
) -> None:
    global _busy
    try:
        ok, err, conv_id, internet_msg_id = _send(item, from_smtp)
        status = "sent" if ok else "failed"
        api.report_status(item["id"], status, err, conv_id, internet_msg_id)

        if ok:
            log.info("[SENT] %s — %s", item["contact_email"], item.get("company_name", ""))
        else:
            log.warning("[FAILED] %s — %s | %s", item["contact_email"],
                        item.get("company_name", ""), err)

        if on_result:
            on_result(item, ok, err)
    except Exception as e:
        log.exception("_send_worker crashed for item %s", item.get("id"))
        try:
            api.report_status(item["id"], "failed", str(e)[:400])
        except Exception:
            pass
        if on_result:
            on_result(item, False, str(e))
    finally:
        with _busy_lock:
            _busy = False


def _send(item: dict, from_smtp: str) -> tuple[bool, str, str, str]:
    """Send via Outlook COM (primary) — falls back to Graph API if COM unavailable."""
    from config import OUTLOOK_AVAILABLE
    reply_conv_id         = item.get("reply_conv_id") or ""
    reply_internet_msg_id = item.get("reply_internet_msg_id") or ""
    if OUTLOOK_AVAILABLE:
        return outlook.send_email(
            to=item["contact_email"],
            subject=item["subject"],
            body=item["body"],
            from_smtp=from_smtp,
            reply_conv_id=reply_conv_id,
            reply_internet_msg_id=reply_internet_msg_id,
        )
    # COM not available (Mac / new Outlook) — use Graph API
    import graph
    token = graph.get_token()
    if token:
        return graph.send_email(
            to=item["contact_email"],
            subject=item["subject"],
            body=item["body"],
        )
    return False, "No send method available — install Outlook or sign in with Microsoft", "", ""


def _maybe_poll_inbox() -> None:
    """Fire inbox polling in background if interval has elapsed."""
    global _last_inbox_poll
    now = time.time()
    if now - _last_inbox_poll < INBOX_POLL_INTERVAL:
        return
    _last_inbox_poll = now
    threading.Thread(target=_poll_inbox_worker, daemon=True).start()


def _poll_inbox_worker() -> None:
    """Fetch tracked items from backend, scan inbox via Graph (or COM), report replies."""
    try:
        tracked = api.get_tracked_items()
        if not tracked:
            return
        log.info("[INBOX] Polling inbox for replies (%d tracked items)", len(tracked))

        import graph
        if graph.get_token():
            replies = graph.poll_inbox(tracked)
        else:
            replies = outlook.poll_inbox(tracked)

        for reply in replies:
            api.report_reply(
                item_id=reply["item_id"],
                contact_email=reply["contact_email"],
                reply_subject=reply["reply_subject"],
                reply_preview=reply["reply_preview"],
                received_at=reply["received_at"],
            )
        if replies:
            log.info("[INBOX] Reported %d reply/replies to backend", len(replies))
    except Exception:
        log.exception("[INBOX] Inbox poll worker error")


def get_counts() -> dict:
    counts = api.get_pending_counts()
    return {
        "pending": counts.get("pending", 0) + counts.get("sending", 0),
        "sent":    counts.get("sent", 0),
        "failed":  counts.get("failed", 0),
    }
