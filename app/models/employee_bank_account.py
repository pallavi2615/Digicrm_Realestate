from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class EmployeeBankAccount(Base):
    """Encrypted employee bank details for payroll disbursement.

    Store only the encrypted account number and its last four digits.
    The confirmation value entered by the employee is UI validation only
    and must never be persisted.
    """

    __tablename__ = "employee_bank_accounts"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "employee_id",
            name="uq_employee_bank_account_tenant_employee",
        ),
        Index(
            "ix_employee_bank_account_tenant_employee",
            "tenant_id",
            "employee_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    employee_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    account_holder_name = Column(String(200), nullable=False)
    bank_name = Column(String(160), nullable=False)
    account_number_encrypted = Column(String(1024), nullable=False)
    account_number_last4 = Column(String(4), nullable=False)
    ifsc_code = Column(String(11), nullable=False, index=True)
    account_type = Column(String(20), nullable=False)

    created_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    updated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


__all__ = ["EmployeeBankAccount"]
