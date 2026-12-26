
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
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


class AttendanceShiftTemplate(Base):
    __tablename__ = "attendance_shift_templates"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "name",
            "version",
            name="uq_attendance_shift_template_tenant_name_version",
        ),
        CheckConstraint(
            "version >= 1",
            name="ck_attendance_shift_template_version_positive",
        ),
        CheckConstraint(
            "grace_period_minutes >= 0",
            name="ck_attendance_shift_grace_nonnegative",
        ),
        CheckConstraint(
            "minimum_working_minutes >= 0",
            name="ck_attendance_shift_minimum_work_nonnegative",
        ),
        CheckConstraint(
            "half_day_working_minutes >= 0",
            name="ck_attendance_shift_half_day_work_nonnegative",
        ),
        CheckConstraint(
            "half_day_working_minutes <= minimum_working_minutes",
            name="ck_attendance_shift_half_day_not_above_full_day",
        ),
        Index(
            "ix_attendance_shift_templates_tenant_active",
            "tenant_id",
            "is_active",
        ),
        {
            "info": {"skip_create": True}
        },
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name = Column(String(150), nullable=False)
    description = Column(String(500), nullable=True)

    # Each published change creates a new version.
    version = Column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )

    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)

    crosses_midnight = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    grace_period_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    minimum_working_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    # Completed minutes at or above this threshold qualify as half-day.
    # A value of 0 preserves legacy behaviour until the tenant configures it.
    half_day_working_minutes = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    # Example:
    # [
    #   {"name": "Lunch", "duration_minutes": 45, "paid": false},
    #   {"name": "Tea Break", "duration_minutes": 15, "paid": true}
    # ]
    break_rules = Column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )

    is_active = Column(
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


class AttendanceShiftAssignment(Base):
    __tablename__ = "attendance_shift_assignments"

    __table_args__ = (
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_attendance_shift_assignment_date_range",
        ),
        Index(
            "ix_attendance_shift_assignments_tenant_user",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_attendance_shift_assignments_template",
            "shift_template_id",
        ),
        Index(
            "ix_attendance_shift_assignments_effective_dates",
            "effective_from",
            "effective_to",
        ),
        {
            "info": {"skip_create": True}
        },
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

    shift_template_id = Column(
        Integer,
        ForeignKey("attendance_shift_templates.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    assigned_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    notes = Column(String(500), nullable=True)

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
