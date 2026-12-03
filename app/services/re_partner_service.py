"""
Real Estate CRM — channel partner and commission service.

Handles partner directories, commission lifecycles, and lead
assignment rules.
"""

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role, is_manager_or_above, is_staff
from app.core.re_scope import apply_tenant_scope
from app.models.realestate import (
    ReAssignmentRule,
    ReChannelPartner,
    ReCommission,
)

_PROTECTED_INPUT_FIELDS = {"id", "tenant_id", "owner_id"}


# ---------------------------------------------------------------------------
# SHARED HELPERS
# ---------------------------------------------------------------------------
def _require_tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return tenant_id


def _require_manager(user: Any) -> None:
    if not is_manager_or_above(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager access is required.",
        )


def _require_staff(user: Any) -> None:
    """Prevent buyer accounts from accessing internal CRM directories and rules."""
    if not is_staff(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CRM staff access is required.",
        )


def _payload_data(payload: Any, *, exclude_unset: bool = False) -> dict:
    """Dump a Pydantic payload without allowing ownership/identity overrides."""
    data = payload.model_dump(exclude_unset=exclude_unset)
    for field in _PROTECTED_INPUT_FIELDS:
        data.pop(field, None)
    return data


def _decimal_or_none(value: Any, field_name: str) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid number.",
        )
    if not result.is_finite():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a finite number.",
        )
    return result


def _get_partner(
    db: Session,
    tenant_id: int,
    partner_id: int,
) -> Optional[ReChannelPartner]:
    return (
        db.query(ReChannelPartner)
        .filter(
            ReChannelPartner.id == partner_id,
            ReChannelPartner.tenant_id == tenant_id,
        )
        .first()
    )


# ---------------------------------------------------------------------------
# CHANNEL PARTNERS
# ---------------------------------------------------------------------------
def list_partners(db: Session, user: Any) -> list[ReChannelPartner]:
    """Return all active channel partners in the caller's tenant."""
    _require_tenant_id(user)
    _require_staff(user)
    return (
        apply_tenant_scope(
            db.query(ReChannelPartner),
            ReChannelPartner,
            user,
        )
        .filter(ReChannelPartner.is_active.is_(True))
        .order_by(ReChannelPartner.name)
        .all()
    )


def create_partner(db: Session, user: Any, payload: Any) -> ReChannelPartner:
    """Register a new channel partner. Restricted to manager and above."""
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    data = _payload_data(payload)
    name = data.get("name")
    if isinstance(name, str):
        data["name"] = name.strip()
        if not data["name"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Channel partner name is required.",
            )

    commission_pct = _decimal_or_none(data.get("commission_pct"), "Commission percentage")
    if commission_pct is not None:
        if commission_pct < 0 or commission_pct > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Commission percentage must be between 0 and 100.",
            )
        data["commission_pct"] = commission_pct

    partner = ReChannelPartner(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(partner)
        db.commit()
        db.refresh(partner)
        return partner
    except Exception:
        db.rollback()
        raise


def update_partner(
    db: Session,
    user: Any,
    partner_id: int,
    payload: Any,
) -> Optional[ReChannelPartner]:
    """Update a channel partner. Restricted to manager and above."""
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    partner = _get_partner(db, tenant_id, partner_id)
    if not partner:
        return None

    update_data = _payload_data(payload, exclude_unset=True)

    if "name" in update_data and isinstance(update_data["name"], str):
        update_data["name"] = update_data["name"].strip()
        if not update_data["name"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Channel partner name cannot be empty.",
            )

    if "commission_pct" in update_data:
        commission_pct = _decimal_or_none(
            update_data["commission_pct"],
            "Commission percentage",
        )
        if commission_pct is not None and not Decimal("0") <= commission_pct <= Decimal("100"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Commission percentage must be between 0 and 100.",
            )
        update_data["commission_pct"] = commission_pct

    try:
        for field, value in update_data.items():
            setattr(partner, field, value)

        db.commit()
        db.refresh(partner)
        return partner
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# COMMISSIONS
# ---------------------------------------------------------------------------
def list_commissions(
    db: Session,
    user: Any,
    status_filter: Optional[str] = None,
    partner_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 500,
) -> list[ReCommission]:
    """Return commissions visible within the caller's tenant."""
    tenant_id = _require_tenant_id(user)
    _require_staff(user)

    query = apply_tenant_scope(
        db.query(ReCommission),
        ReCommission,
        user,
    )

    if status_filter:
        query = query.filter(ReCommission.status == status_filter)
    if partner_id is not None:
        # Avoid accepting a partner identifier from another tenant.
        if _get_partner(db, tenant_id, partner_id) is None:
            return []
        query = query.filter(ReCommission.partner_id == partner_id)

    return (
        query.order_by(ReCommission.id.desc())
        .offset(skip)
        .limit(min(limit, 1000))
        .all()
    )


def act_on_commission(
    db: Session,
    user: Any,
    payload: Any,
) -> Optional[ReCommission]:
    """
    Apply an action to a commission record.

    Supported actions:
        approve → Pending approval → Approved
        pay     → Approved → Paid (records the payment reference)
        reject  → Pending approval → Cancelled

    Restricted to manager and above; only administrators may mark paid.
    """
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    action = (payload.action or "").strip().lower()
    if action not in {"approve", "pay", "reject"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Action must be 'approve', 'pay' or 'reject'.",
        )

    commission = (
        db.query(ReCommission)
        .filter(
            ReCommission.id == payload.commission_id,
            ReCommission.tenant_id == tenant_id,
        )
        .first()
    )
    if not commission:
        return None

    if action == "approve":
        if commission.status != "Pending approval":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Commission is not pending approval.",
            )
        commission.status = "Approved"

    elif action == "pay":
        if get_re_role(user) not in (ReRole.SUPER_ADMIN, ReRole.ADMIN):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Administrator access is required to pay commissions.",
            )
        if commission.status != "Approved":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Commission must be approved before payment.",
            )
        commission.status = "Paid"
        commission.paid_on = date.today()
        commission.reference = payload.reference

    elif action == "reject":
        if commission.status != "Pending approval":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only a pending commission can be rejected.",
            )
        commission.status = "Cancelled"

    try:
        db.commit()
        db.refresh(commission)
        return commission
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# ASSIGNMENT RULES
# ---------------------------------------------------------------------------
def list_assignment_rules(db: Session, user: Any) -> list[ReAssignmentRule]:
    """Return active assignment rules in the tenant, ordered by priority."""
    _require_tenant_id(user)
    _require_staff(user)
    return (
        apply_tenant_scope(
            db.query(ReAssignmentRule),
            ReAssignmentRule,
            user,
        )
        .filter(ReAssignmentRule.active.is_(True))
        .order_by(ReAssignmentRule.priority, ReAssignmentRule.id)
        .all()
    )


