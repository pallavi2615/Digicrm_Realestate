
"""Daily employee work activity session and current status."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceActivitySession(Base):
    __tablename__ = "attendance_activity_sessions"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "business_date",
            name="uq_attendance_activity_session_tenant_user_date",
        ),
        CheckConstraint(
            "current_status IN "
            "('not_started', 'working', 'lunch', 'tea_break_1', "
            "'tea_break_2', 'other_break', 'ended')",
            name="ck_attendance_activity_session_status",
        ),
        CheckConstraint(
            "worked_minutes >= 0",
            name="ck_attendance_activity_session_worked_minutes",
        ),
        CheckConstraint(
            "break_minutes >= 0",
            name="ck_attendance_activity_session_break_minutes",
        ),
        Index(
            "ix_attendance_activity_session_tenant_date",
            "tenant_id",
            "business_date",
        ),
        Index(
            "ix_attendance_activity_session_tenant_status",
            "tenant_id",
            "current_status",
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
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    attendance_summary_id = Column(
        Integer,
        ForeignKey("attendance_summaries.id", ondelete="SET NULL"),
        nullable=True,
    )

    business_date = Column(Date, nullable=False)

    current_status = Column(
        String(30),
        nullable=False,
        default="not_started",
        server_default="not_started",
    )

    state_started_at = Column(DateTime(timezone=True), nullable=True)

    work_started_at = Column(DateTime(timezone=True), nullable=True)

    last_crm_activity_at = Column(DateTime(timezone=True), nullable=True)

    last_event_id = Column(
        Integer,
        ForeignKey("attendance_activity_events.id", ondelete="SET NULL"),
        nullable=True,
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

    ended_at = Column(DateTime(timezone=True), nullable=True)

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
