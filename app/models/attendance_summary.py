
"""Daily calculated attendance summaries.

Punch events remain the source of truth. This table stores the calculated
daily result used by attendance registers, dashboards, and reports.
"""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    JSON,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceSummary(Base):
    __tablename__ = "attendance_summaries"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "business_date",
            name="uq_attendance_summary_tenant_user_date",
        ),
        CheckConstraint(
            "status IN ('pending', 'present', 'half_day', 'absent', 'on_leave', 'holiday', 'week_off')",
            name="ck_attendance_summary_status",
        ),
        CheckConstraint(
            "scheduled_working_minutes >= 0",
            name="ck_attendance_summary_scheduled_minutes",
        ),
        CheckConstraint(
            "worked_minutes >= 0",
            name="ck_attendance_summary_worked_minutes",
        ),
        CheckConstraint(
            "break_minutes >= 0",
            name="ck_attendance_summary_break_minutes",
        ),
        CheckConstraint(
            "late_minutes >= 0",
            name="ck_attendance_summary_late_minutes",
        ),
        CheckConstraint(
            "overtime_minutes >= 0",
            name="ck_attendance_summary_overtime_minutes",
        ),
        Index(
            "ix_attendance_summary_tenant_date",
            "tenant_id",
            "business_date",
        ),
        Index(
            "ix_attendance_summary_tenant_user_date",
            "tenant_id",
            "user_id",
            "business_date",
        ),
        Index(
            "ix_attendance_summary_tenant_status_date",
            "tenant_id",
            "status",
            "business_date",
        ),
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

    business_date = Column(Date, nullable=False, index=True)

    shift_assignment_id = Column(
        Integer,
        ForeignKey("attendance_shift_assignments.id", ondelete="SET NULL"),
        nullable=True,
    )

    policy_id = Column(
        Integer,
        ForeignKey("attendance_policies.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Daily attendance classification.
    # pending means the day has not yet been finalized.
    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    # Punch event references used to derive the first and last punch.
    first_punch_event_id = Column(
        Integer,
        ForeignKey("attendance_punch_events.id", ondelete="SET NULL"),
        nullable=True,
    )

    last_punch_event_id = Column(
        Integer,
        ForeignKey("attendance_punch_events.id", ondelete="SET NULL"),
        nullable=True,
    )

    first_check_in_at = Column(DateTime(timezone=True), nullable=True)
    last_check_out_at = Column(DateTime(timezone=True), nullable=True)

    # Calculated duration values, stored as whole minutes.
    scheduled_working_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    worked_minutes = Column(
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

    late_minutes = Column(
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

    is_late = Column(Boolean, nullable=False, default=False, server_default="false")
    is_half_day = Column(Boolean, nullable=False, default=False, server_default="false")
    missing_check_out = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    # Calculation and review metadata.
    calculation_version = Column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    calculated_at = Column(DateTime(timezone=True), nullable=True)

    review_required = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    review_reason = Column(String(500), nullable=True)

    calculation_details = Column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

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
