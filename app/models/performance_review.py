from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.database import Base


class PerformanceReviewCycle(Base):
    """Tenant-scoped appraisal cycle configured by a Tenant Admin."""

    __tablename__ = "performance_review_cycles"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "name",
            "period_start",
            "period_end",
            name="uq_performance_cycle_tenant_name_period",
        ),
        Index("ix_performance_cycle_tenant_status", "tenant_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name = Column(String(160), nullable=False)
    description = Column(Text, nullable=True)
    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    self_assessment_deadline = Column(Date, nullable=True)
    manager_review_deadline = Column(Date, nullable=True)
    status = Column(String(30), nullable=False, default="draft", index=True)
    created_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    launched_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    reviews = relationship(
        "PerformanceReview",
        back_populates="cycle",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PerformanceGoal(Base):
    """A measurable goal owned by one employee within a tenant."""

    __tablename__ = "performance_goals"
    __table_args__ = (
        Index("ix_performance_goal_tenant_employee_status", "tenant_id", "employee_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(80), nullable=True)
    measurement_unit = Column(String(50), nullable=True)
    target_value = Column(Numeric(14, 2), nullable=True)
    achieved_value = Column(Numeric(14, 2), nullable=True)
    weightage = Column(Numeric(5, 2), nullable=True)
    start_date = Column(Date, nullable=False)
    due_date = Column(Date, nullable=True)
    status = Column(String(30), nullable=False, default="not_started", index=True)
    employee_notes = Column(Text, nullable=True)
    manager_notes = Column(Text, nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class PerformanceReview(Base):
    """Employee review with separate employee and assigned-manager sections."""

    __tablename__ = "performance_reviews"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "cycle_id",
            "employee_id",
            name="uq_performance_review_cycle_employee",
        ),
        Index("ix_performance_review_tenant_employee", "tenant_id", "employee_id"),
        Index("ix_performance_review_tenant_reviewer", "tenant_id", "reviewer_id"),
        Index("ix_performance_review_tenant_status", "tenant_id", "status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cycle_id = Column(
        Integer,
        ForeignKey("performance_review_cycles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reviewer_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    status = Column(String(30), nullable=False, default="not_started", index=True)

    # Employee self-assessment
    self_assessment = Column(Text, nullable=True)
    employee_strengths = Column(Text, nullable=True)
    employee_improvement_areas = Column(Text, nullable=True)
    employee_submitted_at = Column(DateTime(timezone=True), nullable=True)

    # Assigned Manager's assessment. API permissions must restrict this to the
    # employee's assigned Manager and Tenant Admin; peers must never see it.
    manager_summary = Column(Text, nullable=True)
    manager_strengths = Column(Text, nullable=True)
    manager_improvement_areas = Column(Text, nullable=True)
    manager_rating = Column(Numeric(4, 2), nullable=True)
    manager_submitted_at = Column(DateTime(timezone=True), nullable=True)

    # Admin-controlled finalization
    final_rating = Column(Numeric(4, 2), nullable=True)
    final_comments = Column(Text, nullable=True)
    finalized_by_user_id = Column(
        Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    finalized_at = Column(DateTime(timezone=True), nullable=True)

    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    employee_acknowledgement_note = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    cycle = relationship("PerformanceReviewCycle", back_populates="reviews")
    goals = relationship(
        "PerformanceReviewGoal",
        back_populates="review",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PerformanceReviewGoal(Base):
    """Snapshot/link between a review and the goals evaluated in that review."""

    __tablename__ = "performance_review_goals"
    __table_args__ = (
        UniqueConstraint(
            "review_id", "goal_id", name="uq_performance_review_goal_link"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    review_id = Column(
        Integer,
        ForeignKey("performance_reviews.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    goal_id = Column(
        Integer,
        ForeignKey("performance_goals.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    rating = Column(Numeric(4, 2), nullable=True)
    reviewer_comment = Column(Text, nullable=True)
    employee_comment = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    review = relationship("PerformanceReview", back_populates="goals")
    goal = relationship("PerformanceGoal")


class PerformanceFeedback(Base):
    """Structured feedback record. Visibility is controlled by the API service."""

    __tablename__ = "performance_feedback"
    __table_args__ = (
        Index("ix_performance_feedback_tenant_employee_created", "tenant_id", "employee_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    employee_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id = Column(
        Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    review_id = Column(
        Integer,
        ForeignKey("performance_reviews.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    feedback_type = Column(String(30), nullable=False, default="manager")
    visibility = Column(String(30), nullable=False, default="employee")
    rating = Column(Numeric(4, 2), nullable=True)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


__all__ = [
    "PerformanceReviewCycle",
    "PerformanceGoal",
    "PerformanceReview",
    "PerformanceReviewGoal",
    "PerformanceFeedback",
]
