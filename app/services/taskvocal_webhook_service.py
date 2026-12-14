"""TaskVocal webhook verification, deduplication, and call activity updates."""

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.communication_security import decrypt_credentials
from app.models.communication_activity import CommunicationActivity
from app.models.communication_integration import TenantCommunicationIntegration
from app.models.taskvocal_webhook_event import TaskVocalWebhookEvent


PROVIDER_NAME = "taskvocal"
SIGNATURE_HEADER = "X-TaskVocal-Signature"

# Provider event -> DigiCRM communication activity status.
EVENT_STATUS_MAP = {
    "call.ringing": "ringing",
    "call.answered": "connected",
    "call.completed": "completed",
    "call.failed": "failed",
}


class TaskVocalWebhookError(Exception):
    """Base error for TaskVocal webhook processing."""


class TaskVocalWebhookSignatureError(TaskVocalWebhookError):
    """Raised when a webhook signature is missing or invalid."""


class TaskVocalWebhookPayloadError(TaskVocalWebhookError):
    """Raised when the webhook body cannot be interpreted safely."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _event_data(payload: dict[str, Any]) -> dict[str, Any]:
    """Return the provider's event data object, with a safe fallback."""
    data = payload.get("data")
    return data if isinstance(data, dict) else payload


def _event_type(payload: dict[str, Any]) -> str:
    value = payload.get("event") or payload.get("type") or payload.get("event_type")
    if not isinstance(value, str) or not value.strip():
        raise TaskVocalWebhookPayloadError("Webhook event type is missing.")
    return value.strip().lower()


def _provider_reference(payload: dict[str, Any]) -> str:
    data = _event_data(payload)
    value = (
        data.get("call_sid")
        or data.get("callSid")
        or data.get("provider_reference")
        or data.get("call_id")
        or data.get("id")
        or payload.get("call_sid")
        or payload.get("callSid")
    )
    if not isinstance(value, (str, int)) or not str(value).strip():
        raise TaskVocalWebhookPayloadError(
            "Webhook does not contain a TaskVocal call reference."
        )
    return str(value).strip()


def _event_key(
    payload: dict[str, Any],
    raw_body: bytes,
    tenant_id: int,
) -> str:
    """Build a tenant-scoped key from an explicit event ID or exact body.

    A generic payload ``id`` is deliberately not treated as an event ID: some
    providers use it for the call itself, which would collapse ringing,
    answered, and completed deliveries into one deduplication record.
    """
    data = _event_data(payload)
    candidate = (
        payload.get("event_id")
        or payload.get("webhook_event_id")
        or data.get("event_id")
        or data.get("webhook_event_id")
    )
    if isinstance(candidate, (str, int)) and str(candidate).strip():
        raw_key = str(candidate).strip()
    else:
        raw_key = hashlib.sha256(raw_body).hexdigest()

    # The database constraint is global, so include the resolved tenant ID.
    return f"{tenant_id}:{raw_key}"[:255]


def _get_activity_and_secret(
    db: Session,
    provider_reference: str,
    raw_body: bytes,
    signature: Optional[str],
) -> tuple[CommunicationActivity, str]:
    """Resolve a call to the tenant whose secret validates the webhook.

    Provider call references are not assumed globally unique across
    Sub-Organizations. We therefore test the signature against each matching
    tenant's own secret and accept exactly one match. Tenant IDs or client IDs
    supplied in the webhook body are never trusted for tenant resolution.
    """
    activities = (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.provider == PROVIDER_NAME,
            CommunicationActivity.channel == "call",
            CommunicationActivity.provider_reference == provider_reference,
        )
        .order_by(CommunicationActivity.id.desc())
        .all()
    )
    if not activities:
        raise TaskVocalWebhookPayloadError(
            "No DigiCRM TaskVocal call activity matches this call reference."
        )

    valid_matches: list[tuple[CommunicationActivity, str]] = []
    seen_tenants: set[int] = set()
    for activity in activities:
        if activity.tenant_id in seen_tenants:
            continue
        seen_tenants.add(activity.tenant_id)

        integration = (
            db.query(TenantCommunicationIntegration)
            .filter(
                TenantCommunicationIntegration.tenant_id == activity.tenant_id,
                TenantCommunicationIntegration.provider == PROVIDER_NAME,
            )
            .first()
        )
        if integration is None or not integration.credentials_encrypted:
            continue

        try:
            credentials = decrypt_credentials(integration.credentials_encrypted)
        except Exception:
            continue

        secret = (
            credentials.get("webhook_signing_secret")
            or credentials.get("webhook_secret")
            or credentials.get("signing_secret")
        )
        if isinstance(secret, str) and secret.strip() and verify_taskvocal_signature(
            raw_body, signature, secret.strip()
        ):
            valid_matches.append((activity, secret.strip()))

    if len(valid_matches) == 1:
        return valid_matches[0]
    if len(valid_matches) > 1:
        raise TaskVocalWebhookSignatureError(
            "Webhook signature matches more than one tenant; tenant resolution is ambiguous."
        )
    raise TaskVocalWebhookSignatureError(
        "TaskVocal webhook signature is invalid or no matching tenant signing secret is configured."
    )


