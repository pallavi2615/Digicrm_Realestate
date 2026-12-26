"""System-generated daily attendance review and approval records."""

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


class AttendanceReview(Base):
    __tablename__ = "attendance_reviews"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "attendance_summary_id",
            name="uq_attendance_review_tenant_summary",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_attendance_review_status",
        ),
        Index(
            "ix_attendance_review_tenant_status_created",
            "tenant_id",
            "status",
            "created_at",
        ),
        Index(
            "ix_attendance_review_manager_status",
            "tenant_id",
            "assigned_manager_id",
            "status",
        ),
        Index(
            "ix_attendance_review_user_date",
            "tenant_id",
            "user_id",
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

    attendance_summary_id = Column(
        Integer,
        ForeignKey("attendance_summaries.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Matches AttendanceSummary.user_id and users.id.
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    # Matches AttendanceSummary.business_date (PostgreSQL DATE).
    business_date = Column(Date, nullable=False)

    # Snapshot of the employee's assigned Manager when the review is opened.
    assigned_manager_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    review_reason = Column(Text, nullable=False)

    reviewed_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    reviewed_by_role = Column(String(50), nullable=True)

    reviewed_at = Column(DateTime(timezone=True), nullable=True)

    decision_reason = Column(Text, nullable=True)

    # Set after notification rows have been created successfully.
    notifications_created_at = Column(DateTime(timezone=True), nullable=True)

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
