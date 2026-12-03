
"""Industry Pack configuration API — global packs and tenant overrides."""

from datetime import datetime
from typing import Any, Dict, List, Optional, Set

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.models.user import User
from app.models.pack import PackConfig
from app.models.tenant import Tenant
from app.schemas.pack import PackConfigResponse

router = APIRouter(prefix="/packs", tags=["Industry Packs"])

GLOBAL_ADMIN_ROLES: Set[str] = {SA_CONST, ADMIN_ROLE}
TENANT_STAFF_ROLES: Set[str] = {
    SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
}


# Database industry key -> (pack group slug, pack slug).
INDUSTRY_PACK_MAP = {
    "fintech": ("financial-services", "fintech"),
    "lending_nbfc": ("financial-services", "lending"),
    "banking": ("financial-services", "banking"),
    "broking": ("financial-services", "broking"),
    "wealth_investment": ("financial-services", "wealth-investment"),
    "insurance": ("financial-services", "insurance"),
    "payments": ("financial-services", "payments"),

    "real_estate": ("property", "real-estate"),
    "construction": ("property", "construction"),
    "property_management": ("property", "property-management"),

    "retail": ("commerce", "retail"),
    "ecommerce": ("commerce", "ecommerce"),
    "consumer_goods": ("commerce", "consumer-goods"),
    "distribution": ("commerce", "distribution"),

    "logistics": ("mobility-supply-chain", "logistics"),
    "transportation": ("mobility-supply-chain", "transportation"),
    "automotive": ("mobility-supply-chain", "automotive"),
    "travel_hospitality": ("mobility-supply-chain", "travel-hospitality"),

    "hospitals": ("healthcare", "hospitals"),
    "clinics": ("healthcare", "clinics"),
    "diagnostics": ("healthcare", "diagnostics"),
    "healthtech": ("healthcare", "healthtech"),

    "higher_education": ("education", "higher-education"),
    "edtech": ("education", "edtech"),
    "coaching": ("education", "coaching"),
    "career_training": ("education", "career-training"),

    "manufacturing": ("industrial", "manufacturing"),
    "energy": ("industrial", "energy"),
    "engineering": ("industrial", "engineering"),
    "b2b_services": ("industrial", "b2b-services"),

    "consulting": ("professional-services", "consulting"),
    "agencies": ("professional-services", "agencies"),
    "legal": ("professional-services", "legal"),
    "it_company": ("professional-services", "it-services"),
    "staffing": ("professional-services", "staffing"),
}


class PackConfigWrite(BaseModel):
    """Writable pack fields accepted by create/update endpoints.

    ``updated_by`` is intentionally ignored: the authenticated user is the
    authority for writes, and the current PackConfig model has no such column.
    """

    model_config = ConfigDict(extra="ignore")

    tenant_id: Optional[int] = None
    group_slug: str
    pack_slug: str
    name: Optional[str] = None
    tagline: Optional[str] = None
    description: Optional[str] = None
    gradient: Optional[str] = None
    record_label: Optional[str] = None
    record_label_plural: Optional[str] = None
    party_label: Optional[str] = None
    value_label: Optional[str] = None
    stages: Optional[Any] = None
    won_stages: Optional[Any] = None
    lost_stages: Optional[Any] = None
    fields: Optional[Any] = None
    kpi_labels: Optional[Any] = None
    verifications: Optional[Any] = None
    agents: Optional[Any] = None
    is_custom: bool = False
    archived_at: Optional[datetime] = None


class PackArchiveRequest(BaseModel):
    archived_at: Optional[datetime] = None


WRITABLE_FIELDS = {
    "name",
    "tagline",
    "description",
    "gradient",
    "record_label",
    "record_label_plural",
    "party_label",
    "value_label",
    "stages",
    "won_stages",
    "lost_stages",
    "fields",
    "kpi_labels",
    "verifications",
    "agents",
    "is_custom",
    "archived_at",
}


