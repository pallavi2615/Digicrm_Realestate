
"""Tenant-level attendance authentication and GPS policies."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendancePolicy(Base):
    __tablename__ = "attendance_policies"

    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            name="uq_attendance_policy_tenant",
        ),
        CheckConstraint(
            "gps_accuracy_threshold_m > 0",
            name="ck_attendance_policy_gps_accuracy",
        ),
        CheckConstraint(
            "location_retention_days >= 0",
            name="ck_attendance_policy_location_retention",
        ),
        Index(
            "ix_attendance_policy_tenant_active",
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
        unique=True,
        index=True,
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # Authentication methods
    webauthn_enabled = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    biometric_device_enabled = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    pin_fallback_allowed = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    require_user_verification = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    allow_multiple_auth_methods = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    # GPS requirements
    require_gps_on_checkin = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    require_gps_on_checkout = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    gps_accuracy_threshold_m = Column(
        Numeric(8, 2),
        nullable=False,
        default=100,
        server_default="100",
    )

    flag_poor_gps_accuracy = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    reverse_geocoding_enabled = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    location_retention_days = Column(
        Integer,
        nullable=False,
        default=365,
        server_default="365",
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
