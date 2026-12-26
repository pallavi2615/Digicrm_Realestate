
"""Audited employee attendance correction requests."""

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


class AttendanceCorrection(Base):
    __tablename__ = "attendance_corrections"

    __table_args__ = (
        CheckConstraint(
            "correction_type IN "
            "('missed_check_in', 'missed_check_out', 'incorrect_time', 'other')",
            name="ck_attendance_correction_type",
        ),
        CheckConstraint(
            "requested_event_type IS NULL OR "
            "requested_event_type IN ('check_in', 'check_out')",
            name="ck_attendance_correction_event_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_attendance_correction_status",
        ),
        CheckConstraint(
            "manager_decision IS NULL OR "
            "manager_decision IN ('approved', 'rejected')",
            name="ck_attendance_correction_manager_decision",
        ),
        CheckConstraint(
            "admin_override_decision IS NULL OR "
            "admin_override_decision IN ('approved', 'rejected')",
            name="ck_attendance_correction_admin_decision",
        ),
        Index(
            "ix_attendance_correction_tenant_user_date",
            "tenant_id",
            "user_id",
            "business_date",
        ),
        Index(
            "ix_attendance_correction_tenant_status",
            "tenant_id",
            "status",
        ),
        Index(
            "ix_attendance_correction_manager",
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

    business_date = Column(Date, nullable=False, index=True)

    correction_type = Column(String(30), nullable=False)

    existing_punch_event_id = Column(
        Integer,
        ForeignKey("attendance_punch_events.id", ondelete="SET NULL"),
        nullable=True,
    )

    requested_event_type = Column(String(20), nullable=True)

    requested_at = Column(DateTime(timezone=True), nullable=True)

    reason = Column(Text, nullable=False)

    supporting_document_reference = Column(String(500), nullable=True)

    # Manager review: first-level approval.
    manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    manager_decision = Column(String(20), nullable=True)
    manager_decided_at = Column(DateTime(timezone=True), nullable=True)
    manager_reason = Column(Text, nullable=True)

    # Admin can override a manager decision with an audited reason.
    admin_override_decision = Column(String(20), nullable=True)

    admin_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    admin_decided_at = Column(DateTime(timezone=True), nullable=True)
    admin_reason = Column(Text, nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    # Populated when an approved correction creates a compensating
    # punch event. The original punch event is never overwritten.
    resulting_punch_event_id = Column(
        Integer,
        ForeignKey("attendance_punch_events.id", ondelete="SET NULL"),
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
