"""
Tenant-scoped CRUD operations for DigiCRM-to-DialShree agent mappings.

This module performs database operations only. It does not make requests
to the DialShree provider.
"""

import re
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.communication_integration import DialShreeAgentMapping
from app.models.user import User


_AGENT_USER_PATTERN = re.compile(r"^[A-Za-z0-9]{2,20}$")


def _validate_tenant_id(tenant_id: int) -> None:
    if not isinstance(tenant_id, int) or tenant_id <= 0:
        raise ValueError("A valid tenant_id is required.")


def _validate_agent_user(agent_user: str) -> str:
    if not isinstance(agent_user, str):
        raise ValueError("agent_user must be a string.")

    normalized = agent_user.strip()
    if not _AGENT_USER_PATTERN.fullmatch(normalized):
        raise ValueError(
            "agent_user must contain 2-20 alphanumeric characters."
        )

    return normalized


def list_dialshree_agent_mappings(
    db: Session,
    tenant_id: int,
    *,
    active_only: bool = False,
) -> list[DialShreeAgentMapping]:
    """Return mappings belonging to one tenant, optionally active only."""
    _validate_tenant_id(tenant_id)

    query = db.query(DialShreeAgentMapping).filter(
        DialShreeAgentMapping.tenant_id == tenant_id
    )

    if active_only:
        query = query.filter(DialShreeAgentMapping.is_active.is_(True))

    return query.order_by(
        DialShreeAgentMapping.created_at.desc(),
        DialShreeAgentMapping.id.desc(),
    ).all()


def get_dialshree_agent_mapping(
    db: Session,
    tenant_id: int,
    mapping_id: int,
) -> Optional[DialShreeAgentMapping]:
    """Return one mapping only when it belongs to the supplied tenant."""
    _validate_tenant_id(tenant_id)

    if not isinstance(mapping_id, int) or mapping_id <= 0:
        raise ValueError("A valid mapping_id is required.")

    return (
        db.query(DialShreeAgentMapping)
        .filter(
            DialShreeAgentMapping.id == mapping_id,
            DialShreeAgentMapping.tenant_id == tenant_id,
        )
        .first()
    )


def get_user_dialshree_agent_mapping(
    db: Session,
    tenant_id: int,
    user_id: int,
    *,
    active_only: bool = True,
) -> Optional[DialShreeAgentMapping]:
    """
    Return one CRM user's DialShree mapping within the supplied tenant.

    In call-initiation flows, the default active_only=True ensures an
    inactive mapping cannot be used to place a call.
    """
    _validate_tenant_id(tenant_id)

    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("A valid user_id is required.")

    query = db.query(DialShreeAgentMapping).filter(
        DialShreeAgentMapping.tenant_id == tenant_id,
        DialShreeAgentMapping.user_id == user_id,
    )

    if active_only:
        query = query.filter(DialShreeAgentMapping.is_active.is_(True))

    return query.first()


def save_dialshree_agent_mapping(
    db: Session,
    tenant_id: int,
    user_id: int,
    agent_user: str,
    *,
    metadata_json: Optional[dict[str, Any]] = None,
) -> DialShreeAgentMapping:
    """
    Create or update the mapping for a tenant user.

    A CRM user can have one mapping per tenant, and a DialShree agent
    username cannot be assigned to another CRM user in the same tenant.
    """
    _validate_tenant_id(tenant_id)

    if not isinstance(user_id, int) or user_id <= 0:
        raise ValueError("A valid user_id is required.")

    agent_user = _validate_agent_user(agent_user)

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
        raise ValueError("The selected user does not belong to this tenant.")

    if crm_user.status != "active":
        raise ValueError("An inactive CRM user cannot be mapped.")

    existing_agent_mapping = (
        db.query(DialShreeAgentMapping)
        .filter(
            DialShreeAgentMapping.tenant_id == tenant_id,
            DialShreeAgentMapping.agent_user == agent_user,
            DialShreeAgentMapping.user_id != user_id,
        )
        .first()
    )

    if existing_agent_mapping is not None:
        raise ValueError(
            "This DialShree agent username is already assigned "
            "to another user in this tenant."
        )

    mapping = (
        db.query(DialShreeAgentMapping)
        .filter(
            DialShreeAgentMapping.tenant_id == tenant_id,
            DialShreeAgentMapping.user_id == user_id,
        )
        .first()
    )

    if mapping is None:
        mapping = DialShreeAgentMapping(
            tenant_id=tenant_id,
            user_id=user_id,
            agent_user=agent_user,
            is_active=True,
            metadata_json=metadata_json or {},
        )
        db.add(mapping)
    else:
        mapping.agent_user = agent_user
        mapping.is_active = True
        if metadata_json is not None:
            mapping.metadata_json = metadata_json

    try:
        db.commit()
        db.refresh(mapping)
    except Exception:
        db.rollback()
        raise

    return mapping


def deactivate_dialshree_agent_mapping(
    db: Session,
    tenant_id: int,
    mapping_id: int,
) -> Optional[DialShreeAgentMapping]:
    """
    Deactivate a tenant mapping without deleting its audit-relevant row.

    Returns None when the mapping is not found within the tenant.
    """
    mapping = get_dialshree_agent_mapping(
        db=db,
        tenant_id=tenant_id,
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
