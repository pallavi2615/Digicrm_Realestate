# from fastapi import APIRouter, Depends, HTTPException, Query, Request
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from typing import Optional, List
# from datetime import datetime, time, timedelta

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST        # ⭐
# from app.services.audit_service import AuditService
from app.services.attendance_activity_session_service import record_crm_activity                # ⭐
# from app.models.user import User
# from app.models.calendar_event import CalendarEvent
from app.models.attendance_holiday import AttendanceHoliday
# from app.schemas.calendar_event import EventCreate, EventUpdate, EventResponse, CalendarItemResponse

# router = APIRouter(prefix="/calendar", tags=["Calendar"])

# SUPER_ADMIN_ROLE = "super_admin"


# def _apply_tenant_filter(query, user: User):
#     if user.role != SA_CONST:
#         query = query.filter(CalendarEvent.tenant_id == user.tenant_id)
#     return query


# # ============ LIST ============
# @router.get("", response_model=List[EventResponse])
# def list_events(
#     start_date: Optional[datetime] = None,
#     end_date: Optional[datetime] = None,
#     event_type: Optional[str] = None,
#     user: User = Depends(require_feature_permission("calendar", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(CalendarEvent), user)
#     if start_date:
#         query = query.filter(CalendarEvent.start_time >= start_date)
#     if end_date:
#         query = query.filter(CalendarEvent.start_time <= end_date)
#     if event_type:
#         query = query.filter(CalendarEvent.event_type == event_type)
#     return query.order_by(CalendarEvent.start_time).all()


# # ============ GET SINGLE ============
# @router.get("/{event_id}", response_model=EventResponse)
# def get_event(
#     event_id: int,
#     user: User = Depends(require_feature_permission("calendar", "view")),
#     db: Session = Depends(get_db),
# ):
#     event = _apply_tenant_filter(
#         db.query(CalendarEvent), user
#     ).filter(CalendarEvent.id == event_id).first()
#     if not event:
#         raise HTTPException(404, "Event not found")
#     return event


# # ============ CREATE ============
# @router.post("", response_model=EventResponse, status_code=201)
# def create_event(
#     payload: EventCreate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("calendar", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     event = CalendarEvent(
#         tenant_id=user.tenant_id,
#         title=payload.title,
#         description=payload.description,
#         event_type=payload.event_type or "meeting",
#         start_time=payload.start_time,
#         end_time=payload.end_time,
#         all_day=payload.all_day or False,
#         location=payload.location,
#         meeting_link=payload.meeting_link,
#         attendees=payload.attendees or [],
#         created_by=user.id,
#         lead_id=payload.lead_id,
#         contact_id=payload.contact_id,
#     )
#     db.add(event)
#     db.flush()                                                     # ⭐

#     AuditService(db).log_created_obj(                              # ⭐
#         entity_obj=event,
#         tenant_id=user.tenant_id,
#         user=user,
#         request=request,
#     )

#     db.commit()
#     db.refresh(event)
#     return event


# # ============ UPDATE ============
# @router.put("/{event_id}", response_model=EventResponse)
# def update_event(
#     event_id: int,
#     payload: EventUpdate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("calendar", "edit")),
#     db: Session = Depends(get_db),
# ):
#     event = _apply_tenant_filter(
#         db.query(CalendarEvent), user
#     ).filter(CalendarEvent.id == event_id).first()
#     if not event:
#         raise HTTPException(404, "Event not found")

#     # Snapshot before
#     before = {c.name: getattr(event, c.name) for c in event.__table__.columns}  # ⭐

#     for key, value in payload.model_dump(exclude_unset=True).items():
#         setattr(event, key, value)
#     db.flush()                                                     # ⭐

#     # Snapshot after
#     after = {c.name: getattr(event, c.name) for c in event.__table__.columns}   # ⭐

#     svc = AuditService(db)                                         # ⭐
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])  # ⭐
#     if changes:                                                    # ⭐
#         svc.log_updated_obj(                                       # ⭐
#             entity_obj=event,
#             tenant_id=event.tenant_id,
#             user=user,
#             changes=changes,
#             request=request,
#         )

#     db.commit()
#     db.refresh(event)
#     return event


# # ============ DELETE ============
# @router.delete("/{event_id}", status_code=204)
# def delete_event(
#     event_id: int,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("calendar", "delete")),
#     db: Session = Depends(get_db),
# ):
#     event = _apply_tenant_filter(
#         db.query(CalendarEvent), user
#     ).filter(CalendarEvent.id == event_id).first()
#     if not event:
#         raise HTTPException(404, "Event not found")

#     AuditService(db).log_deleted_obj(                              # ⭐
#         entity_obj=event,
#         tenant_id=event.tenant_id,
#         user=user,
#         request=request,
#     )

#     db.delete(event)
#     db.commit()
#     return None



from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Optional, List
from datetime import datetime, time, timedelta

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import scope_query, ensure_can_view
from app.services.audit_service import AuditService
from app.models.user import User
from app.models.calendar_event import CalendarEvent
from app.models.attendance_holiday import AttendanceHoliday
from app.services.attendance_work_calendar_service import (
    get_tenant_weekly_off_rules,
    is_weekly_off,
)
from app.schemas.calendar_event import EventCreate, EventUpdate, EventResponse, CalendarItemResponse

