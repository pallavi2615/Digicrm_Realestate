
"""Attendance leave types and employee leave applications."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceLeaveType(Base):
    __tablename__ = "attendance_leave_types"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "code",
            name="uq_attendance_leave_type_tenant_code",
        ),
        CheckConstraint(
            "annual_quota IS NULL OR annual_quota >= 0",
            name="ck_attendance_leave_type_annual_quota",
        ),
        CheckConstraint(
            "max_consecutive_days IS NULL OR max_consecutive_days > 0",
            name="ck_attendance_leave_type_max_consecutive_days",
        ),
        Index(
            "ix_attendance_leave_type_tenant_active",
            "tenant_id",
            "is_active",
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

    name = Column(String(100), nullable=False)
    code = Column(String(30), nullable=False)
    description = Column(Text, nullable=True)

    annual_quota = Column(Numeric(7, 2), nullable=True)

    is_paid = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    requires_approval = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    requires_document = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    max_consecutive_days = Column(Integer, nullable=True)

    allow_carry_forward = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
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


class AttendanceLeaveRequest(Base):
    __tablename__ = "attendance_leave_requests"

    __table_args__ = (
        CheckConstraint(
            "end_date >= start_date",
            name="ck_attendance_leave_request_date_range",
        ),
        CheckConstraint(
            "total_days > 0",
            name="ck_attendance_leave_request_total_days",
        ),
        CheckConstraint(
            "status IN ('pending', 'manager_approved', 'approved', "
            "'rejected', 'cancelled')",
            name="ck_attendance_leave_request_status",
        ),
        CheckConstraint(
            "manager_decision IS NULL OR "
            "manager_decision IN ('approved', 'rejected')",
            name="ck_attendance_leave_request_manager_decision",
        ),
        CheckConstraint(
            "admin_decision IS NULL OR "
            "admin_decision IN ('approved', 'rejected')",
            name="ck_attendance_leave_request_admin_decision",
        ),
        Index(
            "ix_attendance_leave_request_tenant_user_dates",
            "tenant_id",
            "user_id",
            "start_date",
            "end_date",
        ),
        Index(
            "ix_attendance_leave_request_tenant_status",
            "tenant_id",
            "status",
        ),
        Index(
            "ix_attendance_leave_request_manager",
            "tenant_id",
            "manager_id",
            "status",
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

    leave_type_id = Column(
        Integer,
        ForeignKey("attendance_leave_types.id", ondelete="RESTRICT"),
        nullable=False,
    )

    start_date = Column(Date, nullable=False)
    end_date = Column(Date, nullable=False)

    total_days = Column(Numeric(7, 2), nullable=False)

    reason = Column(Text, nullable=False)

    supporting_document_reference = Column(
        String(500),
        nullable=True,
    )

    manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    manager_decision = Column(String(20), nullable=True)
    manager_decided_at = Column(DateTime(timezone=True), nullable=True)
    manager_reason = Column(Text, nullable=True)

    admin_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    admin_decision = Column(String(20), nullable=True)
    admin_decided_at = Column(DateTime(timezone=True), nullable=True)
    admin_reason = Column(Text, nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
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
