"""Pydantic schemas for Timesheet records, entries, approvals and policies."""

from datetime import date, datetime, time
from typing import List, Optional, Literal

from pydantic import BaseModel, ConfigDict, Field


TimesheetStatus = Literal["draft", "submitted", "approved", "rejected"]
TimesheetFrequency = Literal["daily", "weekly", "monthly"]
TimesheetEntryType = Literal["manual", "crm_activity", "task"]
TimesheetSourceType = Literal["attendance", "manual", "mixed"]


class TimesheetEntryBase(BaseModel):
    entry_type: TimesheetEntryType = "manual"
    category_key: Optional[str] = Field(default=None, max_length=100)
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    duration_minutes: int = Field(default=0, ge=0)
    break_minutes: int = Field(default=0, ge=0)
    is_productive: bool = True
    source_module: Optional[str] = Field(default=None, max_length=100)
    source_record_id: Optional[str] = Field(default=None, max_length=100)


class TimesheetEntryCreate(TimesheetEntryBase):
    pass


class TimesheetEntryUpdate(BaseModel):
    category_key: Optional[str] = Field(default=None, max_length=100)
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(default=None, ge=0)
    break_minutes: Optional[int] = Field(default=None, ge=0)
    is_productive: Optional[bool] = None


class TimesheetEntryResponse(TimesheetEntryBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    timesheet_id: int
    user_id: int
    created_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class TimesheetCreate(BaseModel):
    business_date: date
    employee_description: Optional[str] = None
    entries: List[TimesheetEntryCreate] = Field(default_factory=list)


class TimesheetUpdate(BaseModel):
    employee_description: Optional[str] = None
    entries: Optional[List[TimesheetEntryCreate]] = None


class TimesheetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    user_id: int
    attendance_summary_id: Optional[int] = None
    business_date: date
    assigned_manager_id: Optional[int] = None
    assigned_manager_at_submission_id: Optional[int] = None
    status: TimesheetStatus
    source_type: TimesheetSourceType
    attendance_worked_minutes: int
    break_minutes: int
    productive_minutes: int
    overtime_minutes: int
    employee_description: Optional[str] = None
    submitted_at: Optional[datetime] = None
    reviewed_by_user_id: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    decision_reason: Optional[str] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    entries: List[TimesheetEntryResponse] = Field(default_factory=list)


class TimesheetSubmitRequest(BaseModel):
    confirm: bool = True


class TimesheetDecisionRequest(BaseModel):
    decision: Literal["approved", "rejected"]
    decision_reason: Optional[str] = Field(default=None, max_length=2000)


class TimesheetPolicyBase(BaseModel):
    is_enabled: bool = True
    is_active: bool = True
    auto_generate_from_attendance: bool = True
    allow_manual_entries: bool = True
    allow_employee_edit_generated_entries: bool = False
    submission_frequency: TimesheetFrequency = "weekly"
    week_starts_on: int = Field(default=0, ge=0, le=6)
    submission_cutoff_days: int = Field(default=0, ge=0)
    require_manager_approval: bool = True
    allow_admin_approval: bool = True
    track_breaks: bool = True
    overtime_enabled: bool = True
    overtime_after_minutes: int = Field(default=0, ge=0)
    overtime_requires_approval: bool = True
    default_work_start_time: Optional[time] = None
    default_work_end_time: Optional[time] = None


class TimesheetPolicyCreate(TimesheetPolicyBase):
    pass


class TimesheetPolicyUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    is_active: Optional[bool] = None
    auto_generate_from_attendance: Optional[bool] = None
    allow_manual_entries: Optional[bool] = None
    allow_employee_edit_generated_entries: Optional[bool] = None
    submission_frequency: Optional[TimesheetFrequency] = None
    week_starts_on: Optional[int] = Field(default=None, ge=0, le=6)
    submission_cutoff_days: Optional[int] = Field(default=None, ge=0)
    require_manager_approval: Optional[bool] = None
    allow_admin_approval: Optional[bool] = None
    track_breaks: Optional[bool] = None
    overtime_enabled: Optional[bool] = None
    overtime_after_minutes: Optional[int] = Field(default=None, ge=0)
    overtime_requires_approval: Optional[bool] = None
    default_work_start_time: Optional[time] = None
    default_work_end_time: Optional[time] = None


class TimesheetPolicyResponse(TimesheetPolicyBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    created_by_user_id: Optional[int] = None
    updated_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
