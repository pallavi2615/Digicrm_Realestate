"""Tenant-configurable payroll earning and deduction components.

Components define reusable payroll rules. Employee-specific values and effective
dates belong to EmployeeSalaryStructure, not to this tenant-level catalogue.
"""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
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


class PayrollComponent(Base):
    __tablename__ = "payroll_components"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "component_code",
            name="uq_payroll_component_tenant_code",
        ),
        CheckConstraint(
            "component_type IN ('earning', 'deduction')",
            name="ck_payroll_component_type",
        ),
        CheckConstraint(
            "calculation_type IN ('fixed', 'percentage', 'formula')",
            name="ck_payroll_component_calculation_type",
        ),
        CheckConstraint(
            "amount IS NULL OR amount >= 0",
            name="ck_payroll_component_amount_nonnegative",
        ),
        CheckConstraint(
            "percentage IS NULL OR (percentage >= 0 AND percentage <= 100)",
            name="ck_payroll_component_percentage_range",
        ),
        Index(
            "ix_payroll_component_tenant_active",
            "tenant_id",
            "is_active",
        ),
        Index(
            "ix_payroll_component_tenant_type",
            "tenant_id",
            "component_type",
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

    component_code = Column(String(50), nullable=False)
    component_name = Column(String(150), nullable=False)
    component_type = Column(String(20), nullable=False)

    calculation_type = Column(
        String(20),
        nullable=False,
        default="fixed",
        server_default="fixed",
    )

    # Used by fixed components. Employee-specific overrides are stored in the
    # employee salary structure component rows.
    amount = Column(Numeric(14, 2), nullable=True)

    # Used by percentage components. The calculation base identifies the
    # salary component or predefined base against which the percentage applies.
    percentage = Column(Numeric(7, 4), nullable=True)
    calculation_base = Column(String(100), nullable=True)

    # Formula components are evaluated by the payroll service using a
    # restricted, validated expression evaluator; never execute arbitrary code.
    formula_expression = Column(Text, nullable=True)

    is_taxable = Column(Boolean, nullable=False, default=False, server_default="false")
    is_statutory = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

    display_order = Column(Integer, nullable=False, default=0, server_default="0")
    description = Column(Text, nullable=True)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_by_user_id = Column(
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
