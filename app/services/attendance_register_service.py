"""Role-scoped attendance register query helpers.

This service reads persisted daily summaries. It does not invent absent,
holiday, week-off, or leave rows; those classifications are populated by the
attendance finalization workflow once roster, holiday, and leave rules exist.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SUPER_ADMIN_ROLE,
)
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User
from app.services.attendance_work_calendar_service import list_non_working_days


MAX_REGISTER_RANGE_DAYS = 93
MAX_PAGE_SIZE = 200


def _register_user_scope(db: Session, user: User):
    """Return a tenant-bound user query limited by the caller's role."""
    if user.tenant_id is None:
        raise HTTPException(status_code=403, detail="Attendance is not available for this account.")

    query = db.query(User).filter(
        User.tenant_id == user.tenant_id,
        User.status == "active",
    )

    role = (user.role or "").strip().lower()
    if role == EXECUTIVE_ROLE:
        return query.filter(User.id == user.id)

    if role == MANAGER_ROLE:
        return query.filter(
            (User.id == user.id) | (User.manager_id == user.id)
        )

    if role == ADMIN_ROLE:
        return query.filter(User.role != SUPER_ADMIN_ROLE)

    if role == SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Super Admin accounts cannot access tenant employee attendance registers.",
        )

    raise HTTPException(
        status_code=403,
        detail="Your role is not permitted to view attendance registers.",
    )


def get_attendance_register(
    db: Session,
    *,
    user: User,
    start_date: date,
    end_date: date,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
) -> Dict[str, Any]:
    """Return a paginated register of calculated summaries in caller scope."""
    if end_date < start_date:
        raise HTTPException(
            status_code=422,
            detail="end_date must be on or after start_date.",
        )

    if (end_date - start_date).days + 1 > MAX_REGISTER_RANGE_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"Attendance register range cannot exceed {MAX_REGISTER_RANGE_DAYS} days.",
        )

    if page < 1:
        raise HTTPException(status_code=422, detail="page must be at least 1.")

    if page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise HTTPException(
            status_code=422,
            detail=f"page_size must be between 1 and {MAX_PAGE_SIZE}.",
        )

    normalized_status = status.strip().lower() if status else None
    allowed_statuses = {
        "pending", "present", "half_day", "absent", "on_leave", "holiday", "week_off"
    }
    if normalized_status and normalized_status not in allowed_statuses:
        raise HTTPException(
            status_code=422,
            detail="Unsupported attendance status filter.",
        )

    scoped_users = _register_user_scope(db, user).subquery()

    query = (
        db.query(AttendanceSummary, User)
        .join(
            scoped_users,
            scoped_users.c.id == AttendanceSummary.user_id,
        )
        .join(User, User.id == AttendanceSummary.user_id)
        .filter(
            AttendanceSummary.tenant_id == user.tenant_id,
            AttendanceSummary.business_date >= start_date,
            AttendanceSummary.business_date <= end_date,
        )
    )

    if employee_id is not None:
        # Scope is enforced by the scoped-users subquery, not by trusting
        # the supplied employee ID.
        query = query.filter(AttendanceSummary.user_id == employee_id)

    if department:
        query = query.filter(User.department == department.strip())

    if normalized_status:
        query = query.filter(AttendanceSummary.status == normalized_status)

    total = query.with_entities(func.count(AttendanceSummary.id)).scalar() or 0

    results = (
        query.order_by(
            AttendanceSummary.business_date.desc(),
            User.full_name.asc(),
            AttendanceSummary.id.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    # Attach tenant-wide work-calendar context without synthesizing missing
    # attendance summaries or changing persisted attendance classifications.
    non_working_days = list_non_working_days(
        db,
        tenant_id=user.tenant_id,
        start_date=start_date,
        end_date=end_date,
    )
    non_working_by_date = {
        item["date"]: item for item in non_working_days
    }

    rows = []
    for summary, employee in results:
        calendar_context = non_working_by_date.get(
            summary.business_date.isoformat(),
            {
                "date": summary.business_date.isoformat(),
                "reason": "working_day",
                "is_weekly_off": False,
                "is_holiday": False,
            },
        )
        rows.append({
            "summary_id": summary.id,
            "employee": {
                "id": employee.id,
                "name": employee.full_name,
                "email": employee.email,
                "department": employee.department,
                "designation": employee.designation,
                "role": employee.role,
            },
            "business_date": summary.business_date.isoformat(),
            "status": summary.status,
            "working_calendar": calendar_context,
            "shift_assignment_id": summary.shift_assignment_id,
            "first_check_in_at": summary.first_check_in_at,
            "last_check_out_at": summary.last_check_out_at,
            "scheduled_working_minutes": summary.scheduled_working_minutes,
            "worked_minutes": summary.worked_minutes,
            "break_minutes": summary.break_minutes,
            "late_minutes": summary.late_minutes,
            "overtime_minutes": summary.overtime_minutes,
            "is_late": summary.is_late,
            "is_half_day": summary.is_half_day,
            "missing_check_out": summary.missing_check_out,
            "review_required": summary.review_required,
            "review_reason": summary.review_reason,
            "calculation_version": summary.calculation_version,
            "calculated_at": summary.calculated_at,
        })

    return {
        "date_range": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "working_calendar": {
            "non_working_days": len(non_working_days),
            "weekly_off_days": sum(1 for item in non_working_days if item["is_weekly_off"]),
            "holiday_days": sum(1 for item in non_working_days if item["is_holiday"]),
            "dates": non_working_days,
            "note": (
                "Calendar annotations describe tenant-wide weekly offs and published "
                "holidays. They do not create attendance rows or alter attendance status."
            ),
        },
        "page": page,
        "page_size": page_size,
        "total": int(total),
        "total_pages": (int(total) + page_size - 1) // page_size,
        "rows": rows,
    }
