
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.communication_activity import CommunicationActivity
from app.models.lead import Lead
from app.models.user import User


VALID_CHANNELS = {"call", "whatsapp", "email"}
VALID_PROVIDERS = {"dialshree", "greeter", "pipebot", "smtp", "imap", "taskvocal"}
VALID_DIRECTIONS = {"outbound", "inbound"}

VALID_STATUSES = {
    "initiated",
    "submitted",
    "accepted",
    "queued",
    "ringing",
    "connected",
    "completed",
    "delivered",
    "read",
    "failed",
    "unanswered",
    "busy",
    "cancelled",
    "rejected",
    "received",
}

ACTIVITY_UPDATE_FIELDS = {
    "assigned_to_user_id",
    "status",
    "provider_reference",
    "recipient",
    "subject",
    "content",
    "call_disposition",
    "duration_seconds",
    "provider_status",
    "error_message",
    "metadata_json",
    "attempted_at",
    "provider_accepted_at",
    "connected_at",
    "completed_at",
    "delivered_at",
    "read_at",
}

STATUS_TIMESTAMP_FIELDS = {
    "accepted": "provider_accepted_at",
    "connected": "connected_at",
    "completed": "completed_at",
    "delivered": "delivered_at",
    "read": "read_at",
}

TERMINAL_STATUSES = {
    "completed",
    "failed",
    "unanswered",
    "busy",
    "cancelled",
    "rejected",
}


def _validate_positive_id(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"A valid {field_name} is required.")

    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")

    return value


def _validate_tenant_id(tenant_id: int) -> int:
    return _validate_positive_id(tenant_id, "tenant ID")


def _normalize_value(
    value: str,
    allowed_values: set[str],
    field_name: str,
) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} is required.")

    normalized = value.strip().lower()

    if normalized not in allowed_values:
        raise ValueError(f"Unsupported {field_name}: {value}")

    return normalized


def _validate_status(status: str) -> str:
    return _normalize_value(
        status,
        VALID_STATUSES,
        "communication status",
    )


def _validate_tenant_record(
    db: Session,
    model: Any,
    record_id: Optional[int],
    tenant_id: int,
    field_name: str,
) -> None:
    """
    Ensure a referenced Lead or User belongs to the same tenant.
    """

    if record_id is None:
        return

    _validate_positive_id(record_id, field_name)

    exists = (
        db.query(model.id)
        .filter(
            model.id == record_id,
            model.tenant_id == tenant_id,
        )
        .first()
    )

    if exists is None:
        raise ValueError(
            f"The specified {field_name} does not belong to this tenant."
        )


def _validate_activity_references(
    db: Session,
    tenant_id: int,
    *,
    lead_id: Optional[int] = None,
    initiated_by_user_id: Optional[int] = None,
    assigned_to_user_id: Optional[int] = None,
) -> None:
    _validate_tenant_record(
        db,
        Lead,
        lead_id,
        tenant_id,
        "lead ID",
    )

    _validate_tenant_record(
        db,
        User,
        initiated_by_user_id,
        tenant_id,
        "initiating user ID",
    )

    _validate_tenant_record(
        db,
        User,
        assigned_to_user_id,
        tenant_id,
        "assigned user ID",
    )


