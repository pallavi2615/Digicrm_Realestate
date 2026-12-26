"""Variable payroll inputs submitted for inclusion in a payroll cycle.

Examples include incentives, commissions, reimbursements, bonuses, and
one-time deductions. Approved inputs are consumed by payroll calculation;
they do not directly modify an employee's salary structure.
"""

from sqlalchemy import (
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
)
from sqlalchemy.sql import func

from app.db.database import Base


class PayrollInput(Base):
    __tablename__ = "payroll_inputs"

    __table_args__ = (
        CheckConstraint(
            "input_type IN ('earning', 'deduction', 'reimbursement')",
            name="ck_payroll_input_type",
        ),
        CheckConstraint(
            "status IN ('draft', 'submitted', 'approved', 'rejected', 'applied', 'cancelled')",
            name="ck_payroll_input_status",
        ),
        CheckConstraint(
            "amount > 0",
            name="ck_payroll_input_amount_positive",
        ),
        Index(
            "ix_payroll_input_tenant_employee_status",
            "tenant_id",
            "user_id",
            "status",
        ),
        Index(
            "ix_payroll_input_tenant_period",
            "tenant_id",
            "payroll_cycle_id",
        ),
        Index(
            "ix_payroll_input_tenant_effective_date",
            "tenant_id",
            "effective_date",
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

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    payroll_cycle_id = Column(
        Integer,
        ForeignKey("payroll_cycles.id", ondelete="SET NULL"),
        nullable=True,
    )

    payroll_component_id = Column(
        Integer,
        ForeignKey("payroll_components.id", ondelete="SET NULL"),
        nullable=True,
    )

    input_type = Column(String(20), nullable=False)
    input_code = Column(String(50), nullable=True)
    title = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)

    amount = Column(Numeric(14, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="INR", server_default="INR")
    effective_date = Column(Date, nullable=False)

    # Optional provenance for CRM commissions, approved timesheets, or other
    # source records. Keep as descriptive identifiers to avoid hard coupling
    # to modules whose source tables may evolve independently.
    source_module = Column(String(80), nullable=True)
    source_record_id = Column(String(100), nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

    submitted_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_at = Column(DateTime(timezone=True), nullable=True)

    approved_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = Column(DateTime(timezone=True), nullable=True)

    rejected_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    rejected_at = Column(DateTime(timezone=True), nullable=True)
    decision_reason = Column(Text, nullable=True)

    applied_payroll_record_id = Column(
        Integer,
        ForeignKey("payroll_records.id", ondelete="SET NULL"),
        nullable=True,
    )
    applied_at = Column(DateTime(timezone=True), nullable=True)

    created_by_user_id = Column(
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
