"""
Real Estate CRM — payment service.

Manages payment schedules attached to deals, buyer-reported payments,
the confirmation workflow, and document handling.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.re_roles import ReRole, get_re_role
from app.core.re_scope import apply_user_scope, can_edit_record
from app.models.realestate import ReDeal, ReDocument, RePaymentSchedule


# ---------------------------------------------------------------------------
# SHARED HELPERS
# ---------------------------------------------------------------------------
_MANAGER_ROLES = (
    ReRole.SUPER_ADMIN,
    ReRole.ADMIN,
    ReRole.SALES_MANAGER,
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


def _get_visible_deal(
    db: Session,
    user: Any,
    deal_id: int,
) -> Optional[ReDeal]:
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


def _get_tenant_deal(
    db: Session,
    tenant_id: int,
    deal_id: int,
) -> Optional[ReDeal]:
    return (
        db.query(ReDeal)
        .filter(
            ReDeal.id == deal_id,
            ReDeal.tenant_id == tenant_id,
        )
        .first()
    )


def _get_visible_payment(
    db: Session,
    user: Any,
    payment_id: int,
) -> Optional[RePaymentSchedule]:
    payment = (
        apply_user_scope(
            db.query(RePaymentSchedule),
            RePaymentSchedule,
            user,
            owner_field="owner_id",
        )
        .filter(RePaymentSchedule.id == payment_id)
        .first()
    )
    if payment is None:
        return None

    # A payment is only visible when its linked deal is also in the
    # caller's deal scope. This prevents an independently scoped payment
    # row from exposing a deal the caller cannot access.
    if _get_visible_deal(db, user, payment.deal_id) is None:
        return None

    return payment


def _get_visible_document(
    db: Session,
    user: Any,
    document_id: int,
) -> Optional[ReDocument]:
    document = (
        apply_user_scope(
            db.query(ReDocument),
            ReDocument,
            user,
            owner_field="uploaded_by",
        )
        .filter(ReDocument.id == document_id)
        .first()
    )
    if document is None:
        return None

    if _get_visible_deal(db, user, document.deal_id) is None:
        return None

    return document


def _recompute_deal_document_status(
    db: Session,
    deal: ReDeal,
) -> None:
    documents = (
        db.query(ReDocument)
        .filter(
            ReDocument.tenant_id == deal.tenant_id,
            ReDocument.deal_id == deal.id,
        )
        .all()
    )

    if not documents:
        deal.doc_status = "Pending"
        return

    statuses = {document.status for document in documents}
    if statuses == {"Verified"}:
        deal.doc_status = "Verified"
    elif "Rejected" in statuses:
        deal.doc_status = "Rejected"
    else:
        deal.doc_status = "Pending"


# ---------------------------------------------------------------------------
# PAYMENTS — LIST / READ
# ---------------------------------------------------------------------------
def list_payments(
    db: Session,
    user: Any,
    deal_id: Optional[int] = None,
    status_filter: Optional[str] = None,
    overdue_only: bool = False,
    skip: int = 0,
    limit: int = 500,
) -> list[RePaymentSchedule]:
    """Return payment rows visible to the caller with optional filters."""
    _require_tenant_id(user)

    query = apply_user_scope(
        db.query(RePaymentSchedule),
        RePaymentSchedule,
        user,
        owner_field="owner_id",
    )

    if deal_id is not None:
        # Apply deal visibility before returning its payment schedule.
        if _get_visible_deal(db, user, deal_id) is None:
            return []
        query = query.filter(RePaymentSchedule.deal_id == deal_id)

    if status_filter:
        query = query.filter(RePaymentSchedule.status == status_filter)

    if overdue_only:
        query = query.filter(
            RePaymentSchedule.due_date < date.today(),
            RePaymentSchedule.paid_amount < RePaymentSchedule.amount,
        )

    # Filter out payment rows whose linked deal is outside the user's
    # row-level deal scope.
    rows = (
        query.order_by(RePaymentSchedule.due_date.asc(), RePaymentSchedule.id.asc())
        .offset(skip)
        .limit(min(limit, 1000))
        .all()
    )
    visible = [
        payment for payment in rows
        if _get_visible_deal(db, user, payment.deal_id) is not None
    ]
    return visible


def get_payment(
    db: Session,
    user: Any,
    payment_id: int,
) -> Optional[RePaymentSchedule]:
    """Return a single payment row if both it and its deal are visible."""
    _require_tenant_id(user)
    return _get_visible_payment(db, user, payment_id)


# ---------------------------------------------------------------------------
# PAYMENTS — CREATE
# ---------------------------------------------------------------------------
def create_payment(db: Session, user: Any, payload: Any) -> RePaymentSchedule:
    """Add a payment milestone to a deal. Restricted to manager and above."""
    tenant_id = _require_tenant_id(user)
    _require_manager(user)

    deal = _get_tenant_deal(db, tenant_id, payload.deal_id)
    if not deal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deal not found.",
        )

    amount = Decimal(str(payload.amount))
    if amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment amount must be greater than zero.",
        )

    payment = RePaymentSchedule(
        tenant_id=tenant_id,
        owner_id=user.id,
        deal_id=deal.id,
        milestone=payload.milestone.strip(),
        amount=amount,
        paid_amount=Decimal("0"),
        due_date=payload.due_date,
        status="pending",
        notes=payload.notes,
    )

    try:
        db.add(payment)
        db.commit()
        db.refresh(payment)
        return payment
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# PAYMENTS — CONFIRM
# ---------------------------------------------------------------------------
def confirm_payment(
    db: Session,
    user: Any,
    payment_id: int,
    action: str,
    notes: Optional[str] = None,
) -> RePaymentSchedule:
    """
    Confirm or reject a reported payment.

    Confirmation adds the reported amount to the amount already paid.
    Rejection clears the pending report without changing paid totals.
    """
    _require_tenant_id(user)
    _require_manager(user)

    if action not in ("confirm", "reject"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Action must be 'confirm' or 'reject'.",
        )

    # Resolve through the same payment + linked-deal visibility checks used
    # by read operations. This prevents confirming a payment whose linked
    # deal is outside the caller's permitted scope.
    payment = _get_visible_payment(db, user, payment_id)
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )

    # Confirm/reject is only allowed for an outstanding buyer report.
    if payment.reported_at is None or payment.reported_amount is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="There is no reported payment awaiting review.",
        )

    try:
        if action == "confirm":
            add_amount = Decimal(str(payment.reported_amount))
            current_paid = Decimal(str(payment.paid_amount or 0))
            total_amount = Decimal(str(payment.amount))

            if add_amount <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Reported payment amount must be greater than zero.",
                )
            if current_paid + add_amount > total_amount:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Reported payment exceeds the outstanding balance.",
                )

            payment.paid_amount = current_paid + add_amount
            payment.paid_on = date.today()
            payment.reference = payment.reported_ref
            payment.confirmed_at = datetime.utcnow()
            payment.confirmed_by = user.id
            payment.status = (
                "paid"
                if payment.paid_amount >= total_amount
                else "partial"
            )

        # Both actions consume the report, so it cannot be confirmed twice.
        payment.reported_at = None
        payment.reported_amount = None
        payment.reported_ref = None

        if notes is not None:
            payment.notes = notes

        db.commit()
        db.refresh(payment)
        return payment
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# PAYMENTS — MARK PAID (manual)
# ---------------------------------------------------------------------------
def mark_paid(
    db: Session,
    user: Any,
    payment_id: int,
    reference: Optional[str] = None,
) -> RePaymentSchedule:
    """Mark a payment as fully paid. Restricted to manager and above."""
    _require_tenant_id(user)
    _require_manager(user)

    # Resolve through the same payment + linked-deal visibility checks used
    # by read operations. This prevents confirming a payment whose linked
    # deal is outside the caller's permitted scope.
    payment = _get_visible_payment(db, user, payment_id)
    if payment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment not found.",
        )

    try:
        payment.paid_amount = payment.amount
        payment.paid_on = date.today()
        payment.reference = reference or payment.reference
        payment.status = "paid"
        payment.confirmed_at = datetime.utcnow()
        payment.confirmed_by = user.id

        # A manual settlement supersedes any unreviewed buyer report.
        payment.reported_at = None
        payment.reported_amount = None
        payment.reported_ref = None

        db.commit()
        db.refresh(payment)
        return payment
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# DOCUMENTS — LIST / CREATE
# ---------------------------------------------------------------------------
def list_documents(
    db: Session,
    user: Any,
    deal_id: int,
) -> list[ReDocument]:
    """Return documents attached to a deal visible to the caller."""
    _require_tenant_id(user)

    if _get_visible_deal(db, user, deal_id) is None:
        return []

    return (
        apply_user_scope(
            db.query(ReDocument),
            ReDocument,
            user,
            owner_field="uploaded_by",
        )
        .filter(
            ReDocument.deal_id == deal_id,
            ReDocument.tenant_id == user.tenant_id,
        )
        .order_by(ReDocument.created_at.desc())
        .all()
    )


def create_document(db: Session, user: Any, payload: Any) -> ReDocument:
    """Attach a document to a deal the caller is permitted to access."""
    tenant_id = _require_tenant_id(user)

    deal = _get_visible_deal(db, user, payload.deal_id)
    if not deal:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deal not found.",
        )

    if payload.file_size is not None and payload.file_size < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File size cannot be negative.",
        )

    document = ReDocument(
        tenant_id=tenant_id,
        deal_id=deal.id,
        doc_type=payload.doc_type.strip(),
        file_url=payload.file_url,
        file_name=payload.file_name,
        file_size=payload.file_size,
        status="Pending",
        uploaded_by=user.id,
    )

    try:
        db.add(document)
        db.flush()
        _recompute_deal_document_status(db, deal)
        db.commit()
        db.refresh(document)
        return document
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# DOCUMENTS — VERIFY / REJECT
# ---------------------------------------------------------------------------
def verify_document(
    db: Session,
    user: Any,
    document_id: int,
    action: str,
    reason: Optional[str] = None,
) -> ReDocument:
    """
    Verify or reject a document.

    Restricted to manager and above. The linked deal's document status
    is recomputed using documents from the same tenant and deal.
    """
    _require_tenant_id(user)
    _require_manager(user)

    if action not in ("verify", "reject"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Action must be 'verify' or 'reject'.",
        )

    # Use the same document + linked-deal visibility checks as document reads.
    document = _get_visible_document(db, user, document_id)
    if document is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    deal = _get_tenant_deal(db, document.tenant_id, document.deal_id)
    if deal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Linked deal not found.",
        )

    try:
        if action == "verify":
            document.status = "Verified"
            document.verified_at = datetime.utcnow()
            document.verified_by = user.id
            document.rejection_reason = None
        else:
            document.status = "Rejected"
            document.verified_at = datetime.utcnow()
            document.verified_by = user.id
            document.rejection_reason = reason

        _recompute_deal_document_status(db, deal)

        db.commit()
        db.refresh(document)
        return document
    except Exception:
        db.rollback()
        raise
