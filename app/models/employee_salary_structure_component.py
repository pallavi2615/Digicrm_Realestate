"""Earning and deduction allocations within an employee salary structure."""

from sqlalchemy import (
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


class EmployeeSalaryStructureComponent(Base):
    __tablename__ = "employee_salary_structure_components"

    __table_args__ = (
        UniqueConstraint(
            "salary_structure_id",
            "payroll_component_id",
            name="uq_salary_structure_component",
        ),
        CheckConstraint(
            "amount IS NULL OR amount >= 0",
            name="ck_salary_structure_component_amount",
        ),
        CheckConstraint(
            "percentage IS NULL OR (percentage >= 0 AND percentage <= 100)",
            name="ck_salary_structure_component_percentage",
        ),
        CheckConstraint(
            "calculation_type IS NULL OR calculation_type IN "
            "('fixed', 'percentage', 'formula')",
            name="ck_salary_structure_component_calculation_type",
        ),
        Index(
            "ix_salary_structure_component_structure",
            "salary_structure_id",
        ),
        Index(
            "ix_salary_structure_component_payroll_component",
            "payroll_component_id",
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

    salary_structure_id = Column(
        Integer,
        ForeignKey("employee_salary_structures.id", ondelete="CASCADE"),
        nullable=False,
    )

    payroll_component_id = Column(
        Integer,
        ForeignKey("payroll_components.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Optional overrides let an employee's allocation differ from the
    # reusable tenant-level component defaults.
    calculation_type = Column(String(20), nullable=True)
    amount = Column(Numeric(14, 2), nullable=True)
    percentage = Column(Numeric(7, 4), nullable=True)
    calculation_base = Column(String(100), nullable=True)
    formula_expression = Column(Text, nullable=True)

    display_order = Column(Integer, nullable=False, default=0, server_default="0")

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
