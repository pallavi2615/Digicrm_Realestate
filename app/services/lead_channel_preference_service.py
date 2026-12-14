
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.lead import Lead
from app.models.user import User
from app.models.lead_channel_preference import (
    LeadChannelPreference,
    LeadChannelPreferenceHistory,
)


VALID_CHANNELS = {"call", "whatsapp", "email"}

VALID_CONSENT_STATUSES = {
    "unknown",
    "opted_in",
    "opted_out",
}


def _validate_positive_id(value: int, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"A valid {field_name} is required.")

    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")

    return value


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


def _validate_tenant_lead(
    db: Session,
    tenant_id: int,
    lead_id: int,
) -> None:
    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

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


def _validate_user(
    db: Session,
    tenant_id: int,
    user_id: Optional[int],
) -> None:
    if user_id is None:
        return

    user_id = _validate_positive_id(user_id, "user ID")

    user_exists = (
        db.query(User.id)
        .filter(
            User.id == user_id,
            User.tenant_id == tenant_id,
        )
        .first()
    )

    if user_exists is None:
        raise ValueError(
            "The specified user does not belong to this tenant."
        )


def get_channel_preference(
    db: Session,
    tenant_id: int,
    lead_id: int,
    channel: str,
) -> Optional[LeadChannelPreference]:
    """
    Get a lead's channel preference.

    Returns None when no preference has been recorded.
    This function does not automatically grant consent.
    """

    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

    channel = _normalize_value(
        channel,
        VALID_CHANNELS,
        "communication channel",
    )

    _validate_tenant_lead(db, tenant_id, lead_id)

    return (
        db.query(LeadChannelPreference)
        .filter(
            LeadChannelPreference.tenant_id == tenant_id,
            LeadChannelPreference.lead_id == lead_id,
            LeadChannelPreference.channel == channel,
        )
        .first()
    )


def get_or_create_channel_preference(
    db: Session,
    tenant_id: int,
    lead_id: int,
    channel: str,
) -> LeadChannelPreference:
    """
    Return the existing preference or create one with unknown consent.

    Creating an unknown preference does not constitute opt-in.
    """

    preference = get_channel_preference(
        db=db,
        tenant_id=tenant_id,
        lead_id=lead_id,
        channel=channel,
    )

    if preference is not None:
        return preference

    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

    channel = _normalize_value(
        channel,
        VALID_CHANNELS,
        "communication channel",
    )

    preference = LeadChannelPreference(
        tenant_id=tenant_id,
        lead_id=lead_id,
        channel=channel,
        consent_status="unknown",
    )

    try:
        db.add(preference)
        db.commit()
        db.refresh(preference)
        return preference

    except Exception:
        db.rollback()
        raise


def set_channel_consent(
    db: Session,
    tenant_id: int,
    lead_id: int,
    channel: str,
    consent_status: str,
    *,
    consent_source: Optional[str] = None,
    changed_by_user_id: Optional[int] = None,
    notes: Optional[str] = None,
) -> LeadChannelPreference:
    """
    Create or update a lead's consent preference.

    Every actual consent-status change is recorded in the
    lead_channel_preference_history table.

    Opt-in and opt-out changes require a consent source.
    """

    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

    channel = _normalize_value(
        channel,
        VALID_CHANNELS,
        "communication channel",
    )

    consent_status = _normalize_value(
        consent_status,
        VALID_CONSENT_STATUSES,
        "consent status",
    )

    if consent_source is not None:
        if not isinstance(consent_source, str):
            raise ValueError("Consent source must be a string.")

        consent_source = consent_source.strip() or None

        if consent_source and len(consent_source) > 100:
            raise ValueError(
                "Consent source cannot exceed 100 characters."
            )

    if consent_status in {"opted_in", "opted_out"} and not consent_source:
        raise ValueError(
            "A consent source is required for opt-in or opt-out."
        )

    if notes is not None and not isinstance(notes, str):
        raise ValueError("Notes must be a string.")

    _validate_tenant_lead(db, tenant_id, lead_id)

    _validate_user(
        db,
        tenant_id,
        changed_by_user_id,
    )

    try:
        preference = (
            db.query(LeadChannelPreference)
            .filter(
                LeadChannelPreference.tenant_id == tenant_id,
                LeadChannelPreference.lead_id == lead_id,
                LeadChannelPreference.channel == channel,
            )
            .with_for_update()
            .first()
        )

        if preference is None:
            preference = LeadChannelPreference(
                tenant_id=tenant_id,
                lead_id=lead_id,
                channel=channel,
                consent_status="unknown",
            )
            db.add(preference)
            db.flush()

        previous_status = preference.consent_status

        if previous_status == consent_status:
            return preference

        now = datetime.now(timezone.utc)

        preference.consent_status = consent_status
        preference.consent_source = consent_source
        preference.consent_updated_by = changed_by_user_id
        preference.consent_updated_at = now
        preference.notes = notes
        preference.updated_at = now

        history = LeadChannelPreferenceHistory(
            tenant_id=tenant_id,
            lead_id=lead_id,
            preference_id=preference.id,
            channel=channel,
            previous_status=previous_status,
            new_status=consent_status,
            consent_source=consent_source,
            changed_by_user_id=changed_by_user_id,
            notes=notes,
            changed_at=now,
        )

        db.add(history)
        db.commit()
        db.refresh(preference)

        return preference

    except Exception:
        db.rollback()
        raise


def is_channel_consent_granted(
    db: Session,
    tenant_id: int,
    lead_id: int,
    channel: str,
) -> bool:
    """
    Return True only when explicit opt-in exists.

    Missing preferences and unknown/opted-out statuses return False.
    """

    preference = get_channel_preference(
        db=db,
        tenant_id=tenant_id,
        lead_id=lead_id,
        channel=channel,
    )

    return (
        preference is not None
        and preference.consent_status == "opted_in"
    )


def list_channel_consent_history(
    db: Session,
    tenant_id: int,
    lead_id: int,
    channel: Optional[str] = None,
    *,
    limit: int = 50,
    offset: int = 0,
) -> list[LeadChannelPreferenceHistory]:
    """
    List consent history for a tenant-owned lead.
    """

    tenant_id = _validate_positive_id(tenant_id, "tenant ID")
    lead_id = _validate_positive_id(lead_id, "lead ID")

    _validate_tenant_lead(db, tenant_id, lead_id)

    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Limit must be an integer.")

    if not 1 <= limit <= 200:
        raise ValueError("Limit must be between 1 and 200.")

    if isinstance(offset, bool) or not isinstance(offset, int):
        raise ValueError("Offset must be an integer.")

    if offset < 0:
        raise ValueError("Offset cannot be negative.")

    query = db.query(LeadChannelPreferenceHistory).filter(
        LeadChannelPreferenceHistory.tenant_id == tenant_id,
        LeadChannelPreferenceHistory.lead_id == lead_id,
    )

    if channel is not None:
        channel = _normalize_value(
            channel,
            VALID_CHANNELS,
            "communication channel",
        )

        query = query.filter(
            LeadChannelPreferenceHistory.channel == channel
        )

    return (
        query
        .order_by(
            desc(LeadChannelPreferenceHistory.changed_at),
            desc(LeadChannelPreferenceHistory.id),
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
