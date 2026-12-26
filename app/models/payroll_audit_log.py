"""Append-only audit history for payroll configuration and processing actions."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.sql import func

from app.db.database import Base


class PayrollAuditLog(Base):
    __tablename__ = "payroll_audit_logs"

    __table_args__ = (
        Index(
            "ix_payroll_audit_tenant_created",
            "tenant_id",
            "created_at",
        ),
        Index(
            "ix_payroll_audit_tenant_actor",
            "tenant_id",
            "actor_user_id",
        ),
        Index(
            "ix_payroll_audit_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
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

    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    action = Column(String(100), nullable=False)
    entity_type = Column(String(80), nullable=False)
    entity_id = Column(String(100), nullable=True)

    # Store only relevant before/after values; do not put passwords, bank
    # credentials, tokens, or other secrets in audit payloads.
    old_values = Column(JSON, nullable=True)
    new_values = Column(JSON, nullable=True)
    details = Column(Text, nullable=True)

    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(500), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
