
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendancePunchEvent(Base):
    __tablename__ = "attendance_punch_events"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "request_id",
            name="uq_attendance_punch_tenant_request",
        ),
        CheckConstraint(
            "event_type IN ('check_in', 'check_out')",
            name="ck_attendance_punch_event_type",
        ),
        CheckConstraint(
            "auth_source IN ('webauthn', 'biometric_device', 'manual')",
            name="ck_attendance_punch_auth_source",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90 AND latitude <= 90)",
            name="ck_attendance_punch_latitude",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180 AND longitude <= 180)",
            name="ck_attendance_punch_longitude",
        ),
        CheckConstraint(
            "gps_accuracy_m IS NULL OR gps_accuracy_m >= 0",
            name="ck_attendance_punch_gps_accuracy",
        ),
        CheckConstraint(
            "review_status IN ('not_required', 'pending', 'approved', 'rejected')",
            name="ck_attendance_punch_review_status",
        ),
        Index(
            "ix_attendance_punch_tenant_user_time",
            "tenant_id",
            "user_id",
            "server_received_at",
        ),
        Index(
            "ix_attendance_punch_tenant_business_date",
            "tenant_id",
            "business_date",
        ),
        Index(
            "ix_attendance_punch_review_status",
            "tenant_id",
            "review_status",
        ),
        Index(
            "ix_attendance_punch_shift_assignment",
            "shift_assignment_id",
        ),
        {
            "info": {"skip_create": True}
        },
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

    shift_assignment_id = Column(
        Integer,
        ForeignKey(
            "attendance_shift_assignments.id",
            ondelete="SET NULL",
        ),
        nullable=True,
    )

    # Event information
    event_type = Column(String(20), nullable=False)

    business_date = Column(Date, nullable=False, index=True)

    # Authentication source
    auth_source = Column(String(30), nullable=False)

    # Identifier only; never authentication proof.
    credential_reference = Column(String(512), nullable=True)
    device_reference = Column(String(255), nullable=True)

    # WebAuthn user verification result.
    # Does not identify fingerprint, face or PIN modality.
    user_verified = Column(Boolean, nullable=True)

    # GPS evidence
    latitude = Column(Numeric(10, 7), nullable=True)
    longitude = Column(Numeric(10, 7), nullable=True)
    gps_accuracy_m = Column(Numeric(10, 2), nullable=True)

    location_address = Column(String(1000), nullable=True)
    location_name = Column(String(255), nullable=True)

    location_captured_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    # Client timestamp and authoritative server timestamp
    client_captured_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    server_received_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Client-generated idempotency key
    request_id = Column(String(100), nullable=False)

    # Hardware event reference
    external_event_reference = Column(
        String(255),
        nullable=True,
    )

    # Review and integrity information
    review_status = Column(
        String(30),
        nullable=False,
        default="not_required",
        server_default="not_required",
    )

    review_reason = Column(String(1000), nullable=True)

    integrity_flags = Column(
        JSON,
        nullable=False,
        default=list,
        server_default="[]",
    )

    # Authorized manual entries
    recorded_by = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    manual_entry_reason = Column(
        String(1000),
        nullable=True,
    )

    # Request context
    ip_address = Column(String(45), nullable=True)
    user_agent = Column(String(1000), nullable=True)

    metadata_json = Column(
        JSON,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
