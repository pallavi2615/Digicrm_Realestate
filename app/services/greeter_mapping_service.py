
from typing import Optional

from sqlalchemy.orm import Session

from app.models.greeter_agent_mapping import GreeterAgentMapping
from app.models.user import User


def _validate_positive_id(value: int, field_name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ValueError(f"A valid {field_name} is required.")


def _validate_agent_number(agent_number: str) -> str:
    if not isinstance(agent_number, str):
        raise ValueError("agent_number must be a string.")

    normalized = agent_number.strip()

    if not normalized:
        raise ValueError("Greeter agent number is required.")

    if len(normalized) > 50:
        raise ValueError("Greeter agent number cannot exceed 50 characters.")

    return normalized


def list_greeter_agent_mappings(
    db: Session,
    *,
    tenant_id: Optional[int] = None,
    active_only: bool = False,
) -> list[GreeterAgentMapping]:
    """
    List Greeter mappings.

    When tenant_id is supplied, only that tenant's mappings are returned.
    When omitted, mappings across all tenants are returned. The latter
    should only be exposed through a Super Admin-authorized route.
    """
    if tenant_id is not None:
        _validate_positive_id(tenant_id, "tenant_id")

    query = db.query(GreeterAgentMapping)

    if tenant_id is not None:
        query = query.filter(
            GreeterAgentMapping.tenant_id == tenant_id
        )

    if active_only:
        query = query.filter(
            GreeterAgentMapping.is_active.is_(True)
        )

    return query.order_by(
        GreeterAgentMapping.tenant_id.asc(),
        GreeterAgentMapping.created_at.desc(),
        GreeterAgentMapping.id.desc(),
    ).all()


def get_greeter_agent_mapping(
    db: Session,
    mapping_id: int,
) -> Optional[GreeterAgentMapping]:
    """Retrieve one Greeter mapping by its ID."""
    _validate_positive_id(mapping_id, "mapping_id")

    return (
        db.query(GreeterAgentMapping)
        .filter(GreeterAgentMapping.id == mapping_id)
        .first()
    )


def get_user_greeter_agent_mapping(
    db: Session,
    tenant_id: int,
    user_id: int,
    *,
    active_only: bool = True,
) -> Optional[GreeterAgentMapping]:
    """
    Retrieve a CRM user's Greeter mapping within a tenant.

    Call initiation should use the default active_only=True.
    """
    _validate_positive_id(tenant_id, "tenant_id")
    _validate_positive_id(user_id, "user_id")

    query = db.query(GreeterAgentMapping).filter(
        GreeterAgentMapping.tenant_id == tenant_id,
        GreeterAgentMapping.user_id == user_id,
    )

    if active_only:
        query = query.filter(
            GreeterAgentMapping.is_active.is_(True)
        )

    return query.first()


def save_greeter_agent_mapping(
    db: Session,
    tenant_id: int,
    user_id: int,
    agent_number: str,
    *,
    metadata_json: Optional[dict] = None,
) -> GreeterAgentMapping:
    """
    Create or update the Greeter agent mapping for a tenant user.

    Rules:
      - The CRM user must belong to the selected tenant.
      - The CRM user must be active.
      - A tenant user can have one mapping record.
      - A Greeter agent number cannot be assigned to another mapping
        anywhere on the platform.
    """
    _validate_positive_id(tenant_id, "tenant_id")
    _validate_positive_id(user_id, "user_id")

    agent_number = _validate_agent_number(agent_number)

    if metadata_json is not None and not isinstance(metadata_json, dict):
        raise ValueError("metadata_json must be a dictionary.")

    crm_user = (
        db.query(User)
        .filter(
            User.id == user_id,
            User.tenant_id == tenant_id,
        )
        .first()
    )

    if crm_user is None:
        raise ValueError(
            "The selected user does not belong to this tenant."
        )

    if crm_user.status != "active":
        raise ValueError(
            "An inactive CRM user cannot be assigned a Greeter agent."
        )

    existing_user_mapping = (
        db.query(GreeterAgentMapping)
        .filter(
            GreeterAgentMapping.tenant_id == tenant_id,
            GreeterAgentMapping.user_id == user_id,
        )
        .first()
    )

    # The Greeter account is central, so check the agent number across
    # every tenant, not just the selected tenant.
    existing_agent_mapping = (
        db.query(GreeterAgentMapping)
        .filter(
            GreeterAgentMapping.agent_number == agent_number,
            GreeterAgentMapping.user_id != user_id,
        )
        .first()
    )

    if existing_agent_mapping is not None:
        raise ValueError(
            "This Greeter agent number is already assigned to another "
            "CRM user. Agent numbers must be unique across the platform."
        )

    if existing_user_mapping is None:
        mapping = GreeterAgentMapping(
            tenant_id=tenant_id,
            user_id=user_id,
            agent_number=agent_number,
            is_active=True,
            metadata_json=metadata_json or {},
        )
        db.add(mapping)
    else:
        existing_user_mapping.agent_number = agent_number
        existing_user_mapping.is_active = True

        if metadata_json is not None:
            existing_user_mapping.metadata_json = metadata_json

        mapping = existing_user_mapping

    try:
        db.commit()
        db.refresh(mapping)
    except Exception:
        db.rollback()
        raise

    return mapping


def deactivate_greeter_agent_mapping(
    db: Session,
    mapping_id: int,
) -> Optional[GreeterAgentMapping]:
    """
    Deactivate a mapping without deleting its database record.

    Returns None if the mapping does not exist.
    """
    mapping = get_greeter_agent_mapping(
        db=db,
        mapping_id=mapping_id,
    )

    if mapping is None:
        return None

    if not mapping.is_active:
        return mapping

    mapping.is_active = False

    try:
        db.commit()
        db.refresh(mapping)
    except Exception:
        db.rollback()
        raise

    return mapping
