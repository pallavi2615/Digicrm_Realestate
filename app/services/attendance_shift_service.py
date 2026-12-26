"""Tenant-safe attendance shift template and assignment operations."""

from __future__ import annotations

from datetime import date, time
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE
from app.models.attendance_shift import (
    AttendanceShiftAssignment,
    AttendanceShiftTemplate,
)
from app.models.user import User


def _role(user: User) -> str:
    return (user.role or "").strip().lower()


def _require_shift_management_role(user: User) -> None:
    if _role(user) not in {ADMIN_ROLE, MANAGER_ROLE}:
        raise HTTPException(
            status_code=403,
            detail="Only Admins and Managers can manage attendance shifts.",
        )


def _can_manage_employee(db: Session, actor: User, employee_id: int) -> User:
    employee = (
        db.query(User)
        .filter(
            User.id == employee_id,
            User.tenant_id == actor.tenant_id,
            User.status == "active",
        )
        .first()
    )
    if not employee:
        raise HTTPException(status_code=404, detail="Active employee not found in this tenant.")

    if _role(actor) == MANAGER_ROLE and employee.id != actor.id:
        if employee.manager_id != actor.id:
            raise HTTPException(
                status_code=403,
                detail="Managers can assign shifts only to themselves or directly assigned employees.",
            )
    return employee


def create_shift_template(
    db: Session,
    *,
    actor: User,
    name: str,
    start_time: time,
    end_time: time,
    crosses_midnight: bool = False,
    description: Optional[str] = None,
    grace_period_minutes: int = 0,
    minimum_working_minutes: int = 0,
    half_day_working_minutes: int = 0,
    break_rules: Optional[list] = None,
) -> AttendanceShiftTemplate:
    _require_shift_management_role(actor)

    normalized_name = name.strip()
    if not normalized_name:
        raise HTTPException(status_code=422, detail="Shift name is required.")
    if grace_period_minutes < 0 or minimum_working_minutes < 0 or half_day_working_minutes < 0:
        raise HTTPException(
            status_code=422,
            detail="Grace, full-day and half-day working minutes cannot be negative.",
        )
    if half_day_working_minutes > 0 and minimum_working_minutes <= 0:
        raise HTTPException(
            status_code=422,
            detail="Configure the full-day working-minute requirement before setting a half-day threshold.",
        )
    if half_day_working_minutes > minimum_working_minutes:
        raise HTTPException(
            status_code=422,
            detail="The half-day threshold cannot exceed the full-day working-minute requirement.",
        )
    if start_time == end_time and not crosses_midnight:
        raise HTTPException(status_code=422, detail="A same-time shift must be explicitly configured as crossing midnight.")
    if crosses_midnight and end_time >= start_time:
        raise HTTPException(status_code=422, detail="For an overnight shift, end_time must be earlier than start_time.")
    if not crosses_midnight and end_time <= start_time:
        raise HTTPException(status_code=422, detail="Shift end_time must be later than start_time.")

    rules = break_rules or []
    if not isinstance(rules, list):
        raise HTTPException(status_code=422, detail="break_rules must be a list.")

    for index, rule in enumerate(rules):
        if not isinstance(rule, dict):
            raise HTTPException(status_code=422, detail=f"Break rule {index + 1} must be an object.")
        duration = rule.get("duration_minutes")
        if not isinstance(duration, int) or isinstance(duration, bool) or duration <= 0:
            raise HTTPException(status_code=422, detail=f"Break rule {index + 1} requires a positive duration_minutes value.")
        if not isinstance(rule.get("name"), str) or not rule["name"].strip():
            raise HTTPException(status_code=422, detail=f"Break rule {index + 1} requires a name.")

    latest = (
        db.query(AttendanceShiftTemplate)
        .filter(
            AttendanceShiftTemplate.tenant_id == actor.tenant_id,
            AttendanceShiftTemplate.name == normalized_name,
        )
        .order_by(AttendanceShiftTemplate.version.desc())
        .first()
    )
    version = (latest.version + 1) if latest else 1

    template = AttendanceShiftTemplate(
        tenant_id=actor.tenant_id,
        name=normalized_name,
        description=description.strip() if description else None,
        version=version,
        start_time=start_time,
        end_time=end_time,
        crosses_midnight=crosses_midnight,
        grace_period_minutes=grace_period_minutes,
        minimum_working_minutes=minimum_working_minutes,
        half_day_working_minutes=half_day_working_minutes,
        break_rules=rules,
        is_active=True,
        created_by=actor.id,
    )
    db.add(template)
    db.flush()
    return template


def assign_shift(
    db: Session,
    *,
    actor: User,
    employee_id: int,
    shift_template_id: int,
    effective_from: date,
    effective_to: Optional[date] = None,
    notes: Optional[str] = None,
) -> AttendanceShiftAssignment:
    _require_shift_management_role(actor)
    _can_manage_employee(db, actor, employee_id)

    if effective_to is not None and effective_to < effective_from:
        raise HTTPException(status_code=422, detail="effective_to cannot be earlier than effective_from.")

    template = (
        db.query(AttendanceShiftTemplate)
        .filter(
            AttendanceShiftTemplate.id == shift_template_id,
            AttendanceShiftTemplate.tenant_id == actor.tenant_id,
            AttendanceShiftTemplate.is_active.is_(True),
        )
        .first()
    )
    if not template:
        raise HTTPException(status_code=404, detail="Active shift template not found in this tenant.")

    # Reject any overlapping active assignment for this employee, regardless
    # of which template it references.
    overlap = (
        db.query(AttendanceShiftAssignment)
        .filter(
            AttendanceShiftAssignment.tenant_id == actor.tenant_id,
            AttendanceShiftAssignment.user_id == employee_id,
            AttendanceShiftAssignment.is_active.is_(True),
            AttendanceShiftAssignment.effective_from <= (effective_to or date.max),
            (
                AttendanceShiftAssignment.effective_to.is_(None)
                | (AttendanceShiftAssignment.effective_to >= effective_from)
            ),
        )
        .first()
    )
    if overlap:
        raise HTTPException(
            status_code=409,
            detail="This employee already has an active shift assignment overlapping the requested dates.",
        )

    assignment = AttendanceShiftAssignment(
        tenant_id=actor.tenant_id,
        user_id=employee_id,
        shift_template_id=shift_template_id,
        effective_from=effective_from,
        effective_to=effective_to,
        is_active=True,
        assigned_by=actor.id,
        notes=notes.strip() if notes else None,
    )
    db.add(assignment)
    db.flush()
    return assignment


def list_shift_templates(db: Session, *, actor: User) -> list[Dict[str, Any]]:
    templates = (
        db.query(AttendanceShiftTemplate)
        .filter(
            AttendanceShiftTemplate.tenant_id == actor.tenant_id,
            AttendanceShiftTemplate.is_active.is_(True),
        )
        .order_by(
            AttendanceShiftTemplate.name.asc(),
            AttendanceShiftTemplate.version.desc(),
        )
        .all()
    )
    return [
        {
            "id": item.id,
            "name": item.name,
            "description": item.description,
            "version": item.version,
            "start_time": item.start_time.isoformat(),
            "end_time": item.end_time.isoformat(),
            "crosses_midnight": item.crosses_midnight,
            "grace_period_minutes": item.grace_period_minutes,
            "minimum_working_minutes": item.minimum_working_minutes,
            "half_day_working_minutes": item.half_day_working_minutes,
            "break_rules": item.break_rules or [],
        }
        for item in templates
    ]
