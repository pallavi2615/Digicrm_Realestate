"""Attendance correction request workflow with manager review and Admin override."""

from __future__ import annotations

import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_correction import AttendanceCorrection
from app.models.attendance_punch import AttendancePunchEvent
from app.models.notification import Notification
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User


VALID_CORRECTION_TYPES = {
    "missed_check_in",
    "missed_check_out",
    "incorrect_time",
    "other",
}
VALID_EVENT_TYPES = {"check_in", "check_out"}
CORRECTION_WINDOW_HOURS = 48


def _validate_correction_window(
    db: Session,
    *,
    actor: User,
    business_date: date,
    correction_type: str,
) -> None:
    """Enforce the employee's 48-hour attendance correction submission window.

    Completed attendance days use the recorded final check-out timestamp. A
    missed-check-out complaint has no final check-out, so its window is measured
    from the business date and remains open through the following two days.
    """
    now = datetime.now(timezone.utc)
    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == actor.tenant_id,
            AttendanceSummary.user_id == actor.id,
            AttendanceSummary.business_date == business_date,
        )
        .first()
    )

    if correction_type == "missed_check_out":
        # There is no checkout timestamp to anchor this complaint. Permit it
        # through the end of the second calendar day after the attendance date.
        if now.date() > business_date + timedelta(days=2):
            raise HTTPException(
                status_code=409,
                detail="The 2-day window to report a missed check-out has expired.",
            )
        return

    if not summary or not summary.last_check_out_at:
        raise HTTPException(
            status_code=409,
            detail=(
                "Attendance must have a recorded final check-out before a correction "
                "can be submitted. For a missing check-out, select missed_check_out."
            ),
        )

    checkout_at = summary.last_check_out_at
    if checkout_at.tzinfo is None:
        checkout_at = checkout_at.replace(tzinfo=timezone.utc)
    else:
        checkout_at = checkout_at.astimezone(timezone.utc)

    if now > checkout_at + timedelta(hours=CORRECTION_WINDOW_HOURS):
        raise HTTPException(
            status_code=409,
            detail="The 48-hour window to submit an attendance correction has expired.",
        )


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _ensure_employee_account(user: User) -> None:
    if _role(user) == SUPER_ADMIN_ROLE or not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Platform accounts cannot submit or review employee attendance corrections.",
        )


def _audit(
    db: Session,
    *,
    actor: User,
    action: str,
    correction: AttendanceCorrection,
    description: str,
    reason: Optional[str] = None,
    old_values: Optional[dict] = None,
    new_values: Optional[dict] = None,
) -> None:
    db.add(
        AttendanceAuditLog(
            tenant_id=actor.tenant_id,
            actor_user_id=actor.id,
            actor_role=_role(actor),
            action=action,
            entity_type="attendance_correction",
            entity_id=str(correction.id),
            description=description,
            reason=reason,
            old_values=old_values,
            new_values=new_values,
        )
    )


def _notify_correction_submitted(
    db: Session,
    *,
    correction: AttendanceCorrection,
    employee: User,
) -> None:
    """Notify the assigned active Manager, or tenant Admins if none is available.

    Notifications are added to the caller's transaction. This helper deliberately
    does not commit or roll back so the correction, audit record and notification
    succeed or fail together.
    """
    recipients: list[User] = []

    if employee.manager_id:
        manager = (
            db.query(User)
            .filter(
                User.id == employee.manager_id,
                User.tenant_id == correction.tenant_id,
                User.role == MANAGER_ROLE,
                User.status == "active",
            )
            .first()
        )
        if manager and manager.id != employee.id:
            recipients = [manager]

    if not recipients:
        recipients = (
            db.query(User)
            .filter(
                User.tenant_id == correction.tenant_id,
                User.role == ADMIN_ROLE,
                User.status == "active",
                User.id != employee.id,
            )
            .order_by(User.id.asc())
            .all()
        )

    correction_type_label = correction.correction_type.replace("_", " ")
    for recipient in recipients:
        already_notified = (
            db.query(Notification.id)
            .filter(
                Notification.tenant_id == correction.tenant_id,
                Notification.user_id == recipient.id,
                Notification.type == "attendance_correction_submitted",
                Notification.entity_type == "attendance_correction",
                Notification.entity_id == correction.id,
            )
            .first()
        )
        if already_notified:
            continue

        db.add(
            Notification(
                user_id=recipient.id,
                tenant_id=correction.tenant_id,
                type="attendance_correction_submitted",
                title="Attendance correction requires review",
                message=(
                    f"{employee.full_name} submitted a {correction_type_label} "
                    f"request for {correction.business_date.isoformat()}."
                ),
                entity_type="attendance_correction",
                entity_id=correction.id,
                action_url="/attendance",
                extra_data={
                    "correction_id": correction.id,
                    "employee_id": employee.id,
                    "employee_name": employee.full_name,
                    "business_date": correction.business_date.isoformat(),
                    "correction_type": correction.correction_type,
                },
            )
        )


