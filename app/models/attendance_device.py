
"""Office biometric device integrations and employee mappings."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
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


class AttendanceDeviceIntegration(Base):
    __tablename__ = "attendance_device_integrations"

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'connected', 'disconnected', 'error')",
            name="ck_attendance_device_integration_status",
        ),
        Index(
            "ix_attendance_device_integration_tenant_active",
            "tenant_id",
            "is_active",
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

    name = Column(String(150), nullable=False)

    provider = Column(String(80), nullable=False)

    integration_type = Column(
        String(30),
        nullable=False,
        default="webhook",
        server_default="webhook",
    )

    # Reference to credentials held in the application's secure
    # credential storage. Never store plaintext API secrets here.
    credentials_reference = Column(String(255), nullable=True)

    # Store only a hash of the webhook secret, never the raw secret.
    webhook_secret_hash = Column(String(255), nullable=True)

    status = Column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    last_verified_at = Column(DateTime(timezone=True), nullable=True)
    last_event_received_at = Column(DateTime(timezone=True), nullable=True)

    last_error = Column(Text, nullable=True)

    created_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    updated_by = Column(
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


class AttendanceDeviceMapping(Base):
    __tablename__ = "attendance_device_mappings"

    __table_args__ = (
        UniqueConstraint(
            "integration_id",
            "external_device_id",
            "external_user_id",
            name="uq_attendance_device_mapping_external_user",
        ),
        Index(
            "ix_attendance_device_mapping_tenant_user",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_attendance_device_mapping_integration_active",
            "integration_id",
            "is_active",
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

    integration_id = Column(
        Integer,
        ForeignKey("attendance_device_integrations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    external_device_id = Column(String(150), nullable=False)
    external_user_id = Column(String(150), nullable=False)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    branch_reference = Column(String(100), nullable=True)

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    mapped_by = Column(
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
