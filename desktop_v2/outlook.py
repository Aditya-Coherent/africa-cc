"""Outlook COM helpers — send one email, list accounts."""
from __future__ import annotations
import logging
import time
from config import OUTLOOK_AVAILABLE

log = logging.getLogger("desktop_v2.outlook")

if OUTLOOK_AVAILABLE:
    import win32com.client
    import pythoncom


def list_accounts() -> list[str]:
    """Return SMTP addresses of all Outlook accounts."""
    if not OUTLOOK_AVAILABLE:
        return []
    out: list[str] = []
    try:
        pythoncom.CoInitialize()
        ol = win32com.client.Dispatch("Outlook.Application")
        for acct in ol.GetNamespace("MAPI").Accounts:
            addr = (getattr(acct, "SmtpAddress", "") or "").strip()
            if addr:
                out.append(addr)
    except Exception as e:
        log.warning("list_accounts: %s", e)
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass
    return out


def send_email(
    to: str,
    subject: str,
    body: str,
    from_smtp: str = "",
    reply_conv_id: str = "",
    reply_internet_msg_id: str = "",
) -> tuple[bool, str, str, str]:
    """Send a single email via Outlook COM.

    If reply_conv_id or reply_internet_msg_id is provided, finds the original
    sent item and sends as a reply in the same thread.

    Returns (ok, error_message, conv_id, internet_msg_id).
    conv_id and internet_msg_id are empty strings on failure.
    Tries up to 3 times on transient COM errors.
    """
    if not OUTLOOK_AVAILABLE:
        return False, "pywin32 not installed", "", ""
    if not to or "@" not in to:
        return False, f"Invalid To address: {to!r}", "", ""

    _TRANSIENT = (
        "0x80004005", "-2147467259", "2147942487", "-2147352567",
        "operation failed", "exception occurred", "rpc", "busy",
        "call was rejected", "server execution failed", "0x8001010a",
    )

    def _is_transient(msg: str) -> bool:
        low = msg.lower()
        return any(n in low or n in msg for n in _TRANSIENT)

    last_err = ""
    for attempt in range(3):
        try:
            pythoncom.CoInitialize()
            ol = win32com.client.Dispatch("Outlook.Application")
            ns = ol.GetNamespace("MAPI")

            # Resolve send-from account
            chosen = None
            if from_smtp:
                for acct in ns.Accounts:
                    if (getattr(acct, "SmtpAddress", "") or "").lower() == from_smtp.lower():
                        chosen = acct
                        break

            # ── Threading: find original sent item and reply in-thread ──────
            mail = None
            if reply_conv_id or reply_internet_msg_id:
                try:
                    sent_folder = ns.GetDefaultFolder(5)  # olFolderSentMail
                    items = sent_folder.Items
                    items.Sort("[SentOn]", True)
                    _PROP_MSG_ID = "http://schemas.microsoft.com/mapi/proptag/0x1035001F"
                    for i, sent_item in enumerate(items):
                        if i > 50:
                            break
                        try:
                            match = False
                            if reply_conv_id:
                                match = (getattr(sent_item, "ConversationID", "") or "") == reply_conv_id
                            if not match and reply_internet_msg_id:
                                msg_id = sent_item.PropertyAccessor.GetProperty(_PROP_MSG_ID) or ""
                                match = msg_id == reply_internet_msg_id
                            if match:
                                mail = sent_item.Reply()
                                mail.Body = body
                                break
                        except Exception:
                            continue
                except Exception as e:
                    log.warning("send_email: could not find original for threading — %s", e)

            # ── Fallback: fresh email if no original found ───────────────────
            if mail is None:
                mail = ol.CreateItem(0)  # olMailItem
                mail.To = to.strip()
                mail.Subject = subject
                mail.Body = body

            if chosen is not None:
                try:
                    mail.SendUsingAccount = chosen
                except Exception:
                    pass

            mail.ReadReceiptRequested = False
            mail.Save()

            # ResolveAll returns False for valid external addresses not in address book
            try:
                mail.Recipients.ResolveAll()
            except Exception:
                pass

            # Capture ConversationID before Send() — after Send() the COM
            # object is moved to Outbox/Sent and becomes stale (error -2147352567)
            conv_id = getattr(mail, "ConversationID", "") or ""

            mail.Send()

            # Force Outlook to transmit from Outbox
            try:
                ns.SendAndReceive(False)
                time.sleep(1.5)
                outbox = ns.GetDefaultFolder(4)
                if outbox.Items.Count:
                    log.warning("send_email: messages still in Outbox after SendAndReceive")
            except Exception:
                pass

            # Pull InternetMessageId from Sent Items (needed for In-Reply-To matching)
            internet_msg_id = ""
            try:
                _PROP_MSG_ID = "http://schemas.microsoft.com/mapi/proptag/0x1035001F"
                sent_folder = ns.GetDefaultFolder(5)
                items = sent_folder.Items
                items.Sort("[SentOn]", True)
                for i, s in enumerate(items):
                    if i > 20:
                        break
                    try:
                        if (getattr(s, "ConversationID", "") or "") == conv_id:
                            internet_msg_id = s.PropertyAccessor.GetProperty(_PROP_MSG_ID) or ""
                            break
                    except Exception:
                        continue
            except Exception:
                pass

            log.info("send_email: sent to %s conv_id=%s", to, conv_id[:16] if conv_id else "—")
            return True, "", conv_id, internet_msg_id

        except Exception as e:
            last_err = str(e)[:400]
            if attempt < 2 and _is_transient(last_err):
                time.sleep(0.7 * (attempt + 1))
                continue
            break
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass

    log.warning("send_email: failed to %s — %s", to, last_err)
    return False, last_err, "", ""