def _visible_correction_query(db: Session, actor: User):
    role = _role(actor)
    query = db.query(AttendanceCorrection).filter(
        AttendanceCorrection.tenant_id == actor.tenant_id
    )

    if role == EXECUTIVE_ROLE:
        return query.filter(AttendanceCorrection.user_id == actor.id)

    if role == MANAGER_ROLE:
        return query.filter(AttendanceCorrection.manager_id == actor.id)

    if role == ADMIN_ROLE:
        return query

    raise HTTPException(status_code=403, detail="Your role cannot access attendance corrections.")


def create_correction_request(
    db: Session,
    *,
    actor: User,
    business_date: date,
    correction_type: str,
    reason: str,
    requested_event_type: Optional[str] = None,
    requested_at: Optional[datetime] = None,
    existing_punch_event_id: Optional[int] = None,
    supporting_document_reference: Optional[str] = None,
) -> AttendanceCorrection:
    _ensure_employee_account(actor)

    if _role(actor) not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot submit attendance corrections.")

    if correction_type not in VALID_CORRECTION_TYPES:
        raise HTTPException(status_code=422, detail="Unsupported correction_type.")
    if requested_event_type is not None and requested_event_type not in VALID_EVENT_TYPES:
        raise HTTPException(status_code=422, detail="requested_event_type must be check_in or check_out.")
    if correction_type in {"missed_check_in", "missed_check_out"} and requested_event_type is None:
        requested_event_type = (
            "check_in" if correction_type == "missed_check_in" else "check_out"
        )
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A correction reason is required.")

    _validate_correction_window(
        db,
        actor=actor,
        business_date=business_date,
        correction_type=correction_type,
    )

    if requested_at is not None and requested_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="requested_at must include a timezone offset.")

    if existing_punch_event_id is not None:
        punch = (
            db.query(AttendancePunchEvent)
            .filter(
                AttendancePunchEvent.id == existing_punch_event_id,
                AttendancePunchEvent.tenant_id == actor.tenant_id,
                AttendancePunchEvent.user_id == actor.id,
                AttendancePunchEvent.business_date == business_date,
            )
            .first()
        )
        if not punch:
            raise HTTPException(
                status_code=404,
                detail="The referenced punch event was not found for this employee and date.",
            )

    employee = (
        db.query(User)
        .filter(User.id == actor.id, User.tenant_id == actor.tenant_id)
        .first()
    )
    if not employee:
        raise HTTPException(status_code=404, detail="Employee account not found.")

    correction = AttendanceCorrection(
        tenant_id=actor.tenant_id,
        user_id=actor.id,
        business_date=business_date,
        correction_type=correction_type,
        existing_punch_event_id=existing_punch_event_id,
        requested_event_type=requested_event_type,
        requested_at=requested_at,
        reason=reason.strip(),
        supporting_document_reference=supporting_document_reference,
        manager_id=employee.manager_id,
        status="pending",
    )
    db.add(correction)
    db.flush()

    _audit(
        db,
        actor=actor,
        action="attendance_correction_submitted",
        correction=correction,
        description=f"Attendance correction request submitted for {business_date.isoformat()}.",
        reason=reason.strip(),
        new_values={
            "status": "pending",
            "correction_type": correction_type,
            "requested_event_type": requested_event_type,
            "requested_at": requested_at.isoformat() if requested_at else None,
            "business_date": business_date.isoformat(),
        },
    )
    _notify_correction_submitted(db, correction=correction, employee=employee)
    db.flush()
    return correction


