"""Attendance leave types and employee leave-request operations."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_holiday import AttendanceHoliday
from app.models.attendance_leave import AttendanceLeaveRequest, AttendanceLeaveType
from app.models.tenant import Tenant
from app.models.user import User


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _ensure_tenant_employee(actor: User) -> None:
    if _role(actor) == SUPER_ADMIN_ROLE or not actor.tenant_id:
        raise HTTPException(status_code=403, detail="Platform accounts cannot access employee leave records.")


def _tenant_weekly_off_days(db: Session, tenant_id: int) -> set[int]:
    """Return configured Python weekday numbers (Monday=0 ... Sunday=6).

    Configuration is stored in tenants.settings under:
      attendance_calendar.weekly_off_days

    Existing tenants without this setting default to Sunday only.
    """
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    settings = tenant.settings if tenant and isinstance(tenant.settings, dict) else {}
    attendance_calendar = settings.get("attendance_calendar", {})
    configured = (
        attendance_calendar.get("weekly_off_days")
        if isinstance(attendance_calendar, dict)
        else None
    )
    if configured is None:
        return {6}
    if not isinstance(configured, list) or any(
        not isinstance(day, int) or isinstance(day, bool) or day < 0 or day > 6
        for day in configured
    ):
        raise HTTPException(
            status_code=500,
            detail="Tenant attendance_calendar.weekly_off_days configuration is invalid.",
        )
    return set(configured)


def calculate_leave_working_days(
    db: Session,
    *,
    tenant_id: int,
    start_date: date,
    end_date: date,
) -> Decimal:
    """Count chargeable leave days excluding tenant weekly offs and published holidays."""
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    weekly_off_days = _tenant_weekly_off_days(db, tenant_id)
    holidays = {
        row.holiday_date
        for row in db.query(AttendanceHoliday.holiday_date)
        .filter(
            AttendanceHoliday.tenant_id == tenant_id,
            AttendanceHoliday.status == "published",
            AttendanceHoliday.scope == "tenant",
            AttendanceHoliday.holiday_date >= start_date,
            AttendanceHoliday.holiday_date <= end_date,
        )
        .all()
    }

    chargeable_days = 0
    current = start_date
    while current <= end_date:
        if current.weekday() not in weekly_off_days and current not in holidays:
            chargeable_days += 1
        current += timedelta(days=1)
    return Decimal(chargeable_days)


def _audit(
    db: Session,
    *,
    actor: User,
    action: str,
    entity_id: int,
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
            entity_type="attendance_leave_request",
            entity_id=str(entity_id),
            description=description,
            reason=reason,
            old_values=old_values,
            new_values=new_values,
        )
    )


def create_leave_type(
    db: Session,
    *,
    actor: User,
    name: str,
    code: str,
    description: Optional[str] = None,
    annual_quota: Optional[Decimal] = None,
    is_paid: bool = True,
    requires_approval: bool = True,
    requires_document: bool = False,
    max_consecutive_days: Optional[int] = None,
    allow_carry_forward: bool = False,
) -> AttendanceLeaveType:
    _ensure_tenant_employee(actor)
    if _role(actor) != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only tenant Admins can create leave types.")

    normalized_name = name.strip()
    normalized_code = code.strip().upper()
    if not normalized_name or not normalized_code:
        raise HTTPException(status_code=422, detail="Leave type name and code are required.")
    if annual_quota is not None and annual_quota < 0:
        raise HTTPException(status_code=422, detail="annual_quota cannot be negative.")
    if max_consecutive_days is not None and max_consecutive_days <= 0:
        raise HTTPException(status_code=422, detail="max_consecutive_days must be positive.")

    existing = (
        db.query(AttendanceLeaveType)
        .filter(
            AttendanceLeaveType.tenant_id == actor.tenant_id,
            AttendanceLeaveType.code == normalized_code,
        )
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="A leave type with this code already exists.")

    leave_type = AttendanceLeaveType(
        tenant_id=actor.tenant_id,
        name=normalized_name,
        code=normalized_code,
        description=description.strip() if description else None,
        annual_quota=annual_quota,
        is_paid=is_paid,
        requires_approval=requires_approval,
        requires_document=requires_document,
        max_consecutive_days=max_consecutive_days,
        allow_carry_forward=allow_carry_forward,
        is_active=True,
        created_by=actor.id,
    )
    db.add(leave_type)
    db.flush()
    return leave_type


def list_leave_types(
    db: Session,
    *,
    actor: User,
    include_inactive: bool = False,
) -> list[Dict[str, Any]]:
    _ensure_tenant_employee(actor)
    query = db.query(AttendanceLeaveType).filter(
        AttendanceLeaveType.tenant_id == actor.tenant_id
    )
    if not include_inactive:
        query = query.filter(AttendanceLeaveType.is_active.is_(True))

    rows = query.order_by(AttendanceLeaveType.name.asc()).all()
    return [
        {
            "id": item.id,
            "name": item.name,
            "code": item.code,
            "description": item.description,
            "annual_quota": float(item.annual_quota) if item.annual_quota is not None else None,
            "is_paid": item.is_paid,
            "requires_approval": item.requires_approval,
            "requires_document": item.requires_document,
            "max_consecutive_days": item.max_consecutive_days,
            "allow_carry_forward": item.allow_carry_forward,
            "is_active": item.is_active,
        }
        for item in rows
    ]


def create_leave_request(
    db: Session,
    *,
    actor: User,
    leave_type_id: int,
    start_date: date,
    end_date: date,
    total_days: Decimal,
    reason: str,
    supporting_document_reference: Optional[str] = None,
) -> AttendanceLeaveRequest:
    _ensure_tenant_employee(actor)
    if _role(actor) not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot submit leave requests.")
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")
    # The server calculates chargeable leave days from the tenant's configured
    # weekly offs and published tenant-wide holidays. The client-supplied
    # total_days is retained in the request schema for compatibility only.
    calculated_total_days = calculate_leave_working_days(
        db,
        tenant_id=actor.tenant_id,
        start_date=start_date,
        end_date=end_date,
    )
    if calculated_total_days <= 0:
        raise HTTPException(
            status_code=422,
            detail="The selected date range contains no working days after weekly offs and published holidays.",
        )
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A leave reason is required.")

    leave_type = (
        db.query(AttendanceLeaveType)
        .filter(
            AttendanceLeaveType.id == leave_type_id,
            AttendanceLeaveType.tenant_id == actor.tenant_id,
            AttendanceLeaveType.is_active.is_(True),
        )
        .first()
    )
    if not leave_type:
        raise HTTPException(status_code=404, detail="Active leave type not found.")

    if leave_type.requires_document and not supporting_document_reference:
        raise HTTPException(status_code=422, detail="This leave type requires a supporting document.")

    if leave_type.max_consecutive_days and (end_date - start_date).days + 1 > leave_type.max_consecutive_days:
        raise HTTPException(status_code=422, detail="The selected leave duration exceeds this leave type's maximum.")

    overlapping = (
        db.query(AttendanceLeaveRequest)
        .filter(
            AttendanceLeaveRequest.tenant_id == actor.tenant_id,
            AttendanceLeaveRequest.user_id == actor.id,
            AttendanceLeaveRequest.status.in_(["pending", "manager_approved", "approved"]),
            AttendanceLeaveRequest.start_date <= end_date,
            AttendanceLeaveRequest.end_date >= start_date,
        )
        .first()
    )
    if overlapping:
        raise HTTPException(status_code=409, detail="An active leave request already overlaps these dates.")

    employee = (
        db.query(User)
        .filter(User.id == actor.id, User.tenant_id == actor.tenant_id)
        .first()
    )
    if not employee:
        raise HTTPException(status_code=404, detail="Employee account not found.")

    initial_status = "approved" if not leave_type.requires_approval else "pending"
    leave_request = AttendanceLeaveRequest(
        tenant_id=actor.tenant_id,
        user_id=actor.id,
        leave_type_id=leave_type.id,
        start_date=start_date,
        end_date=end_date,
        total_days=calculated_total_days,
        reason=reason.strip(),
        supporting_document_reference=supporting_document_reference,
        manager_id=employee.manager_id,
        status=initial_status,
    )
    db.add(leave_request)
    db.flush()

    _audit(
        db,
        actor=actor,
        action="attendance_leave_submitted",
        entity_id=leave_request.id,
        description=f"Leave request submitted for {start_date.isoformat()} to {end_date.isoformat()}.",
        reason=reason.strip(),
        new_values={
            "status": initial_status,
            "leave_type_id": leave_type.id,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "total_days": str(calculated_total_days),
            "weekly_off_days": sorted(_tenant_weekly_off_days(db, actor.tenant_id)),
            "holiday_exclusions_applied": True,
        },
    )
    return leave_request


def list_leave_requests(
    db: Session,
    *,
    actor: User,
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> list[Dict[str, Any]]:
    _ensure_tenant_employee(actor)
    if _role(actor) not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot view leave requests.")
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")
    if status and status not in {"pending", "manager_approved", "approved", "rejected", "cancelled"}:
        raise HTTPException(status_code=422, detail="Invalid leave request status.")

    query = (
        db.query(AttendanceLeaveRequest, AttendanceLeaveType, User)
        .join(AttendanceLeaveType, AttendanceLeaveType.id == AttendanceLeaveRequest.leave_type_id)
        .join(User, User.id == AttendanceLeaveRequest.user_id)
        .filter(
            AttendanceLeaveRequest.tenant_id == actor.tenant_id,
            AttendanceLeaveType.tenant_id == actor.tenant_id,
            User.tenant_id == actor.tenant_id,
        )
    )

    role = _role(actor)
    if role == EXECUTIVE_ROLE:
        query = query.filter(AttendanceLeaveRequest.user_id == actor.id)
        if employee_id is not None and employee_id != actor.id:
            raise HTTPException(status_code=403, detail="Executives can view only their own leave requests.")
    elif role == MANAGER_ROLE:
        query = query.filter(
            (AttendanceLeaveRequest.user_id == actor.id)
            | (AttendanceLeaveRequest.manager_id == actor.id)
        )
        if employee_id is not None:
            if employee_id != actor.id:
                target = (
                    db.query(User)
                    .filter(
                        User.id == employee_id,
                        User.tenant_id == actor.tenant_id,
                        User.manager_id == actor.id,
                    )
                    .first()
                )
                if not target:
                    raise HTTPException(status_code=403, detail="Managers can view only their own and directly assigned employees' requests.")
            query = query.filter(AttendanceLeaveRequest.user_id == employee_id)
    elif employee_id is not None:
        query = query.filter(AttendanceLeaveRequest.user_id == employee_id)

    if status:
        query = query.filter(AttendanceLeaveRequest.status == status)
    if start_date:
        query = query.filter(AttendanceLeaveRequest.end_date >= start_date)
    if end_date:
        query = query.filter(AttendanceLeaveRequest.start_date <= end_date)

    rows = query.order_by(AttendanceLeaveRequest.created_at.desc()).all()
    return [
        {
            "id": request.id,
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "employee_email": employee.email,
            "leave_type_id": leave_type.id,
            "leave_type_name": leave_type.name,
            "start_date": request.start_date.isoformat(),
            "end_date": request.end_date.isoformat(),
            "total_days": float(request.total_days),
            "reason": request.reason,
            "supporting_document_reference": request.supporting_document_reference,
            "manager_id": request.manager_id,
            "manager_decision": request.manager_decision,
            "manager_decided_at": request.manager_decided_at.isoformat() if request.manager_decided_at else None,
            "manager_reason": request.manager_reason,
            "admin_id": request.admin_id,
            "admin_decision": request.admin_decision,
            "admin_decided_at": request.admin_decided_at.isoformat() if request.admin_decided_at else None,
            "admin_reason": request.admin_reason,
            "status": request.status,
            "created_at": request.created_at.isoformat() if request.created_at else None,
        }
        for request, leave_type, employee in rows
    ]


def cancel_leave_request(
    db: Session,
    *,
    actor: User,
    leave_request_id: int,
    reason: str,
) -> AttendanceLeaveRequest:
    _ensure_tenant_employee(actor)
    leave_request = (
        db.query(AttendanceLeaveRequest)
        .filter(
            AttendanceLeaveRequest.id == leave_request_id,
            AttendanceLeaveRequest.tenant_id == actor.tenant_id,
            AttendanceLeaveRequest.user_id == actor.id,
        )
        .with_for_update()
        .first()
    )
    if not leave_request:
        raise HTTPException(status_code=404, detail="Leave request not found.")
    if leave_request.status not in {"pending", "manager_approved"}:
        raise HTTPException(status_code=409, detail="Only leave requests awaiting final approval can be cancelled.")
    if not reason or not reason.strip():
        raise HTTPException(status_code=422, detail="A cancellation reason is required.")

    old_status = leave_request.status
    leave_request.status = "cancelled"
    _audit(
        db,
        actor=actor,
        action="attendance_leave_cancelled",
        entity_id=leave_request.id,
        description="Employee cancelled a leave request.",
        reason=reason.strip(),
        old_values={"status": old_status},
        new_values={"status": "cancelled"},
    )
    db.flush()
    return leave_request
