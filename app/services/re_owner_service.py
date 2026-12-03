
"""
Real Estate CRM — Owner Service

Handles:
- Owner creation
- Owner listing and searching
- Owner retrieval
- Owner updates
- Owner deactivation
- Tenant-level data isolation
- Executive-level record restrictions
"""

from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role
from app.models.re_owner import ReOwner
from app.models.realestate import ReProperty
from app.models.user import User


# ============================================================
# ACCESS HELPERS
# ============================================================

def _get_tenant_id(user: Any) -> int:
    """
    Resolve the authenticated user's tenant.

    Owner records must always belong to a tenant.
    """

    tenant_id = getattr(user, "tenant_id", None)

    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid tenant context is required.",
        )

    return tenant_id


def _tenant_query(db: Session, user: Any):
    """
    Return owners belonging to the authenticated user's tenant.

    Super admins can view owners across tenants.
    """

    query = db.query(ReOwner)

    if get_re_role(user) != ReRole.SUPER_ADMIN:
        query = query.filter(
            ReOwner.tenant_id == _get_tenant_id(user)
        )

    return query


def _owner_query(db: Session, user: Any):
    """
    Apply tenant isolation and executive-level visibility.

    Executives can only view owners assigned to themselves.

    Managers currently receive tenant-level visibility because
    the existing Real Estate role configuration does not define
    a dedicated Owners team scope.
    """

    query = _tenant_query(db, user)

    if get_re_role(user) == ReRole.SALES_EXECUTIVE:
        query = query.filter(
            ReOwner.assigned_agent_id == user.id
        )

    return query


def _ensure_staff(user: Any) -> None:
    """Prevent buyer accounts from accessing internal owner operations."""

    if get_re_role(user) == ReRole.BUYER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Buyer accounts cannot access owner management.",
        )


def _validate_assigned_agent(
    db: Session,
    tenant_id: int,
    agent_id: Optional[int],
) -> None:
    """
    Ensure that an assigned agent exists, is active,
    and belongs to the same tenant.
    """

    if agent_id is None:
        return

    agent = (
        db.query(User)
        .filter(
            User.id == agent_id,
            User.tenant_id == tenant_id,
            User.status == "active",
        )
        .first()
    )

    if not agent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Assigned agent does not exist, is inactive, "
                "or does not belong to this tenant."
            ),
        )


def _get_owner_or_404(
    db: Session,
    user: Any,
    owner_id: int,
) -> ReOwner:
    """Retrieve an owner visible to the authenticated user."""

    _ensure_staff(user)

    owner = (
        _owner_query(db, user)
        .filter(ReOwner.id == owner_id)
        .first()
    )

    if not owner:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Owner not found.",
        )

    return owner


def _ensure_can_edit(
    user: Any,
    owner: ReOwner,
) -> None:
    """
    Check whether the user can edit the selected owner.

    Admin and Super Admin: all permitted tenant records.
    Sales Manager: all records in their tenant.
    Sales Executive: only their assigned records.
    Buyer: no access.
    """

    role = get_re_role(user)

    if role in (
        ReRole.SUPER_ADMIN,
        ReRole.ADMIN,
        ReRole.SALES_MANAGER,
    ):
        return

    if (
        role == ReRole.SALES_EXECUTIVE
        and owner.assigned_agent_id == user.id
    ):
        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You are not permitted to modify this owner.",
    )


# ============================================================
# LIST OWNERS
# ============================================================

