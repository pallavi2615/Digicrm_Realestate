
"""Audit trail for attendance-related administrative and employee actions."""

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


class AttendanceAuditLog(Base):
    __tablename__ = "attendance_audit_logs"

    __table_args__ = (
        Index(
            "ix_attendance_audit_tenant_created",
            "tenant_id",
            "created_at",
        ),
        Index(
            "ix_attendance_audit_tenant_actor",
            "tenant_id",
            "actor_user_id",
            "created_at",
        ),
        Index(
            "ix_attendance_audit_entity",
            "tenant_id",
            "entity_type",
            "entity_id",
        ),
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

    actor_role = Column(String(50), nullable=True)

    action = Column(String(100), nullable=False)

    entity_type = Column(String(100), nullable=False)
    entity_id = Column(String(100), nullable=True)

    description = Column(Text, nullable=True)

    # Store relevant before/after values without secrets or unnecessary
    # sensitive personal information.
    old_values = Column(JSON, nullable=True)
    new_values = Column(JSON, nullable=True)

    reason = Column(Text, nullable=True)

    ip_address = Column(String(45), nullable=True)
    user_agent = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
