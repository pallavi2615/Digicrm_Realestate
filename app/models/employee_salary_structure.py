"""Effective-dated salary structure assigned to a tenant employee.

The employee identity is represented by the existing users table. Individual
earning and deduction allocations are stored in a separate salary-structure
component table so a structure can contain multiple payroll components.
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
    UniqueConstraint,
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.db.database import Base


class EmployeeSalaryStructure(Base):
    __tablename__ = "employee_salary_structures"

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'active', 'superseded', 'cancelled')",
            name="ck_employee_salary_structure_status",
        ),
        CheckConstraint(
            "effective_to IS NULL OR effective_to >= effective_from",
            name="ck_employee_salary_structure_effective_dates",
        ),
        CheckConstraint(
            "annual_ctc IS NULL OR annual_ctc >= 0",
            name="ck_employee_salary_structure_annual_ctc",
        ),
        CheckConstraint(
            "monthly_ctc IS NULL OR monthly_ctc >= 0",
            name="ck_employee_salary_structure_monthly_ctc",
        ),
        UniqueConstraint(
            "tenant_id",
            "user_id",
            "version_number",
            name="uq_employee_salary_structure_version",
        ),
        Index(
            "ix_employee_salary_structure_tenant_user",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_employee_salary_structure_tenant_status",
            "tenant_id",
            "status",
        ),
        Index(
            "ix_employee_salary_structure_effective_dates",
            "tenant_id",
            "user_id",
            "effective_from",
            "effective_to",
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

    # DigiCRM employees are users; do not introduce a parallel employee identity.
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    version_number = Column(Integer, nullable=False, default=1, server_default="1")

    structure_name = Column(String(150), nullable=False)
    currency = Column(String(3), nullable=False, default="INR", server_default="INR")

    effective_from = Column(Date, nullable=False)
    effective_to = Column(Date, nullable=True)

    annual_ctc = Column(Numeric(14, 2), nullable=True)
    monthly_ctc = Column(Numeric(14, 2), nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="draft",
        server_default="draft",
    )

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

    # Expose the allocated earning/deduction lines to API response schemas.
    components = relationship(
        "EmployeeSalaryStructureComponent",
        lazy="select",
        cascade="all, delete-orphan",
        order_by="EmployeeSalaryStructureComponent.display_order",
    )
