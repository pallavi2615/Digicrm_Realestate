"""
Real Estate CRM — brokerage service.

Manages owner-side and tenant-side brokerage receivables separately from
ReCommission, which remains the external channel-partner commission ledger.
All reads and writes are tenant-scoped; financial mutations require manager
or administrator access.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role, is_staff
from app.models.re_brokerage import ReBrokerage, ReBrokerageSplit
from app.models.re_owner import ReOwner
from app.models.realestate import ReDeal, ReProperty
from app.models.user import User


CENT = Decimal("0.01")
ZERO = Decimal("0.00")
_MANAGER_ROLES = (ReRole.SUPER_ADMIN, ReRole.ADMIN, ReRole.SALES_MANAGER)
_ADMIN_ROLES = (ReRole.SUPER_ADMIN, ReRole.ADMIN)
_PROTECTED_FIELDS = {
    "id", "uuid", "tenant_id", "deal_id", "party_type", "re_owner_id",
    "created_by", "created_at", "updated_at", "generated_at",
    "tds_amount", "net_amount", "received_amount", "status",
}


def _money(value: Any, field_name: str) -> Decimal:
    try:
        result = Decimal(str(value if value is not None else "0"))
    except (InvalidOperation, ValueError, TypeError):
        raise HTTPException(status_code=400, detail=f"{field_name} must be a valid amount.")
    if not result.is_finite() or result < 0:
        raise HTTPException(status_code=400, detail=f"{field_name} must be a non-negative finite amount.")
    return result.quantize(CENT, rounding=ROUND_HALF_UP)


def _tenant_id(user: Any) -> int:
    value = getattr(user, "tenant_id", None)
    if value is None:
        raise HTTPException(status_code=400, detail="A tenant context is required.")
    return int(value)


def _require_staff(user: Any) -> None:
    if not is_staff(user):
        raise HTTPException(status_code=403, detail="CRM staff access is required.")


def _require_manager(user: Any) -> None:
    if get_re_role(user) not in _MANAGER_ROLES:
        raise HTTPException(status_code=403, detail="Manager access is required.")


def _require_admin(user: Any) -> None:
    if get_re_role(user) not in _ADMIN_ROLES:
        raise HTTPException(status_code=403, detail="Administrator access is required.")


def _get_deal(db: Session, tenant_id: int, deal_id: int) -> ReDeal:
    deal = db.query(ReDeal).filter(
        ReDeal.id == deal_id,
        ReDeal.tenant_id == tenant_id,
    ).first()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found.")
    return deal


def _get_brokerage(db: Session, tenant_id: int, brokerage_id: int) -> ReBrokerage:
    item = db.query(ReBrokerage).filter(
        ReBrokerage.id == brokerage_id,
        ReBrokerage.tenant_id == tenant_id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Brokerage record not found.")
    return item


def _calculate(gross: Decimal, tds_pct: Decimal) -> tuple[Decimal, Decimal]:
    tds = (gross * tds_pct / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    return tds, (gross - tds).quantize(CENT, rounding=ROUND_HALF_UP)


def _refresh_status(item: ReBrokerage) -> None:
    if item.status == "disputed" or item.status == "waived":
        return
    received = _money(item.received_amount, "Received amount")
    net = _money(item.net_amount, "Net amount")
    if received <= ZERO:
        item.status = "pending"
    elif received < net:
        item.status = "partially_received"
    else:
        item.status = "received"


def _as_decimal(value: Any, default: str = "0") -> Decimal:
    try:
        result = Decimal(str(value if value is not None else default))
        return result if result.is_finite() else Decimal(default)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default)


def list_brokerages(
    db: Session,
    user: Any,
    status_filter: Optional[str] = None,
    party_type: Optional[str] = None,
    deal_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 100,
) -> list[ReBrokerage]:
    _require_staff(user)
    tenant_id = _tenant_id(user)
    query = db.query(ReBrokerage).filter(ReBrokerage.tenant_id == tenant_id)
    if status_filter:
        query = query.filter(ReBrokerage.status == status_filter)
    if party_type:
        if party_type not in ("owner", "tenant"):
            raise HTTPException(status_code=400, detail="party_type must be owner or tenant.")
        query = query.filter(ReBrokerage.party_type == party_type)
    if deal_id is not None:
        query = query.filter(ReBrokerage.deal_id == deal_id)
    return query.order_by(ReBrokerage.created_at.desc(), ReBrokerage.id.desc()).offset(
        max(skip, 0)
    ).limit(min(max(limit, 1), 500)).all()


def get_brokerage(db: Session, user: Any, brokerage_id: int) -> ReBrokerage:
    _require_staff(user)
    return _get_brokerage(db, _tenant_id(user), brokerage_id)


def create_brokerage(db: Session, user: Any, payload: Any) -> ReBrokerage:
    """Create a manual owner/tenant brokerage obligation for a tenant deal."""
    _require_manager(user)
    tenant_id = _tenant_id(user)
    data = payload.model_dump(exclude_unset=True)
    deal_id = int(data.pop("deal_id"))
    deal = _get_deal(db, tenant_id, deal_id)

    party_type = data.get("party_type")
    if party_type not in ("owner", "tenant"):
        raise HTTPException(status_code=400, detail="party_type must be owner or tenant.")

    existing = db.query(ReBrokerage).filter(
        ReBrokerage.tenant_id == tenant_id,
        ReBrokerage.deal_id == deal_id,
        ReBrokerage.party_type == party_type,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail=f"{party_type.title()} brokerage already exists for this deal.")

    owner_id = data.get("re_owner_id")
    if owner_id is not None:
        owner = db.query(ReOwner).filter(
            ReOwner.id == owner_id, ReOwner.tenant_id == tenant_id
        ).first()
        if not owner:
            raise HTTPException(status_code=404, detail="Property owner not found.")

    calculation_type = data.get("calculation_type", "percentage")
    if calculation_type not in ("percentage", "fixed"):
        raise HTTPException(status_code=400, detail="calculation_type must be percentage or fixed.")
    rate = _money(data.get("rate", 0), "Rate")
    gross = _money(data.get("gross_amount", 0), "Gross amount")
    tds_pct = _money(data.get("tds_pct", 0), "TDS percentage")
    if tds_pct > 100 or (calculation_type == "percentage" and rate > 100):
        raise HTTPException(status_code=400, detail="Percentage values cannot exceed 100.")
    tds, net = _calculate(gross, tds_pct)

    allowed = {
        "party_type", "re_owner_id", "party_name", "party_phone", "party_email",
        "calculation_type", "calculation_basis", "rate", "gross_amount",
        "tds_pct", "due_date", "notes",
    }
    values = {key: value for key, value in data.items() if key in allowed}
    values.update(
        tenant_id=tenant_id,
        deal_id=deal.id,
        created_by=user.id,
        rate=rate,
        gross_amount=gross,
        tds_pct=tds_pct,
        tds_amount=tds,
        net_amount=net,
        received_amount=ZERO,
        status="pending",
    )
    item = ReBrokerage(**values)
    try:
        db.add(item)
        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        raise


def update_brokerage(
    db: Session, user: Any, brokerage_id: int, payload: Any
) -> ReBrokerage:
    _require_manager(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    data = payload.model_dump(exclude_unset=True)
    if _PROTECTED_FIELDS.intersection(data):
        raise HTTPException(status_code=400, detail="System-managed fields cannot be changed.")

    if item.received_amount and any(k in data for k in ("gross_amount", "rate", "tds_pct", "calculation_type")):
        raise HTTPException(status_code=409, detail="Calculation terms cannot be changed after a receipt has been recorded.")

    for key in ("rate", "gross_amount", "tds_pct"):
        if key in data and data[key] is not None:
            data[key] = _money(data[key], key)
    if data.get("tds_pct", item.tds_pct) > 100:
        raise HTTPException(status_code=400, detail="TDS percentage cannot exceed 100.")
    if data.get("calculation_type", item.calculation_type) == "percentage" and data.get("rate", item.rate) > 100:
        raise HTTPException(status_code=400, detail="Brokerage percentage cannot exceed 100.")

    for key, value in data.items():
        setattr(item, key, value)
    item.tds_amount, item.net_amount = _calculate(
        _money(item.gross_amount, "Gross amount"),
        _money(item.tds_pct, "TDS percentage"),
    )
    _refresh_status(item)
    try:
        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        raise


def record_brokerage_receipt(
    db: Session, user: Any, brokerage_id: int, payload: Any
) -> ReBrokerage:
    _require_manager(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    if item.status in ("disputed", "waived"):
        raise HTTPException(status_code=409, detail="Receipts cannot be added to disputed or waived brokerage.")
    data = payload.model_dump(exclude_unset=True)
    amount = _money(data.get("amount"), "Receipt amount")
    remaining = _money(item.net_amount, "Net amount") - _money(item.received_amount, "Received amount")
    if amount > remaining:
        raise HTTPException(status_code=400, detail="Receipt amount exceeds the outstanding net brokerage.")
    item.received_amount = _money(item.received_amount, "Received amount") + amount
    item.last_received_on = data["received_on"]
    if data.get("payment_reference"):
        item.payment_reference = data["payment_reference"]
    if data.get("receipt_url"):
        item.receipt_url = data["receipt_url"]
    if data.get("notes"):
        item.notes = "\n".join(filter(None, [item.notes, data["notes"]]))
    _refresh_status(item)
    try:
        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        raise


def update_brokerage_status(
    db: Session, user: Any, brokerage_id: int, payload: Any
) -> ReBrokerage:
    _require_manager(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    data = payload.model_dump(exclude_unset=True)
    new_status = data.get("status")
    if new_status == "received" and _money(item.received_amount, "Received amount") < _money(item.net_amount, "Net amount"):
        raise HTTPException(status_code=400, detail="Brokerage cannot be marked received until the full net amount is recorded.")
    if new_status == "partially_received" and not (ZERO < _money(item.received_amount, "Received amount") < _money(item.net_amount, "Net amount")):
        raise HTTPException(status_code=400, detail="A partial receipt must be recorded before selecting this status.")
    if new_status == "disputed" and not (data.get("dispute_reason") or item.dispute_reason):
        raise HTTPException(status_code=400, detail="A reason is required when disputing brokerage.")
    item.status = new_status
    if "dispute_reason" in data:
        item.dispute_reason = data["dispute_reason"]
    if data.get("notes"):
        item.notes = "\n".join(filter(None, [item.notes, data["notes"]]))
    try:
        db.commit()
        db.refresh(item)
        return item
    except Exception:
        db.rollback()
        raise


def list_brokerage_splits(db: Session, user: Any, brokerage_id: int) -> list[ReBrokerageSplit]:
    _require_staff(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    return db.query(ReBrokerageSplit).filter(
        ReBrokerageSplit.tenant_id == item.tenant_id,
        ReBrokerageSplit.brokerage_id == item.id,
    ).order_by(ReBrokerageSplit.id).all()


def create_brokerage_split(
    db: Session, user: Any, brokerage_id: int, payload: Any
) -> ReBrokerageSplit:
    _require_manager(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    data = payload.model_dump(exclude_unset=True)
    beneficiary_type = data.get("beneficiary_type")
    user_id = data.get("user_id")
    if beneficiary_type == "company" and user_id is not None:
        raise HTTPException(status_code=400, detail="Company split must not reference a staff user.")
    if beneficiary_type in ("agent", "team_lead"):
        if user_id is None:
            raise HTTPException(status_code=400, detail="A staff user is required for agent/team lead splits.")
        staff = db.query(User).filter(
            User.id == user_id,
            User.tenant_id == item.tenant_id,
            User.status == "active",
        ).first()
        if not staff:
            raise HTTPException(status_code=404, detail="Split beneficiary not found or inactive.")
    split_pct = _money(data.get("split_pct", 0), "Split percentage")
    existing = db.query(ReBrokerageSplit).filter(
        ReBrokerageSplit.tenant_id == item.tenant_id,
        ReBrokerageSplit.brokerage_id == item.id,
    ).all()
    total_pct = sum((_money(x.split_pct, "Existing split percentage") for x in existing), ZERO)
    if total_pct + split_pct > Decimal("100"):
        raise HTTPException(status_code=400, detail="Combined brokerage splits cannot exceed 100%.")
    amount = (_money(item.net_amount, "Net amount") * split_pct / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    split = ReBrokerageSplit(
        tenant_id=item.tenant_id,
        brokerage_id=item.id,
        beneficiary_type=beneficiary_type,
        user_id=user_id,
        beneficiary_name=data["beneficiary_name"].strip(),
        split_pct=split_pct,
        amount=amount,
        paid_amount=ZERO,
        status="pending",
        notes=data.get("notes"),
    )
    try:
        db.add(split)
        db.commit()
        db.refresh(split)
        return split
    except Exception:
        db.rollback()
        raise


def update_brokerage_split(
    db: Session, user: Any, brokerage_id: int, split_id: int, payload: Any
) -> ReBrokerageSplit:
    _require_manager(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    split = db.query(ReBrokerageSplit).filter(
        ReBrokerageSplit.id == split_id,
        ReBrokerageSplit.brokerage_id == item.id,
        ReBrokerageSplit.tenant_id == item.tenant_id,
    ).first()
    if not split:
        raise HTTPException(status_code=404, detail="Brokerage split not found.")
    if split.paid_amount and "split_pct" in payload.model_fields_set:
        raise HTTPException(status_code=409, detail="A split cannot be recalculated after payment.")
    data = payload.model_dump(exclude_unset=True)
    if "beneficiary_name" in data:
        data["beneficiary_name"] = data["beneficiary_name"].strip()
    if "split_pct" in data:
        pct = _money(data["split_pct"], "Split percentage")
        others = db.query(ReBrokerageSplit).filter(
            ReBrokerageSplit.tenant_id == item.tenant_id,
            ReBrokerageSplit.brokerage_id == item.id,
            ReBrokerageSplit.id != split.id,
        ).all()
        total = sum((_money(x.split_pct, "Split percentage") for x in others), ZERO)
        if total + pct > Decimal("100"):
            raise HTTPException(status_code=400, detail="Combined brokerage splits cannot exceed 100%.")
        data["split_pct"] = pct
        data["amount"] = (_money(item.net_amount, "Net amount") * pct / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
    for key, value in data.items():
        setattr(split, key, value)
    try:
        db.commit()
        db.refresh(split)
        return split
    except Exception:
        db.rollback()
        raise


def record_split_payment(
    db: Session, user: Any, brokerage_id: int, split_id: int,
    amount: Decimal, paid_on: date, payment_reference: Optional[str] = None,
) -> ReBrokerageSplit:
    _require_admin(user)
    item = _get_brokerage(db, _tenant_id(user), brokerage_id)
    split = db.query(ReBrokerageSplit).filter(
        ReBrokerageSplit.id == split_id,
        ReBrokerageSplit.brokerage_id == item.id,
        ReBrokerageSplit.tenant_id == item.tenant_id,
    ).first()
    if not split:
        raise HTTPException(status_code=404, detail="Brokerage split not found.")
    payment = _money(amount, "Payment amount")
    outstanding = _money(split.amount, "Split amount") - _money(split.paid_amount, "Paid amount")
    if payment <= ZERO or payment > outstanding:
        raise HTTPException(status_code=400, detail="Payment must be greater than zero and cannot exceed the split balance.")
    split.paid_amount = _money(split.paid_amount, "Paid amount") + payment
    split.paid_on = paid_on
    split.payment_reference = payment_reference
    split.status = "paid" if split.paid_amount >= split.amount else "partially_paid"
    try:
        db.commit()
        db.refresh(split)
        return split
    except Exception:
        db.rollback()
        raise


def generate_brokerage_for_deal(
    db: Session, deal_id: int, tenant_id: int, created_by: Optional[int] = None
) -> list[ReBrokerage]:
    """
    Idempotently generate configured owner-side brokerage on move_in.

    Owner terms are read from ReOwner.brokerage_type / brokerage_value.
    Tenant-side terms are not guessed: they can be configured explicitly
    through create_brokerage when agreed with the tenant/buyer.
    """
    deal = _get_deal(db, tenant_id, deal_id)
    if deal.stage != "move_in":
        return []

    created: list[ReBrokerage] = []

    # ReDeal.owner_id is the internal CRM user who created/owns the deal;
    # it is NOT a ReOwner primary key. The actual property-owner relation is
    # ReProperty.re_owner_id.
    prop = None
    if getattr(deal, "property_id", None) is not None:
        prop = db.query(ReProperty).filter(
            ReProperty.id == deal.property_id,
            ReProperty.tenant_id == tenant_id,
        ).first()

    re_owner_id = getattr(prop, "re_owner_id", None) if prop else None

    if re_owner_id is not None:
        owner = db.query(ReOwner).filter(
            ReOwner.id == re_owner_id,
            ReOwner.tenant_id == tenant_id,
        ).first()
        if owner:
            existing = db.query(ReBrokerage).filter(
                ReBrokerage.tenant_id == tenant_id,
                ReBrokerage.deal_id == deal.id,
                ReBrokerage.party_type == "owner",
            ).first()
            if not existing:
                raw_type = str(getattr(owner, "brokerage_type", "") or "").strip().lower()
                raw_value = _as_decimal(getattr(owner, "brokerage_value", None))
                basis = _as_decimal(getattr(deal, "final_value", None))
                if basis <= ZERO:
                    basis = _as_decimal(getattr(deal, "expected_value", None))
                if raw_type in ("percentage", "percent", "%") and raw_value > ZERO:
                    gross = (basis * raw_value / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
                    calculation_type = "percentage"
                elif raw_type in ("fixed", "flat", "amount") and raw_value > ZERO:
                    gross = raw_value.quantize(CENT, rounding=ROUND_HALF_UP)
                    calculation_type = "fixed"
                else:
                    gross = ZERO
                    calculation_type = "fixed"
                if gross > ZERO:
                    item = ReBrokerage(
                        tenant_id=tenant_id,
                        deal_id=deal.id,
                        party_type="owner",
                        re_owner_id=owner.id,
                        party_name=getattr(owner, "full_name", None) or "Property owner",
                        party_phone=getattr(owner, "phone", None),
                        party_email=getattr(owner, "email", None),
                        calculation_type=calculation_type,
                        calculation_basis=basis,
                        rate=raw_value,
                        gross_amount=gross,
                        tds_pct=ZERO,
                        tds_amount=ZERO,
                        net_amount=gross,
                        received_amount=ZERO,
                        status="pending",
                        generated_at=datetime.utcnow(),
                        created_by=created_by,
                    )
                    db.add(item)
                    created.append(item)
    if created:
        db.flush()
    return created


def get_brokerage_summary(db: Session, user: Any) -> dict:
    _require_staff(user)
    rows = db.query(ReBrokerage).filter(
        ReBrokerage.tenant_id == _tenant_id(user)
    ).all()
    summary = {
        "total_gross": ZERO,
        "total_net": ZERO,
        "total_received": ZERO,
        "total_pending": ZERO,
        "total_disputed": ZERO,
        "owner_brokerage": ZERO,
        "tenant_brokerage": ZERO,
        "brokerage_count": len(rows),
        "pending_count": 0,
        "received_count": 0,
        "disputed_count": 0,
    }
    for row in rows:
        gross = _money(row.gross_amount, "Gross amount")
        net = _money(row.net_amount, "Net amount")
        received = _money(row.received_amount, "Received amount")
        summary["total_gross"] += gross
        summary["total_net"] += net
        summary["total_received"] += received
        summary["total_pending"] += max(net - received, ZERO) if row.status not in ("disputed", "waived") else ZERO
        if row.party_type == "owner":
            summary["owner_brokerage"] += net
        else:
            summary["tenant_brokerage"] += net
        if row.status in ("pending", "partially_received"):
            summary["pending_count"] += 1
        elif row.status == "received":
            summary["received_count"] += 1
        elif row.status == "disputed":
            summary["disputed_count"] += 1
            summary["total_disputed"] += max(net - received, ZERO)
    return summary
