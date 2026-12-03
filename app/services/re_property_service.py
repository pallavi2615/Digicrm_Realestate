"""
Real Estate CRM — property and project service.

Manages inventory listings and the projects they belong to.
"""

from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role
from app.core.re_scope import apply_tenant_scope
from app.models.realestate import ReProject, ReProperty
from app.models.re_owner import ReOwner


# ---------------------------------------------------------------------------
# SHARED HELPERS
# ---------------------------------------------------------------------------
_MANAGER_ROLES = (
    ReRole.SUPER_ADMIN,
    ReRole.ADMIN,
    ReRole.SALES_MANAGER,
)

_ADMIN_ROLES = (
    ReRole.SUPER_ADMIN,
    ReRole.ADMIN,
)


def _require_tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return tenant_id


def _require_role(user: Any, allowed_roles: tuple[ReRole, ...], message: str) -> None:
    if get_re_role(user) not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=message,
        )


def _inventory_to_status(inventory_status: Optional[str]) -> str:
    """Map the existing inventory labels to the internal property status."""
    normalized = (inventory_status or "").strip().lower()

    if normalized == "sold":
        return "sold"
    if normalized == "available":
        return "available"
    if normalized == "rented":
        return "rented"
    return "hold"


def _get_project_in_tenant(
    db: Session,
    user: Any,
    project_id: Optional[int],
) -> Optional[ReProject]:
    if project_id is None:
        return None

    return (
        apply_tenant_scope(db.query(ReProject), ReProject, user)
        .filter(
            ReProject.id == project_id,
            ReProject.is_active.is_(True),
        )
        .first()
    )



def _get_owner_in_tenant(
    db: Session,
    user: Any,
    owner_id: Optional[int],
) -> Optional[ReOwner]:
    """Return an active Real Estate owner belonging to the caller's tenant."""
    if owner_id is None:
        return None

    return (
        db.query(ReOwner)
        .filter(
            ReOwner.id == owner_id,
            ReOwner.tenant_id == _require_tenant_id(user),
            ReOwner.status == "active",
        )
        .first()
    )


# ---------------------------------------------------------------------------
# PROJECTS
# ---------------------------------------------------------------------------
def list_projects(db: Session, user: Any) -> list[ReProject]:
    """Return all active projects in the caller's tenant."""
    return (
        apply_tenant_scope(db.query(ReProject), ReProject, user)
        .filter(ReProject.is_active.is_(True))
        .order_by(ReProject.name)
        .all()
    )


def get_project(db: Session, user: Any, project_id: int) -> Optional[ReProject]:
    """Return a project visible within the caller's tenant."""
    return (
        apply_tenant_scope(db.query(ReProject), ReProject, user)
        .filter(ReProject.id == project_id)
        .first()
    )


def create_project(db: Session, user: Any, payload: Any) -> ReProject:
    """Create a project. Restricted to manager and above."""
    _require_role(user, _MANAGER_ROLES, "Manager access is required.")
    tenant_id = _require_tenant_id(user)

    data = payload.model_dump(exclude_unset=True)
    project = ReProject(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(project)
        db.commit()
        db.refresh(project)
        return project
    except Exception:
        db.rollback()
        raise


def update_project(
    db: Session,
    user: Any,
    project_id: int,
    payload: Any,
) -> Optional[ReProject]:
    """Update a project. Restricted to manager and above."""
    _require_role(user, _MANAGER_ROLES, "Manager access is required.")

    project = get_project(db, user, project_id)
    if not project:
        return None

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)

    try:
        db.commit()
        db.refresh(project)
        return project
    except Exception:
        db.rollback()
        raise