router = APIRouter(prefix="/calendar", tags=["Calendar"])

SUPER_ADMIN_ROLE = "super_admin"
OWNER_FIELD = "created_by"


def _scope(query, user, db):
    """Role-based scoping for calendar events."""
    return scope_query(query, user, db, owner_field=OWNER_FIELD)


def _get_event_or_404(db: Session, event_id: int, user: User) -> CalendarEvent:
    event = db.query(CalendarEvent).filter(CalendarEvent.id == event_id).first()
    if not event:
        raise HTTPException(404, "Event not found")
    ensure_can_view(user, event, db, owner_field=OWNER_FIELD)
    return event


# ════════════════════════════════════════════════════════════
# LIST
# ════════════════════════════════════════════════════════════
@router.get("", response_model=List[CalendarItemResponse])
def list_events(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    event_type: Optional[str] = None,
    user: User = Depends(require_feature_permission("calendar", "view")),
    db: Session = Depends(get_db),
):
    """Return CRM calendar events together with published tenant holidays.

    Attendance holidays remain stored in attendance_holidays. They are projected
    into this response only; no duplicate calendar_events rows are created.
    """
    query = _scope(db.query(CalendarEvent), user, db)

    if start_date:
        query = query.filter(CalendarEvent.start_time >= start_date)
    if end_date:
        query = query.filter(CalendarEvent.start_time <= end_date)
    if event_type:
        query = query.filter(CalendarEvent.event_type == event_type)

    # Preserve the existing calendar-event response fields and add source metadata
    # so the frontend can distinguish editable CRM events from read-only holidays.
    items = []
    for event in query.order_by(CalendarEvent.start_time).all():
        items.append({
            "id": event.id,
            "tenant_id": event.tenant_id,
            "title": event.title,
            "description": event.description,
            "event_type": event.event_type,
            "start_time": event.start_time,
            "end_time": event.end_time,
            "all_day": event.all_day,
            "location": event.location,
            "meeting_link": event.meeting_link,
            "attendees": event.attendees or [],
            "lead_id": event.lead_id,
            "contact_id": event.contact_id,
            "created_at": event.created_at,
            "source": "calendar_event",
            "source_id": event.id,
            "is_read_only": False,
            "is_optional": None,
            "holiday_scope": None,
        })

    # Holidays are tenant-isolated and visible to all calendar viewers in that
    # tenant. The current User model has no branch assignment field, so only
    # tenant-wide holidays are projected here; branch mapping can be added when
    # the application's user-to-branch relationship is available.
    holiday_dates = set()
    if user.tenant_id and event_type in (None, "holiday", "weekly_off"):
        holiday_query = db.query(AttendanceHoliday).filter(
            AttendanceHoliday.tenant_id == user.tenant_id,
            AttendanceHoliday.scope == "tenant",
            AttendanceHoliday.status == "published",
        )
        if start_date:
            holiday_query = holiday_query.filter(
                AttendanceHoliday.holiday_date >= start_date.date()
            )
        if end_date:
            holiday_query = holiday_query.filter(
                AttendanceHoliday.holiday_date <= end_date.date()
            )

        holiday_rows = holiday_query.order_by(AttendanceHoliday.holiday_date).all()
        holiday_dates = {holiday.holiday_date for holiday in holiday_rows}

        for holiday in holiday_rows:
            # When the caller specifically asks for weekly offs, retain the
            # holiday dates for overlap suppression but do not return holidays.
            if event_type == "weekly_off":
                continue
            holiday_start = datetime.combine(holiday.holiday_date, time.min)
            items.append({
                # Negative IDs avoid collisions with positive calendar_event IDs.
                # source/source_id are the stable discriminator for the frontend.
                "id": -holiday.id,
                "tenant_id": holiday.tenant_id,
                "title": holiday.name,
                "description": holiday.description,
                "event_type": "holiday",
                "start_time": holiday_start,
                "end_time": None,
                "all_day": True,
                "location": None,
                "meeting_link": None,
                "attendees": [],
                "lead_id": None,
                "contact_id": None,
                "created_at": holiday.created_at,
                "source": "attendance_holiday",
                "source_id": holiday.id,
                "is_read_only": True,
                "is_optional": holiday.is_optional,
                "holiday_scope": holiday.scope,
            })

    # Weekly offs are generated from tenant settings, not stored as calendar
    # event rows. Require both bounds so an unbounded calendar request cannot
    # accidentally generate an unlimited series of dates.
    if (
        user.tenant_id
        and start_date is not None
        and end_date is not None
        and event_type in (None, "weekly_off")
    ):
        range_start = start_date.date()
        range_end = end_date.date()
        if range_end < range_start:
            raise HTTPException(422, "end_date cannot be earlier than start_date")

        weekly_off_rules = get_tenant_weekly_off_rules(db, user.tenant_id)
        current_day = range_start
        while current_day <= range_end:
            # A published holiday already represents this non-working date in
            # the unfiltered calendar, so avoid showing a duplicate item.
            if (
                current_day not in holiday_dates
                and is_weekly_off(current_day, weekly_off_rules)
            ):
                weekly_off_start = datetime.combine(current_day, time.min)
                items.append({
                    # Date-derived negative IDs avoid collisions with positive
                    # CRM event IDs and negative holiday IDs.
                    "id": -(1_000_000_000 + current_day.toordinal()),
                    "tenant_id": user.tenant_id,
                    "title": "Weekly Off",
                    "description": "Configured weekly non-working day.",
                    "event_type": "weekly_off",
                    "start_time": weekly_off_start,
                    "end_time": None,
                    "all_day": True,
                    "location": None,
                    "meeting_link": None,
                    "attendees": [],
                    "lead_id": None,
                    "contact_id": None,
                    "created_at": None,
                    "source": "weekly_off",
                    "source_id": None,
                    "is_read_only": True,
                    "is_optional": None,
                    "holiday_scope": None,
                    "is_weekly_off": True,
                    "non_working_reason": "weekly_off",
                })
            current_day += timedelta(days=1)

    items.sort(key=lambda item: item["start_time"] or datetime.min)
    return items


