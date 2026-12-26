
"""WebAuthn credentials registered by tenant employees."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceWebAuthnCredential(Base):
    __tablename__ = "attendance_webauthn_credentials"

    __table_args__ = (
        UniqueConstraint(
            "credential_id",
            name="uq_attendance_webauthn_credential_id",
        ),
        CheckConstraint(
            "sign_count >= 0",
            name="ck_attendance_webauthn_sign_count",
        ),
        Index(
            "ix_attendance_webauthn_tenant_user",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_attendance_webauthn_tenant_active",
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

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Credential ID is an opaque identifier, not a private key.
    credential_id = Column(LargeBinary, nullable=False)

    # Public key only. Never store the authenticator's private key.
    public_key = Column(LargeBinary, nullable=False)

    sign_count = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    credential_name = Column(String(150), nullable=True)

    transports = Column(
        String(255),
        nullable=True,
    )

    aaguid = Column(String(64), nullable=True)

    backup_eligible = Column(
        Boolean,
        nullable=True,
    )

    backup_state = Column(
        Boolean,
        nullable=True,
    )

    is_active = Column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    last_used_at = Column(DateTime(timezone=True), nullable=True)

    registered_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    revoked_at = Column(DateTime(timezone=True), nullable=True)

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