def _resolve_write_tenant(
    requested_tenant_id: Optional[int],
    user: User,
) -> Optional[int]:
    """Resolve and authorize global versus tenant-scoped writes."""
    if requested_tenant_id is None:
        if user.role not in GLOBAL_ADMIN_ROLES:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only Admins and Super Admins can modify global pack configurations.",
            )
        return None

    if user.role not in TENANT_STAFF_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to modify tenant pack configurations.",
        )

    if user.role != SA_CONST and requested_tenant_id != user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can modify pack configurations only for your own tenant.",
        )

    return requested_tenant_id


def _get_tenant_industry_pack(
    db: Session,
    tenant_id: int,
) -> Optional[tuple]:
    """Return the allowed (group_slug, pack_slug) for a tenant's industry."""
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()

    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found.",
        )

    industry_key = (tenant.industry or "").strip().lower()

    return INDUSTRY_PACK_MAP.get(industry_key)


def _validate_tenant_pack_industry(
    db: Session,
    tenant_id: Optional[int],
    group_slug: str,
    pack_slug: str,
) -> None:
    """Ensure a tenant can access only the pack mapped to its industry."""

    # Global configurations are not tied to a tenant industry.
    if tenant_id is None:
        return

    expected_pack = _get_tenant_industry_pack(db, tenant_id)

    if not expected_pack:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No supported industry pack is configured for this tenant.",
        )

    if expected_pack != (group_slug, pack_slug):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This pack does not belong to the tenant's industry.",
        )


def _get_pack_row(
    db: Session,
    group_slug: str,
    pack_slug: str,
    tenant_id: Optional[int],
) -> Optional[PackConfig]:
    query = db.query(PackConfig).filter(
        PackConfig.group_slug == group_slug,
        PackConfig.pack_slug == pack_slug,
    )

    if tenant_id is None:
        query = query.filter(PackConfig.tenant_id.is_(None))
    else:
        query = query.filter(PackConfig.tenant_id == tenant_id)

    return query.first()


def _write_values(payload: PackConfigWrite) -> Dict[str, Any]:
    values = payload.model_dump(
        exclude={"tenant_id", "group_slug", "pack_slug"}
    )
    return {
        key: value
        for key, value in values.items()
        if key in WRITABLE_FIELDS
    }