def delete_project(db: Session, user: Any, project_id: int) -> bool:
    """Soft-delete a project. Restricted to administrators."""
    _require_role(user, _ADMIN_ROLES, "Administrator access is required.")

    project = get_project(db, user, project_id)
    if not project:
        return False

    project.is_active = False

    try:
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# PROPERTIES
# ---------------------------------------------------------------------------
def list_properties(
    db: Session,
    user: Any,
    status_filter: Optional[str] = None,
    city: Optional[str] = None,
    project_id: Optional[int] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 500,
    page: Optional[int] = None,
    page_size: Optional[int] = None,
) -> tuple[list[ReProperty], int]:
    """Return tenant-visible properties and the total matching count."""
    query = (
        apply_tenant_scope(db.query(ReProperty), ReProperty, user)
        .filter(ReProperty.is_active.is_(True))
    )

    if status_filter:
        query = query.filter(ReProperty.inventory_status == status_filter)
    if city:
        query = query.filter(ReProperty.city == city)
    if project_id is not None:
        query = query.filter(ReProperty.project_id == project_id)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            or_(
                ReProperty.title.ilike(pattern),
                ReProperty.city.ilike(pattern),
                ReProperty.location.ilike(pattern),
                ReProperty.unit_no.ilike(pattern),
            )
        )

    total = query.order_by(None).count()
    if page is not None and page_size is not None:
        offset = (max(page, 1) - 1) * max(page_size, 1)
        limit = max(page_size, 1)
    else:
        offset = max(skip, 0)

    items = (
        query.order_by(ReProperty.created_at.desc(), ReProperty.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return items, total


def get_property(
    db: Session,
    user: Any,
    property_id: int,
) -> Optional[ReProperty]:
    """Return a property visible within the caller's tenant."""
    return (
        apply_tenant_scope(db.query(ReProperty), ReProperty, user)
        .filter(
            ReProperty.id == property_id,
            ReProperty.is_active.is_(True),
        )
        .first()
    )


def create_property(db: Session, user: Any, payload: Any) -> ReProperty:
    """Create a property listing. Restricted to manager and above."""
    _require_role(user, _MANAGER_ROLES, "Manager access is required.")
    tenant_id = _require_tenant_id(user)

    data = payload.model_dump(exclude_unset=True)

    # A linked Real Estate owner must be active and belong to this tenant.
    re_owner_id = data.get("re_owner_id")
    if re_owner_id is not None and _get_owner_in_tenant(db, user, re_owner_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property owner not found or inactive.",
        )

    # A project must belong to the same tenant as the new property.
    project = _get_project_in_tenant(db, user, data.get("project_id"))
    if data.get("project_id") is not None and project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    # Derive a display title when one is not provided.
    if not data.get("title"):
        parts = [
            project.name if project else None,
            data.get("tower"),
            f"Unit {data['unit_no']}" if data.get("unit_no") else None,
        ]
        data["title"] = " · ".join(part for part in parts if part) or "Untitled unit"

    # Inherit location and RERA from the project when missing.
    if project:
        if not data.get("city"):
            data["city"] = project.city
        if not data.get("location"):
            data["location"] = project.location
        if not data.get("rera_number"):
            data["rera_number"] = project.rera_number

    # Keep the internal status consistent with the inventory status.
    data["status"] = _inventory_to_status(data.get("inventory_status"))

    prop = ReProperty(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(prop)
        db.commit()
        db.refresh(prop)
        return prop
    except Exception:
        db.rollback()
        raise


def update_property(
    db: Session,
    user: Any,
    property_id: int,
    payload: Any,
) -> Optional[ReProperty]:
    """Update a property. Restricted to manager and above."""
    _require_role(user, _MANAGER_ROLES, "Manager access is required.")

    prop = get_property(db, user, property_id)
    if not prop:
        return None

    update_data = payload.model_dump(exclude_unset=True)

    # Validate a newly selected Real Estate owner against the caller's tenant.
    # An unchanged existing link is retained even if that owner was later
    # deactivated; sending null explicitly clears the relationship.
    if (
        "re_owner_id" in update_data
        and update_data["re_owner_id"] is not None
        and update_data["re_owner_id"] != prop.re_owner_id
        and _get_owner_in_tenant(db, user, update_data["re_owner_id"]) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property owner not found or inactive.",
        )

    # Validate a changed project_id against the caller's tenant.
    if "project_id" in update_data and update_data["project_id"] is not None:
        project = _get_project_in_tenant(db, user, update_data["project_id"])
        if project is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )

        # Preserve the existing inheritance behaviour when these fields
        # are omitted from the update payload.
        if "city" not in update_data and not prop.city:
            update_data["city"] = project.city
        if "location" not in update_data and not prop.location:
            update_data["location"] = project.location
        if "rera_number" not in update_data and not prop.rera_number:
            update_data["rera_number"] = project.rera_number

    for field, value in update_data.items():
        setattr(prop, field, value)

    if "inventory_status" in update_data:
        prop.status = _inventory_to_status(update_data["inventory_status"])

    try:
        db.commit()
        db.refresh(prop)
        return prop
    except Exception:
        db.rollback()
        raise


def update_inventory_status(
    db: Session,
    user: Any,
    property_id: int,
    new_status: str,
) -> Optional[ReProperty]:
    """Change a property's inventory status."""
    _require_role(user, _MANAGER_ROLES, "Manager access is required.")

    prop = get_property(db, user, property_id)
    if not prop:
        return None

    prop.inventory_status = new_status
    prop.status = _inventory_to_status(new_status)

    try:
        db.commit()
        db.refresh(prop)
        return prop
    except Exception:
        db.rollback()
        raise


def delete_property(db: Session, user: Any, property_id: int) -> bool:
    """Soft-delete a property. Restricted to administrators."""
    _require_role(user, _ADMIN_ROLES, "Administrator access is required.")

    prop = get_property(db, user, property_id)
    if not prop:
        return False

    prop.is_active = False

    try:
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise
