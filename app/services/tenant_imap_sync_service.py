"""Tenant-isolated IMAP synchronization for inbound lead email replies.

Only messages whose From address matches a Lead.email in the same tenant are
stored. The mailbox cursor is advanced transactionally with each stored or
safely ignored message so retries do not silently skip messages.
"""

from __future__ import annotations

import email
import hashlib
import imaplib
import logging
import re
import ssl
from datetime import datetime, timezone
from email import policy
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Optional

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.communication_security import decrypt_credentials
from app.models.communication_activity import CommunicationActivity
from app.models.communication_integration import TenantCommunicationIntegration
from app.models.lead import Lead
from app.models.tenant_email_sync_state import TenantEmailSyncState

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT_SECONDS = 20
MAX_MESSAGES_PER_SYNC = 100
MAX_BODY_CHARS = 200_000


class TenantImapSyncError(RuntimeError):
    """Safe, user-displayable IMAP synchronization error."""


class _PlainTextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        value = data.strip()
        if value:
            self.parts.append(value)


def _decode_header_value(value: Optional[str]) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value))).strip()
    except (LookupError, UnicodeError, ValueError):
        return value.strip()


def _decode_part(part: email.message.Message) -> str:
    payload = part.get_payload(decode=True)
    if payload is None:
        raw = part.get_payload()
        return raw if isinstance(raw, str) else ""
    charset = part.get_content_charset() or "utf-8"
    try:
        return payload.decode(charset, errors="replace")
    except LookupError:
        return payload.decode("utf-8", errors="replace")


def _message_text(message: email.message.Message) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    parts = message.walk() if message.is_multipart() else [message]
    for part in parts:
        if part.get_content_disposition() == "attachment":
            continue
        content_type = part.get_content_type().lower()
        if content_type == "text/plain":
            plain_parts.append(_decode_part(part))
        elif content_type == "text/html":
            html_parts.append(_decode_part(part))

    if plain_parts:
        content = "\n\n".join(plain_parts)
    elif html_parts:
        parser = _PlainTextHTMLParser()
        parser.feed("\n".join(html_parts))
        content = "\n".join(parser.parts)
    else:
        content = ""

    return content.strip()[:MAX_BODY_CHARS]


def _parse_message_date(value: Optional[str]) -> datetime:
    if value:
        try:
            parsed = parsedate_to_datetime(value)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            pass
    return datetime.now(timezone.utc)


def _extract_fetch_bytes(response: Any) -> Optional[bytes]:
    if not isinstance(response, (list, tuple)):
        return None
    for item in response:
        if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
            return item[1]
    return None


def _response_code(client: imaplib.IMAP4, name: str) -> Optional[int]:
    try:
        values = client.response(name)
        if values and values[1]:
            raw = values[1][0]
            if isinstance(raw, bytes):
                raw = raw.decode("ascii", errors="ignore")
            match = re.search(r"\d+", str(raw))
            if match:
                return int(match.group(0))
    except Exception:
        return None
    return None