def list_correction_requests(
    db: Session,
    *,
    actor: User,
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> list[Dict[str, Any]]:
    _ensure_employee_account(actor)
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    query = _visible_correction_query(db, actor)
    if status:
        if status not in {"pending", "approved", "rejected", "cancelled"}:
            raise HTTPException(status_code=422, detail="Invalid correction status.")
        query = query.filter(AttendanceCorrection.status == status)

    role = _role(actor)
    if employee_id is not None:
        if role == EXECUTIVE_ROLE and employee_id != actor.id:
            raise HTTPException(status_code=403, detail="Executives can view only their own requests.")
        query = query.filter(AttendanceCorrection.user_id == employee_id)

    if start_date:
        query = query.filter(AttendanceCorrection.business_date >= start_date)
    if end_date:
        query = query.filter(AttendanceCorrection.business_date <= end_date)

    rows = (
        query.order_by(
            AttendanceCorrection.created_at.desc(),
            AttendanceCorrection.id.desc(),
        )
        .all()
    )

    employee_ids = {row.user_id for row in rows}
    employees = {}
    if employee_ids:
        for employee in (
            db.query(User)
            .filter(
                User.tenant_id == actor.tenant_id,
                User.id.in_(employee_ids),
            )
            .all()
        ):
            employees[employee.id] = employee

    result = []
    for row in rows:
        employee = employees.get(row.user_id)
        result.append(
            {
                "id": row.id,
                "employee_id": row.user_id,
                "employee_name": employee.full_name if employee else None,
                "employee_email": employee.email if employee else None,
                "business_date": row.business_date.isoformat(),
                "correction_type": row.correction_type,
                "existing_punch_event_id": row.existing_punch_event_id,
                "requested_event_type": row.requested_event_type,
                "requested_at": row.requested_at.isoformat() if row.requested_at else None,
                "reason": row.reason,
                "supporting_document_reference": row.supporting_document_reference,
                "manager_id": row.manager_id,
                "manager_decision": row.manager_decision,
                "manager_decided_at": row.manager_decided_at.isoformat() if row.manager_decided_at else None,
                "manager_reason": row.manager_reason,
                "admin_override_decision": row.admin_override_decision,
                "admin_id": row.admin_id,
                "admin_decided_at": row.admin_decided_at.isoformat() if row.admin_decided_at else None,
                "admin_reason": row.admin_reason,
                "status": row.status,
                "resulting_punch_event_id": row.resulting_punch_event_id,
                "created_at": row.created_at.isoformat() if row.created_at else None,
            }
        )
    return result


def cancel_correction_request(
    db: Session,
    *,
    actor: User,
    correction_id: int,
    reason: str,
) -> AttendanceCorrection:
    _ensure_employee_account(actor)
    correction = (
        db.query(AttendanceCorrection)
        .filter(
            AttendanceCorrection.id == correction_id,
            AttendanceCorrection.tenant_id == actor.tenant_id,
            AttendanceCorrection.user_id == actor.id,
        )
        .with_for_update()
        .first()
    )
    if not correction:
        raise HTTPException(status_code=404, detail="Correction request not found.")
    if correction.status != "pending":
        raise HTTPException(status_code=409, detail="Only pending correction requests can be cancelled.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A cancellation reason is required.")

    correction.status = "cancelled"
    _audit(
        db,
        actor=actor,
        action="attendance_correction_cancelled",
        correction=correction,
        description="Employee cancelled an attendance correction request.",
        reason=reason.strip(),
        old_values={"status": "pending"},
        new_values={"status": "cancelled"},
    )
    db.flush()
    return correction