def create_communication_activity(
    db: Session,
    tenant_id: int,
    *,
    channel: str,
    provider: str,
    lead_id: Optional[int] = None,
    initiated_by_user_id: Optional[int] = None,
    assigned_to_user_id: Optional[int] = None,
    direction: str = "outbound",
    status: str = "initiated",
    provider_reference: Optional[str] = None,
    recipient: Optional[str] = None,
    subject: Optional[str] = None,
    content: Optional[str] = None,
    call_disposition: Optional[str] = None,
    duration_seconds: Optional[int] = None,
    provider_status: Optional[str] = None,
    error_message: Optional[str] = None,
    metadata_json: Optional[dict[str, Any]] = None,
    attempted_at: Optional[datetime] = None,
) -> CommunicationActivity:
    """
    Create a tenant-scoped communication activity.

    Outbound activities record attempts; inbound IMAP email activities
    record messages received from the tenant mailbox.
    """

    tenant_id = _validate_tenant_id(tenant_id)

    channel = _normalize_value(
        channel,
        VALID_CHANNELS,
        "communication channel",
    )

    provider = _normalize_value(
        provider,
        VALID_PROVIDERS,
        "communication provider",
    )

    direction = _normalize_value(
        direction,
        VALID_DIRECTIONS,
        "communication direction",
    )

    status = _validate_status(status)

    if duration_seconds is not None:
        if (
            isinstance(duration_seconds, bool)
            or not isinstance(duration_seconds, int)
        ):
            raise ValueError("Duration must be an integer.")

        if duration_seconds < 0:
            raise ValueError("Duration cannot be negative.")

    if metadata_json is not None and not isinstance(metadata_json, dict):
        raise ValueError("metadata_json must be a dictionary.")

    if channel == "call" and provider not in {"dialshree", "greeter", "taskvocal"}:
        raise ValueError("Call activities must use the DialShree or Greeter provider.")

    if channel == "whatsapp" and provider != "pipebot":
        raise ValueError("WhatsApp activities must use the Pipebot provider.")

    if channel == "email":
        if provider == "smtp" and direction != "outbound":
            raise ValueError("SMTP email activities must be outbound.")
        if provider == "imap" and direction != "inbound":
            raise ValueError("IMAP email activities must be inbound.")
        if provider not in {"smtp", "imap"}:
            raise ValueError("Email activities must use the SMTP or IMAP provider.")

    if provider == "imap" and channel != "email":
        raise ValueError("IMAP activities must use the email channel.")

    _validate_activity_references(
        db,
        tenant_id,
        lead_id=lead_id,
        initiated_by_user_id=initiated_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
    )

    now = datetime.now(timezone.utc)

    activity = CommunicationActivity(
        tenant_id=tenant_id,
        lead_id=lead_id,
        initiated_by_user_id=initiated_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
        channel=channel,
        direction=direction,
        provider=provider,
        status=status,
        provider_reference=provider_reference,
        recipient=recipient,
        subject=subject,
        content=content,
        call_disposition=call_disposition,
        duration_seconds=duration_seconds,
        provider_status=provider_status,
        error_message=error_message,
        metadata_json=metadata_json,
        attempted_at=attempted_at or now,
    )

    timestamp_field = STATUS_TIMESTAMP_FIELDS.get(status)

    if timestamp_field:
        setattr(activity, timestamp_field, now)

    if status in TERMINAL_STATUSES:
        activity.completed_at = now

    try:
        db.add(activity)
        db.commit()
        db.refresh(activity)
        return activity

    except Exception:
        db.rollback()
        raise


def get_communication_activity(
    db: Session,
    tenant_id: int,
    activity_id: int,
) -> Optional[CommunicationActivity]:
    """Fetch one activity, scoped to its tenant."""

    tenant_id = _validate_tenant_id(tenant_id)
    activity_id = _validate_positive_id(activity_id, "activity ID")

    return (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.id == activity_id,
            CommunicationActivity.tenant_id == tenant_id,
        )
        .first()
    )


