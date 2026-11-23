"""
Row-level scoping by role for ALL modules.

Rules:
    super_admin → all rows (all tenants)
    admin       → own tenant only
    manager     → own tenant + own team (manager_id / invited_by) + unassigned
    executive   → own tenant + own records only
"""

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session, Query

from app.models.user import User
from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)


def _team_user_ids(db: Session, manager: User) -> list[int]:
    """Return user IDs managed by this manager + themselves."""
    conditions = [User.id == manager.id]
    if hasattr(User, "manager_id"):
        conditions.append(User.manager_id == manager.id)
    if hasattr(User, "invited_by"):
        conditions.append(User.invited_by == manager.id)

    rows = (
        db.query(User.id)
        .filter(
            User.tenant_id == manager.tenant_id,
            or_(*conditions),
        )
        .all()
    )
    return [r[0] for r in rows]


def _entity(query: Query):
    """Extract the primary model from a SQLAlchemy query."""
    return query.column_descriptions[0]["entity"]


def _owner_column(Model, owner_field: str):
    """Get the owner column safely."""
    if not hasattr(Model, owner_field):
        raise HTTPException(
            500,
            f"Model {Model.__name__} has no column '{owner_field}'",
        )
    return getattr(Model, owner_field)


def scope_query(
    query: Query,
    user: User,
    db: Session,
    owner_field: str = "assigned_to",
) -> Query:
    """
    Generic scoping for any model that has:
        - tenant_id
        - <owner_field> (assigned_to | owner_id | created_by)
    """
    Model = _entity(query)

    if user.role == SUPER_ADMIN_ROLE:
        return query

    if not user.tenant_id:
        raise HTTPException(403, "User has no tenant")

    if user.role == ADMIN_ROLE:
        return query.filter(Model.tenant_id == user.tenant_id)

    if user.role == MANAGER_ROLE:
        team_ids = _team_user_ids(db, user)
        OwnerCol = _owner_column(Model, owner_field)
        return query.filter(
            Model.tenant_id == user.tenant_id,
            or_(OwnerCol.in_(team_ids), OwnerCol.is_(None)),
        )

    if user.role == EXECUTIVE_ROLE:
        OwnerCol = _owner_column(Model, owner_field)
        return query.filter(
            Model.tenant_id == user.tenant_id,
            OwnerCol == user.id,
        )

    raise HTTPException(403, f"Unknown role: {user.role}")


def ensure_can_view(
    user: User,
    instance,
    db: Session,
    owner_field: str = "assigned_to",
) -> None:
    """Raise 404 if the current user cannot see this specific row."""
    if user.role == SUPER_ADMIN_ROLE:
        return
    if instance.tenant_id != user.tenant_id:
        raise HTTPException(404, "Not found")

    if user.role == ADMIN_ROLE:
        return

    owner_id = getattr(instance, owner_field, None)

    if user.role == MANAGER_ROLE:
        if owner_id is None or owner_id == user.id:
            return
        target = db.query(User).filter(User.id == owner_id).first()
        if target and (
            getattr(target, "manager_id", None) == user.id
            or getattr(target, "invited_by", None) == user.id
        ):
            return
        raise HTTPException(404, "Not found")

    if user.role == EXECUTIVE_ROLE:
        if owner_id != user.id:
            raise HTTPException(404, "Not found")
        return

    raise HTTPException(403, f"Unknown role: {user.role}")


def scope_leads(query: Query, user: User, db: Session) -> Query:
    return scope_query(query, user, db, owner_field="assigned_to")


def ensure_can_view_lead(user: User, lead, db: Session) -> None:
    return ensure_can_view(user, lead, db, owner_field="assigned_to")


def scope_users(query: Query, user: User, db: Session) -> Query:
    Model = _entity(query)

    if user.role == SUPER_ADMIN_ROLE:
        return query

    if not user.tenant_id:
        raise HTTPException(403, "User has no tenant")

    if user.role == ADMIN_ROLE:
        return query.filter(Model.tenant_id == user.tenant_id)

    if user.role == MANAGER_ROLE:
        team_ids = _team_user_ids(db, user)
        return query.filter(
            Model.tenant_id == user.tenant_id,
            Model.id.in_(team_ids),
        )

    if user.role == EXECUTIVE_ROLE:
        return query.filter(Model.id == user.id)

    raise HTTPException(403, f"Unknown role: {user.role}")