@router.get("/configs", response_model=List[PackConfigResponse])
def list_pack_configs(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(PackConfig)

    if user.role != SA_CONST:
        if user.tenant_id:
            expected_pack = _get_tenant_industry_pack(db, user.tenant_id)

            if not expected_pack:
                return []

            group_slug, pack_slug = expected_pack

            query = query.filter(
                PackConfig.group_slug == group_slug,
                PackConfig.pack_slug == pack_slug,
                or_(
                    PackConfig.tenant_id.is_(None),
                    PackConfig.tenant_id == user.tenant_id,
                ),
            )
        else:
            # Preserve existing access to global configurations
            # for users who do not belong to a tenant.
            query = query.filter(PackConfig.tenant_id.is_(None))

    return query.order_by(desc(PackConfig.created_at)).all()


@router.get(
    "/configs/{group_slug}/{pack_slug}",
    response_model=List[PackConfigResponse],
)
def get_pack_config(
    group_slug: str,
    pack_slug: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(PackConfig).filter(
        PackConfig.group_slug == group_slug,
        PackConfig.pack_slug == pack_slug,
    )

    if user.role != SA_CONST:
        if user.tenant_id:
            _validate_tenant_pack_industry(
                db,
                user.tenant_id,
                group_slug,
                pack_slug,
            )

            query = query.filter(
                or_(
                    PackConfig.tenant_id.is_(None),
                    PackConfig.tenant_id == user.tenant_id,
                )
            )
        else:
            query = query.filter(PackConfig.tenant_id.is_(None))

    return query.order_by(
        PackConfig.tenant_id.asc().nullsfirst()
    ).all()


@router.get("/tenant-pack-key")
def get_tenant_pack_key(
    tenant_id: Optional[int] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the pack key for the caller's tenant or an authorized target tenant."""
    if user.role == SA_CONST:
        target_tenant = (
            tenant_id if tenant_id is not None else user.tenant_id
        )
    else:
        if not user.tenant_id:
            if tenant_id is not None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="You are not authorized to access this tenant.",
                )
            return {"key": None}

        if tenant_id is not None and tenant_id != user.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorized to access this tenant.",
            )

        target_tenant = user.tenant_id

    if target_tenant is None:
        return {"key": None}

    expected_pack = _get_tenant_industry_pack(db, target_tenant)

    if not expected_pack:
        return {"key": None}

    group_slug, pack_slug = expected_pack

    row = (
        db.query(PackConfig)
        .filter(
            PackConfig.tenant_id == target_tenant,
            PackConfig.group_slug == group_slug,
            PackConfig.pack_slug == pack_slug,
            PackConfig.archived_at.is_(None),
        )
        .first()
    )

    if not row:
        return {"key": None}

    return {"key": f"{row.group_slug}::{row.pack_slug}"}


@router.post(
    "/configs",
    response_model=PackConfigResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_pack_config(
    payload: PackConfigWrite,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a global pack config or an override for an authorized tenant."""
    target_tenant = _resolve_write_tenant(payload.tenant_id, user)

    _validate_tenant_pack_industry(
        db,
        target_tenant,
        payload.group_slug,
        payload.pack_slug,
    )

    existing = _get_pack_row(
        db,
        payload.group_slug,
        payload.pack_slug,
        target_tenant,
    )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pack configuration with this group and slug already exists in this scope.",
        )

    row = PackConfig(
        tenant_id=target_tenant,
        group_slug=payload.group_slug,
        pack_slug=payload.pack_slug,
        **_write_values(payload),
    )

    db.add(row)
    db.commit()
    db.refresh(row)

    return row


@router.put("/configs/{group_slug}/{pack_slug}", response_model=PackConfigResponse)
def upsert_pack_config(
    group_slug: str,
    pack_slug: str,
    payload: PackConfigWrite,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update an existing config or create it when no row exists in that scope."""
    if payload.group_slug != group_slug or payload.pack_slug != pack_slug:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The payload group_slug and pack_slug must match the URL.",
        )

    target_tenant = _resolve_write_tenant(payload.tenant_id, user)

    _validate_tenant_pack_industry(
        db,
        target_tenant,
        group_slug,
        pack_slug,
    )

    row = _get_pack_row(
        db,
        group_slug,
        pack_slug,
        target_tenant,
    )

    values = _write_values(payload)

    if row:
        for key, value in values.items():
            setattr(row, key, value)
    else:
        row = PackConfig(
            tenant_id=target_tenant,
            group_slug=group_slug,
            pack_slug=pack_slug,
            **values,
        )
        db.add(row)

    db.commit()
    db.refresh(row)

    return row


@router.delete("/configs/{group_slug}/{pack_slug}")
def delete_pack_config(
    group_slug: str,
    pack_slug: str,
    tenant_id: Optional[int] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a global config or the caller's authorized tenant override."""
    target_tenant = _resolve_write_tenant(tenant_id, user)

    _validate_tenant_pack_industry(
        db,
        target_tenant,
        group_slug,
        pack_slug,
    )

    row = _get_pack_row(
        db,
        group_slug,
        pack_slug,
        target_tenant,
    )

    if not row:
        return {"success": True, "deleted": False}

    db.delete(row)
    db.commit()

    return {"success": True, "deleted": True}


@router.patch(
    "/configs/{group_slug}/{pack_slug}/archive",
    response_model=PackConfigResponse,
)
def set_pack_archive_status(
    group_slug: str,
    pack_slug: str,
    payload: PackArchiveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Archive or restore a global pack configuration (Admin CMS action)."""
    if user.role not in GLOBAL_ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only Admins and Super Admins can archive or restore global packs.",
        )

    row = _get_pack_row(db, group_slug, pack_slug, None)

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Global pack configuration not found.",
        )

    row.archived_at = payload.archived_at
    db.commit()
    db.refresh(row)

    return row