def list_owners(
    db: Session,
    user: Any,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    city: Optional[str] = None,
    locality: Optional[str] = None,
    assigned_agent_id: Optional[int] = None,
    page: int = 1,
    page_size: int = 10,
    skip: Optional[int] = None,
    limit: Optional[int] = None,
) -> Dict[str, Any]:
    """
    List owners with optional search and filters.

    Searchable fields:
    - Owner name
    - Phone
    - Alternate phone
    - Email
    - City
    - Locality
    """

    _ensure_staff(user)

    query = _owner_query(db, user)

    if status_filter == "deleted":
        # Deleted owners are visible only in the dedicated Deleted category.
        query = query.filter(ReOwner.status == "deleted")
    elif status_filter in ("active", "inactive"):
        query = query.filter(ReOwner.status == status_filter)
    else:
        # All owners means active + inactive, never archived/deleted records.
        query = query.filter(ReOwner.status.in_(["active", "inactive"]))

    if city:
        query = query.filter(
            ReOwner.city.ilike(f"%{city.strip()}%")
        )

    if locality:
        query = query.filter(
            ReOwner.locality.ilike(f"%{locality.strip()}%")
        )

    if assigned_agent_id is not None:
        query = query.filter(
            ReOwner.assigned_agent_id == assigned_agent_id
        )

    if search:
        search_value = search.strip()

        if search_value:
            pattern = f"%{search_value}%"

            query = query.filter(
                or_(
                    ReOwner.full_name.ilike(pattern),
                    ReOwner.phone.ilike(pattern),
                    ReOwner.alternate_phone.ilike(pattern),
                    ReOwner.email.ilike(pattern),
                    ReOwner.city.ilike(pattern),
                    ReOwner.locality.ilike(pattern),
                )
            )

    # Count after applying visibility and filters, but before pagination.
    total = query.count()

    # Keep the legacy skip/limit parameters working for existing callers.
    # New clients should use page/page_size.
    if skip is not None or limit is not None:
        offset = max(skip or 0, 0)
        effective_page_size = min(max(limit if limit is not None else page_size, 1), 500)
        current_page = (offset // effective_page_size) + 1
    else:
        current_page = max(page, 1)
        effective_page_size = min(max(page_size, 1), 100)
        offset = (current_page - 1) * effective_page_size

    items = (
        query
        .order_by(ReOwner.created_at.desc(), ReOwner.id.desc())
        .offset(offset)
        .limit(effective_page_size)
        .all()
    )

    total_pages = (total + effective_page_size - 1) // effective_page_size

    return {
        "items": items,
        "meta": {
            "total": total,
            "page": current_page,
            "page_size": effective_page_size,
            "total_pages": total_pages,
            "has_next": current_page < total_pages,
            "has_previous": current_page > 1,
        },
    }


# ============================================================
# GET OWNER
# ============================================================

def get_owner(
    db: Session,
    user: Any,
    owner_id: int,
) -> ReOwner:
    """Retrieve one owner by ID."""

    return _get_owner_or_404(
        db=db,
        user=user,
        owner_id=owner_id,
    )


def list_owner_properties(
    db: Session,
    user: Any,
    owner_id: int,
) -> List[ReProperty]:
    """Return active properties linked to an owner visible to the user.

    The owner lookup applies the existing tenant and executive-assignment
    visibility rules. Properties are then restricted to that owner's tenant
    and linked owner ID, including when a Super Admin views another tenant.
    """

    owner = _get_owner_or_404(
        db=db,
        user=user,
        owner_id=owner_id,
    )

    return (
        db.query(ReProperty)
        .filter(
            ReProperty.tenant_id == owner.tenant_id,
            ReProperty.re_owner_id == owner.id,
            ReProperty.is_active.is_(True),
        )
        .order_by(ReProperty.created_at.desc(), ReProperty.id.desc())
        .all()
    )


# ============================================================
# CREATE OWNER
# ============================================================

def create_owner(
    db: Session,
    user: Any,
    payload: Any,
) -> ReOwner:
    """
    Create a property owner under the authenticated tenant.

    The tenant ID is always derived from the authenticated user.
    Executives are automatically assigned as the owner record's
    responsible agent.
    """

    _ensure_staff(user)

    role = get_re_role(user)
    tenant_id = _get_tenant_id(user)

    data = payload.model_dump(exclude_unset=True)

    # Executives cannot assign records to other users.
    if role == ReRole.SALES_EXECUTIVE:
        assigned_agent_id = user.id

    else:
        assigned_agent_id = data.get("assigned_agent_id")

        # Default assignment to the current user.
        if assigned_agent_id is None:
            assigned_agent_id = user.id

    _validate_assigned_agent(
        db=db,
        tenant_id=tenant_id,
        agent_id=assigned_agent_id,
    )

    data["assigned_agent_id"] = assigned_agent_id

    owner = ReOwner(
        tenant_id=tenant_id,
        **data,
    )

    try:
        db.add(owner)
        db.commit()
        db.refresh(owner)

        return owner

    except Exception:
        db.rollback()
        raise


# ============================================================
# UPDATE OWNER
# ============================================================

def update_owner(
    db: Session,
    user: Any,
    owner_id: int,
    payload: Any,
) -> ReOwner:
    """
    Update an existing owner.

    Only fields supplied in the request are updated.
    Tenant ID, primary ID and UUID cannot be changed.
    """

    owner = _get_owner_or_404(
        db=db,
        user=user,
        owner_id=owner_id,
    )

    _ensure_can_edit(user, owner)

    data = payload.model_dump(exclude_unset=True)

    protected_fields = {
        "id",
        "uuid",
        "tenant_id",
        "created_at",
        "updated_at",
    }

    if protected_fields.intersection(data.keys()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="System-managed fields cannot be modified.",
        )

    # Status transitions are administrative actions. Keep lifecycle values explicit.
    if "status" in data:
        role = get_re_role(user)
        if role not in (ReRole.SUPER_ADMIN, ReRole.ADMIN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrator access is required to change owner status.",
            )
        if data["status"] not in ("active", "inactive", "deleted"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Owner status must be active, inactive, or deleted.",
            )

    # Executives cannot reassign owner records.
    if (
        "assigned_agent_id" in data
        and get_re_role(user) == ReRole.SALES_EXECUTIVE
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Executives cannot reassign owner records.",
        )

    if "assigned_agent_id" in data:
        _validate_assigned_agent(
            db=db,
            tenant_id=owner.tenant_id,
            agent_id=data["assigned_agent_id"],
        )

    for field, value in data.items():
        setattr(owner, field, value)

    try:
        db.commit()
        db.refresh(owner)

        return owner

    except Exception:
        db.rollback()
        raise


# ============================================================
# DEACTIVATE OWNER
# ============================================================

def deactivate_owner(
    db: Session,
    user: Any,
    owner_id: int,
) -> bool:
    """
    Soft-deactivate an owner.

    The database record is preserved to avoid breaking
    existing property and deal relationships.

    Only Admin and Super Admin can deactivate owners.
    """

    role = get_re_role(user)

    if role not in (
        ReRole.SUPER_ADMIN,
        ReRole.ADMIN,
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required to deactivate an owner.",
        )

    owner = _get_owner_or_404(
        db=db,
        user=user,
        owner_id=owner_id,
    )

    owner.status = "inactive"

    try:
        db.commit()
        return True

    except Exception:
        db.rollback()
        raise
