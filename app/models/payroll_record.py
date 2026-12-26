"""Employee payroll result for a single monthly payroll cycle.

Amounts are stored as snapshots so later salary-structure or attendance changes
cannot silently rewrite a previously calculated payroll record.
"""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class PayrollRecord(Base):
    __tablename__ = "payroll_records"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "payroll_cycle_id",
            "user_id",
            name="uq_payroll_record_cycle_employee",
        ),
        CheckConstraint(
            "status IN ('draft', 'review', 'approved', 'finalized', 'on_hold')",
            name="ck_payroll_record_status",
        ),
        CheckConstraint(
            "working_days >= 0",
            name="ck_payroll_record_working_days",
        ),
        CheckConstraint(
            "paid_days >= 0",
            name="ck_payroll_record_paid_days",
        ),
        CheckConstraint(
            "lop_days >= 0",
            name="ck_payroll_record_lop_days",
        ),
        CheckConstraint(
            "gross_earnings >= 0",
            name="ck_payroll_record_gross_earnings",
        ),
        CheckConstraint(
            "total_deductions >= 0",
            name="ck_payroll_record_total_deductions",
        ),
        CheckConstraint(
            "net_pay >= 0",
            name="ck_payroll_record_net_pay",
        ),
        Index(
            "ix_payroll_record_tenant_employee",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_payroll_record_tenant_cycle_status",
            "tenant_id",
            "payroll_cycle_id",
            "status",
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

    payroll_cycle_id = Column(
        Integer,
        ForeignKey("payroll_cycles.id", ondelete="CASCADE"),
        nullable=False,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    salary_structure_id = Column(
        Integer,
        ForeignKey("employee_salary_structures.id", ondelete="RESTRICT"),
        nullable=True,
    )

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

    currency = Column(String(3), nullable=False, default="INR", server_default="INR")

    working_days = Column(Numeric(7, 2), nullable=False, default=0, server_default="0")
    paid_days = Column(Numeric(7, 2), nullable=False, default=0, server_default="0")
    lop_days = Column(Numeric(7, 2), nullable=False, default=0, server_default="0")
    overtime_minutes = Column(Integer, nullable=False, default=0, server_default="0")

    gross_earnings = Column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    total_deductions = Column(
        Numeric(14, 2), nullable=False, default=0, server_default="0"
    )
    net_pay = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")

    # Frozen breakdown of each earning/deduction and source inputs used.
    component_snapshot = Column(JSON, nullable=False, default=dict, server_default="{}")
    source_snapshot = Column(JSON, nullable=False, default=dict, server_default="{}")

    employee_note = Column(Text, nullable=True)
    internal_note = Column(Text, nullable=True)

    calculated_at = Column(DateTime(timezone=True), nullable=True)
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
