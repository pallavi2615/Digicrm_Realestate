"""Itemized earning and deduction lines for an employee payroll record."""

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


class PayrollRecordComponent(Base):
    __tablename__ = "payroll_record_components"

    __table_args__ = (
        CheckConstraint(
            "component_type IN ('earning', 'deduction')",
            name="ck_payroll_record_component_type",
        ),
        CheckConstraint(
            "amount >= 0",
            name="ck_payroll_record_component_amount",
        ),
        UniqueConstraint(
            "payroll_record_id",
            "line_number",
            name="uq_payroll_record_component_line",
        ),
        Index(
            "ix_payroll_record_component_record",
            "payroll_record_id",
        ),
        Index(
            "ix_payroll_record_component_tenant",
            "tenant_id",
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

    payroll_record_id = Column(
        Integer,
        ForeignKey("payroll_records.id", ondelete="CASCADE"),
        nullable=False,
    )

    payroll_component_id = Column(
        Integer,
        ForeignKey("payroll_components.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Snapshot the code and name so historical payslips remain readable even
    # if the tenant later renames or deactivates the source component.
    component_code = Column(String(50), nullable=False)
    component_name = Column(String(150), nullable=False)
    component_type = Column(String(20), nullable=False)

    calculation_type = Column(String(20), nullable=True)
    calculation_base = Column(String(100), nullable=True)
    rate = Column(Numeric(14, 4), nullable=True)
    quantity = Column(Numeric(12, 4), nullable=True)
    amount = Column(Numeric(14, 2), nullable=False)

    line_number = Column(Integer, nullable=False, default=0, server_default="0")
    description = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

