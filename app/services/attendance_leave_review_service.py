"""Manager approval and Admin override for employee leave requests."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_leave import AttendanceLeaveRequest, AttendanceLeaveType
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    *,
    actor: User,
    request: AttendanceLeaveRequest,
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
            entity_type="attendance_leave_request",
            entity_id=str(request.id),
            description=description,
            reason=reason,
            old_values=old_values,
            new_values=new_values,
        )
    )


def _load_request(
    db: Session,
    *,
    actor: User,
    leave_request_id: int,
) -> AttendanceLeaveRequest:
    request = (
        db.query(AttendanceLeaveRequest)
        .filter(
            AttendanceLeaveRequest.id == leave_request_id,
            AttendanceLeaveRequest.tenant_id == actor.tenant_id,
        )
        .with_for_update()
        .first()
    )
    if not request:
        raise HTTPException(status_code=404, detail="Leave request not found.")
    return request


def _set_approved_leave_summaries(
    db: Session,
    *,
    request: AttendanceLeaveRequest,
) -> None:
    leave_type = (
        db.query(AttendanceLeaveType)
        .filter(
            AttendanceLeaveType.id == request.leave_type_id,
            AttendanceLeaveType.tenant_id == request.tenant_id,
        )
        .first()
    )
    if not leave_type:
        raise HTTPException(status_code=404, detail="Leave type not found.")

    # Do not overwrite a day already represented by a holiday or week-off.
    # Existing punch-derived metrics are retained for audit/review purposes.
    for day_number in range((request.end_date - request.start_date).days + 1):
        from datetime import timedelta
        business_day = request.start_date + timedelta(days=day_number)

        summary = (
            db.query(AttendanceSummary)
            .filter(
                AttendanceSummary.tenant_id == request.tenant_id,
                AttendanceSummary.user_id == request.user_id,
                AttendanceSummary.business_date == business_day,
            )
            .with_for_update()
            .first()
        )
        if summary is None:
            summary = AttendanceSummary(
                tenant_id=request.tenant_id,
                user_id=request.user_id,
                business_date=business_day,
                status="on_leave",
                scheduled_working_minutes=0,
                worked_minutes=0,
                break_minutes=0,
                late_minutes=0,
                overtime_minutes=0,
                is_late=False,
                is_half_day=False,
                missing_check_out=False,
                calculation_version=1,
                review_required=False,
                calculation_details={
                    "source": "approved_leave_request",
                    "leave_request_id": request.id,
                    "leave_type_id": leave_type.id,
                    "leave_type_code": leave_type.code,
                    "is_paid": leave_type.is_paid,
                    "total_requested_days": str(request.total_days),
                },
            )
            db.add(summary)
        elif summary.status not in {"holiday", "week_off"}:
            summary.status = "on_leave"
            summary.review_required = True if summary.worked_minutes > 0 else summary.review_required
            summary.review_reason = (
                "Approved leave overlaps recorded attendance; manager review required."
                if summary.worked_minutes > 0
                else summary.review_reason
            )
            details = summary.calculation_details if isinstance(summary.calculation_details, dict) else {}
            details.update({
                "source": "approved_leave_request",
                "leave_request_id": request.id,
                "leave_type_id": leave_type.id,
                "leave_type_code": leave_type.code,
                "is_paid": leave_type.is_paid,
                "total_requested_days": str(request.total_days),
            })
            summary.calculation_details = details

    db.flush()


def review_leave_as_manager(
    db: Session,
    *,
    actor: User,
    leave_request_id: int,
    decision: str,
    reason: str,
) -> AttendanceLeaveRequest:
    if _role(actor) != MANAGER_ROLE:
        raise HTTPException(status_code=403, detail="Only Managers can review leave requests.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant Manager account is required.")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="decision must be approved or rejected.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A review reason is required.")

    request = _load_request(db, actor=actor, leave_request_id=leave_request_id)
    if request.manager_id != actor.id:
        raise HTTPException(status_code=403, detail="Managers can review only directly assigned employees' leave requests.")
    if request.status != "pending" or request.manager_decision is not None:
        raise HTTPException(status_code=409, detail="This leave request has already been reviewed.")

    old_status = request.status
    request.manager_decision = decision
    request.manager_decided_at = _now()
    request.manager_reason = reason.strip()
    request.status = "approved" if decision == "approved" else "rejected"

    if decision == "approved":
        _set_approved_leave_summaries(db, request=request)

    _audit(
        db,
        actor=actor,
        request=request,
        action=f"attendance_leave_manager_{decision}",
        description=f"Manager {decision} leave request.",
        reason=reason.strip(),
        old_values={"status": old_status, "manager_decision": None},
        new_values={"status": request.status, "manager_decision": decision},
    )
    db.flush()
    return request


def decide_leave_as_admin(
    db: Session,
    *,
    actor: User,
    leave_request_id: int,
    decision: str,
    reason: str,
) -> AttendanceLeaveRequest:
    if _role(actor) != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only tenant Admins can approve or override leave requests.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant Admin account is required.")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="decision must be approved or rejected.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="An Admin decision reason is required.")

    request = _load_request(db, actor=actor, leave_request_id=leave_request_id)
    if request.status == "cancelled":
        raise HTTPException(status_code=409, detail="Cancelled leave requests cannot be approved or overridden.")
    if decision == "rejected" and request.status == "approved":
        raise HTTPException(
            status_code=409,
            detail="An approved leave request requires a separate audited reversal workflow before rejection.",
        )

    old_values = {
        "status": request.status,
        "manager_decision": request.manager_decision,
        "admin_decision": request.admin_decision,
    }
    request.admin_id = actor.id
    request.admin_decision = decision
    request.admin_decided_at = _now()
    request.admin_reason = reason.strip()
    request.status = decision

    if decision == "approved":
        _set_approved_leave_summaries(db, request=request)

    _audit(
        db,
        actor=actor,
        request=request,
        action=f"attendance_leave_admin_{decision}",
        description=f"Admin {decision} leave request.",
        reason=reason.strip(),
        old_values=old_values,
        new_values={
            "status": request.status,
            "admin_decision": decision,
            "admin_id": actor.id,
        },
    )
    db.flush()
    return request
