"""
Real Estate CRM — deal service.

Handles deal lifecycle operations including creation, stage transitions,
negotiations, discount approval workflows, and bookings.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core import re_config
from app.core.re_roles import ReRole, can_approve_discount, get_re_role
from app.core.re_scope import apply_tenant_scope, apply_user_scope, can_edit_record
from app.models.agency import DealStageHistory
from app.models.realestate import (
    ReChannelPartner,
    ReClient,
    ReCommission,
    ReDeal,
    ReNegotiation,
    RePaymentSchedule,
    ReProject,
    ReProperty,
)
from app.models.user import User
from app.services.re_brokerage_service import generate_brokerage_for_deal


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

# Only forward progression is allowed during normal operation. A lost deal
# may be reopened to inquiry and then proceed through the lifecycle again.
_DEAL_STAGE_TRANSITIONS = {
    "inquiry": {"shortlisted", "lost"},
    "shortlisted": {"visit_done", "lost"},
    "visit_done": {"negotiation", "lost"},
    "negotiation": {"token_paid", "lost"},
    "token_paid": {"agreement", "lost"},
    "agreement": {"move_in", "lost"},
    "move_in": {"closed", "lost"},
    "closed": set(),
    "lost": {"inquiry"},
}


def _record_stage_transition(
    db: Session, deal: ReDeal, new_stage: str
) -> None:
    """Close the current history interval and append the new stage interval."""
    now = datetime.utcnow()
    current = (
        db.query(DealStageHistory)
        .filter(
            DealStageHistory.tenant_id == deal.tenant_id,
            DealStageHistory.deal_id == deal.id,
            DealStageHistory.exited_at.is_(None),
        )
        .order_by(DealStageHistory.entered_at.desc())
        .first()
    )
    if current:
        current.exited_at = now

    db.add(
        DealStageHistory(
            tenant_id=deal.tenant_id,
            deal_id=deal.id,
            stage=new_stage,
            entered_at=now,
        )
    )


def _require_tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return tenant_id


def _require_manager(user: Any) -> None:
    if get_re_role(user) not in _MANAGER_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager access is required.",
        )


def _validate_agent(db: Session, tenant_id: int, agent_id: Optional[int]) -> None:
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


def _get_property_in_tenant(
    db: Session,
    tenant_id: int,
    property_id: Optional[int],
) -> Optional[ReProperty]:
    if property_id is None:
        return None
    return (
        db.query(ReProperty)
        .filter(
            ReProperty.id == property_id,
            ReProperty.tenant_id == tenant_id,
        )
        .first()
    )


def _get_client_in_tenant(
    db: Session,
    tenant_id: int,
    client_id: Optional[int],
) -> Optional[ReClient]:
    if client_id is None:
        return None
    return (
        db.query(ReClient)
        .filter(
            ReClient.id == client_id,
            ReClient.tenant_id == tenant_id,
        )
        .first()
    )


def _get_project_in_tenant(
    db: Session,
    tenant_id: int,
    project_id: Optional[int],
) -> Optional[ReProject]:
    if project_id is None:
        return None
    return (
        db.query(ReProject)
        .filter(
            ReProject.id == project_id,
            ReProject.tenant_id == tenant_id,
        )
        .first()
    )


def _get_user_in_tenant(
    db: Session,
    tenant_id: int,
    user_id: Optional[int],
) -> Optional[User]:
    if user_id is None:
        return None
    return (
        db.query(User)
        .filter(
            User.id == user_id,
            User.tenant_id == tenant_id,
        )
        .first()
    )


def _get_partner_in_tenant(
    db: Session,
    tenant_id: int,
    partner_id: Optional[int],
) -> Optional[ReChannelPartner]:
    if partner_id is None:
        return None
    return (
        db.query(ReChannelPartner)
        .filter(
            ReChannelPartner.id == partner_id,
            ReChannelPartner.tenant_id == tenant_id,
        )
        .first()
    )


def _sync_property_after_won(prop: ReProperty) -> None:
    """
    Mark a won listing unavailable.

    Rental listings become rented; sale listings become sold. The listing
    type is read defensively so this remains compatible with older records.
    """
    listing_type = str(getattr(prop, "listing_type", "") or "").strip().lower()
    if listing_type in {"rent", "rental", "lease"}:
        prop.inventory_status = "Rented"
        prop.status = "rented"
    else:
        prop.inventory_status = "Sold"
        prop.status = "sold"


# ---------------------------------------------------------------------------
# LIST / READ
# ---------------------------------------------------------------------------
def list_deals(
    db: Session,
    user: Any,
    stage: Optional[str] = None,
    assigned_to: Optional[int] = None,
    property_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 500,
) -> list[ReDeal]:
    """Return deals visible to the caller with optional filters."""
    query = apply_user_scope(
        db.query(ReDeal),
        ReDeal,
        user,
        owner_field="agent_id",
    )

    if stage:
        query = query.filter(ReDeal.stage == stage)
    if assigned_to is not None:
        query = query.filter(ReDeal.agent_id == assigned_to)
    if property_id is not None:
        query = query.filter(ReDeal.property_id == property_id)

    return (
        query.order_by(ReDeal.updated_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


def get_deal(db: Session, user: Any, deal_id: int) -> Optional[ReDeal]:
    """Return a single deal if visible to the caller."""
    return (
        apply_user_scope(
            db.query(ReDeal),
            ReDeal,
            user,
            owner_field="agent_id",
        )
        .filter(ReDeal.id == deal_id)
        .first()
    )


# ---------------------------------------------------------------------------
# CREATE
# ---------------------------------------------------------------------------
def create_deal(db: Session, user: Any, payload: Any) -> ReDeal:
    """
    Create a deal and snapshot related property and client details.

    Related records and any assigned agent must belong to the caller's
    tenant. Executives are always assigned as the deal agent.
    """
    tenant_id = _require_tenant_id(user)
    data = payload.model_dump()

    property_id = data.get("property_id")
    property_obj = _get_property_in_tenant(db, tenant_id, property_id)
    if property_id is not None and property_obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found.",
        )

    client_id = data.get("client_id")
    client_obj = _get_client_in_tenant(db, tenant_id, client_id)
    if client_id is not None and client_obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found.",
        )

    project_id = data.get("project_id")
    if project_id is not None and _get_project_in_tenant(db, tenant_id, project_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    channel_partner_id = data.get("channel_partner_id")
    if channel_partner_id is not None and _get_partner_in_tenant(
        db, tenant_id, channel_partner_id
    ) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Channel partner not found.",
        )

    buyer_user_id = data.get("buyer_user_id")
    if buyer_user_id is not None and _get_user_in_tenant(
        db, tenant_id, buyer_user_id
    ) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer user not found.",
        )

    requested_agent_id = data.pop("agent_id", None)
    if get_re_role(user) == ReRole.SALES_EXECUTIVE:
        agent_id = user.id
    else:
        agent_id = requested_agent_id or user.id
        _validate_agent(db, tenant_id, agent_id)

    deal = ReDeal(
        tenant_id=tenant_id,
        owner_id=user.id,
        agent_id=agent_id,
        property_title=property_obj.title if property_obj else None,
        property_tower=property_obj.tower if property_obj else None,
        property_unit_no=property_obj.unit_no if property_obj else None,
        property_location=property_obj.location if property_obj else None,
        property_city=property_obj.city if property_obj else None,
        client_name=client_obj.full_name if client_obj else None,
        client_phone=client_obj.phone if client_obj else None,
        **data,
    )

    # Auto-link the buyer user when no explicit buyer was supplied and the
    # email matches an account in this tenant.
    if deal.buyer_user_id is None and deal.buyer_email:
        buyer = (
            db.query(User)
            .filter(
                User.email == deal.buyer_email,
                User.tenant_id == tenant_id,
            )
            .first()
        )
        if buyer:
            deal.buyer_user_id = buyer.id

    try:
        db.add(deal)
        db.flush()
        _record_stage_transition(db, deal, deal.stage or "inquiry")
        db.commit()
        db.refresh(deal)
        return deal
    except Exception:
        db.rollback()
        raise


def update_deal(
    db: Session,
    user: Any,
    deal_id: int,
    payload: Any,
) -> Optional[ReDeal]:
    """Update a deal after verifying edit and assignment permissions."""
    deal = get_deal(db, user, deal_id)
    if not deal:
        return None

    if not can_edit_record(user, deal, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to edit this deal.",
        )

    update_data = payload.model_dump(exclude_unset=True)

    # Stage changes must go through move_deal_stage so transition validation,
    # stage history, and property availability synchronization cannot be bypassed.
    if "stage" in update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use the deal stage transition action to change a deal stage.",
        )

    if "agent_id" in update_data:
        if get_re_role(user) == ReRole.SALES_EXECUTIVE and update_data["agent_id"] != deal.agent_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a manager or administrator can reassign a deal.",
            )
        if update_data["agent_id"] != deal.agent_id:
            _require_manager(user)
            _validate_agent(db, deal.tenant_id, update_data["agent_id"])

    if "property_id" in update_data:
        property_obj = _get_property_in_tenant(
            db,
            deal.tenant_id,
            update_data["property_id"],
        )
        if update_data["property_id"] is not None and property_obj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Property not found.",
            )
        if property_obj:
            update_data.update(
                {
                    "property_title": property_obj.title,
                    "property_tower": property_obj.tower,
                    "property_unit_no": property_obj.unit_no,
                    "property_location": property_obj.location,
                    "property_city": property_obj.city,
                }
            )

    if "client_id" in update_data:
        client_obj = _get_client_in_tenant(
            db,
            deal.tenant_id,
            update_data["client_id"],
        )
        if update_data["client_id"] is not None and client_obj is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found.",
            )
        if client_obj:
            update_data.update(
                {
                    "client_name": client_obj.full_name,
                    "client_phone": client_obj.phone,
                }
            )

    if "project_id" in update_data and update_data["project_id"] is not None:
        if _get_project_in_tenant(
            db, deal.tenant_id, update_data["project_id"]
        ) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found.",
            )

    if "channel_partner_id" in update_data and update_data["channel_partner_id"] is not None:
        if _get_partner_in_tenant(
            db, deal.tenant_id, update_data["channel_partner_id"]
        ) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Channel partner not found.",
            )

    if "buyer_user_id" in update_data and update_data["buyer_user_id"] is not None:
        if _get_user_in_tenant(
            db, deal.tenant_id, update_data["buyer_user_id"]
        ) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Buyer user not found.",
            )

    for field, value in update_data.items():
        setattr(deal, field, value)

    # Re-resolve the buyer user when email changes, including clearing it.
    if "buyer_email" in update_data and "buyer_user_id" not in update_data:
        buyer = None
        if deal.buyer_email:
            buyer = (
                db.query(User)
                .filter(
                    User.email == deal.buyer_email,
                    User.tenant_id == deal.tenant_id,
                )
                .first()
            )
        deal.buyer_user_id = buyer.id if buyer else None

    try:
        db.commit()
        db.refresh(deal)
        return deal
    except Exception:
        db.rollback()
        raise


def delete_deal(db: Session, user: Any, deal_id: int) -> bool:
    """Delete a deal. Restricted to administrators."""
    if get_re_role(user) not in _ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access is required.",
        )

    deal = (
        apply_tenant_scope(db.query(ReDeal), ReDeal, user)
        .filter(ReDeal.id == deal_id)
        .first()
    )
    if not deal:
        return False

    try:
        db.delete(deal)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# STAGE TRANSITIONS
# ---------------------------------------------------------------------------
def move_deal_stage(
    db: Session,
    user: Any,
    deal_id: int,
    new_stage: str,
) -> Optional[ReDeal]:
    """Move a deal through the approved transaction lifecycle.

    Token payment places the linked property on hold. A closed deal marks the
    listing sold/rented. Lost deals do not release inventory automatically;
    availability/refund confirmation is a separate operational decision.
    A lost deal can be reopened to inquiry.
    """
    allowed_stages = set(re_config.DEAL_STAGES) | set(re_config.DEAL_LOST_STAGES)
    if new_stage not in allowed_stages:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown stage: {new_stage}",
        )

    deal = get_deal(db, user, deal_id)
    if not deal:
        return None

    if not can_edit_record(user, deal, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to move this deal.",
        )

    current_stage_raw = (deal.stage or "inquiry").strip().lower()
    current_stage = re_config.LEGACY_DEAL_STAGE_MAP.get(current_stage_raw, current_stage_raw)
    if current_stage == new_stage:
        return deal

    allowed_next = _DEAL_STAGE_TRANSITIONS.get(current_stage)
    if allowed_next is None or new_stage not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid deal stage transition: {current_stage} → {new_stage}.",
        )

    # A token must be recorded before the transaction can enter Token Paid.
    # booking_amount is the existing persisted token/booking amount field.
    if new_stage == "token_paid":
        token_amount = Decimal(str(deal.booking_amount or 0))
        if token_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Enter a token amount greater than zero before moving the deal to Token Paid.",
            )

    try:
        deal.stage = new_stage

        if new_stage == "token_paid":
            deal.booking_date = deal.booking_date or date.today()
            if deal.property_id:
                prop = _get_property_in_tenant(db, deal.tenant_id, deal.property_id)
                if prop:
                    prop.inventory_status = "Hold"
                    prop.status = "hold"

        if new_stage == "closed":
            deal.closed_at = datetime.utcnow()
            if deal.property_id:
                prop = _get_property_in_tenant(db, deal.tenant_id, deal.property_id)
                if prop:
                    _sync_property_after_won(prop)

        if current_stage == "closed" and new_stage == "lost":
            deal.closed_at = None

        if current_stage == "lost" and new_stage == "inquiry":
            deal.closed_at = None

        _record_stage_transition(db, deal, new_stage)

        # Generate configured owner-side brokerage when the deal reaches
        # Move In. The brokerage service is idempotent, so retries do not
        # create duplicate owner-side brokerage records.
        if new_stage == "move_in":
            generate_brokerage_for_deal(
                db=db,
                deal_id=deal.id,
                tenant_id=deal.tenant_id,
                created_by=user.id,
            )

        db.commit()
        db.refresh(deal)
        return deal
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# NEGOTIATIONS
# ---------------------------------------------------------------------------
def record_negotiation(
    db: Session,
    user: Any,
    deal_id: int,
    payload: Any,
) -> ReNegotiation:
    """
    Record a negotiation against a visible deal.

    The approval level is derived from the discount percentage using
    the existing Real Estate configuration.
    """
    deal = get_deal(db, user, deal_id)
    if not deal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deal not found.",
        )

    if not can_edit_record(user, deal, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to negotiate this deal.",
        )

    list_price = Decimal(str(payload.list_price or deal.expected_value or 0))
    final_price = Decimal(str(payload.final_price))

    if list_price < 0 or final_price < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Negotiation prices cannot be negative.",
        )

    discount_pct = (
        (list_price - final_price) / list_price * 100
        if list_price > 0
        else Decimal("0")
    )

    approval_level = re_config.discount_approval_level(float(discount_pct))

    negotiation = ReNegotiation(
        tenant_id=deal.tenant_id,
        deal_id=deal.id,
        list_price=list_price,
        customer_offer=payload.customer_offer,
        seller_quote=payload.seller_quote,
        final_price=final_price,
        discount_pct=discount_pct,
        note=payload.note,
        status="Pending",
        approval_level=approval_level,
        owner_id=user.id,
    )

    try:
        db.add(negotiation)
        db.commit()
        db.refresh(negotiation)
        return negotiation
    except Exception:
        db.rollback()
        raise


def approve_negotiation(
    db: Session,
    user: Any,
    negotiation_id: int,
    action: str,
) -> Optional[ReNegotiation]:
    """
    Approve or reject a discount negotiation.

    The approver must be authorised for the discount size and cannot
    approve their own request.
    """
    if action not in ("approve", "reject"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Action must be 'approve' or 'reject'.",
        )

    negotiation = (
        apply_tenant_scope(db.query(ReNegotiation), ReNegotiation, user)
        .filter(ReNegotiation.id == negotiation_id)
        .first()
    )
    if not negotiation:
        return None

    deal = get_deal(db, user, negotiation.deal_id)
    if not deal:
        return None

    if not can_approve_discount(user, float(negotiation.discount_pct)):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Your role cannot approve a {negotiation.discount_pct}% discount.",
        )

    if negotiation.owner_id == user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot approve your own discount request.",
        )

    if negotiation.status != "Pending":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This negotiation has already been processed.",
        )

    negotiation.status = "Approved" if action == "approve" else "Rejected"
    negotiation.approved_by = user.id
    negotiation.approved_at = datetime.utcnow()

    if action == "approve":
        deal.final_value = negotiation.final_price
        deal.discount = negotiation.list_price - negotiation.final_price
        deal.discount_pct = negotiation.discount_pct

    try:
        db.commit()
        db.refresh(negotiation)
        return negotiation
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# BOOKING
# ---------------------------------------------------------------------------
def book_deal(
    db: Session,
    user: Any,
    deal_id: int,
    channel_partner_id: Optional[int] = None,
) -> ReDeal:
    """
    Confirm token receipt for a deal.

    Existing payment-schedule and channel-partner commission behaviour is
    preserved. The existing booking_amount field is the mandatory token amount.
      - Transitions the deal to the 'token_paid' stage.
      - Marks the linked property as on hold.
      - Generates the existing default 10/20/60/10 payment schedule
        when no schedule exists.
      - Creates a commission record for a valid channel partner.
    """
    _require_manager(user)
    tenant_id = _require_tenant_id(user)

    deal = get_deal(db, user, deal_id)
    if not deal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deal not found.",
        )

    if not can_edit_record(user, deal, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to book this deal.",
        )

    pending = (
        db.query(ReNegotiation)
        .filter(
            ReNegotiation.tenant_id == tenant_id,
            ReNegotiation.deal_id == deal.id,
            ReNegotiation.status == "Pending",
        )
        .count()
    )
    if pending:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A discount approval is still pending.",
        )

    partner = _get_partner_in_tenant(db, tenant_id, channel_partner_id)
    if channel_partner_id is not None and partner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Channel partner not found.",
        )

    token_amount = Decimal(str(deal.booking_amount or 0))
    if token_amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enter a token amount greater than zero before confirming token receipt.",
        )

    deal_value = Decimal(str(deal.final_value or deal.expected_value or 0))
    if deal_value < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Deal value cannot be negative.",
        )

    current_stage_raw = (deal.stage or "inquiry").strip().lower()
    current_stage = re_config.LEGACY_DEAL_STAGE_MAP.get(current_stage_raw, current_stage_raw)
    if "token_paid" not in _DEAL_STAGE_TRANSITIONS.get(current_stage, set()):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A deal in stage '{current_stage}' cannot receive a token payment.",
        )

    deal.stage = "token_paid"
    deal.booking_date = deal.booking_date or date.today()
    deal.channel_partner_id = channel_partner_id

    if deal.property_id:
        prop = _get_property_in_tenant(db, tenant_id, deal.property_id)
        if prop:
            prop.inventory_status = "Hold"
            prop.status = "hold"

    _record_stage_transition(db, deal, "token_paid")

    existing_schedule = (
        db.query(RePaymentSchedule)
        .filter(
            RePaymentSchedule.tenant_id == tenant_id,
            RePaymentSchedule.deal_id == deal.id,
        )
        .count()
    )

    if existing_schedule == 0:
        today = date.today()

        def _due(days: int) -> date:
            return today + timedelta(days=days)

        db.add_all(
            [
                RePaymentSchedule(
                    tenant_id=tenant_id,
                    deal_id=deal.id,
                    milestone="Booking (10%)",
                    amount=deal_value * Decimal("0.1"),
                    due_date=today,
                    owner_id=user.id,
                ),
                RePaymentSchedule(
                    tenant_id=tenant_id,
                    deal_id=deal.id,
                    milestone="Agreement (20%)",
                    amount=deal_value * Decimal("0.2"),
                    due_date=_due(30),
                    owner_id=user.id,
                ),
                RePaymentSchedule(
                    tenant_id=tenant_id,
                    deal_id=deal.id,
                    milestone="Construction-linked (60%)",
                    amount=deal_value * Decimal("0.6"),
                    due_date=_due(180),
                    owner_id=user.id,
                ),
                RePaymentSchedule(
                    tenant_id=tenant_id,
                    deal_id=deal.id,
                    milestone="Possession (10%)",
                    amount=deal_value * Decimal("0.1"),
                    due_date=_due(365),
                    owner_id=user.id,
                ),
            ]
        )

    if partner:
        pct = partner.commission_pct or Decimal("2")
        db.add(
            ReCommission(
                tenant_id=tenant_id,
                deal_id=deal.id,
                partner_id=partner.id,
                booking_value=deal_value,
                pct=pct,
                amount=deal_value * pct / Decimal("100"),
                tds_pct=re_config.DEFAULT_TDS_PCT,
                status="Pending approval",
                owner_id=user.id,
            )
        )

    try:
        db.commit()
        db.refresh(deal)
        return deal
    except Exception:
        db.rollback()
        raise
