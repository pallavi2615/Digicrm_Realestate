"""Operational API routes for tenant Timesheets.

The API layer owns transaction boundaries. Service functions perform validation
and flush changes; routes commit successful requests and roll back failures.
"""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_enabled_module
from app.db.database import get_db
from app.models.timesheet import Timesheet
from app.models.user import User
from app.schemas.timesheet import (
    TimesheetCreate,
    TimesheetDecisionRequest,
    TimesheetEntryCreate,
    TimesheetEntryResponse,
    TimesheetResponse,
)
from app.services.timesheet_service import (
    create_timesheet_entry,
    get_or_create_daily_timesheet,
    list_timesheet_entries,
    list_timesheets,
    review_timesheet,
    submit_timesheet,
)


router = APIRouter(
    prefix="/timesheets",
    tags=["Timesheets"],
    dependencies=[Depends(require_enabled_module("timesheets"))],
)


def _serialize_timesheet(db: Session, actor: User, sheet) -> TimesheetResponse:
    """Build the response with entries without requiring an ORM relationship."""
    entries = list_timesheet_entries(db, actor, sheet.id)
    response = TimesheetResponse.model_validate(sheet)
    return response.model_copy(
        update={
            "entries": [
                TimesheetEntryResponse.model_validate(entry)
                for entry in entries
            ]
        }
    )


@router.get("/", response_model=list[TimesheetResponse])
def get_timesheets(
    employee_id: Optional[int] = Query(default=None, ge=1),
    status: Optional[str] = Query(default=None),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List the current employee's, Manager's team, or tenant Admin's timesheets."""
    if start_date and end_date and end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot precede start_date.")
    sheets = list_timesheets(
        db,
        user,
        employee_id=employee_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        offset=offset,
        limit=limit,
    )
    return [_serialize_timesheet(db, user, sheet) for sheet in sheets]


@router.post("/daily", response_model=TimesheetResponse)
def create_or_get_daily_timesheet(
    payload: TimesheetCreate,
    employee_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create or retrieve one daily timesheet and add supplied manual/activity entries."""
    try:
        sheet = get_or_create_daily_timesheet(
            db,
            user,
            employee_id=employee_id,
            business_date=payload.business_date,
        )
        if payload.employee_description is not None:
            if sheet.status not in {"draft", "rejected"}:
                raise HTTPException(
                    status_code=409,
                    detail="Only draft or rejected timesheets can be edited.",
                )
            sheet.employee_description = payload.employee_description
        for entry in payload.entries:
            create_timesheet_entry(
                db,
                user,
                timesheet_id=sheet.id,
                entry_type=entry.entry_type,
                title=entry.title,
                description=entry.description,
                category_key=entry.category_key,
                start_at=entry.start_at,
                end_at=entry.end_at,
                duration_minutes=entry.duration_minutes,
                break_minutes=entry.break_minutes,
                is_productive=entry.is_productive,
                source_module=entry.source_module,
                source_record_id=entry.source_record_id,
            )
        db.commit()
        db.refresh(sheet)
        return _serialize_timesheet(db, user, sheet)
    except Exception:
        db.rollback()
        raise


@router.get("/{timesheet_id}", response_model=TimesheetResponse)
def get_timesheet(
    timesheet_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Retrieve one timesheet, enforcing tenant and employee/team scope."""
    tenant_id = user.tenant_id
    if not tenant_id:
        raise HTTPException(status_code=403, detail="A tenant-scoped user is required.")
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
    # This service call enforces Executive-own and Manager-team visibility.
    list_timesheet_entries(db, user, sheet.id)
    return _serialize_timesheet(db, user, sheet)


@router.post("/{timesheet_id}/entries", response_model=TimesheetEntryResponse)
def add_timesheet_entry(
    timesheet_id: int,
    payload: TimesheetEntryCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Add a task, CRM activity, or manual entry to an editable timesheet."""
    try:
        entry = create_timesheet_entry(
            db,
            user,
            timesheet_id=timesheet_id,
            entry_type=payload.entry_type,
            title=payload.title,
            description=payload.description,
            category_key=payload.category_key,
            start_at=payload.start_at,
            end_at=payload.end_at,
            duration_minutes=payload.duration_minutes,
            break_minutes=payload.break_minutes,
            is_productive=payload.is_productive,
            source_module=payload.source_module,
            source_record_id=payload.source_record_id,
        )
        db.commit()
        db.refresh(entry)
        return TimesheetEntryResponse.model_validate(entry)
    except Exception:
        db.rollback()
        raise


@router.get("/{timesheet_id}/entries", response_model=list[TimesheetEntryResponse])
def get_timesheet_entries(
    timesheet_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List entries belonging to a timesheet visible to the current user."""
    entries = list_timesheet_entries(db, user, timesheet_id)
    return [TimesheetEntryResponse.model_validate(entry) for entry in entries]


@router.post("/{timesheet_id}/submit", response_model=TimesheetResponse)
def submit_one_timesheet(
    timesheet_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Submit an employee timesheet for the configured approval workflow."""
    try:
        sheet = submit_timesheet(db, user, timesheet_id)
        db.commit()
        db.refresh(sheet)
        return _serialize_timesheet(db, user, sheet)
    except Exception:
        db.rollback()
        raise


@router.post("/{timesheet_id}/decision", response_model=TimesheetResponse)
def decide_timesheet(
    timesheet_id: int,
    payload: TimesheetDecisionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approve or reject a submitted timesheet as its assigned Manager or tenant Admin."""
    try:
        sheet = review_timesheet(
            db,
            user,
            timesheet_id,
            decision=payload.decision,
            decision_reason=payload.decision_reason,
        )
        db.commit()
        db.refresh(sheet)
        return _serialize_timesheet(db, user, sheet)
    except Exception:
        db.rollback()
        raise
