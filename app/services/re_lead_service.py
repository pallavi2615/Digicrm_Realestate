"""
Real Estate CRM — lead (client) service.

Encapsulates all business logic for lead management including creation,
scoring, assignment, and follow-up scheduling.
"""

from datetime import datetime
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import or_, func
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role, is_manager_or_above
from app.core.re_scope import apply_tenant_scope, apply_user_scope, can_edit_record
from app.models.lead import Lead
from app.models.realestate import ReChannelPartner, ReClient, ReFollowup
from app.models.user import User


# ---------------------------------------------------------------------------
# SHARED VALIDATION
# ---------------------------------------------------------------------------
def _require_tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return tenant_id


def _validate_agent(db: Session, tenant_id: int, agent_id: Optional[int]) -> None:
    """Ensure an assigned agent belongs to the same tenant and is active."""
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
            detail="The assigned agent is invalid or inactive.",
        )


def _validate_channel_partner(
    db: Session,
    tenant_id: int,
    channel_partner_id: Optional[int],
) -> None:
    """Ensure a lead's channel partner belongs to the same tenant and is active."""
    if channel_partner_id is None:
        return

    partner = (
        db.query(ReChannelPartner)
        .filter(
            ReChannelPartner.id == channel_partner_id,
            ReChannelPartner.tenant_id == tenant_id,
            ReChannelPartner.is_active.is_(True),
        )
        .first()
    )
    if not partner:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The channel partner is invalid, inactive, or belongs to another tenant.",
        )



def _json_safe(value: Any) -> Any:
    """Convert Real Estate values into JSON-compatible values."""
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "as_tuple"):  # Decimal
        return float(value)
    return value


def _sync_shared_lead(db: Session, client: ReClient) -> None:
    """Create or synchronize the shared CRM Lead linked to a Real Estate client.

    Email is optional and uniqueness is tenant-scoped. Existing linked records
    are updated in place; an unlinked shared lead is matched only by email
    within the same tenant. If no match exists, a shared lead is created even
    when the Real Estate client has no email address.
    """
    email = (client.email or "").strip().lower() or None

    shared_lead = None
    if client.lead_id is not None:
        shared_lead = (
            db.query(Lead)
            .filter(Lead.id == client.lead_id, Lead.tenant_id == client.tenant_id)
            .first()
        )
        if not shared_lead:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The linked CRM lead could not be found for this tenant.",
            )

    if shared_lead is None and email:
        shared_lead = (
            db.query(Lead)
            .filter(
                Lead.tenant_id == client.tenant_id,
                func.lower(func.trim(Lead.email)) == email,
            )
            .first()
        )
        if shared_lead:
            already_linked = (
                db.query(ReClient.id)
                .filter(
                    ReClient.tenant_id == client.tenant_id,
                    ReClient.lead_id == shared_lead.id,
                    ReClient.id != client.id,
                )
                .first()
            )
            if already_linked:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This CRM lead is already linked to another Real Estate profile.",
                )

    real_estate_fields = (
        "intent", "segment", "preferred_city", "preferred_location", "bhk",
        "budget_min", "budget_max", "size_min", "possession_pref", "purpose",
        "timeline_days", "loan_required", "down_payment", "requirement",
        "temperature", "channel_partner_id", "kyc_status",
    )
    real_estate_data = {
        field: _json_safe(getattr(client, field, None))
        for field in real_estate_fields
        if getattr(client, field, None) is not None
    }
    real_estate_data.update(dict(client.custom_fields or {}))

    if shared_lead is None:
        shared_lead = Lead(
            tenant_id=client.tenant_id,
            name=client.full_name,
            email=email,
            phone=client.phone,
            source=client.source or "real_estate",
            status="new",
            industry_group="real_estate",
            assigned_to=client.agent_id,
            custom_fields={"real_estate": real_estate_data},
        )
        db.add(shared_lead)
        db.flush()
    else:
        shared_lead.name = client.full_name or shared_lead.name
        shared_lead.email = email
        shared_lead.phone = client.phone
        shared_lead.source = client.source or shared_lead.source or "real_estate"
        shared_lead.industry_group = "real_estate"
        shared_lead.assigned_to = client.agent_id
        existing_fields = dict(shared_lead.custom_fields or {})
        existing_fields["real_estate"] = {
            **(existing_fields.get("real_estate") or {}),
            **real_estate_data,
        }
        shared_lead.custom_fields = existing_fields

    client.lead_id = shared_lead.id


# ---------------------------------------------------------------------------
# LIST / READ
# ---------------------------------------------------------------------------
def list_leads(
    db: Session,
    user: Any,
    status: Optional[str] = None,
    source: Optional[str] = None,
    temperature: Optional[str] = None,
    assigned_to: Optional[int] = None,
    search: Optional[str] = None,
    skip: int = 0,
    limit: int = 500,
) -> list[ReClient]:
    """Return leads visible to the caller, applying optional filters."""
    query = apply_user_scope(
        db.query(ReClient),
        ReClient,
        user,
        owner_field="agent_id",
    )

    if status:
        query = query.filter(ReClient.status == status)
    if source:
        query = query.filter(ReClient.source == source)
    if temperature:
        query = query.filter(ReClient.temperature == temperature)
    if assigned_to is not None:
        query = query.filter(ReClient.agent_id == assigned_to)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                ReClient.full_name.ilike(pattern),
                ReClient.phone.ilike(pattern),
                ReClient.email.ilike(pattern),
                ReClient.preferred_city.ilike(pattern),
                ReClient.preferred_location.ilike(pattern),
            )
        )

    return (
        query.order_by(ReClient.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_lead(db: Session, user: Any, lead_id: int) -> Optional[ReClient]:
    """Return a single lead if visible to the caller."""
    return (
        apply_user_scope(
            db.query(ReClient),
            ReClient,
            user,
            owner_field="agent_id",
        )
        .filter(ReClient.id == lead_id)
        .first()
    )


# ---------------------------------------------------------------------------
# MUTATIONS
# ---------------------------------------------------------------------------
def create_lead(db: Session, user: Any, payload: Any) -> ReClient:
    """
    Create a lead.

    Temperature is derived from the requested timeline and budget.
    Executives are assigned as the lead agent; managers may assign a
    lead to another active user in the same tenant.
    """
    tenant_id = _require_tenant_id(user)
    role = get_re_role(user)
    data = payload.model_dump(exclude_unset=True)

    timeline = data.get("timeline_days") or 0
    if timeline and timeline <= 30 and data.get("budget_max"):
        data["temperature"] = "Hot"
    elif timeline and timeline <= 90:
        data["temperature"] = "Warm"
    else:
        data["temperature"] = data.get("temperature") or "Cold"

    if role == ReRole.SALES_EXECUTIVE:
        data["agent_id"] = user.id
    else:
        data.setdefault("agent_id", user.id)
        if data.get("agent_id") is not None:
            _validate_agent(db, tenant_id, data["agent_id"])

    if "channel_partner_id" in data:
        _validate_channel_partner(db, tenant_id, data["channel_partner_id"])

    # owner_id records who created the lead; agent_id controls assignment.
    lead = ReClient(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(lead)
        db.flush()
        _sync_shared_lead(db, lead)
        db.commit()
        db.refresh(lead)
        return lead
    except Exception:
        db.rollback()
        raise


def update_lead(
    db: Session,
    user: Any,
    lead_id: int,
    payload: Any,
) -> Optional[ReClient]:
    """Update a lead after verifying edit and assignment permissions."""
    lead = get_lead(db, user, lead_id)
    if not lead:
        return None

    if not can_edit_record(user, lead, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to edit this lead.",
        )

    data = payload.model_dump(exclude_unset=True)
    role = get_re_role(user)

    if "agent_id" in data:
        if role == ReRole.SALES_EXECUTIVE and data["agent_id"] != lead.agent_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a manager or administrator can reassign a lead.",
            )
        if not is_manager_or_above(user) and data["agent_id"] != lead.agent_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Manager access is required to reassign a lead.",
            )
        if data["agent_id"] is not None:
            _validate_agent(db, lead.tenant_id, data["agent_id"])

    if "channel_partner_id" in data:
        _validate_channel_partner(db, lead.tenant_id, data["channel_partner_id"])

    for field, value in data.items():
        setattr(lead, field, value)

    try:
        db.flush()
        _sync_shared_lead(db, lead)
        db.commit()
        db.refresh(lead)
        return lead
    except Exception:
        db.rollback()
        raise


def delete_lead(db: Session, user: Any, lead_id: int) -> bool:
    """Delete a lead. Restricted to administrators."""
    if get_re_role(user) not in (ReRole.SUPER_ADMIN, ReRole.ADMIN):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required.",
        )

    lead = (
        apply_tenant_scope(db.query(ReClient), ReClient, user)
        .filter(ReClient.id == lead_id)
        .first()
    )
    if not lead:
        return False

    try:
        db.delete(lead)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def assign_lead(
    db: Session,
    user: Any,
    lead_id: int,
    agent_id: int,
) -> Optional[ReClient]:
    """Reassign a lead to another active agent. Restricted to manager and above."""
    if not is_manager_or_above(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager access is required.",
        )

    lead = (
        apply_tenant_scope(db.query(ReClient), ReClient, user)
        .filter(ReClient.id == lead_id)
        .first()
    )
    if not lead:
        return None

    _validate_agent(db, lead.tenant_id, agent_id)
    lead.agent_id = agent_id

    try:
        # Keep the shared CRM Lead assignment in sync with the Real Estate
        # profile so both entry points show the same owner/agent.
        db.flush()
        _sync_shared_lead(db, lead)
        db.commit()
        db.refresh(lead)
        return lead
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# FOLLOW-UPS
# ---------------------------------------------------------------------------
def list_followups(
    db: Session,
    user: Any,
    client_id: Optional[int] = None,
    done: Optional[bool] = None,
) -> list[ReFollowup]:
    """Return follow-ups visible to the caller."""
    query = apply_user_scope(
        db.query(ReFollowup),
        ReFollowup,
        user,
        owner_field="owner_id",
    )

    if client_id is not None:
        query = query.filter(ReFollowup.client_id == client_id)
    if done is not None:
        query = query.filter(ReFollowup.done.is_(done))

    return query.order_by(ReFollowup.due_at).all()


def create_followup(db: Session, user: Any, payload: Any) -> ReFollowup:
    """Schedule a follow-up for a lead visible to the caller."""
    tenant_id = _require_tenant_id(user)
    data = payload.model_dump(exclude_unset=True)

    client_id = data.get("client_id")
    lead = get_lead(db, user, client_id)
    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found.",
        )

    followup = ReFollowup(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(followup)
        db.commit()
        db.refresh(followup)
        return followup
    except Exception:
        db.rollback()
        raise


def complete_followup(
    db: Session,
    user: Any,
    followup_id: int,
) -> Optional[ReFollowup]:
    """Mark a follow-up as completed if it is visible to the caller."""
    followup = (
        apply_user_scope(
            db.query(ReFollowup),
            ReFollowup,
            user,
            owner_field="owner_id",
        )
        .filter(ReFollowup.id == followup_id)
        .first()
    )
    if not followup:
        return None

    followup.done = True
    followup.done_at = datetime.utcnow()

    try:
        db.commit()
        db.refresh(followup)
        return followup
    except Exception:
        db.rollback()
        raise