def _get_setting(settings: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        value = settings.get(key)
        if value is not None and value != "":
            return value
    return default


def _imap_configuration(
    integration: TenantCommunicationIntegration,
) -> tuple[dict[str, Any], str, int, str, str, str]:
    settings = integration.settings if isinstance(integration.settings, dict) else {}
    try:
        credentials = decrypt_credentials(integration.credentials_encrypted or "")
    except Exception as exc:
        raise TenantImapSyncError("The tenant IMAP credentials could not be decrypted.") from exc

    host = _get_setting(settings, "imap_host", "host", "imap_server")
    username = _get_setting(credentials, "username", "imap_username", "email", "mailbox")
    password = _get_setting(credentials, "password", "imap_password", "app_password")
    if not host or not username or not password:
        raise TenantImapSyncError("IMAP host, username, and password must be configured.")

    try:
        port = int(_get_setting(settings, "imap_port", "port", default=993))
    except (TypeError, ValueError) as exc:
        raise TenantImapSyncError("The configured IMAP port is invalid.") from exc
    if not 1 <= port <= 65535:
        raise TenantImapSyncError("The configured IMAP port is invalid.")

    encryption = str(
        _get_setting(settings, "imap_encryption", "encryption", default="ssl")
    ).strip().lower()
    if encryption in {"starttls", "tls"}:
        encryption = "tls"
    elif encryption in {"ssl", "ssl/tls", "implicit_ssl"}:
        encryption = "ssl"
    elif encryption in {"none", "plain"}:
        encryption = "none"
    else:
        raise TenantImapSyncError("The configured IMAP encryption mode is unsupported.")

    folder = str(_get_setting(settings, "imap_folder", "mailbox_folder", default="INBOX")).strip()
    if not folder or len(folder) > 255:
        raise TenantImapSyncError("The configured IMAP mailbox folder is invalid.")

    return credentials, str(host).strip(), port, encryption, str(username).strip(), folder


def _connect_imap(host: str, port: int, encryption: str) -> imaplib.IMAP4:
    timeout = DEFAULT_TIMEOUT_SECONDS
    try:
        if encryption == "ssl":
            return imaplib.IMAP4_SSL(
                host,
                port,
                ssl_context=ssl.create_default_context(),
                timeout=timeout,
            )
        client = imaplib.IMAP4(host, port, timeout=timeout)
        if encryption == "tls":
            client.starttls(ssl_context=ssl.create_default_context())
        return client
    except (OSError, imaplib.IMAP4.error, ssl.SSLError) as exc:
        raise TenantImapSyncError("Could not connect to the tenant IMAP server. Check the host, port, and encryption settings.") from exc


def _find_lead(db: Session, tenant_id: int, sender_email: str) -> Optional[Lead]:
    normalized = sender_email.strip().lower()
    if not normalized:
        return None
    return (
        db.query(Lead)
        .filter(
            Lead.tenant_id == tenant_id,
            Lead.email.isnot(None),
            func.lower(Lead.email) == normalized,
        )
        .first()
    )


def _email_thread_id(message: email.message.Message) -> Optional[str]:
    """Return a stable conversation root identifier from RFC threading headers."""
    references = _decode_header_value(message.get("References"))
    in_reply_to = _decode_header_value(message.get("In-Reply-To"))
    message_id = _decode_header_value(message.get("Message-ID"))

    # References is an ordered chain; its first Message-ID is the conversation
    # root. Otherwise use the immediate parent, then this message's own ID.
    candidates = references.split() if references else []
    if candidates:
        return candidates[0][:998]
    if in_reply_to:
        return in_reply_to.split()[0][:998]
    if message_id:
        return message_id.split()[0][:998]
    return None


def _stable_message_reference(
    message_id: str,
    tenant_id: int,
    integration_id: int,
    folder: str,
    uid_validity: int,
    uid: int,
) -> str:
    normalized = message_id.strip()
    if normalized:
        # Keep ordinary Message-IDs readable. Hash unusually long values so
        # truncation cannot make two distinct messages share a reference.
        if len(normalized) <= 255:
            return normalized
        digest = hashlib.sha256(normalized.encode("utf-8", errors="replace")).hexdigest()
        return f"imap-message-id:{digest}"
    # Message-ID is optional in real mail. UIDVALIDITY + UID is stable for
    # this mailbox generation and prevents duplicate ingestion on retries.
    return f"imap:{tenant_id}:{integration_id}:{folder}:{uid_validity}:{uid}"[:255]


def _header_message(client: imaplib.IMAP4, uid: int) -> email.message.Message:
    status, data = client.uid("fetch", str(uid), "(BODY.PEEK[HEADER])")
    if status != "OK":
        raise TenantImapSyncError("An email header could not be read from the tenant mailbox.")
    raw = _extract_fetch_bytes(data)
    if raw is None:
        raise TenantImapSyncError("The tenant IMAP server returned an unreadable email header.")
    return email.message_from_bytes(raw, policy=policy.default)


def _full_message(client: imaplib.IMAP4, uid: int) -> email.message.Message:
    status, data = client.uid("fetch", str(uid), "(BODY.PEEK[])")
    if status != "OK":
        raise TenantImapSyncError("A matched email could not be downloaded from the tenant mailbox.")
    raw = _extract_fetch_bytes(data)
    if raw is None:
        raise TenantImapSyncError("The tenant IMAP server returned an unreadable email message.")
    return email.message_from_bytes(raw, policy=policy.default)


def _store_inbound_activity(
    db: Session,
    *,
    tenant_id: int,
    lead: Lead,
    message: email.message.Message,
    sender_email: str,
    reference: str,
    uid: int,
    uid_validity: int,
    folder: str,
) -> bool:
    exists = (
        db.query(CommunicationActivity.id)
        .filter(
            CommunicationActivity.tenant_id == tenant_id,
            CommunicationActivity.provider == "imap",
            CommunicationActivity.direction == "inbound",
            CommunicationActivity.provider_reference == reference,
        )
        .first()
    )
    if exists:
        return False

    subject = _decode_header_value(message.get("Subject"))[:500] or None
    content = _message_text(message)
    message_date = _parse_message_date(message.get("Date"))
    metadata = {
        "message_id": _decode_header_value(message.get("Message-ID"))[:998] or None,
        "in_reply_to": _decode_header_value(message.get("In-Reply-To"))[:998] or None,
        "references": _decode_header_value(message.get("References"))[:4000] or None,
        "thread_id": _email_thread_id(message),
        "from_name": _decode_header_value(parseaddr(str(message.get("From", "")))[0])[:255] or None,
        "from_email": sender_email,
        "to": _decode_header_value(message.get("To"))[:2000] or None,
        "cc": _decode_header_value(message.get("Cc"))[:2000] or None,
        "imap_uid": uid,
        "imap_uid_validity": uid_validity,
        "mailbox_folder": folder,
        "message_date": message_date.isoformat(),
    }

    activity = CommunicationActivity(
        tenant_id=tenant_id,
        lead_id=lead.id,
        channel="email",
        direction="inbound",
        provider="imap",
        status="received",
        provider_reference=reference,
        recipient=sender_email,
        subject=subject,
        content=content,
        metadata_json=metadata,
        attempted_at=message_date,
        provider_accepted_at=message_date,
    )
    # A savepoint isolates a duplicate-key race without rolling back the
    # mailbox cursor or other work in the outer sync transaction.
    try:
        with db.begin_nested():
            db.add(activity)
            db.flush()
        return True
    except IntegrityError:
        return False


def sync_tenant_imap_mailbox(
    db: Session,
    tenant_id: int,
    *,
    max_messages: int = MAX_MESSAGES_PER_SYNC,
) -> dict[str, Any]:
    """Sync a bounded batch of one tenant's enabled IMAP mailbox.

    The function is safe to call repeatedly. It never searches or downloads
    message bodies for unrelated senders; only headers are read until the
    sender is matched to a lead belonging to this tenant.
    """
    if isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0:
        raise ValueError("A valid tenant ID is required.")
    if isinstance(max_messages, bool) or not isinstance(max_messages, int) or not 1 <= max_messages <= 500:
        raise ValueError("max_messages must be between 1 and 500.")

    integration = (
        db.query(TenantCommunicationIntegration)
        .filter(
            TenantCommunicationIntegration.tenant_id == tenant_id,
            TenantCommunicationIntegration.provider == "imap",
            TenantCommunicationIntegration.is_enabled.is_(True),
        )
        .first()
    )
    if integration is None:
        raise TenantImapSyncError("IMAP is not enabled for this tenant.")
    if not integration.credentials_encrypted:
        raise TenantImapSyncError("IMAP credentials have not been configured for this tenant.")

    credentials, host, port, encryption, username, folder = _imap_configuration(integration)
    password = _get_setting(credentials, "password", "imap_password", "app_password")
    if not password:
        raise TenantImapSyncError("The tenant IMAP password or app password is missing.")

    state = (
        db.query(TenantEmailSyncState)
        .filter(TenantEmailSyncState.tenant_id == tenant_id)
        .with_for_update()
        .first()
    )
    if state is None:
        state = TenantEmailSyncState(
            tenant_id=tenant_id,
            integration_id=integration.id,
            mailbox_folder=folder,
            uid_validity=None,
            last_processed_uid=0,
        )
        db.add(state)
        db.flush()
    elif state.integration_id != integration.id:
        raise TenantImapSyncError("The mailbox sync state does not match this tenant's IMAP integration.")

    # A folder change is a different UID namespace even when the server happens
    # to report the same UIDVALIDITY value.
    folder_changed = state.mailbox_folder != folder
    if folder_changed:
        state.mailbox_folder = folder
        state.uid_validity = None
        state.last_processed_uid = 0
        db.flush()

    client: Optional[imaplib.IMAP4] = None
    processed = 0
    stored = 0
    ignored = 0
    last_uid = int(state.last_processed_uid or 0)

    try:
        client = _connect_imap(host, port, encryption)
        try:
            client.login(username, str(password))
        except (imaplib.IMAP4.error, OSError) as exc:
            raise TenantImapSyncError("IMAP authentication failed. Check the mailbox username and app password.") from exc

        select_status, _ = client.select(folder, readonly=True)
        if select_status != "OK":
            raise TenantImapSyncError("The configured IMAP mailbox folder could not be opened.")

        uid_validity = _response_code(client, "UIDVALIDITY")
        if uid_validity is None:
            raise TenantImapSyncError("The IMAP server did not provide mailbox UIDVALIDITY.")
        if state.uid_validity != uid_validity:
            state.uid_validity = uid_validity
            state.last_processed_uid = 0
            last_uid = 0
            state.mailbox_folder = folder
            db.flush()

        search_status, search_data = client.uid("search", None, f"UID {last_uid + 1}:*")
        if search_status != "OK":
            raise TenantImapSyncError("The tenant mailbox could not be searched.")
        uid_blob = search_data[0] if search_data and search_data[0] else b""
        # Some IMAP servers include the current maximum UID for a range ending
        # in '*', even when the lower bound is beyond the mailbox end.
        uids = sorted(
            uid for uid in {int(value) for value in uid_blob.split() if value.isdigit()}
            if uid > last_uid
        )[:max_messages]

        for uid in uids:
            header = _header_message(client, uid)
            sender_name, sender_email = parseaddr(str(header.get("From", "")))
            sender_email = sender_email.strip().lower()
            lead = _find_lead(db, tenant_id, sender_email)

            if lead is None:
                ignored += 1
                state.last_processed_uid = uid
                state.last_synced_at = datetime.now(timezone.utc)
                last_uid = uid
                processed += 1
                continue

            full_message = _full_message(client, uid)
            message_id = _decode_header_value(full_message.get("Message-ID"))
            reference = _stable_message_reference(
                message_id,
                tenant_id,
                integration.id,
                folder,
                uid_validity,
                uid,
            )
            try:
                was_stored = _store_inbound_activity(
                    db,
                    tenant_id=tenant_id,
                    lead=lead,
                    message=full_message,
                    sender_email=sender_email,
                    reference=reference,
                    uid=uid,
                    uid_validity=uid_validity,
                    folder=folder,
                )
                state.last_processed_uid = uid
                state.last_synced_at = datetime.now(timezone.utc)
                state.last_error = None
                if was_stored:
                    stored += 1
                else:
                    ignored += 1
            except Exception:
                db.rollback()
                raise

            last_uid = uid
            processed += 1

        state = db.query(TenantEmailSyncState).filter(TenantEmailSyncState.tenant_id == tenant_id).first()
        if state is not None:
            state.last_error = None
            state.last_synced_at = datetime.now(timezone.utc)
        # Commit once per batch. The row-level lock remains held for the whole
        # mailbox pass, and messages plus cursor advance atomically.
        db.commit()

        return {
            "tenant_id": tenant_id,
            "integration_id": integration.id,
            "mailbox_folder": folder,
            "processed": processed,
            "stored": stored,
            "ignored": ignored,
            "last_processed_uid": last_uid,
            "uid_validity": uid_validity,
        }

    except Exception as exc:
        db.rollback()
        safe_message = exc.args[0] if isinstance(exc, TenantImapSyncError) and exc.args else "IMAP synchronization failed."
        try:
            failed_state = (
                db.query(TenantEmailSyncState)
                .filter(TenantEmailSyncState.tenant_id == tenant_id)
                .first()
            )
            if failed_state is not None:
                failed_state.last_error = str(safe_message)[:2000]
                db.commit()
        except Exception:
            db.rollback()
        if isinstance(exc, TenantImapSyncError):
            raise
        logger.exception("Tenant IMAP sync failed for tenant_id=%s", tenant_id)
        raise TenantImapSyncError("IMAP synchronization failed. Check the mailbox settings and server availability.") from exc
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass
