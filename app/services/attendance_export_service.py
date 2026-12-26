"""Role-scoped CSV/XLSX exports for persisted attendance summaries.

Exports never synthesize attendance rows or modify punch/summary records.
Managers are restricted to themselves and their direct reports; tenant
Admins can export active employees in their tenant.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SUPER_ADMIN_ROLE,
)
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User

MAX_EXPORT_RANGE_DAYS = 366
MAX_EXPORT_ROWS = 50000

EXPORT_COLUMNS: Sequence[Tuple[str, str]] = (
    ("Employee ID", "employee_id"),
    ("Employee Name", "employee_name"),
    ("Email", "email"),
    ("Department", "department"),
    ("Designation", "designation"),
    ("Role", "role"),
    ("Attendance Date", "business_date"),
    ("Status", "status"),
    ("First Check-in", "first_check_in_at"),
    ("Last Check-out", "last_check_out_at"),
    ("Scheduled Minutes", "scheduled_working_minutes"),
    ("Worked Minutes", "worked_minutes"),
    ("Break Minutes", "break_minutes"),
    ("Late Minutes", "late_minutes"),
    ("Overtime Minutes", "overtime_minutes"),
    ("Late", "is_late"),
    ("Half Day", "is_half_day"),
    ("Missing Check-out", "missing_check_out"),
    ("Review Required", "review_required"),
    ("Review Reason", "review_reason"),
    ("Calculated At", "calculated_at"),
)


def _export_employee_scope(db: Session, user: User):
    if user.tenant_id is None:
        raise HTTPException(status_code=403, detail="Attendance is not available for this account.")

    role = (user.role or "").strip().lower()
    if role not in {ADMIN_ROLE, MANAGER_ROLE}:
        if role == EXECUTIVE_ROLE:
            detail = "Only Managers and Admins can export attendance reports."
        elif role == SUPER_ADMIN_ROLE:
            detail = "Super Admin accounts cannot export tenant employee attendance."
        else:
            detail = "Your role is not permitted to export attendance reports."
        raise HTTPException(status_code=403, detail=detail)

    query = db.query(User).filter(
        User.tenant_id == user.tenant_id,
        User.status == "active",
    )
    if role == MANAGER_ROLE:
        query = query.filter((User.id == user.id) | (User.manager_id == user.id))
    else:
        query = query.filter(User.role != SUPER_ADMIN_ROLE)
    return query


def _safe_cell(value: Any) -> Any:
    """Prevent spreadsheet formula execution for text originating in records."""
    if value is None:
        return ""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


def export_attendance(
    db: Session,
    *,
    user: User,
    start_date: date,
    end_date: date,
    file_format: str,
    employee_id: Optional[int] = None,
    employee_ids: Optional[List[int]] = None,
    department: Optional[str] = None,
    status: Optional[str] = None,
) -> Tuple[bytes, str, str, Dict[str, Any]]:
    """Build an attendance export and return (content, MIME, filename, meta)."""
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date must be on or after start_date.")
    if (end_date - start_date).days + 1 > MAX_EXPORT_RANGE_DAYS:
        raise HTTPException(
            status_code=422,
            detail=f"Attendance export range cannot exceed {MAX_EXPORT_RANGE_DAYS} days.",
        )

    normalized_format = (file_format or "").strip().lower()
    if normalized_format not in {"csv", "xlsx"}:
        raise HTTPException(status_code=422, detail="file_format must be csv or xlsx.")

    normalized_status = status.strip().lower() if status else None
    allowed_statuses = {"pending", "present", "half_day", "absent", "on_leave", "holiday", "week_off"}
    if normalized_status and normalized_status not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Unsupported attendance status filter.")

    if employee_ids is not None:
        employee_ids = list(dict.fromkeys(int(value) for value in employee_ids))
        if not employee_ids:
            raise HTTPException(status_code=422, detail="employee_ids cannot be empty when supplied.")
        if len(employee_ids) > 500:
            raise HTTPException(status_code=422, detail="At most 500 employee IDs can be selected per export.")
    if employee_id is not None and employee_ids is not None and employee_id not in employee_ids:
        raise HTTPException(status_code=422, detail="employee_id must be included in employee_ids when both are supplied.")

    scoped_users = _export_employee_scope(db, user).subquery()
    query = (
        db.query(AttendanceSummary, User)
        .join(scoped_users, scoped_users.c.id == AttendanceSummary.user_id)
        .join(User, User.id == AttendanceSummary.user_id)
        .filter(
            AttendanceSummary.tenant_id == user.tenant_id,
            AttendanceSummary.business_date >= start_date,
            AttendanceSummary.business_date <= end_date,
        )
    )

    if employee_id is not None:
        query = query.filter(AttendanceSummary.user_id == employee_id)
    if employee_ids is not None:
        query = query.filter(AttendanceSummary.user_id.in_(employee_ids))
    if department:
        query = query.filter(User.department == department.strip())
    if normalized_status:
        query = query.filter(AttendanceSummary.status == normalized_status)

    results = query.order_by(
        AttendanceSummary.business_date.asc(),
        User.full_name.asc(),
        AttendanceSummary.id.asc(),
    ).limit(MAX_EXPORT_ROWS + 1).all()

    if len(results) > MAX_EXPORT_ROWS:
        raise HTTPException(
            status_code=413,
            detail=f"Export exceeds {MAX_EXPORT_ROWS} rows. Narrow the date range or employee selection.",
        )

    rows: List[List[Any]] = []
    for summary, employee in results:
        record = {
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "email": employee.email,
            "department": employee.department,
            "designation": employee.designation,
            "role": employee.role,
            "business_date": summary.business_date,
            "status": summary.status,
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
            "calculated_at": summary.calculated_at,
        }
        rows.append([_safe_cell(record[key]) for _, key in EXPORT_COLUMNS])

    stamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
    filename = f"attendance_{start_date.isoformat()}_to_{end_date.isoformat()}_{stamp}"
    headers = [label for label, _ in EXPORT_COLUMNS]

    if normalized_format == "csv":
        output = io.StringIO(newline="")
        writer = csv.writer(output)
        writer.writerow(headers)
        writer.writerows(rows)
        content = output.getvalue().encode("utf-8-sig")
        media_type = "text/csv; charset=utf-8"
        filename += ".csv"
    else:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font
        except ImportError as exc:
            raise HTTPException(status_code=500, detail="Excel export dependency openpyxl is not installed.") from exc

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.title = "Attendance"
        worksheet.append(headers)
        for cell in worksheet[1]:
            cell.font = Font(bold=True)
        for row in rows:
            worksheet.append(row)
        for column_index, header in enumerate(headers, start=1):
            sample_width = max(
                [len(str(header))]
                + [len(str(row[column_index - 1] or "")) for row in rows[:200]]
            )
            worksheet.column_dimensions[worksheet.cell(1, column_index).column_letter].width = min(sample_width + 2, 48)
        worksheet.freeze_panes = "A2"
        worksheet.auto_filter.ref = worksheet.dimensions
        buffer = io.BytesIO()
        workbook.save(buffer)
        content = buffer.getvalue()
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename += ".xlsx"

    metadata = {
        "row_count": len(rows),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "format": normalized_format,
    }
    return content, media_type, filename, metadata
