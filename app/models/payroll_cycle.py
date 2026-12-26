"""Monthly payroll processing cycle for a tenant."""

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


class PayrollCycle(Base):
    __tablename__ = "payroll_cycles"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "period_year",
            "period_month",
            name="uq_payroll_cycle_tenant_period",
        ),
        CheckConstraint(
            "period_month >= 1 AND period_month <= 12",
            name="ck_payroll_cycle_period_month",
        ),
        CheckConstraint(
            "period_year >= 2000 AND period_year <= 2200",
            name="ck_payroll_cycle_period_year",
        ),
        CheckConstraint(
            "status IN ('draft', 'processing', 'review', 'approved', "
            "'finalized', 'cancelled')",
            name="ck_payroll_cycle_status",
        ),
        CheckConstraint(
            "period_end >= period_start",
            name="ck_payroll_cycle_period_dates",
        ),
        Index(
            "ix_payroll_cycle_tenant_status",
            "tenant_id",
            "status",
        ),
        Index(
            "ix_payroll_cycle_tenant_period_dates",
            "tenant_id",
            "period_start",
            "period_end",
        ),
        # HR tables are created and maintained through pgAdmin in this project.
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    cycle_name = Column(String(120), nullable=False)
    period_year = Column(Integer, nullable=False)
    period_month = Column(Integer, nullable=False)

    period_start = Column(Date, nullable=False)
    period_end = Column(Date, nullable=False)
    payment_date = Column(Date, nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

    employee_count = Column(Integer, nullable=False, default=0, server_default="0")

    notes = Column(Text, nullable=True)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)
    finalized_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    finalized_at = Column(DateTime(timezone=True), nullable=True)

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