def poll_inbox(known: list[dict]) -> list[dict]:
    """Scan Outlook Inbox for replies to our sent emails.

    known: list of dicts with keys conv_id, internet_msg_id, contact_email, item_id
           (item_id = WarmupScheduleItem.id, used to tell backend which record replied)

    Returns list of reply dicts:
        {item_id, contact_email, reply_subject, reply_preview, received_at}
    for every item where a reply was detected.
    """
    if not OUTLOOK_AVAILABLE or not known:
        return []

    _PROP_IN_REPLY_TO = "http://schemas.microsoft.com/mapi/proptag/0x1042001F"

    # Build lookup: conv_id → item, internet_msg_id → item
    by_conv: dict[str, dict] = {}
    by_msgid: dict[str, dict] = {}
    by_email: dict[str, dict] = {}
    for k in known:
        if k.get("conv_id"):
            by_conv[k["conv_id"]] = k
        if k.get("internet_msg_id"):
            by_msgid[k["internet_msg_id"]] = k
        if k.get("contact_email"):
            by_email[k["contact_email"].lower()] = k

    replies: list[dict] = []

    try:
        pythoncom.CoInitialize()
        ol = win32com.client.Dispatch("Outlook.Application")
        ns = ol.GetNamespace("MAPI")
        inbox = ns.GetDefaultFolder(6)   # olFolderInbox
        items = inbox.Items
        items.Sort("[ReceivedTime]", True)

        checked = 0
        for msg in items:
            if checked >= 300:
                break
            checked += 1
            try:
                msg_class = getattr(msg, "MessageClass", "") or ""
                # Accept regular replies AND auto-replies (OOF, vacation notices)
                if not any(x in msg_class for x in ("IPM.Note", "IPM.Schedule")):
                    continue

                matched = None
                # 1. Match by ConversationID
                cid = getattr(msg, "ConversationID", "") or ""
                if cid and cid in by_conv:
                    matched = by_conv[cid]
                # 2. Match by In-Reply-To header
                if not matched:
                    try:
                        in_reply_to = msg.PropertyAccessor.GetProperty(_PROP_IN_REPLY_TO) or ""
                        if in_reply_to and in_reply_to in by_msgid:
                            matched = by_msgid[in_reply_to]
                    except Exception:
                        pass
                # 3. Fallback: sender address matches a known contact
                if not matched:
                    sender = (getattr(msg, "SenderEmailAddress", "") or "").lower()
                    if sender in by_email:
                        matched = by_email[sender]

                if not matched:
                    continue

                received = getattr(msg, "ReceivedTime", None)
                received_str = received.strftime("%Y-%m-%d %H:%M") if received else ""
                subject  = (getattr(msg, "Subject", "") or "")[:200]
                preview  = (getattr(msg, "Body", "") or "")[:300].strip()

                replies.append({
                    "item_id":       matched.get("item_id", ""),
                    "contact_email": matched.get("contact_email", ""),
                    "reply_subject": subject,
                    "reply_preview": preview,
                    "received_at":   received_str,
                })
                log.info("poll_inbox: reply detected from %s (item %s)",
                         matched.get("contact_email"), matched.get("item_id"))
            except Exception:
                continue
    except Exception as e:
        log.warning("poll_inbox: error — %s", e)
    finally:
        try:
            pythoncom.CoUninitialize()
        except Exception:
            pass

    return replies