def create_assignment_rule(
    db: Session,
    user: Any,
    payload: Any,
) -> ReAssignmentRule:
    """Create an assignment rule. Restricted to manager and above."""
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    data = _payload_data(payload)
    if "city" in data and isinstance(data["city"], str):
        data["city"] = data["city"].strip() or None
    if "segment" in data and isinstance(data["segment"], str):
        data["segment"] = data["segment"].strip() or None

    for field in ("budget_min", "budget_max"):
        if field in data:
            data[field] = _decimal_or_none(data[field], field.replace("_", " ").title())

    budget_min = data.get("budget_min")
    budget_max = data.get("budget_max")
    if (
        budget_min is not None
        and budget_max is not None
        and budget_min > budget_max
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Minimum budget cannot exceed maximum budget.",
        )

    rule = ReAssignmentRule(
        tenant_id=tenant_id,
        owner_id=user.id,
        **data,
    )

    try:
        db.add(rule)
        db.commit()
        db.refresh(rule)
        return rule
    except Exception:
        db.rollback()
        raise


def delete_assignment_rule(db: Session, user: Any, rule_id: int) -> bool:
    """Delete an assignment rule. Restricted to manager and above."""
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    rule = (
        db.query(ReAssignmentRule)
        .filter(
            ReAssignmentRule.id == rule_id,
            ReAssignmentRule.tenant_id == tenant_id,
        )
        .first()
    )
    if not rule:
        return False

    try:
        db.delete(rule)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def pick_assignment_rule(
    db: Session,
    user: Any,
    lead_data: dict,
) -> Optional[ReAssignmentRule]:
    """
    Return the first matching assignment rule for the given lead data.

    Rules are evaluated in ascending priority order. A rule matches when
    the lead's city, segment, and budget fall within the configured
    criteria (criteria left blank match any value).
    """
    rules = list_assignment_rules(db, user)

    lead_city = str(lead_data.get("preferred_city") or "").strip().casefold()
    lead_segment = str(lead_data.get("segment") or "").strip().casefold()
    lead_budget_min = _decimal_or_none(
        lead_data.get("budget_min"),
        "Lead minimum budget",
    ) or Decimal("0")
    lead_budget_max = _decimal_or_none(
        lead_data.get("budget_max"),
        "Lead maximum budget",
    ) or Decimal("0")

    for rule in rules:
        rule_city = (rule.city or "").strip().casefold()
        rule_segment = (rule.segment or "").strip().casefold()

        if rule_city and rule_city != lead_city:
            continue
        if rule_segment and rule_segment != lead_segment:
            continue

        rule_min = _decimal_or_none(rule.budget_min, "Rule minimum budget")
        rule_max = _decimal_or_none(rule.budget_max, "Rule maximum budget")

        if rule_min is not None and lead_budget_max and lead_budget_max < rule_min:
            continue
        if rule_max is not None and lead_budget_min and lead_budget_min > rule_max:
            continue

        return rule

    return None