def verify_taskvocal_signature(
    raw_body: bytes,
    signature: Optional[str],
    signing_secret: str,
) -> bool:
    """Verify HMAC-SHA256(raw_body, secret), represented as lowercase hex."""
    if not isinstance(raw_body, bytes) or not isinstance(signing_secret, str):
        return False
    if not signing_secret or not isinstance(signature, str):
        return False

    supplied = signature.strip()
    # TaskVocal documents a hex digest. Also accept the conventional sha256=
    # prefix without weakening the digest comparison.
    if supplied.lower().startswith("sha256="):
        supplied = supplied[7:]

    if len(supplied) != 64:
        return False

    expected = hmac.new(
        signing_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, supplied.lower())


def _parse_timestamp(value: Any) -> Optional[datetime]:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(value, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value.strip():
        normalized = value.strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(normalized)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def _apply_call_event(
    activity: CommunicationActivity,
    event_type: str,
    data: dict[str, Any],
) -> None:
    """Apply only documented lifecycle transitions and available call facts."""
    new_status = EVENT_STATUS_MAP.get(event_type)
    if new_status is None:
        return

    # Keep lifecycle state monotonic: late ringing events must not move an
    # answered call backwards, and the first terminal outcome remains final.
    terminal = {"completed", "failed", "unanswered", "busy", "cancelled", "rejected"}
    current_status = (activity.status or "").lower()
    can_advance = current_status not in terminal
    if new_status == "ringing" and current_status == "connected":
        can_advance = False

    # A late event with a different outcome must not overwrite even the
    # provider_status/error/timestamps of an already terminal call.
    if current_status in terminal and new_status != current_status:
        return

    if can_advance:
        activity.status = new_status

    activity.provider_status = event_type
    now = _utc_now()

    if new_status == "ringing" and activity.provider_accepted_at is None:
        activity.provider_accepted_at = _parse_timestamp(
            data.get("timestamp") or data.get("ringing_at")
        ) or now

    if new_status == "connected" and activity.connected_at is None:
        activity.connected_at = _parse_timestamp(
            data.get("answered_at") or data.get("timestamp")
        ) or now

    if new_status in {"completed", "failed"}:
        activity.completed_at = _parse_timestamp(
            data.get("completed_at") or data.get("ended_at") or data.get("timestamp")
        ) or now

    duration = data.get("duration_seconds")
    if isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0:
        activity.duration_seconds = duration

    disposition = data.get("disposition") or data.get("call_disposition")
    if isinstance(disposition, str) and disposition.strip():
        activity.call_disposition = disposition.strip()[:100]

    if new_status == "failed":
        reason = data.get("reason") or data.get("error") or data.get("message")
        if isinstance(reason, str) and reason.strip():
            activity.error_message = reason.strip()[:2000]

    existing_metadata = _as_dict(activity.metadata_json).copy()
    existing_metadata["taskvocal_last_event"] = event_type
    # Keep only useful, non-secret provider result fields.
    for key in ("recording_url", "transcript", "summary", "lead", "billed_minutes"):
        if key in data:
            existing_metadata[f"taskvocal_{key}"] = data[key]
    activity.metadata_json = existing_metadata


def process_taskvocal_webhook(
    db: Session,
    *,
    raw_body: bytes,
    signature: Optional[str],
) -> dict[str, Any]:
    """Verify, deduplicate, and apply one TaskVocal call lifecycle webhook.

    The caller must pass ``await request.body()`` as ``raw_body`` before
    parsing the request. This function commits the event receipt and activity
    update in one database transaction.
    """
    if not isinstance(raw_body, bytes) or not raw_body:
        raise TaskVocalWebhookPayloadError("Webhook request body is empty.")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise TaskVocalWebhookPayloadError("Webhook body is not valid JSON.") from exc

    if not isinstance(payload, dict):
        raise TaskVocalWebhookPayloadError("Webhook JSON must be an object.")

    event_type = _event_type(payload)
    provider_reference = _provider_reference(payload)
    data = _event_data(payload)

    activity, signing_secret = _get_activity_and_secret(
        db,
        provider_reference,
        raw_body,
        signature,
    )
    event_key = _event_key(payload, raw_body, activity.tenant_id)

    # Lock an existing receipt so concurrent retries of a previously failed
    # delivery cannot both reprocess it. PostgreSQL honors FOR UPDATE here.
    existing_event = (
        db.query(TaskVocalWebhookEvent)
        .filter(
            TaskVocalWebhookEvent.tenant_id == activity.tenant_id,
            TaskVocalWebhookEvent.event_key == event_key,
        )
        .with_for_update()
        .first()
    )

    if existing_event is not None and existing_event.status != "failed":
        return {
            "accepted": True,
            "duplicate": True,
            "event_id": existing_event.id,
            "status": existing_event.status,
        }

    attempt_number = 1
    if existing_event is not None:
        # A failed receipt must be retryable. Previously, it was acknowledged
        # as a duplicate forever, preventing TaskVocal retries from recovering.
        receipt = existing_event
        receipt.status = "processing"
        receipt.attempts = (receipt.attempts or 0) + 1
        attempt_number = receipt.attempts
        receipt.last_error = None
        receipt.processed_at = None
        receipt.payload = payload
        receipt.signature_verified = True
    else:
        receipt = TaskVocalWebhookEvent(
            tenant_id=activity.tenant_id,
            event_key=event_key,
            event_type=event_type,
            provider_reference=provider_reference,
            status="processing",
            payload=payload,
            signature_verified=True,
            attempts=1,
        )
        db.add(receipt)

    try:
        _apply_call_event(activity, event_type, data)
        receipt.status = "processed" if event_type in EVENT_STATUS_MAP else "ignored"
        receipt.processed_at = _utc_now()
        db.commit()
        db.refresh(receipt)
    except IntegrityError:
        # Two first-time deliveries may race to insert the same unique event.
        # The transaction that loses the unique constraint acknowledges only
        # after confirming that the winning receipt is now present.
        db.rollback()
        duplicate = (
            db.query(TaskVocalWebhookEvent)
            .filter(
                TaskVocalWebhookEvent.tenant_id == activity.tenant_id,
                TaskVocalWebhookEvent.event_key == event_key,
            )
            .first()
        )
        if duplicate is not None:
            return {
                "accepted": True,
                "duplicate": True,
                "event_id": duplicate.id,
                "status": duplicate.status,
            }
        raise
    except Exception as exc:
        db.rollback()
        # Persist a failed receipt for diagnostics. If this was a retry of an
        # existing failed receipt, update that row rather than attempting a
        # second insert against its unique event key.
        failed_receipt = (
            db.query(TaskVocalWebhookEvent)
            .filter(
                TaskVocalWebhookEvent.tenant_id == activity.tenant_id,
                TaskVocalWebhookEvent.event_key == event_key,
            )
            .with_for_update()
            .first()
        )
        if failed_receipt is None:
            failed_receipt = TaskVocalWebhookEvent(
                tenant_id=activity.tenant_id,
                event_key=event_key,
                event_type=event_type,
                provider_reference=provider_reference,
                status="failed",
                payload=payload,
                signature_verified=True,
                attempts=attempt_number,
                last_error=str(exc)[:2000],
            )
            db.add(failed_receipt)
        else:
            failed_receipt.status = "failed"
            failed_receipt.attempts = max(failed_receipt.attempts or 0, attempt_number)
            failed_receipt.last_error = str(exc)[:2000]
            failed_receipt.payload = payload
            failed_receipt.signature_verified = True
        try:
            db.commit()
        except Exception:
            db.rollback()
        raise

    return {
        "accepted": True,
        "duplicate": False,
        "event_id": receipt.id,
        "status": receipt.status,
        "activity_id": activity.id,
    }