def list_communication_activities(
    db: Session,
    tenant_id: int,
    *,
    lead_id: Optional[int] = None,
    channel: Optional[str] = None,
    status: Optional[str] = None,
    assigned_to_user_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[CommunicationActivity]:
    """List activities belonging to one tenant."""

    tenant_id = _validate_tenant_id(tenant_id)

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 200
    ):
        raise ValueError("Limit must be between 1 and 200.")

    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or offset < 0
    ):
        raise ValueError("Offset cannot be negative.")

    if lead_id is not None:
        _validate_tenant_record(
            db, Lead, lead_id, tenant_id, "lead ID"
        )

    if assigned_to_user_id is not None:
        _validate_tenant_record(
            db, User, assigned_to_user_id, tenant_id, "assigned user ID"
        )

    query = db.query(CommunicationActivity).filter(
        CommunicationActivity.tenant_id == tenant_id
    )

    if lead_id is not None:
        query = query.filter(
            CommunicationActivity.lead_id == lead_id
        )

    if channel is not None:
        channel = _normalize_value(
            channel, VALID_CHANNELS, "communication channel"
        )
        query = query.filter(
            CommunicationActivity.channel == channel
        )

    if status is not None:
        status = _validate_status(status)
        query = query.filter(
            CommunicationActivity.status == status
        )

    if assigned_to_user_id is not None:
        query = query.filter(
            CommunicationActivity.assigned_to_user_id
            == assigned_to_user_id
        )

    return (
        query
        .order_by(
            desc(CommunicationActivity.created_at),
            desc(CommunicationActivity.id),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )


def update_communication_activity(
    db: Session,
    tenant_id: int,
    activity_id: int,
    **updates: Any,
) -> Optional[CommunicationActivity]:
    """
    Update an existing activity within the specified tenant.

    Only explicitly permitted fields can be changed.
    Tenant ownership is checked before changing user assignments.
    """

    tenant_id = _validate_tenant_id(tenant_id)
    activity_id = _validate_positive_id(activity_id, "activity ID")

    if not updates:
        raise ValueError("At least one update field is required.")

    invalid_fields = set(updates) - ACTIVITY_UPDATE_FIELDS

    if invalid_fields:
        raise ValueError(
            "Unsupported activity update fields: "
            + ", ".join(sorted(invalid_fields))
        )

    if "status" in updates:
        updates["status"] = _validate_status(updates["status"])

    if "metadata_json" in updates:
        metadata = updates["metadata_json"]

        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError("metadata_json must be a dictionary.")

    if "duration_seconds" in updates:
        duration = updates["duration_seconds"]

        if duration is not None:
            if isinstance(duration, bool) or not isinstance(duration, int):
                raise ValueError("Duration must be an integer.")

            if duration < 0:
                raise ValueError("Duration cannot be negative.")

    if "assigned_to_user_id" in updates:
        _validate_tenant_record(
            db,
            User,
            updates["assigned_to_user_id"],
            tenant_id,
            "assigned user ID",
        )

    activity = get_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity_id,
    )

    if activity is None:
        return None

    now = datetime.now(timezone.utc)

    # Communication providers may return their initial API response after a
    # webhook has already advanced the activity. Never let that late response
    # regress a newer lifecycle state (for example connected -> queued), and
    # preserve the first terminal outcome.
    requested_status = updates.get("status")
    status_was_applied = requested_status is not None
    if requested_status is not None:
        current_status = (activity.status or "").strip().lower()
        if current_status in TERMINAL_STATUSES and requested_status != current_status:
            status_was_applied = False
        elif current_status == "connected" and requested_status in {
            "initiated", "submitted", "accepted", "queued", "ringing",
        }:
            status_was_applied = False
        elif current_status == "ringing" and requested_status in {
            "initiated", "submitted", "accepted", "queued",
        }:
            status_was_applied = False
        elif current_status == "queued" and requested_status in {
            "initiated", "submitted", "accepted",
        }:
            status_was_applied = False
        elif current_status == "accepted" and requested_status in {
            "initiated", "submitted",
        }:
            status_was_applied = False
        elif current_status == "submitted" and requested_status == "initiated":
            status_was_applied = False

    for field, value in updates.items():
        if field == "status" and not status_was_applied:
            continue
        setattr(activity, field, value)

    new_status = requested_status if status_was_applied else None

    if new_status in STATUS_TIMESTAMP_FIELDS:
        timestamp_field = STATUS_TIMESTAMP_FIELDS[new_status]

        if getattr(activity, timestamp_field) is None:
            setattr(activity, timestamp_field, now)

    if new_status in TERMINAL_STATUSES and activity.completed_at is None:
        activity.completed_at = now

    try:
        db.commit()
        db.refresh(activity)
        return activity

    except Exception:
        db.rollback()
        raise


def mark_communication_activity_failed(
    db: Session,
    tenant_id: int,
    activity_id: int,
    error_message: str,
    *,
    provider_status: Optional[str] = None,
) -> Optional[CommunicationActivity]:
    """Record a failed provider operation."""

    if not isinstance(error_message, str) or not error_message.strip():
        raise ValueError("A failure reason is required.")

    updates = {
        "status": "failed",
        "error_message": error_message.strip(),
        "completed_at": datetime.now(timezone.utc),
    }

    if provider_status is not None:
        updates["provider_status"] = provider_status

    return update_communication_activity(
        db,
        tenant_id,
        activity_id,
        **updates,
    )