# ════════════════════════════════════════════════════════════
# GET SINGLE
# ════════════════════════════════════════════════════════════
@router.get("/{event_id}", response_model=EventResponse)
def get_event(
    event_id: int,
    user: User = Depends(require_feature_permission("calendar", "view")),
    db: Session = Depends(get_db),
):
    return _get_event_or_404(db, event_id, user)


# ════════════════════════════════════════════════════════════
# CREATE
# ════════════════════════════════════════════════════════════
@router.post("", response_model=EventResponse, status_code=201)
def create_event(
    payload: EventCreate,
    request: Request,
    user: User = Depends(require_feature_permission("calendar", "create")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    event = CalendarEvent(
        tenant_id=user.tenant_id,
        title=payload.title,
        description=payload.description,
        event_type=payload.event_type or "meeting",
        start_time=payload.start_time,
        end_time=payload.end_time,
        all_day=payload.all_day or False,
        location=payload.location,
        meeting_link=payload.meeting_link,
        attendees=payload.attendees or [],
        created_by=user.id,
        lead_id=payload.lead_id,
        contact_id=payload.contact_id,
    )
    db.add(event)
    db.flush()

    AuditService(db).log_created_obj(
        entity_obj=event, tenant_id=user.tenant_id, user=user, request=request,
    )

    record_crm_activity(
        db,
        user=user,
        module_name="calendar",
        action_name="calendar_event_created",
        description=f"Created calendar event: {event.title}.",
        event_reference=f"calendar_event:{event.id}:created",
        metadata={
            "event_id": event.id,
            "event_type": event.event_type,
            "lead_id": event.lead_id,
            "start_time": event.start_time.isoformat() if event.start_time else None,
        },
    )

    db.commit()
    db.refresh(event)
    return event


# ════════════════════════════════════════════════════════════
# UPDATE
# ════════════════════════════════════════════════════════════
@router.put("/{event_id}", response_model=EventResponse)
def update_event(
    event_id: int,
    payload: EventUpdate,
    request: Request,
    user: User = Depends(require_feature_permission("calendar", "edit")),
    db: Session = Depends(get_db),
):
    event = _get_event_or_404(db, event_id, user)

    before = {c.name: getattr(event, c.name) for c in event.__table__.columns}

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(event, key, value)
    db.flush()

    after = {c.name: getattr(event, c.name) for c in event.__table__.columns}

    svc = AuditService(db)
    changes = svc.diff(before, after, ignore_fields=["updated_at"])
    if changes:
        svc.log_updated_obj(
            entity_obj=event, tenant_id=event.tenant_id, user=user,
            changes=changes, request=request,
        )
        record_crm_activity(
            db,
            user=user,
            module_name="calendar",
            action_name="calendar_event_updated",
            description=f"Updated calendar event: {event.title}.",
            metadata={
                "event_id": event.id,
                "changed_fields": sorted(changes.keys()),
                "event_type": event.event_type,
            },
        )

    db.commit()
    db.refresh(event)
    return event


# ════════════════════════════════════════════════════════════
# DELETE
# ════════════════════════════════════════════════════════════
@router.delete("/{event_id}", status_code=204)
def delete_event(
    event_id: int,
    request: Request,
    user: User = Depends(require_feature_permission("calendar", "delete")),
    db: Session = Depends(get_db),
):
    event = _get_event_or_404(db, event_id, user)

    AuditService(db).log_deleted_obj(
        entity_obj=event, tenant_id=event.tenant_id, user=user, request=request,
    )

    record_crm_activity(
        db,
        user=user,
        module_name="calendar",
        action_name="calendar_event_deleted",
        description=f"Deleted calendar event: {event.title}.",
        metadata={
            "event_id": event.id,
            "event_type": event.event_type,
            "lead_id": event.lead_id,
        },
    )

    db.delete(event)
    db.commit()
    return None