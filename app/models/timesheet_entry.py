"""Task-level and CRM-linked entries belonging to a daily timesheet.

Entries describe work performed during the attendance day. Their durations
are not automatically added to attendance worked minutes because they may
overlap with the attendance interval.
"""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.sql import func

from app.db.database import Base


class TimesheetEntry(Base):
    __tablename__ = "timesheet_entries"

    __table_args__ = (
        CheckConstraint(
            "entry_type IN ('manual', 'crm_activity', 'task')",
            name="ck_timesheet_entry_type",
        ),
        CheckConstraint(
            "duration_minutes >= 0",
            name="ck_timesheet_entry_duration_minutes",
        ),
        CheckConstraint(
            "break_minutes >= 0",
            name="ck_timesheet_entry_break_minutes",
        ),
        CheckConstraint(
            "end_at IS NULL OR start_at IS NULL OR end_at >= start_at",
            name="ck_timesheet_entry_time_order",
        ),
        Index(
            "ix_timesheet_entry_tenant_timesheet",
            "tenant_id",
            "timesheet_id",
        ),
        Index(
            "ix_timesheet_entry_tenant_user_time",
            "tenant_id",
            "user_id",
            "start_at",
        ),
        Index(
            "ix_timesheet_entry_tenant_source",
            "tenant_id",
            "source_module",
            "source_record_id",
        ),
        # HR tables are managed through pgAdmin in this project.
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    timesheet_id = Column(
        Integer,
        ForeignKey("timesheets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    entry_type = Column(
        String(20),
        nullable=False,
        default="manual",
        server_default="manual",
    )

    # Configurable tenant category, e.g. lead_follow_up, meeting, site_visit.
    category_key = Column(String(100), nullable=True)

    title = Column(String(200), nullable=False)

    description = Column(Text, nullable=True)

    start_at = Column(DateTime(timezone=True), nullable=True)

    end_at = Column(DateTime(timezone=True), nullable=True)

    duration_minutes = Column(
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

    is_productive = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Generic source reference avoids coupling this table to one CRM module.
    # source_record_id is text because source tables may use different key
    # types and can be added without altering this schema.
    source_module = Column(String(100), nullable=True)

    source_record_id = Column(String(100), nullable=True)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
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
