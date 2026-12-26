"""Read and manage tenant-scoped attendance shift assignments."""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.models.attendance_shift import AttendanceShiftAssignment, AttendanceShiftTemplate
from app.models.user import User


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _assert_supported_tenant_user(actor: User) -> None:
    if _role(actor) == SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Super Admin platform accounts do not have employee shift assignments.",
        )


def list_shift_assignments(
    db: Session,
    *,
    actor: User,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
    include_inactive: bool = False,
) -> list[Dict[str, Any]]:
    _assert_supported_tenant_user(actor)

    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    role = _role(actor)
    if role not in {ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot view attendance shift assignments.")

    query = (
        db.query(AttendanceShiftAssignment, AttendanceShiftTemplate, User)
        .join(
            AttendanceShiftTemplate,
            AttendanceShiftTemplate.id == AttendanceShiftAssignment.shift_template_id,
        )
        .join(User, User.id == AttendanceShiftAssignment.user_id)
        .filter(
            AttendanceShiftAssignment.tenant_id == actor.tenant_id,
            AttendanceShiftTemplate.tenant_id == actor.tenant_id,
            User.tenant_id == actor.tenant_id,
        )
    )

    if not include_inactive:
        query = query.filter(AttendanceShiftAssignment.is_active.is_(True))

    if start_date:
        query = query.filter(
            AttendanceShiftAssignment.effective_to.is_(None)
            | (AttendanceShiftAssignment.effective_to >= start_date)
        )
    if end_date:
        query = query.filter(AttendanceShiftAssignment.effective_from <= end_date)

    if role == EXECUTIVE_ROLE:
        query = query.filter(AttendanceShiftAssignment.user_id == actor.id)
        if employee_id is not None and employee_id != actor.id:
            raise HTTPException(status_code=403, detail="Executives can view only their own shift assignments.")
    elif role == MANAGER_ROLE:
        # Managers see their own assignments and those of directly assigned employees.
        query = query.filter(
            (AttendanceShiftAssignment.user_id == actor.id)
            | (User.manager_id == actor.id)
        )
        if employee_id is not None:
            if employee_id != actor.id:
                target = (
                    db.query(User)
                    .filter(
                        User.id == employee_id,
                        User.tenant_id == actor.tenant_id,
                    )
                    .first()
                )
                if not target or target.manager_id != actor.id:
                    raise HTTPException(
                        status_code=403,
                        detail="Managers can view only their own assignments and directly assigned employees.",
                    )
            query = query.filter(AttendanceShiftAssignment.user_id == employee_id)
    elif employee_id is not None:
        query = query.filter(AttendanceShiftAssignment.user_id == employee_id)

    if department:
        query = query.filter(User.department == department)

    rows = (
        query.order_by(
            AttendanceShiftAssignment.effective_from.desc(),
            User.full_name.asc(),
            AttendanceShiftAssignment.id.desc(),
        )
        .all()
    )

    return [
        {
            "id": assignment.id,
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "employee_email": employee.email,
            "department": employee.department,
            "shift_template_id": template.id,
            "shift_name": template.name,
            "shift_version": template.version,
            "start_time": template.start_time.isoformat(),
            "end_time": template.end_time.isoformat(),
            "crosses_midnight": template.crosses_midnight,
            "effective_from": assignment.effective_from.isoformat(),
            "effective_to": (
                assignment.effective_to.isoformat()
                if assignment.effective_to else None
            ),
            "is_active": assignment.is_active,
            "assigned_by": assignment.assigned_by,
            "notes": assignment.notes,
        }
        for assignment, template, employee in rows
    ]
