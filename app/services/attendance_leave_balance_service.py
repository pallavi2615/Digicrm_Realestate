"""Calculated annual leave balances from configured quotas and leave requests.

This is a read-only calculation. It does not create or mutate a leave ledger.
Approved requests consume quota; pending and manager-approved requests are
reported separately as reserved/pending days.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE
from app.models.attendance_leave import AttendanceLeaveRequest, AttendanceLeaveType
from app.models.user import User
from app.services.attendance_work_calendar_service import count_working_days


CENT = Decimal("0.01")
APPROVED_STATUSES = ("approved",)
PENDING_STATUSES = ("pending", "manager_approved")


def _role(actor: User) -> str:
    return (actor.role or "").strip().lower()


def _tenant_actor(actor: User) -> int:
    if _role(actor) not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot view leave balances.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant account is required.")
    return actor.tenant_id


def _year_bounds(year: int) -> tuple[date, date]:
    if year < 1900 or year > 2200:
        raise HTTPException(status_code=422, detail="Year must be between 1900 and 2200.")
    return date(year, 1, 1), date(year, 12, 31)


def _overlap_allocation(
    db: Session,
    tenant_id: int,
    request: AttendanceLeaveRequest,
    year_start: date,
    year_end: date,
) -> Decimal:
    """Allocate cross-year leave proportionally by working days.

    Requests contained in one calendar year retain their exact total_days.
    For cross-year requests, the schema has no per-day breakdown, so the
    shared tenant working calendar provides a consistent allocation basis.
    """
    overlap_start = max(request.start_date, year_start)
    overlap_end = min(request.end_date, year_end)
    if overlap_start > overlap_end:
        return Decimal("0.00")

    if request.start_date >= year_start and request.end_date <= year_end:
        return Decimal(request.total_days).quantize(CENT)

    total_working_days = count_working_days(
        db,
        tenant_id=tenant_id,
        start_date=request.start_date,
        end_date=request.end_date,
    )
    overlap_working_days = count_working_days(
        db,
        tenant_id=tenant_id,
        start_date=overlap_start,
        end_date=overlap_end,
    )
    if total_working_days <= 0 or overlap_working_days <= 0:
        return Decimal("0.00")
    allocated = (
        Decimal(request.total_days)
        * Decimal(overlap_working_days)
        / Decimal(total_working_days)
    )
    return allocated.quantize(CENT, rounding=ROUND_HALF_UP)


def get_employee_leave_balance(
    db: Session,
    *,
    actor: User,
    year: int,
    employee_id: Optional[int] = None,
) -> Dict[str, Any]:
    tenant_id = _tenant_actor(actor)
    year_start, year_end = _year_bounds(year)
    role = _role(actor)

    target_id = employee_id if employee_id is not None else actor.id
    employee = (
        db.query(User)
        .filter(User.id == target_id, User.tenant_id == tenant_id)
        .first()
    )
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if role == EXECUTIVE_ROLE and target_id != actor.id:
        raise HTTPException(status_code=403, detail="Executives can view only their own leave balance.")
    if role == MANAGER_ROLE and target_id != actor.id and employee.manager_id != actor.id:
        raise HTTPException(status_code=403, detail="Managers can view only their own and directly assigned employees' balances.")

    leave_types = (
        db.query(AttendanceLeaveType)
        .filter(
            AttendanceLeaveType.tenant_id == tenant_id,
            AttendanceLeaveType.is_active.is_(True),
        )
        .order_by(AttendanceLeaveType.name.asc())
        .all()
    )

    requests = (
        db.query(AttendanceLeaveRequest)
        .filter(
            AttendanceLeaveRequest.tenant_id == tenant_id,
            AttendanceLeaveRequest.user_id == target_id,
            AttendanceLeaveRequest.status.in_(APPROVED_STATUSES + PENDING_STATUSES),
            AttendanceLeaveRequest.start_date <= year_end,
            AttendanceLeaveRequest.end_date >= year_start,
        )
        .all()
    )

    balances = []
    for leave_type in leave_types:
        approved_used = Decimal("0.00")
        pending_days = Decimal("0.00")
        approved_request_count = 0
        pending_request_count = 0

        for request in requests:
            if request.leave_type_id != leave_type.id:
                continue
            allocated = _overlap_allocation(db, tenant_id, request, year_start, year_end)
            if request.status in APPROVED_STATUSES:
                approved_used += allocated
                approved_request_count += 1
            elif request.status in PENDING_STATUSES:
                pending_days += allocated
                pending_request_count += 1

        quota = Decimal(leave_type.annual_quota) if leave_type.annual_quota is not None else None
        remaining = (quota - approved_used).quantize(CENT) if quota is not None else None
        balances.append({
            "leave_type_id": leave_type.id,
            "leave_type_name": leave_type.name,
            "leave_type_code": leave_type.code,
            "is_paid": leave_type.is_paid,
            "annual_quota": float(quota) if quota is not None else None,
            "approved_days_used": float(approved_used.quantize(CENT)),
            "pending_days": float(pending_days.quantize(CENT)),
            "remaining_days": float(remaining) if remaining is not None else None,
            "approved_request_count": approved_request_count,
            "pending_request_count": pending_request_count,
            "quota_configured": quota is not None,
            "carry_forward_enabled": bool(leave_type.allow_carry_forward),
            "carry_forward_days": None,
            "balance_note": (
                "Carry-forward is enabled in the leave type, but no carry-forward ledger or year-end carryover records exist yet."
                if leave_type.allow_carry_forward
                else None
            ),
        })

    return {
        "year": year,
        "employee": {
            "id": employee.id,
            "name": employee.full_name,
            "email": employee.email,
        },
        "calculation": {
            "approved_requests_deduct_quota": True,
            "pending_requests_deduct_quota": False,
            "cross_year_allocation": "proportional_working_days",
            "cross_year_note": (
                "For requests crossing calendar years, total_days is allocated proportionally "
                "by the shared tenant working calendar because the request schema does not store "
                "a per-day breakdown. Weekly offs and published tenant-wide holidays are excluded."
            ),
        },
        "balances": balances,
    }


def list_team_leave_balances(
    db: Session,
    *,
    actor: User,
    year: int,
) -> List[Dict[str, Any]]:
    tenant_id = _tenant_actor(actor)
    _year_bounds(year)
    role = _role(actor)

    if role == EXECUTIVE_ROLE:
        employee_ids = [actor.id]
    elif role == MANAGER_ROLE:
        employee_ids = [actor.id] + [
            row.id for row in db.query(User.id).filter(
                User.tenant_id == tenant_id,
                User.manager_id == actor.id,
            ).all()
        ]
    elif role == ADMIN_ROLE:
        employee_ids = [
            row.id for row in db.query(User.id).filter(
                User.tenant_id == tenant_id,
                User.role != "super_admin",
            ).all()
        ]
    else:
        raise HTTPException(status_code=403, detail="Your role cannot view leave balances.")

    results = []
    for employee_id in employee_ids:
        results.append(
            get_employee_leave_balance(
                db,
                actor=actor,
                year=year,
                employee_id=employee_id,
            )
        )
    return results
