"""Tenant-level configuration for timesheet generation and approval."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class TimesheetPolicy(Base):
    __tablename__ = "timesheet_policies"

    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_timesheet_policy_tenant"),
        CheckConstraint(
            "submission_frequency IN ('daily', 'weekly', 'monthly')",
            name="ck_timesheet_policy_submission_frequency",
        ),
        CheckConstraint(
            "week_starts_on >= 0 AND week_starts_on <= 6",
            name="ck_timesheet_policy_week_starts_on",
        ),
        CheckConstraint(
            "submission_cutoff_days >= 0",
            name="ck_timesheet_policy_submission_cutoff",
        ),
        CheckConstraint(
            "overtime_after_minutes >= 0",
            name="ck_timesheet_policy_overtime_threshold",
        ),
        Index("ix_timesheet_policy_tenant_active", "tenant_id", "is_active"),
        # HR tables in this project are created and maintained through pgAdmin.
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    is_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

    # Attendance-derived entries and manual task entries are independently configurable.
    auto_generate_from_attendance = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    allow_manual_entries = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    allow_employee_edit_generated_entries = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    submission_frequency = Column(
        String(20), nullable=False, default="weekly", server_default="weekly"
    )
    week_starts_on = Column(Integer, nullable=False, default=0, server_default="0")
    submission_cutoff_days = Column(
        Integer, nullable=False, default=0, server_default="0"
    )

    require_manager_approval = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    allow_admin_approval = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    track_breaks = Column(Boolean, nullable=False, default=True, server_default="true")
    overtime_enabled = Column(Boolean, nullable=False, default=True, server_default="true")
    overtime_after_minutes = Column(
        Integer, nullable=False, default=0, server_default="0"
    )
    overtime_requires_approval = Column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    default_work_start_time = Column(Time, nullable=True)
    default_work_end_time = Column(Time, nullable=True)

    created_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
