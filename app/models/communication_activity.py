
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    JSON,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class CommunicationActivity(Base):
    __tablename__ = "communication_activities"

    __table_args__ = (
        Index(
            "ix_communication_activities_tenant_lead",
            "tenant_id",
            "lead_id",
        ),
        Index(
            "ix_communication_activities_tenant_channel",
            "tenant_id",
            "channel",
        ),
        Index(
            "ix_communication_activities_provider_reference",
            "provider",
            "provider_reference",
        ),
        Index(
            "ix_communication_activities_created_at",
            "created_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    initiated_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    assigned_to_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Communication channel: call, whatsapp, email
    channel = Column(String(30), nullable=False, index=True)

    # Current integrations are primarily outbound.
    direction = Column(String(20), nullable=False, default="outbound")

    # dialshree, pipebot, smtp
    provider = Column(String(50), nullable=False, index=True)

    # initiated, submitted, accepted, ringing, connected,
    # completed, delivered, read, failed, unanswered, etc.
    status = Column(String(40), nullable=False, default="initiated", index=True)

    # Provider-specific call/message/email reference.
    provider_reference = Column(String(255), nullable=True)

    # Destination phone number or email address.
    recipient = Column(String(255), nullable=True)

    # Email subject or optional communication title.
    subject = Column(String(500), nullable=True)

    # Message/email content or internal call notes.
    content = Column(Text, nullable=True)

    # Call-specific fields.
    call_disposition = Column(String(100), nullable=True)
    duration_seconds = Column(Integer, nullable=True)

    # Provider's current status or response message.
    provider_status = Column(String(100), nullable=True)

    # Failure details, if any.
    error_message = Column(Text, nullable=True)

    # Provider event identifiers and additional non-secret metadata.
    metadata_json = Column(JSON, nullable=True)

    attempted_at = Column(DateTime(timezone=True), nullable=True)
    provider_accepted_at = Column(DateTime(timezone=True), nullable=True)
    connected_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    delivered_at = Column(DateTime(timezone=True), nullable=True)
    read_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
