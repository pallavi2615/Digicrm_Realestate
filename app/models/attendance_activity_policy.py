
"""Tenant configuration for optional CRM-based work activity tracking."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceActivityPolicy(Base):
    __tablename__ = "attendance_activity_policies"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            name="uq_attendance_activity_policy_tenant",
        ),
        CheckConstraint(
            "inactivity_threshold_minutes > 0",
            name="ck_attendance_activity_inactivity_threshold",
        ),
        CheckConstraint(
            "tracking_interval_seconds > 0",
            name="ck_attendance_activity_tracking_interval",
        ),
        CheckConstraint(
            "lunch_duration_minutes >= 0",
            name="ck_attendance_activity_lunch_duration",
        ),
        CheckConstraint(
            "tea_break_duration_minutes >= 0",
            name="ck_attendance_activity_tea_duration",
        ),
        CheckConstraint(
            "work_end_time > work_start_time",
            name="ck_attendance_activity_work_time",
        ),
        Index(
            "ix_attendance_activity_policy_tenant_active",
            "tenant_id",
            "is_enabled",
        ),
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    is_enabled = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    work_start_time = Column(
        Time,
        nullable=False,
        default="09:00",
        server_default="09:00",
    )

    work_end_time = Column(
        Time,
        nullable=False,
        default="18:00",
        server_default="18:00",
    )

    lunch_duration_minutes = Column(
        Integer,
        nullable=False,
        default=45,
        server_default="45",
    )

    tea_break_duration_minutes = Column(
        Integer,
        nullable=False,
        default=15,
        server_default="15",
    )

    number_of_tea_breaks = Column(
        Integer,
        nullable=False,
        default=2,
        server_default="2",
    )

    inactivity_threshold_minutes = Column(
        Integer,
        nullable=False,
        default=15,
        server_default="15",
    )

    tracking_interval_seconds = Column(
        Integer,
        nullable=False,
        default=60,
        server_default="60",
    )

    # Controls which employees are included in activity tracking.
    # Supported configuration is interpreted by the service layer.
    tracking_scope = Column(
        String(20),
        nullable=False,
        default="all",
        server_default="all",
    )

    tracking_scope_config = Column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    # Configurable allowed timing windows and break definitions.
    allowed_timing_rules = Column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    break_rules = Column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )

    manager_visibility_enabled = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    executive_can_manage_breaks = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updated_by = Column(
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
