
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, desc
from sqlalchemy.orm import Session

from app.models.communication_activity import CommunicationActivity
from app.models.lead import Lead


WHATSAPP_CUSTOMER_SERVICE_WINDOW = timedelta(hours=24)


def _validate_positive_id(value: int, field_name: str) -> int:
    """Validate tenant and lead IDs."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"A valid {field_name} is required.")

    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")

    return value


def _normalize_datetime(value: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _get_latest_inbound_whatsapp_message(
    db: Session,
    tenant_id: int,
    lead_id: int,
) -> Optional[CommunicationActivity]:
    """
    Find the latest inbound WhatsApp message for a lead.

    Only inbound WhatsApp activities from Pipebot are considered.
    Outbound messages, template sends, delivery receipts and read
    receipts must never open or extend the customer-service window.
    """

    timestamp_expression = func.coalesce(
        CommunicationActivity.attempted_at,
        CommunicationActivity.created_at,
    )

    return (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.tenant_id == tenant_id,
            CommunicationActivity.lead_id == lead_id,
            CommunicationActivity.channel == "whatsapp",
            CommunicationActivity.provider == "pipebot",
            CommunicationActivity.direction == "inbound",
        )
        .order_by(
            desc(timestamp_expression),
            desc(CommunicationActivity.id),
        )
        .first()
    )


def get_whatsapp_window_status(
    db: Session,
    tenant_id: int,
    lead_id: int,
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """
    Calculate WhatsApp's 24-hour customer-service window.

    The window starts from the customer's latest inbound message.

    Free-form text is available only while the window is open.
    Approved templates may be sent outside the window, subject
    to template approval, consent and the existing permission checks.

    Args:
        db: Active SQLAlchemy database session.
        tenant_id: DigiCRM tenant ID.
        lead_id: CRM lead ID.
        now: Optional reference time, useful for deterministic testing.

    Returns:
        A JSON-serializable dictionary describing window eligibility.
    """

    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

    # Ensure that the lead belongs to the requested tenant.
    lead_exists = (
        db.query(Lead.id)
        .filter(
            Lead.id == lead_id,
            Lead.tenant_id == tenant_id,
        )
        .first()
    )

    if lead_exists is None:
        raise ValueError(
            "The specified lead does not belong to this tenant."
        )

    current_time = _normalize_datetime(
        now if now is not None else datetime.now(timezone.utc)
    )

    latest_message = _get_latest_inbound_whatsapp_message(
        db=db,
        tenant_id=tenant_id,
        lead_id=lead_id,
    )

    # No recorded customer reply means the 24-hour window is closed.
    if latest_message is None:
        return {
            "lead_id": lead_id,
            "window_open": False,
            "can_send_text": False,
            "template_required": True,
            "last_customer_message_at": None,
            "window_expires_at": None,
            "remaining_seconds": 0,
            "remaining_minutes": 0,
            "remaining_hours": 0,
            "status": "closed",
            "reason": (
                "No inbound WhatsApp message has been recorded "
                "from this customer. An approved template is "
                "required to initiate the conversation."
            ),
        }

    message_timestamp = (
        latest_message.attempted_at
        or latest_message.created_at
    )

    if message_timestamp is None:
        raise ValueError(
            "The latest inbound WhatsApp message has no valid timestamp."
        )

    message_timestamp = _normalize_datetime(message_timestamp)

    expires_at = (
        message_timestamp + WHATSAPP_CUSTOMER_SERVICE_WINDOW
    )

    remaining = expires_at - current_time

    # A message timestamp in the future must not open the window.
    if message_timestamp > current_time:
        window_open = False
        remaining = timedelta(0)
        status = "invalid_timestamp"
        reason = (
            "The latest inbound WhatsApp message has a future "
            "timestamp. Normal text messaging is unavailable."
        )

    elif remaining.total_seconds() > 0:
        window_open = True
        status = "open"
        reason = (
            "The customer's 24-hour WhatsApp service window is open. "
            "Normal text messages can be sent."
        )

    else:
        window_open = False
        status = "closed"
        remaining = timedelta(0)
        reason = (
            "The customer's 24-hour WhatsApp service window has expired. "
            "An approved WhatsApp template is required."
        )

    remaining_seconds = max(
        0,
        int(remaining.total_seconds()),
    )

    return {
        "lead_id": lead_id,
        "window_open": window_open,
        "can_send_text": window_open,
        "template_required": not window_open,
        "last_customer_message_at": message_timestamp.isoformat(),
        "window_expires_at": expires_at.isoformat(),
        "remaining_seconds": remaining_seconds,
        "remaining_minutes": remaining_seconds // 60,
        "remaining_hours": remaining_seconds // 3600,
        "status": status,
        "reason": reason,
    }


def is_whatsapp_window_open(
    db: Session,
    tenant_id: int,
    lead_id: int,
    *,
    now: Optional[datetime] = None,
) -> bool:
    """
    Convenience helper for backend send-message enforcement.

    Returns True only when normal WhatsApp text messaging is allowed.
    """

    result = get_whatsapp_window_status(
        db=db,
        tenant_id=tenant_id,
        lead_id=lead_id,
        now=now,
    )

    return result["window_open"]
