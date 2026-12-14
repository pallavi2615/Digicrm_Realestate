
# app/services/pipebot_webhook_service.py

import re
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.communication_activity import CommunicationActivity
from app.models.communication_integration import TenantCommunicationIntegration
from app.models.lead import Lead
from app.models.webhook_event import WebhookEvent
from app.schemas.pipebot_webhook import PipebotWebhookEnvelope


SUPPORTED_EVENTS = {
    "whatsapp.message.received",
    "whatsapp.message.sent",
    "whatsapp.message.delivered",
    "whatsapp.message.read",
    "whatsapp.message.failed",
}

STATUS_PRIORITY = {
    "initiated": 0,
    "submitted": 1,
    "sent": 2,
    "delivered": 3,
    "read": 4,
}


class PipebotWebhookError(Exception):
    """Base exception for Pipebot webhook processing."""


class PipebotWebhookMappingError(PipebotWebhookError):
    """Webhook cannot be mapped safely to a DigiCRM tenant."""


def _digits(value: Any) -> str:
    """Normalize phone numbers for matching."""
    return re.sub(r"\D", "", str(value or ""))


def _phone_matches(first: Any, second: Any) -> bool:
    """
    Match exact normalized numbers or an Indian number
    with/without the country code.
    """
    a = _digits(first)
    b = _digits(second)

    if not a or not b:
        return False

    if a == b:
        return True

    if len(a) == 12 and a.startswith("91") and len(b) == 10:
        return a[2:] == b

    if len(b) == 12 and b.startswith("91") and len(a) == 10:
        return b[2:] == a

    return False


def _event_time(value: Any) -> datetime:
    """Convert a Unix timestamp or ISO datetime to UTC."""
    if isinstance(value, datetime):
        dt = value
    elif value is None or value == "":
        raise ValueError("Webhook message timestamp is missing.")
    elif isinstance(value, (int, float)):
        dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
    elif isinstance(value, str) and value.strip().replace(".", "", 1).isdigit():
        dt = datetime.fromtimestamp(float(value), tz=timezone.utc)
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)

    return dt.astimezone(timezone.utc)


def _get_attributes(payload: PipebotWebhookEnvelope) -> Any:
    resource = payload.data.resource if payload.data else None
    return resource.attributes if resource else None


def _get_message_id(payload: PipebotWebhookEnvelope) -> Optional[str]:
    resource = payload.data.resource if payload.data else None
    attributes = _get_attributes(payload)

    value = (
        (attributes.message_id if attributes else None)
        or (resource.id if resource else None)
    )
    return str(value).strip() if value else None


def _get_business_number_id(
    payload: PipebotWebhookEnvelope,
) -> Optional[str]:
    relationships = payload.data.relationships if payload.data else None
    metadata = relationships.metadata if relationships else None

    value = metadata.phone_number_id if metadata else None
    return str(value).strip() if value else None


def _resolve_tenant(
    db: Session,
    payload: PipebotWebhookEnvelope,
) -> int:
    """
    Match Pipebot configuration to exactly one DigiCRM tenant.

    Required integration settings:
        pipebot_tenant_id
        phone_number_id

    Pipebot's tenant.id must never be used directly as
    the DigiCRM tenant_id.
    """
    pipebot_tenant_id = (
        str(payload.tenant.id)
        if payload.tenant and payload.tenant.id is not None
        else None
    )
    phone_number_id = _get_business_number_id(payload)

    if not pipebot_tenant_id or not phone_number_id:
        raise PipebotWebhookMappingError(
            "Missing Pipebot tenant ID or business phone number ID."
        )

    integrations = (
        db.query(TenantCommunicationIntegration)
        .filter(
            TenantCommunicationIntegration.provider == "pipebot",
            TenantCommunicationIntegration.is_enabled.is_(True),
        )
        .all()
    )

    matches = []

    for integration in integrations:
        settings = integration.settings or {}

        if not isinstance(settings, dict):
            continue

        configured_tenant = settings.get("pipebot_tenant_id")
        configured_phone = settings.get("phone_number_id")

        if (
            configured_tenant is not None
            and configured_phone is not None
            and str(configured_tenant) == pipebot_tenant_id
            and str(configured_phone) == phone_number_id
        ):
            matches.append(integration.tenant_id)

    matches = list(set(matches))

    if len(matches) != 1:
        raise PipebotWebhookMappingError(
            "No unique enabled DigiCRM tenant mapping found "
            "for the Pipebot tenant and business phone number."
        )

    return matches[0]


