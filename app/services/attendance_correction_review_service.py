"""Manager review and audited Admin override for attendance corrections."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_correction import AttendanceCorrection
from app.models.attendance_punch import AttendancePunchEvent
from app.models.notification import Notification
from app.models.attendance_shift import AttendanceShiftAssignment
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User
from app.services.attendance_summary_service import recalculate_attendance_summary


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    *,
    actor: User,
    correction: AttendanceCorrection,
    action: str,
    description: str,
    reason: str,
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


def _load_correction(db: Session, actor: User, correction_id: int) -> AttendanceCorrection:
    correction = (
        db.query(AttendanceCorrection)
        .filter(
            AttendanceCorrection.id == correction_id,
            AttendanceCorrection.tenant_id == actor.tenant_id,
        )
        .with_for_update()
        .first()
    )
    if not correction:
        raise HTTPException(status_code=404, detail="Attendance correction request not found.")
    return correction


def _create_compensating_punch(
    db: Session,
    *,
    actor: User,
    correction: AttendanceCorrection,
) -> AttendancePunchEvent:
    if correction.resulting_punch_event_id:
        existing = (
            db.query(AttendancePunchEvent)
            .filter(
                AttendancePunchEvent.id == correction.resulting_punch_event_id,
                AttendancePunchEvent.tenant_id == actor.tenant_id,
            )
            .first()
        )
        if existing:
            return existing
        raise HTTPException(
            status_code=409,
            detail="Correction references a resulting punch that could not be found.",
        )

    if correction.requested_at is None or correction.requested_event_type is None:
        raise HTTPException(
            status_code=422,
            detail="An approved correction must contain requested_at and requested_event_type.",
        )
    if correction.requested_at.tzinfo is None:
        raise HTTPException(
            status_code=422,
            detail="The requested correction time must include a timezone offset.",
        )

    shift_assignment = (
        db.query(AttendanceShiftAssignment)
        .filter(
            AttendanceShiftAssignment.tenant_id == actor.tenant_id,
            AttendanceShiftAssignment.user_id == correction.user_id,
            AttendanceShiftAssignment.is_active.is_(True),
            AttendanceShiftAssignment.effective_from <= correction.business_date,
            (
                AttendanceShiftAssignment.effective_to.is_(None)
                | (AttendanceShiftAssignment.effective_to >= correction.business_date)
            ),
        )
        .order_by(AttendanceShiftAssignment.effective_from.desc())
        .first()
    )

    # A correction is a new, auditable compensating event. The original
    # punch event is never updated or deleted.
    punch = AttendancePunchEvent(
        tenant_id=actor.tenant_id,
        user_id=correction.user_id,
        shift_assignment_id=shift_assignment.id if shift_assignment else None,
        event_type=correction.requested_event_type,
        business_date=correction.business_date,
        auth_source="manual",
        credential_reference=None,
        device_reference=None,
        user_verified=False,
        latitude=None,
        longitude=None,
        gps_accuracy_m=None,
        location_address=None,
        location_name=None,
        location_captured_at=None,
        client_captured_at=correction.requested_at,
        server_received_at=_utcnow(),
        request_id=f"correction-{correction.id}-{secrets.token_urlsafe(18)}",
        external_event_reference=None,
        review_status="approved",
        review_reason="Approved attendance correction",
        integrity_flags=["approved_correction"],
        recorded_by=actor.id,
        manual_entry_reason=correction.reason,
        ip_address=None,
        user_agent=None,
        metadata_json={
            "source": "attendance_correction",
            "correction_id": correction.id,
            "approved_by_user_id": actor.id,
            "approved_by_role": _role(actor),
        },
    )
    db.add(punch)
    db.flush()
    correction.resulting_punch_event_id = punch.id
    return punch




def _recalculate_affected_summary(
    db: Session,
    *,
    correction: AttendanceCorrection,
    attendance_status: str,
    actor: User,
) -> None:
    """Recalculate the day, then apply the reviewer's explicit classification.

    Approval requires a deliberate Present or Half Day choice. The chosen
    classification takes precedence over automatic shift thresholds.
    """
    recalculate_attendance_summary(
        db,
        tenant_id=correction.tenant_id,
        user_id=correction.user_id,
        business_date=correction.business_date,
        flush=True,
    )

    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == correction.tenant_id,
            AttendanceSummary.user_id == correction.user_id,
            AttendanceSummary.business_date == correction.business_date,
        )
        .with_for_update()
        .first()
    )
    if not summary:
        raise HTTPException(
            status_code=409,
            detail="Attendance summary could not be found after the approved correction.",
        )

    summary.status = attendance_status
    summary.is_half_day = attendance_status == "half_day"
    summary.review_required = False
    summary.review_reason = None
    details = dict(summary.calculation_details or {})
    details["approved_correction"] = {
        "correction_id": correction.id,
        "approved_by_user_id": actor.id,
        "approved_by_role": _role(actor),
        "approval_status": "approved",
        "classification_override": attendance_status,
    }
    summary.calculation_details = details
    db.flush()

def _notify_employee_of_decision(
    db: Session,
    *,
    actor: User,
    correction: AttendanceCorrection,
    decision: str,
    reviewer_kind: str,
    reason: str,
    attendance_status: Optional[str] = None,
) -> None:
    """Notify the employee of a Manager or Admin correction decision.

    The notification is part of the caller's transaction. A distinct type for
    each review level allows an Admin override to generate its own notification
    after a Manager decision without duplicating either event.
    """
    employee = (
        db.query(User)
        .filter(
            User.id == correction.user_id,
            User.tenant_id == correction.tenant_id,
            User.status == "active",
        )
        .first()
    )
    if not employee:
        return

    notification_type = f"attendance_correction_{reviewer_kind}_{decision}"
    already_notified = (
        db.query(Notification.id)
        .filter(
            Notification.tenant_id == correction.tenant_id,
            Notification.user_id == employee.id,
            Notification.type == notification_type,
            Notification.entity_type == "attendance_correction",
            Notification.entity_id == correction.id,
        )
        .first()
    )
    if already_notified:
        return

    reviewer_label = "Manager" if reviewer_kind == "manager" else "Admin"
    decision_label = decision.title()
    db.add(
        Notification(
            user_id=employee.id,
            tenant_id=correction.tenant_id,
            type=notification_type,
            title=f"Attendance correction {decision_label.lower()}",
            message=(
                f"Your attendance correction request for "
                f"{correction.business_date.isoformat()} was {decision_label.lower()} "
                f"by a {reviewer_label}. Reason: {reason.strip()}"
            ),
            entity_type="attendance_correction",
            entity_id=correction.id,
            action_url="/attendance/reviews",
            extra_data={
                "correction_id": correction.id,
                "business_date": correction.business_date.isoformat(),
                "decision": decision,
                "reviewer_kind": reviewer_kind,
                "reviewed_by_user_id": actor.id,
                "reviewed_by_role": _role(actor),
                "decision_reason": reason.strip(),
                "attendance_status": (
                    attendance_status if decision == "approved" else None
                ),
            },
        )
    )


def review_correction_as_manager(
    db: Session,
    *,
    actor: User,
    correction_id: int,
    decision: str,
    reason: str,
    attendance_status: Optional[str] = None,
) -> AttendanceCorrection:
    if _role(actor) != MANAGER_ROLE:
        raise HTTPException(status_code=403, detail="Only Managers can perform first-level correction review.")
    if not actor.tenant_id or _role(actor) == SUPER_ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Platform accounts cannot review employee corrections.")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="decision must be approved or rejected.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A review reason is required.")
    if decision == "approved" and attendance_status not in {"present", "half_day"}:
        raise HTTPException(status_code=422, detail="Approval requires attendance_status 'present' or 'half_day'.")
    if decision == "rejected" and attendance_status is not None:
        raise HTTPException(status_code=422, detail="Do not provide attendance_status when rejecting a correction.")

    correction = _load_correction(db, actor, correction_id)
    if correction.manager_id != actor.id:
        raise HTTPException(
            status_code=403,
            detail="Managers can review only requests assigned to them.",
        )
    if correction.status != "pending" or correction.manager_decision is not None:
        raise HTTPException(status_code=409, detail="This correction has already been reviewed.")

    old_status = correction.status
    correction.manager_decision = decision
    correction.manager_decided_at = _utcnow()
    correction.manager_reason = reason.strip()
    correction.status = decision

    resulting_punch_id = None
    if decision == "approved":
        punch = _create_compensating_punch(db, actor=actor, correction=correction)
        resulting_punch_id = punch.id
        _recalculate_affected_summary(db, correction=correction, attendance_status=attendance_status, actor=actor)

    _audit(
        db,
        actor=actor,
        correction=correction,
        action=f"attendance_correction_manager_{decision}",
        description=f"Manager {decision} attendance correction request.",
        reason=reason.strip(),
        old_values={"status": old_status, "manager_decision": None},
        new_values={
            "status": correction.status,
            "manager_decision": decision,
            "resulting_punch_event_id": resulting_punch_id,
            "attendance_status": attendance_status if decision == "approved" else None,
        },
    )
    _notify_employee_of_decision(
        db,
        actor=actor,
        correction=correction,
        decision=decision,
        reviewer_kind="manager",
        reason=reason.strip(),
        attendance_status=attendance_status,
    )
    db.flush()
    return correction


def override_correction_as_admin(
    db: Session,
    *,
    actor: User,
    correction_id: int,
    decision: str,
    reason: str,
    attendance_status: Optional[str] = None,
) -> AttendanceCorrection:
    if _role(actor) != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only tenant Admins can override correction decisions.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant Admin account is required.")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="decision must be approved or rejected.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="An Admin override reason is required.")
    if decision == "approved" and attendance_status not in {"present", "half_day"}:
        raise HTTPException(status_code=422, detail="Approval requires attendance_status 'present' or 'half_day'.")
    if decision == "rejected" and attendance_status is not None:
        raise HTTPException(status_code=422, detail="Do not provide attendance_status when rejecting a correction.")

    correction = _load_correction(db, actor, correction_id)
    if correction.status == "cancelled":
        raise HTTPException(status_code=409, detail="Cancelled correction requests cannot be overridden.")

    # An Admin override is a single, final escalation decision. Keeping it
    # immutable prevents repeated API calls from rewriting the final outcome
    # or creating confusing duplicate audit entries.
    if correction.admin_override_decision is not None or correction.admin_id is not None:
        raise HTTPException(
            status_code=409,
            detail="An Admin override has already been recorded for this correction.",
        )

    if decision == "rejected" and correction.resulting_punch_event_id is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "This correction already created an approved punch event. "
                "Rejecting it requires a separate audited punch-reversal workflow."
            ),
        )

    old_values = {
        "status": correction.status,
        "manager_decision": correction.manager_decision,
        "admin_override_decision": correction.admin_override_decision,
    }

    correction.admin_override_decision = decision
    correction.admin_id = actor.id
    correction.admin_decided_at = _utcnow()
    correction.admin_reason = reason.strip()
    correction.status = decision

    resulting_punch_id = None
    if decision == "approved":
        punch = _create_compensating_punch(db, actor=actor, correction=correction)
        resulting_punch_id = punch.id
        _recalculate_affected_summary(db, correction=correction, attendance_status=attendance_status, actor=actor)

    _audit(
        db,
        actor=actor,
        correction=correction,
        action=f"attendance_correction_admin_override_{decision}",
        description=f"Admin {decision} attendance correction and overrode the prior workflow state.",
        reason=reason.strip(),
        old_values=old_values,
        new_values={
            "status": correction.status,
            "admin_override_decision": decision,
            "admin_id": actor.id,
            "resulting_punch_event_id": resulting_punch_id,
            "attendance_status": attendance_status if decision == "approved" else None,
        },
    )
    _notify_employee_of_decision(
        db,
        actor=actor,
        correction=correction,
        decision=decision,
        reviewer_kind="admin",
        reason=reason.strip(),
        attendance_status=attendance_status,
    )
    db.flush()
    return correction
