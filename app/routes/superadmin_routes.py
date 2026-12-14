
"""
SuperAdmin API endpoints.

Provides cross-tenant administrative access to platform-wide
data including clients, leads, proposals, users, audit logs,
and centrally managed Greeter configuration.

All endpoints in this module require SuperAdmin privileges.
"""

from typing import Optional

from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.permissions import require_super_admin
from app.models.user import User
from app.models.tenant import Tenant
from app.models.lead import Lead
from app.models.proposal import Proposal
from app.models.platform_communication_integration import (
    PlatformCommunicationIntegration,
)
from app.models.greeter_agent_mapping import GreeterAgentMapping
from app.schemas.greeter import GreeterPlatformConfigUpdate
from app.services.platform_communication_integration_service import (
    get_platform_integration,
    save_platform_integration,
)
from app.services.greeter_mapping_service import (
    list_greeter_agent_mappings,
    save_greeter_agent_mapping,
    deactivate_greeter_agent_mapping,
)

router = APIRouter(prefix="/superadmin", tags=["SuperAdmin"])


# ============================================================
# GLOBAL STATISTICS
# ============================================================

@router.get("/stats")
def get_global_stats(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve platform-wide statistics.

    Aggregates counts and totals across all tenants.
    Requires SuperAdmin access.
    """
    total_clients = db.query(Tenant).count()
    active_clients = db.query(Tenant).filter(Tenant.status == "active").count()

    total_users = db.query(User).count()
    total_leads = db.query(Lead).count()
    total_proposals = db.query(Proposal).count()
    accepted_proposals = (
        db.query(Proposal).filter(Proposal.status == "accepted").count()
    )

    total_revenue = (
        db.query(func.sum(Proposal.amount))
        .filter(Proposal.status == "accepted")
        .scalar()
        or 0
    )

    return {
        "clients": {
            "total": total_clients,
            "active": active_clients,
        },
        "users": {
            "total": total_users,
        },
        "leads": {
            "total": total_leads,
        },
        "proposals": {
            "total": total_proposals,
            "accepted": accepted_proposals,
        },
        "revenue": {
            "total": float(total_revenue),
        },
    }


# ============================================================
# CLIENTS (TENANTS)
# ============================================================

@router.get("/clients")
def list_all_clients(
    search: Optional[str] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    skip: int = 0,
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve all clients (tenants) with optional filters.

    Enriched with lead/proposal/user counts using grouped queries
    (avoids N+1 — only 4 queries total regardless of page size).
    """
    query = db.query(Tenant)

    if status_filter:
        query = query.filter(Tenant.status == status_filter)
    if search:
        query = query.filter(Tenant.name.ilike(f"%{search}%"))

    clients = query.order_by(desc(Tenant.created_at)).offset(skip).limit(limit).all()

    if not clients:
        return []

    tenant_ids = [c.id for c in clients]

    lead_counts = dict(
        db.query(Lead.tenant_id, func.count(Lead.id))
        .filter(Lead.tenant_id.in_(tenant_ids))
        .group_by(Lead.tenant_id)
        .all()
    )

    proposal_counts = dict(
        db.query(Proposal.tenant_id, func.count(Proposal.id))
        .filter(Proposal.tenant_id.in_(tenant_ids))
        .group_by(Proposal.tenant_id)
        .all()
    )

    user_counts = dict(
        db.query(User.tenant_id, func.count(User.id))
        .filter(User.tenant_id.in_(tenant_ids))
        .group_by(User.tenant_id)
        .all()
    )

    return [
        {
            "id": c.id,
            "name": c.name,
            "subdomain": c.subdomain,
            "status": c.status,
            "created_at": c.created_at,
            "lead_count": lead_counts.get(c.id, 0),
            "proposal_count": proposal_counts.get(c.id, 0),
            "user_count": user_counts.get(c.id, 0),
        }
        for c in clients
    ]


@router.get("/clients/{client_id}")
def get_client_detail(
    client_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve detailed information for a specific client.

    Includes counts of associated leads, proposals, and users.
    """
    client = db.query(Tenant).filter(Tenant.id == client_id).first()
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")

    return {
        "id": client.id,
        "name": client.name,
        "subdomain": client.subdomain,
        "status": client.status,
        "settings": client.settings,
        "branding": client.branding,
        "created_at": client.created_at,
        "lead_count": db.query(Lead).filter(Lead.tenant_id == client.id).count(),
        "proposal_count": (
            db.query(Proposal).filter(Proposal.tenant_id == client.id).count()
        ),
        "user_count": db.query(User).filter(User.tenant_id == client.id).count(),
    }


# ============================================================
# LEADS (ALL TENANTS)
# ============================================================

@router.get("/leads")
def list_all_leads(
    tenant_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    skip: int = 0,
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve leads across all tenants.

    Optionally filter by a specific tenant.
    """
    query = db.query(Lead)

    if tenant_id:
        query = query.filter(Lead.tenant_id == tenant_id)
    if status_filter:
        query = query.filter(Lead.status == status_filter)

    return query.order_by(desc(Lead.created_at)).offset(skip).limit(limit).all()


# ============================================================
# PROPOSALS (ALL TENANTS)
# ============================================================

@router.get("/proposals")
def list_all_proposals(
    tenant_id: Optional[int] = None,
    status_filter: Optional[str] = Query(None, alias="status"),
    skip: int = 0,
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve proposals across all tenants.

    Optionally filter by a specific tenant.
    """
    query = db.query(Proposal)

    if tenant_id:
        query = query.filter(Proposal.tenant_id == tenant_id)
    if status_filter:
        query = query.filter(Proposal.status == status_filter)

    return query.order_by(desc(Proposal.created_at)).offset(skip).limit(limit).all()


# ============================================================
# USERS (ALL TENANTS)
# ============================================================

@router.get("/users")
def list_all_users(
    tenant_id: Optional[int] = None,
    role: Optional[str] = None,
    skip: int = 0,
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Retrieve users across all tenants.

    Optionally filter by tenant or role.
    """
    query = db.query(User)

    if tenant_id:
        query = query.filter(User.tenant_id == tenant_id)
    if role:
        query = query.filter(User.role == role)

    users = query.order_by(desc(User.created_at)).offset(skip).limit(limit).all()

    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "status": u.status,
            "tenant_id": u.tenant_id,
            "created_at": u.created_at,
        }
        for u in users
    ]


# ============================================================
# GREETER — CENTRAL PLATFORM CONFIGURATION
# ============================================================

def _serialize_greeter_config(
    integration: Optional[PlatformCommunicationIntegration],
):
    """
    Return safe configuration details.

    Encrypted credentials are never returned by this endpoint.
    """
    if integration is None:
        return {
            "provider": "greeter",
            "account_id": None,
            "api_base_url": None,
            "is_enabled": False,
            "connection_status": "not_configured",
            "has_credentials": False,
            "last_verified_at": None,
            "last_error": None,
        }

    return {
        "provider": integration.provider,
        "account_id": integration.account_id,
        "api_base_url": integration.api_base_url,
        "is_enabled": integration.is_enabled,
        "connection_status": integration.connection_status,
        "has_credentials": bool(integration.credentials_encrypted),
        "last_verified_at": integration.last_verified_at,
        "last_error": integration.last_error,
    }


@router.get("/greeter/config")
def get_greeter_platform_config(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Retrieve the central Greeter configuration without secrets."""
    integration = get_platform_integration(db, provider="greeter")
    return _serialize_greeter_config(integration)


@router.put("/greeter/config")
def update_greeter_platform_config(
    payload: GreeterPlatformConfigUpdate,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Create or update the central Greeter configuration.

    Only Super Admin can manage this configuration.
    Existing encrypted credentials are preserved when omitted.
    """
    try:
        integration = save_platform_integration(
            db,
            provider="greeter",
            account_id=payload.account_id,
            api_base_url=payload.api_base_url,
            is_enabled=payload.is_enabled,
            credentials=payload.credentials,
            settings=payload.settings,
            clear_credentials=payload.clear_credentials,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return _serialize_greeter_config(integration)


# ============================================================
# GREETER — AGENT MAPPINGS
# ============================================================

@router.get("/greeter/mappings")
def get_greeter_agent_mappings(
    tenant_id: Optional[int] = Query(None, gt=0),
    active_only: bool = False,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    List central Greeter agent mappings.

    Super Admin can see mappings across all tenants or filter by
    a particular tenant.
    """
    mappings = list_greeter_agent_mappings(
        db,
        tenant_id=tenant_id,
        active_only=active_only,
    )

    if not mappings:
        return []

    tenant_ids = list({mapping.tenant_id for mapping in mappings})
    user_ids = list({mapping.user_id for mapping in mappings})

    tenants = {
        tenant.id: tenant
        for tenant in (
            db.query(Tenant)
            .filter(Tenant.id.in_(tenant_ids))
            .all()
        )
    }

    users = {
        user.id: user
        for user in (
            db.query(User)
            .filter(User.id.in_(user_ids))
            .all()
        )
    }

    return [
        {
            "id": mapping.id,
            "tenant_id": mapping.tenant_id,
            "tenant_name": (
                tenants[mapping.tenant_id].name
                if mapping.tenant_id in tenants
                else None
            ),
            "user_id": mapping.user_id,
            "user_name": (
                users[mapping.user_id].full_name
                if mapping.user_id in users
                else None
            ),
            "user_email": (
                users[mapping.user_id].email
                if mapping.user_id in users
                else None
            ),
            "user_status": (
                users[mapping.user_id].status
                if mapping.user_id in users
                else None
            ),
            "agent_number": mapping.agent_number,
            "is_active": mapping.is_active,
            "metadata_json": mapping.metadata_json or {},
            "created_at": mapping.created_at,
            "updated_at": mapping.updated_at,
        }
        for mapping in mappings
    ]


@router.put("/greeter/mappings")
def create_or_update_greeter_agent_mapping(
    payload: dict,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Create or update a CRM user's Greeter agent mapping.

    Expected JSON:
        {
            "tenant_id": 1,
            "user_id": 25,
            "agent_number": "9876543210",
            "metadata_json": {}
        }

    The mapping service validates tenant ownership and global agent
    number uniqueness.
    """
    tenant_id = payload.get("tenant_id")
    user_id = payload.get("user_id")
    agent_number = payload.get("agent_number")
    metadata_json = payload.get("metadata_json")

    if isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0:
        raise HTTPException(status_code=400, detail="A valid tenant_id is required.")

    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id <= 0:
        raise HTTPException(status_code=400, detail="A valid user_id is required.")

    if not isinstance(agent_number, str) or not agent_number.strip():
        raise HTTPException(status_code=400, detail="A valid agent_number is required.")

    if metadata_json is not None and not isinstance(metadata_json, dict):
        raise HTTPException(status_code=400, detail="metadata_json must be an object.")

    try:
        mapping = save_greeter_agent_mapping(
            db,
            tenant_id=tenant_id,
            user_id=user_id,
            agent_number=agent_number,
            metadata_json=metadata_json,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This Greeter agent number or CRM user already has a conflicting mapping.",
        )

    return {
        "id": mapping.id,
        "tenant_id": mapping.tenant_id,
        "user_id": mapping.user_id,
        "agent_number": mapping.agent_number,
        "is_active": mapping.is_active,
        "metadata_json": mapping.metadata_json or {},
        "message": "Greeter agent mapping saved successfully.",
    }


@router.delete("/greeter/mappings/{mapping_id}")
def deactivate_greeter_agent_mapping_route(
    mapping_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """
    Deactivate a Greeter mapping.

    The record is retained for audit/history purposes.
    """
    try:
        mapping = deactivate_greeter_agent_mapping(
            db,
            mapping_id=mapping_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if mapping is None:
        raise HTTPException(
            status_code=404,
            detail="Greeter agent mapping not found.",
        )

    return {
        "id": mapping.id,
        "tenant_id": mapping.tenant_id,
        "user_id": mapping.user_id,
        "agent_number": mapping.agent_number,
        "is_active": mapping.is_active,
        "message": "Greeter agent mapping deactivated successfully.",
    }