def _find_lead(
    db: Session,
    tenant_id: int,
    phone_number: str,
) -> Optional[Lead]:
    """Find a unique CRM lead by WhatsApp phone number."""
    phone = _digits(phone_number)

    if not phone:
        return None

    candidates = (
        db.query(Lead)
        .filter(
            Lead.tenant_id == tenant_id,
            Lead.phone.isnot(None),
        )
        .all()
    )

    matches = [
        lead for lead in candidates
        if _phone_matches(lead.phone, phone)
    ]

    # Never attach a message to an arbitrary lead if multiple
    # records share the same phone number.
    return matches[0] if len(matches) == 1 else None


def _record_incoming_message(
    db: Session,
    tenant_id: int,
    payload: PipebotWebhookEnvelope,
) -> dict[str, Any]:
    attributes = _get_attributes(payload)

    if attributes is None:
        raise ValueError("Incoming webhook has no message attributes.")

    sender = _digits(attributes.from_)

    if not sender:
        raise ValueError("Incoming WhatsApp sender is missing.")

    message_id = _get_message_id(payload)

    if not message_id:
        raise ValueError("Incoming WhatsApp message ID is missing.")

    existing = (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.tenant_id == tenant_id,
            CommunicationActivity.provider == "pipebot",
            CommunicationActivity.direction == "inbound",
            CommunicationActivity.provider_reference == message_id,
        )
        .first()
    )

    if existing:
        return {
            "action": "already_recorded",
            "activity_id": existing.id,
            "lead_id": existing.lead_id,
        }

    lead = _find_lead(db, tenant_id, sender)

    timestamp = _event_time(attributes.timestamp)

    relationships = payload.data.relationships if payload.data else None
    contact = relationships.contact if relationships else None

    activity = CommunicationActivity(
        tenant_id=tenant_id,
        lead_id=lead.id if lead else None,
        assigned_to_user_id=lead.assigned_to if lead else None,
        channel="whatsapp",
        direction="inbound",
        provider="pipebot",
        status="completed",
        provider_reference=message_id,
        recipient=sender,
        content=attributes.text,
        provider_status="received",
        attempted_at=timestamp,
        completed_at=timestamp,
        metadata_json={
            "message_type": attributes.type,
            "sender_phone": sender,
            "contact_name": contact.name if contact else None,
            "phone_number_id": _get_business_number_id(payload),
            "provider_message_timestamp": timestamp.isoformat(),
            "pipebot_event_id": payload.event.id,
        },
    )

    db.add(activity)
    db.flush()

    return {
        "action": "incoming_recorded",
        "activity_id": activity.id,
        "lead_id": activity.lead_id,
        "message_id": message_id,
    }


