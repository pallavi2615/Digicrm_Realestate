
"""Short-lived, single-use WebAuthn authentication challenges."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
)
from sqlalchemy.sql import func

from app.db.database import Base


class AttendanceWebAuthnChallenge(Base):
    __tablename__ = "attendance_webauthn_challenges"

    __table_args__ = (
        CheckConstraint(
            "purpose IN ('registration', 'authentication')",
            name="ck_attendance_webauthn_challenge_purpose",
        ),
        Index(
            "ix_attendance_webauthn_challenge_tenant_user",
            "tenant_id",
            "user_id",
        ),
        Index(
            "ix_attendance_webauthn_challenge_expiry",
            "expires_at",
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

    challenge = Column(LargeBinary, nullable=False, unique=True)

    purpose = Column(String(30), nullable=False)

    # Bind the challenge to the intended browser origin and relying party.
    expected_origin = Column(String(500), nullable=False)
    expected_rp_id = Column(String(255), nullable=False)

    expires_at = Column(DateTime(timezone=True), nullable=False)

    consumed_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
