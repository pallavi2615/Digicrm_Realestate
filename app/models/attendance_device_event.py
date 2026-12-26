
"""Incoming events received from office biometric attendance devices."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceDeviceEvent(Base):
    __tablename__ = "attendance_device_events"

    __table_args__ = (
        UniqueConstraint(
            "integration_id",
            "external_event_id",
            name="uq_attendance_device_event_external_id",
        ),
        CheckConstraint(
            "processing_status IN "
            "('received', 'processing', 'processed', 'rejected', 'failed')",
            name="ck_attendance_device_event_processing_status",
        ),
        Index(
            "ix_attendance_device_event_tenant_received",
            "tenant_id",
            "received_at",
        ),
        Index(
            "ix_attendance_device_event_integration_status",
            "integration_id",
            "processing_status",
        ),
        Index(
            "ix_attendance_device_event_user_received",
            "tenant_id",
            "user_id",
            "received_at",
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
        ForeignKey("attendance_device_integrations.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    mapping_id = Column(
        Integer,
        ForeignKey("attendance_device_mappings.id", ondelete="SET NULL"),
        nullable=True,
    )

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    external_event_id = Column(String(255), nullable=False)

    external_device_id = Column(String(150), nullable=True)
    external_user_id = Column(String(150), nullable=True)

    event_type = Column(String(30), nullable=True)

    device_event_at = Column(DateTime(timezone=True), nullable=True)

    received_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    payload_hash = Column(LargeBinary, nullable=True)

    payload = Column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    processing_status = Column(
        String(20),
        nullable=False,
        default="received",
        server_default="received",
    )

    processed_at = Column(DateTime(timezone=True), nullable=True)

    resulting_punch_event_id = Column(
        Integer,
        ForeignKey("attendance_punch_events.id", ondelete="SET NULL"),
        nullable=True,
    )

    rejection_reason = Column(Text, nullable=True)
    processing_error = Column(Text, nullable=True)

    signature_verified = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
