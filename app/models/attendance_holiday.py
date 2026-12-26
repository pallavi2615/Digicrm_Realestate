
"""Tenant and branch-specific attendance holidays."""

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
    Text,
    text,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceHoliday(Base):
    __tablename__ = "attendance_holidays"

    __table_args__ = (
        CheckConstraint(
            "scope IN ('tenant', 'branch')",
            name="ck_attendance_holiday_scope",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'cancelled')",
            name="ck_attendance_holiday_status",
        ),
        CheckConstraint(
            "(scope = 'tenant' AND branch_reference IS NULL) "
            "OR "
            "(scope = 'branch' AND branch_reference IS NOT NULL)",
            name="ck_attendance_holiday_branch_scope",
        ),
        Index(
            "uq_attendance_holiday_tenant_date",
            "tenant_id",
            "holiday_date",
            unique=True,
            postgresql_where=text("scope = 'tenant'"),
        ),
        Index(
            "uq_attendance_holiday_branch_date",
            "tenant_id",
            "holiday_date",
            "branch_reference",
            unique=True,
            postgresql_where=text("scope = 'branch'"),
        ),
        Index(
            "ix_attendance_holiday_tenant_date",
            "tenant_id",
            "holiday_date",
        ),
        Index(
            "ix_attendance_holiday_tenant_status_date",
            "tenant_id",
            "status",
            "holiday_date",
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

    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)

    holiday_date = Column(Date, nullable=False, index=True)

    scope = Column(
        String(20),
        nullable=False,
        default="tenant",
        server_default="tenant",
    )

    branch_reference = Column(String(100), nullable=True)

    is_optional = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

    source = Column(
        String(30),
        nullable=False,
        default="manual",
        server_default="manual",
    )

    import_batch_reference = Column(String(100), nullable=True)

    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    published_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    published_at = Column(DateTime(timezone=True), nullable=True)

    cancelled_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    cancellation_reason = Column(Text, nullable=True)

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
