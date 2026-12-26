from datetime import datetime
from typing import Any, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class EventCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    event_type: Optional[str] = "meeting"
    start_time: datetime
    end_time: Optional[datetime] = None
    all_day: Optional[bool] = False
    location: Optional[str] = None
    meeting_link: Optional[str] = None
    attendees: Optional[List[Any]] = Field(default_factory=list)
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None


class EventUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    event_type: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    all_day: Optional[bool] = None
    location: Optional[str] = None
    meeting_link: Optional[str] = None
    attendees: Optional[List[Any]] = None


class EventResponse(BaseModel):
    id: int
    tenant_id: int
    title: str
    description: Optional[str] = None
    event_type: str
    start_time: datetime
    end_time: Optional[datetime] = None
    all_day: bool
    location: Optional[str] = None
    meeting_link: Optional[str] = None
    attendees: Optional[List[Any]] = Field(default_factory=list)
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class CalendarItemResponse(BaseModel):
    """Unified read model for CRM events and projected Attendance holidays.

    Holiday items are read-only projections from attendance_holidays. Their
    `source` and `source_id` fields identify the underlying record without
    creating a duplicate row in calendar_events.
    """

    id: int
    tenant_id: int
    title: str
    description: Optional[str] = None
    event_type: str
    start_time: datetime
    end_time: Optional[datetime] = None
    all_day: bool = False
    location: Optional[str] = None
    meeting_link: Optional[str] = None
    attendees: List[Any] = Field(default_factory=list)
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    created_at: Optional[datetime] = None

    source: Literal["calendar_event", "attendance_holiday", "weekly_off"] = "calendar_event"
    source_id: Optional[int] = None
    is_read_only: bool = False
    is_optional: Optional[bool] = None
    holiday_scope: Optional[Literal["tenant", "branch"]] = None
    is_weekly_off: bool = False
    non_working_reason: Optional[Literal["weekly_off", "holiday"]] = None

    model_config = ConfigDict(from_attributes=True)