def _update_outgoing_status(
    db: Session,
    tenant_id: int,
    payload: PipebotWebhookEnvelope,
) -> dict[str, Any]:
    attributes = _get_attributes(payload)

    if attributes is None:
        raise ValueError("Status webhook has no attributes.")

    message_id = _get_message_id(payload)

    if not message_id:
        raise ValueError("Status webhook has no message ID.")

    status = (
        attributes.status
        or payload.event.type.rsplit(".", 1)[-1]
    ).lower()

    if status not in {"sent", "delivered", "read", "failed"}:
        return {
            "action": "unsupported_status",
            "message_id": message_id,
        }

    activity = (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.tenant_id == tenant_id,
            CommunicationActivity.provider == "pipebot",
            CommunicationActivity.channel == "whatsapp",
            CommunicationActivity.direction == "outbound",
            CommunicationActivity.provider_reference == message_id,
        )
        .order_by(CommunicationActivity.id.desc())
        .first()
    )

    if activity is None:
        # Preserve the webhook event for future reconciliation.
        # Do not attach a status to a message using only its
        # recipient phone number.
        return {
            "action": "outgoing_message_not_found",
            "message_id": message_id,
            "provider_status": status,
        }

    current_status = (activity.status or "").lower()

    # Never downgrade a message from read to delivered, etc.
    if (
        status in STATUS_PRIORITY
        and STATUS_PRIORITY.get(current_status, -1)
        > STATUS_PRIORITY[status]
    ):
        return {
            "action": "older_status_ignored",
            "activity_id": activity.id,
            "provider_status": status,
        }

    # A late failure event should not overwrite confirmed
    # delivery or read.
    if status == "failed" and current_status in {"delivered", "read"}:
        return {
            "action": "late_failure_ignored",
            "activity_id": activity.id,
        }

    timestamp = _event_time(attributes.timestamp)

    activity.provider_status = status

    # Existing communication statuses use "submitted" for
    # provider acceptance. Keep that convention for "sent".
    activity.status = "submitted" if status == "sent" else status

    if status == "sent":
        activity.provider_accepted_at = (
            activity.provider_accepted_at or timestamp
        )
    elif status == "delivered":
        activity.delivered_at = timestamp
    elif status == "read":
        activity.read_at = timestamp
    elif status == "failed":
        activity.completed_at = timestamp
        activity.error_message = "Pipebot reported message failure."

    metadata = dict(activity.metadata_json or {})
    metadata["last_pipebot_event_id"] = payload.event.id
    metadata["last_provider_status"] = status
    activity.metadata_json = metadata

    db.flush()

    return {
        "action": "outgoing_status_updated",
        "activity_id": activity.id,
        "message_id": message_id,
        "provider_status": status,
    }


def process_pipebot_webhook(
    db: Session,
    payload: PipebotWebhookEnvelope,
) -> dict[str, Any]:
    """
    Process one validated Pipebot webhook.

    IMPORTANT:
    The HTTP route must authenticate the webhook request
    before calling this function.

    All database changes are committed together.
    """
    event_id = payload.event.id.strip()
    event_type = payload.event.type.strip().lower()

    if not event_id:
        raise ValueError("Pipebot event ID is missing.")

    if event_type not in SUPPORTED_EVENTS:
        return {
            "success": True,
            "event_id": event_id,
            "action": "unsupported_event_ignored",
        }

    existing = (
        db.query(WebhookEvent)
        .filter(WebhookEvent.event_id == event_id)
        .first()
    )

    if existing and existing.status == "processed":
        return {
            "success": True,
            "event_id": event_id,
            "action": "duplicate_ignored",
        }

    tenant_id = _resolve_tenant(db, payload)

    try:
        if existing:
            event_record = existing
            event_record.attempts = (event_record.attempts or 0) + 1
        else:
            event_record = WebhookEvent(
                tenant_id=tenant_id,
                event_id=event_id,
                webhook_id="pipebot",
                attempts=1,
                max_attempts=5,
            )
            db.add(event_record)

        event_record.tenant_id = tenant_id
        event_record.status = "pending"
        event_record.payload = payload.model_dump(
            mode="json",
            by_alias=True,
        )

        # Reserve the unique event ID before modifying activities.
        db.flush()

        if event_type == "whatsapp.message.received":
            result = _record_incoming_message(
                db, tenant_id, payload
            )
        else:
            result = _update_outgoing_status(
                db, tenant_id, payload
            )

        event_record.status = "processed"
        event_record.last_error = None
        event_record.response_status = 200
        event_record.response_body = result["action"]

        db.commit()

        return {
            "success": True,
            "event_id": event_id,
            "tenant_id": tenant_id,
            **result,
        }

    except IntegrityError:
        db.rollback()

        duplicate = (
            db.query(WebhookEvent)
            .filter(WebhookEvent.event_id == event_id)
            .first()
        )

        if duplicate and duplicate.status == "processed":
            return {
                "success": True,
                "event_id": event_id,
                "action": "duplicate_ignored",
            }

        raise

    except Exception:
        db.rollback()
        raise
