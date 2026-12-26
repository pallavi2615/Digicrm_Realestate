
"""Timesheet lifecycle, attendance integration, and approval helpers.

Transaction boundaries belong to the API caller. This service uses flush()
but never commits or rolls back. AttendanceSummary is authoritative for
attendance durations; task/activity entry durations are analytical and may
overlap with attendance time.

CRM activity entries are imported from AttendanceActivityEvent. These are
point-in-time events, so no work duration is inferred from an event.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE
from app.models.attendance_activity import AttendanceActivityEvent
from app.models.attendance_summary import AttendanceSummary
from app.models.notification import Notification
from app.models.tenant import Tenant
from app.models.timesheet import Timesheet
from app.models.timesheet_entry import TimesheetEntry
from app.models.timesheet_policy import TimesheetPolicy
from app.models.user import User


VALID_ENTRY_TYPES = {"manual", "crm_activity", "task"}
VALID_TIMESHEET_STATUSES = {"draft", "submitted", "approved", "rejected"}
TIMESHEET_NOTIFICATION_TYPE = "timesheet_approval_required"
TIMESHEET_ACTION_URL = "/attendance/timesheets-approvals"

CRM_ACTIVITY_SOURCE_MODULE = "attendance_activity"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _tenant_id(actor: User) -> int:
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant-scoped user is required.")
    return int(actor.tenant_id)


def _role(actor: User) -> str:
    return str(actor.role or "").strip().lower()


def _require_employee_role(actor: User) -> None:
    if _role(actor) not in {ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE}:
        raise HTTPException(status_code=403, detail="This role cannot use tenant timesheets.")


def _get_employee(db: Session, tenant_id: int, employee_id: int) -> User:
    employee = (
        db.query(User)
        .filter(User.id == employee_id, User.tenant_id == tenant_id)
        .first()
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found in this tenant.")
    return employee


def _assert_employee_scope(actor: User, employee: User) -> None:
    role = _role(actor)

    if employee.tenant_id != actor.tenant_id:
        raise HTTPException(status_code=404, detail="Employee not found.")

    if role == EXECUTIVE_ROLE and employee.id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only your own timesheets.")

    if (
        role == MANAGER_ROLE
        and employee.id != actor.id
        and employee.manager_id != actor.id
    ):
        raise HTTPException(status_code=403, detail="Employee is outside your assigned team.")

    if role not in {ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE}:
        raise HTTPException(status_code=403, detail="Timesheet access denied.")


def get_timesheet_policy(db: Session, actor: User) -> TimesheetPolicy:
    tenant_id = _tenant_id(actor)
    _require_employee_role(actor)

    policy = (
        db.query(TimesheetPolicy)
        .filter(
            TimesheetPolicy.tenant_id == tenant_id,
            TimesheetPolicy.is_active.is_(True),
        )
        .first()
    )

    if policy is None:
        # A missing policy must not silently enable a tenant feature.
        raise HTTPException(
            status_code=409,
            detail="Timesheets have not been configured for this tenant.",
        )

    if not policy.is_enabled:
        raise HTTPException(
            status_code=403,
            detail="Timesheets are disabled for this tenant.",
        )

    return policy


def _get_tenant_timezone(
    db: Session,
    tenant_id: int,
) -> ZoneInfo:
    tenant = (
        db.query(Tenant)
        .filter(Tenant.id == tenant_id)
        .first()
    )

    timezone_name = (
        tenant.timezone
        if tenant and tenant.timezone
        else "UTC"
    )

    try:
        return ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        raise HTTPException(
            status_code=500,
            detail="Tenant timezone is invalid. Ask an Admin to correct it.",
        )


def _sync_crm_activity_entries(
    db: Session,
    *,
    sheet: Timesheet,
    employee: User,
    business_date: date,
) -> int:
    """Import CRM activity events for this employee and tenant-local date.

    Only CRM-originated crm_activity events are imported. Work-state events,
    break events, idle signals and other system events are excluded.

    The source event ID is stored on the TimesheetEntry so repeated calls
    do not create duplicate entries.

    CRM events are point-in-time records. Their duration is deliberately
    kept at zero rather than inventing a duration.
    """
    if sheet.status not in {"draft", "rejected"}:
        return 0

    tenant_timezone = _get_tenant_timezone(db, sheet.tenant_id)

    # Convert tenant-local midnight boundaries to UTC. This also handles
    # tenant timezones whose UTC offset changes during the year.
    local_start = datetime.combine(
        business_date,
        time.min,
        tzinfo=tenant_timezone,
    )
    local_end = datetime.combine(
        business_date + timedelta(days=1),
        time.min,
        tzinfo=tenant_timezone,
    )

    utc_start = local_start.astimezone(timezone.utc)
    utc_end = local_end.astimezone(timezone.utc)

    events = (
        db.query(AttendanceActivityEvent)
        .filter(
            AttendanceActivityEvent.tenant_id == sheet.tenant_id,
            AttendanceActivityEvent.user_id == employee.id,
            AttendanceActivityEvent.event_type == "crm_activity",
            AttendanceActivityEvent.activity_source == "crm_system",
            AttendanceActivityEvent.occurred_at >= utc_start,
            AttendanceActivityEvent.occurred_at < utc_end,
        )
        .order_by(
            AttendanceActivityEvent.occurred_at.asc(),
            AttendanceActivityEvent.id.asc(),
        )
        .all()
    )

    if not events:
        return 0

    imported_count = 0

    for event in events:
        source_record_id = str(event.id)

        # Idempotency check: one TimesheetEntry per source event per
        # Timesheet. The Timesheet row is locked by the caller.
        existing_entry = (
            db.query(TimesheetEntry.id)
            .filter(
                TimesheetEntry.tenant_id == sheet.tenant_id,
                TimesheetEntry.timesheet_id == sheet.id,
                TimesheetEntry.entry_type == "crm_activity",
                TimesheetEntry.source_module == CRM_ACTIVITY_SOURCE_MODULE,
                TimesheetEntry.source_record_id == source_record_id,
            )
            .first()
        )

        if existing_entry:
            continue

        occurred_at = event.occurred_at

        # PostgreSQL TIMESTAMPTZ normally returns an aware datetime.
        # Retain a safe fallback for legacy rows or alternate DB drivers.
        if occurred_at.tzinfo is None:
            occurred_at = occurred_at.replace(tzinfo=timezone.utc)

        module_name = (event.module_name or "CRM").strip()
        action_name = (event.action_name or "Activity recorded").strip()

        title = f"{module_name}: {action_name}"[:200]

        entry = TimesheetEntry(
            tenant_id=sheet.tenant_id,
            timesheet_id=sheet.id,
            user_id=employee.id,
            entry_type="crm_activity",
            category_key=module_name[:100],
            title=title,
            description=event.description,
            start_at=occurred_at,
            end_at=None,
            duration_minutes=0,
            break_minutes=0,
            is_productive=True,
            source_module=CRM_ACTIVITY_SOURCE_MODULE,
            source_record_id=source_record_id,
            created_by_user_id=None,
        )

        db.add(entry)
        imported_count += 1

    if imported_count:
        db.flush()
        _refresh_productive_minutes(db, sheet)

    return imported_count


def get_or_create_daily_timesheet(
    db: Session,
    actor: User,
    *,
    employee_id: Optional[int] = None,
    business_date: date,
) -> Timesheet:
    """Get/create one daily header, snapshotting finalized attendance if present.

    Recorded CRM activity events for the same employee and tenant-local
    business date are also synchronized into editable Timesheets.
    """
    tenant_id = _tenant_id(actor)
    _require_employee_role(actor)

    target_id = int(employee_id or actor.id)
    employee = _get_employee(db, tenant_id, target_id)
    _assert_employee_scope(actor, employee)

    policy = get_timesheet_policy(db, actor)

    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == tenant_id,
            AttendanceSummary.user_id == target_id,
            AttendanceSummary.business_date == business_date,
        )
        .first()
    )

    if (
        summary is not None
        and summary.status == "pending"
        and summary.last_check_out_at is None
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "The attendance day is not finalized. "
                "Complete check-out before generating the timesheet."
            ),
        )

    sheet = (
        db.query(Timesheet)
        .filter(
            Timesheet.tenant_id == tenant_id,
            Timesheet.user_id == target_id,
            Timesheet.business_date == business_date,
        )
        .with_for_update()
        .first()
    )

    if sheet is None:
        if not policy.auto_generate_from_attendance and summary is None:
            source_type = "manual"
        else:
            source_type = "attendance" if summary is not None else "manual"

        manager_id = employee.manager_id

        if manager_id is not None:
            manager = (
                db.query(User)
                .filter(
                    User.id == manager_id,
                    User.tenant_id == tenant_id,
                    User.status == "active",
                    User.role == MANAGER_ROLE,
                )
                .first()
            )

            if manager is None:
                manager_id = None

        sheet = Timesheet(
            tenant_id=tenant_id,
            user_id=target_id,
            attendance_summary_id=summary.id if summary else None,
            business_date=business_date,
            assigned_manager_id=manager_id,
            status="draft",
            source_type=source_type,
            attendance_worked_minutes=(
                int(summary.worked_minutes or 0) if summary else 0
            ),
            break_minutes=(
                int(summary.break_minutes or 0)
                if summary and policy.track_breaks
                else 0
            ),
            overtime_minutes=(
                int(summary.overtime_minutes or 0)
                if summary and policy.overtime_enabled
                else 0
            ),
        )

        db.add(sheet)
        db.flush()

    else:
        # Refresh attendance snapshot only while still a draft.
        if sheet.status == "draft" and summary is not None:
            sheet.attendance_summary_id = summary.id
            sheet.source_type = "attendance"
            sheet.attendance_worked_minutes = int(summary.worked_minutes or 0)

            sheet.break_minutes = (
                int(summary.break_minutes or 0)
                if policy.track_breaks
                else 0
            )

            sheet.overtime_minutes = (
                int(summary.overtime_minutes or 0)
                if policy.overtime_enabled
                else 0
            )

            if sheet.assigned_manager_id is None:
                sheet.assigned_manager_id = employee.manager_id

            sheet.updated_at = _now()

        db.flush()

    # Import only into editable Timesheets. The helper independently checks
    # the status so submitted/approved records cannot be modified.
    if sheet.status in {"draft", "rejected"}:
        _sync_crm_activity_entries(
            db,
            sheet=sheet,
            employee=employee,
            business_date=business_date,
        )

    return sheet


def list_timesheets(
    db: Session,
    actor: User,
    *,
    employee_id: Optional[int] = None,
    status: Optional[str] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    offset: int = 0,
    limit: int = 100,
) -> list[Timesheet]:
    tenant_id = _tenant_id(actor)
    _require_employee_role(actor)
    get_timesheet_policy(db, actor)

    query = db.query(Timesheet).filter(Timesheet.tenant_id == tenant_id)
    role = _role(actor)

    if role == EXECUTIVE_ROLE:
        query = query.filter(Timesheet.user_id == actor.id)

    elif role == MANAGER_ROLE:
        query = query.filter(
            (Timesheet.user_id == actor.id)
            | (Timesheet.assigned_manager_id == actor.id)
        )

    if employee_id is not None:
        employee = _get_employee(db, tenant_id, int(employee_id))
        _assert_employee_scope(actor, employee)
        query = query.filter(Timesheet.user_id == employee.id)

    if status:
        normalized = status.strip().lower()

        if normalized not in VALID_TIMESHEET_STATUSES:
            raise HTTPException(
                status_code=422,
                detail="Invalid timesheet status.",
            )

        query = query.filter(Timesheet.status == normalized)

    if start_date:
        query = query.filter(Timesheet.business_date >= start_date)

    if end_date:
        query = query.filter(Timesheet.business_date <= end_date)

    return (
        query.order_by(
            Timesheet.business_date.desc(),
            Timesheet.id.desc(),
        )
        .offset(max(0, int(offset)))
        .limit(min(max(1, int(limit)), 200))
        .all()
    )


def list_timesheet_entries(
    db: Session,
    actor: User,
    timesheet_id: int,
) -> list[TimesheetEntry]:
    tenant_id = _tenant_id(actor)

    sheet = (
        db.query(Timesheet)
        .filter(
            Timesheet.id == timesheet_id,
            Timesheet.tenant_id == tenant_id,
        )
        .first()
    )

    if sheet is None:
        raise HTTPException(status_code=404, detail="Timesheet not found.")

    employee = _get_employee(db, tenant_id, sheet.user_id)
    _assert_employee_scope(actor, employee)

    return (
        db.query(TimesheetEntry)
        .filter(
            TimesheetEntry.tenant_id == tenant_id,
            TimesheetEntry.timesheet_id == sheet.id,
        )
        .order_by(
            TimesheetEntry.start_at.asc().nulls_last(),
            TimesheetEntry.id.asc(),
        )
        .all()
    )


def create_timesheet_entry(
    db: Session,
    actor: User,
    *,
    timesheet_id: int,
    entry_type: str,
    title: str,
    description: Optional[str] = None,
    category_key: Optional[str] = None,
    start_at: Optional[datetime] = None,
    end_at: Optional[datetime] = None,
    duration_minutes: int = 0,
    break_minutes: int = 0,
    is_productive: bool = True,
    source_module: Optional[str] = None,
    source_record_id: Optional[str] = None,
) -> TimesheetEntry:
    tenant_id = _tenant_id(actor)
    policy = get_timesheet_policy(db, actor)

    sheet = (
        db.query(Timesheet)
        .filter(
            Timesheet.id == timesheet_id,
            Timesheet.tenant_id == tenant_id,
        )
        .with_for_update()
        .first()
    )

    if sheet is None:
        raise HTTPException(status_code=404, detail="Timesheet not found.")

    employee = _get_employee(db, tenant_id, sheet.user_id)
    _assert_employee_scope(actor, employee)

    if sheet.status not in {"draft", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail="Only draft or rejected timesheets can be edited.",
        )

    normalized_type = (entry_type or "").strip().lower()

    if normalized_type not in VALID_ENTRY_TYPES:
        raise HTTPException(
            status_code=422,
            detail="Invalid timesheet entry type.",
        )

    if normalized_type == "manual" and not policy.allow_manual_entries:
        raise HTTPException(
            status_code=403,
            detail="Manual timesheet entries are disabled.",
        )

    if not title or not title.strip():
        raise HTTPException(
            status_code=422,
            detail="Entry title is required.",
        )

    if int(duration_minutes) < 0 or int(break_minutes) < 0:
        raise HTTPException(
            status_code=422,
            detail="Duration and break minutes cannot be negative.",
        )

    if start_at and end_at and end_at < start_at:
        raise HTTPException(
            status_code=422,
            detail="Entry end time cannot precede start time.",
        )

    if start_at and end_at and int(duration_minutes) == 0:
        duration_minutes = max(
            0,
            int((end_at - start_at).total_seconds() // 60),
        )

    entry = TimesheetEntry(
        tenant_id=tenant_id,
        timesheet_id=sheet.id,
        user_id=sheet.user_id,
        entry_type=normalized_type,
        category_key=category_key,
        title=title.strip(),
        description=description,
        start_at=start_at,
        end_at=end_at,
        duration_minutes=int(duration_minutes),
        break_minutes=int(break_minutes),
        is_productive=bool(is_productive),
        source_module=source_module,
        source_record_id=(
            str(source_record_id)
            if source_record_id is not None
            else None
        ),
        created_by_user_id=actor.id,
    )

    db.add(entry)
    db.flush()

    _refresh_productive_minutes(db, sheet)

    return entry


def _refresh_productive_minutes(
    db: Session,
    sheet: Timesheet,
) -> None:
    entries = (
        db.query(TimesheetEntry)
        .filter(
            TimesheetEntry.tenant_id == sheet.tenant_id,
            TimesheetEntry.timesheet_id == sheet.id,
            TimesheetEntry.is_productive.is_(True),
        )
        .all()
    )

    sheet.productive_minutes = sum(
        max(
            0,
            int(item.duration_minutes or 0)
            - int(item.break_minutes or 0),
        )
        for item in entries
    )

    sheet.updated_at = _now()
    db.flush()


def submit_timesheet(
    db: Session,
    actor: User,
    timesheet_id: int,
) -> Timesheet:
    tenant_id = _tenant_id(actor)
    policy = get_timesheet_policy(db, actor)

    sheet = (
        db.query(Timesheet)
        .filter(
            Timesheet.id == timesheet_id,
            Timesheet.tenant_id == tenant_id,
        )
        .with_for_update()
        .first()
    )

    if sheet is None:
        raise HTTPException(status_code=404, detail="Timesheet not found.")

    employee = _get_employee(db, tenant_id, sheet.user_id)
    _assert_employee_scope(actor, employee)

    if sheet.user_id != actor.id:
        if _role(actor) not in {ADMIN_ROLE, MANAGER_ROLE}:
            raise HTTPException(
                status_code=403,
                detail="You cannot submit another employee's timesheet.",
            )

    if sheet.status not in {"draft", "rejected"}:
        raise HTTPException(
            status_code=409,
            detail="This timesheet has already been submitted or decided.",
        )

    if policy.require_manager_approval:
        manager_id = employee.manager_id
        manager = None

        if manager_id is not None:
            manager = (
                db.query(User)
                .filter(
                    User.id == manager_id,
                    User.tenant_id == tenant_id,
                    User.status == "active",
                    User.role == MANAGER_ROLE,
                )
                .first()
            )

        if manager is None and not policy.allow_admin_approval:
            raise HTTPException(
                status_code=409,
                detail=(
                    "No active reporting Manager is assigned and "
                    "Admin approval is disabled."
                ),
            )

        sheet.assigned_manager_id = manager.id if manager else None
        sheet.assigned_manager_at_submission_id = manager.id if manager else None

    else:
        sheet.assigned_manager_id = None
        sheet.assigned_manager_at_submission_id = None

    sheet.status = "submitted"
    sheet.submitted_at = _now()
    sheet.reviewed_by_user_id = None
    sheet.reviewed_at = None
    sheet.decision_reason = None

    db.flush()

    recipients: dict[int, User] = {}

    if sheet.assigned_manager_id:
        recipients[sheet.assigned_manager_id] = _get_employee(
            db,
            tenant_id,
            sheet.assigned_manager_id,
        )

    if policy.allow_admin_approval:
        admins = (
            db.query(User)
            .filter(
                User.tenant_id == tenant_id,
                User.status == "active",
                User.role == ADMIN_ROLE,
            )
            .all()
        )

        for admin in admins:
            recipients[admin.id] = admin

    employee_name = employee.full_name or employee.email
    date_label = sheet.business_date.strftime("%d %b %Y")

    for recipient in recipients.values():
        db.add(
            Notification(
                user_id=recipient.id,
                tenant_id=tenant_id,
                type=TIMESHEET_NOTIFICATION_TYPE,
                title="Timesheet awaiting approval",
                message=(
                    f"{employee_name} submitted a timesheet for "
                    f"{date_label}."
                ),
                entity_type="timesheet",
                entity_id=sheet.id,
                action_url=TIMESHEET_ACTION_URL,
                extra_data={
                    "timesheet_id": sheet.id,
                    "employee_id": employee.id,
                    "business_date": sheet.business_date.isoformat(),
                },
            )
        )

    db.flush()

    return sheet


def review_timesheet(
    db: Session,
    actor: User,
    timesheet_id: int,
    *,
    decision: str,
    decision_reason: Optional[str] = None,
) -> Timesheet:
    tenant_id = _tenant_id(actor)
    _require_employee_role(actor)

    if _role(actor) not in {ADMIN_ROLE, MANAGER_ROLE}:
        raise HTTPException(
            status_code=403,
            detail="Only Admins and Managers can review timesheets.",
        )

    normalized = (decision or "").strip().lower()

    if normalized not in {"approved", "rejected"}:
        raise HTTPException(
            status_code=422,
            detail="Decision must be approved or rejected.",
        )

    sheet = (
        db.query(Timesheet)
        .filter(
            Timesheet.id == timesheet_id,
            Timesheet.tenant_id == tenant_id,
        )
        .with_for_update()
        .first()
    )

    if sheet is None:
        raise HTTPException(status_code=404, detail="Timesheet not found.")

    if sheet.status != "submitted":
        raise HTTPException(
            status_code=409,
            detail="Only submitted timesheets can be reviewed.",
        )

    if (
        _role(actor) == MANAGER_ROLE
        and sheet.assigned_manager_id != actor.id
    ):
        raise HTTPException(
            status_code=403,
            detail="This timesheet is not assigned to you.",
        )

    if _role(actor) == ADMIN_ROLE:
        # Tenant Admin approval is independently configurable, even when a
        # reporting Manager is also assigned to the submitted timesheet.
        policy = (
            db.query(TimesheetPolicy)
            .filter(
                TimesheetPolicy.tenant_id == tenant_id,
                TimesheetPolicy.is_active.is_(True),
            )
            .first()
        )

        if policy is None or not policy.allow_admin_approval:
            raise HTTPException(
                status_code=403,
                detail="Admin approval is not enabled for this tenant.",
            )

    sheet.status = normalized
    sheet.reviewed_by_user_id = actor.id
    sheet.reviewed_at = _now()
    sheet.decision_reason = (decision_reason or "").strip() or None

    db.flush()

    return sheet
