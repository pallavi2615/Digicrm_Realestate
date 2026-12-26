"""Daily employee timesheet header and approval state.

AttendanceSummary remains the source of truth for attendance-derived working
and break durations. Task-level time is stored separately in TimesheetEntry;
these values must not be added to attendance minutes unless a future policy
explicitly defines that calculation.
"""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class Timesheet(Base):
    __tablename__ = "timesheets"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "business_date",
            name="uq_timesheet_tenant_user_date",
        ),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'rejected')",
            name="ck_timesheet_status",
        ),
        CheckConstraint(
            "source_type IN ('attendance', 'manual', 'mixed')",
            name="ck_timesheet_source_type",
        ),
        CheckConstraint(
            "attendance_worked_minutes >= 0",
            name="ck_timesheet_attendance_worked_minutes",
        ),
        CheckConstraint(
            "break_minutes >= 0",
            name="ck_timesheet_break_minutes",
        ),
        CheckConstraint(
            "productive_minutes >= 0",
            name="ck_timesheet_productive_minutes",
        ),
        CheckConstraint(
            "overtime_minutes >= 0",
            name="ck_timesheet_overtime_minutes",
        ),
        Index(
            "ix_timesheet_tenant_date",
            "tenant_id",
            "business_date",
        ),
        Index(
            "ix_timesheet_tenant_user_date",
            "tenant_id",
            "user_id",
            "business_date",
        ),
        Index(
            "ix_timesheet_tenant_status_date",
            "tenant_id",
            "status",
            "business_date",
        ),
        Index(
            "ix_timesheet_tenant_manager_status",
            "tenant_id",
            "assigned_manager_id",
            "status",
        ),
        # Attendance tables in this project use manually managed pgAdmin DDL.
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # One daily timesheet may optionally be linked to its finalized attendance
    # summary. The unique employee/date constraint prevents duplicate headers.
    attendance_summary_id = Column(
        Integer,
        ForeignKey("attendance_summaries.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    business_date = Column(Date, nullable=False, index=True)

    assigned_manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

    source_type = Column(
        String(20),
        nullable=False,
        default="attendance",
        server_default="attendance",
    )

    # Snapshot of attendance-derived durations. Do not add task-entry minutes
    # to this value: task entries may describe work already inside attendance.
    attendance_worked_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    break_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    # Sum of task/activity entries marked productive. This is an analytical
    # measure and can overlap with attendance_worked_minutes.
    productive_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    overtime_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    employee_description = Column(Text, nullable=True)

    submitted_at = Column(DateTime(timezone=True), nullable=True)

    assigned_manager_at_submission_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    reviewed_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    decision_reason = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
