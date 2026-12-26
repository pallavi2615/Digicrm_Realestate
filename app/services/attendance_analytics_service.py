"""Role-scoped attendance analytics based on persisted daily summaries.

Only persisted summary rows are aggregated. This service intentionally does
not infer absent days from missing rows; roster/holiday/leave finalization
must create those classifications first.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import case, func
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


MAX_ANALYTICS_RANGE_DAYS = 366


def _scoped_employee_ids(db: Session, user: User):
    if user.tenant_id is None:
        raise HTTPException(status_code=403, detail="Attendance is not available for this account.")

    role = (user.role or "").strip().lower()
    query = db.query(User.id).filter(
        User.tenant_id == user.tenant_id,
        User.status == "active",
    )

    if role == EXECUTIVE_ROLE:
        return query.filter(User.id == user.id).subquery()

    if role == MANAGER_ROLE:
        return query.filter(
            (User.id == user.id) | (User.manager_id == user.id)
        ).subquery()

    if role == ADMIN_ROLE:
        return query.filter(User.role != SUPER_ADMIN_ROLE).subquery()

    if role == SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Super Admin accounts cannot access tenant attendance analytics.",
        )

    raise HTTPException(status_code=403, detail="Your role cannot access attendance analytics.")


def get_attendance_analytics(
    db: Session,
    *,
    user: User,
    start_date: date,
    end_date: date,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
) -> Dict[str, Any]:
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date.")

    if (end_date - start_date).days + 1 > MAX_ANALYTICS_RANGE_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"Analytics date range cannot exceed {MAX_ANALYTICS_RANGE_DAYS} days.",
        )

    scoped_ids = _scoped_employee_ids(db, user)

    query = (
        db.query(
            AttendanceSummary.status.label("status"),
            func.count(AttendanceSummary.id).label("days_count"),
            func.coalesce(func.sum(AttendanceSummary.scheduled_working_minutes), 0).label("scheduled_minutes"),
            func.coalesce(func.sum(AttendanceSummary.worked_minutes), 0).label("worked_minutes"),
            func.coalesce(func.sum(AttendanceSummary.break_minutes), 0).label("break_minutes"),
            func.coalesce(func.sum(AttendanceSummary.late_minutes), 0).label("late_minutes"),
            func.coalesce(func.sum(AttendanceSummary.overtime_minutes), 0).label("overtime_minutes"),
            func.sum(case((AttendanceSummary.is_late.is_(True), 1), else_=0)).label("late_days"),
            func.sum(case((AttendanceSummary.missing_check_out.is_(True), 1), else_=0)).label("missing_checkout_days"),
            func.sum(case((AttendanceSummary.review_required.is_(True), 1), else_=0)).label("review_days"),
        )
        .filter(
            AttendanceSummary.tenant_id == user.tenant_id,
            AttendanceSummary.user_id.in_(scoped_ids),
            AttendanceSummary.business_date >= start_date,
            AttendanceSummary.business_date <= end_date,
        )
    )

    if employee_id is not None:
        query = query.filter(AttendanceSummary.user_id == employee_id)

    if department:
        employee_ids_in_department = (
            db.query(User.id)
            .filter(
                User.tenant_id == user.tenant_id,
                User.status == "active",
                User.department == department.strip(),
                User.id.in_(scoped_ids),
            )
            .subquery()
        )
        query = query.filter(AttendanceSummary.user_id.in_(employee_ids_in_department))

    grouped = query.group_by(AttendanceSummary.status).all()

    # Calendar context is calculated independently from persisted attendance
    # summaries. It describes scheduled working opportunities; it does not
    # convert missing summary rows into absences.
    non_working_days = list_non_working_days(
        db,
        tenant_id=user.tenant_id,
        start_date=start_date,
        end_date=end_date,
    )
    calendar_day_count = (end_date - start_date).days + 1
    weekly_off_count = sum(1 for item in non_working_days if item["is_weekly_off"])
    holiday_count = sum(1 for item in non_working_days if item["is_holiday"])
    working_day_count = calendar_day_count - len(non_working_days)

    status_totals: Dict[str, int] = {}
    totals = {
        "days_with_summary": 0,
        "scheduled_minutes": 0,
        "worked_minutes": 0,
        "break_minutes": 0,
        "late_minutes": 0,
        "overtime_minutes": 0,
        "late_days": 0,
        "missing_checkout_days": 0,
        "review_days": 0,
    }

    for row in grouped:
        status_totals[row.status] = int(row.days_count or 0)
        totals["days_with_summary"] += int(row.days_count or 0)
        totals["scheduled_minutes"] += int(row.scheduled_minutes or 0)
        totals["worked_minutes"] += int(row.worked_minutes or 0)
        totals["break_minutes"] += int(row.break_minutes or 0)
        totals["late_minutes"] += int(row.late_minutes or 0)
        totals["overtime_minutes"] += int(row.overtime_minutes or 0)
        totals["late_days"] += int(row.late_days or 0)
        totals["missing_checkout_days"] += int(row.missing_checkout_days or 0)
        totals["review_days"] += int(row.review_days or 0)

    return {
        "date_range": {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        },
        "scope": {
            "employee_id": employee_id,
            "department": department,
        },
        "status_totals": status_totals,
        "working_calendar": {
            "calendar_days": calendar_day_count,
            "working_days": working_day_count,
            "non_working_days": len(non_working_days),
            "weekly_off_days": weekly_off_count,
            "holiday_days": holiday_count,
            "non_working_dates": non_working_days,
            "note": (
                "Weekly offs and published tenant-wide holidays are excluded "
                "from working days. A date that is both is counted once."
            ),
        },
        "totals": totals,
        "hours": {
            "scheduled": round(totals["scheduled_minutes"] / 60, 2),
            "worked": round(totals["worked_minutes"] / 60, 2),
            "break": round(totals["break_minutes"] / 60, 2),
            "late": round(totals["late_minutes"] / 60, 2),
            "overtime": round(totals["overtime_minutes"] / 60, 2),
        },
        "data_note": (
            "Totals include persisted attendance summaries only. Missing summary "
            "rows are not treated as absences."
        ),
    }
