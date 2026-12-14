from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.sql import func

from app.db.database import Base


class TaskVocalWebhookEvent(Base):
    """Persist TaskVocal webhook deliveries for idempotent processing.

    The tenant is nullable because an incoming event must first be matched
    to a previously stored TaskVocal call reference. Never trust a tenant ID
    supplied by the webhook payload to establish tenant ownership.

    ``event_key`` is the stable provider event ID when TaskVocal supplies one.
    If the provider does not supply an event ID, the webhook handler must
    derive a deterministic key from the verified event data before inserting.
    """

    __tablename__ = "taskvocal_webhook_events"

    id = Column(Integer, primary_key=True, index=True)

    # Filled only after matching the call reference to a tenant-owned
    # CommunicationActivity record. Unknown/unmatched events remain NULL.
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Provider event identifier, or deterministic fallback key generated
    # by the webhook handler. Unique per provider to prevent duplicate work.
    event_key = Column(String(255), nullable=False)
    event_type = Column(String(100), nullable=False, index=True)

    # TaskVocal call_sid or equivalent provider reference, when available.
    provider_reference = Column(String(255), nullable=True, index=True)

    # Processing lifecycle: received, processing, processed, ignored, failed.
    status = Column(
        String(30),
        nullable=False,
        default="received",
        server_default="received",
        index=True,
    )

    # Store the parsed event body only after signature verification.
    # Do not put API keys, webhook secrets, or other credentials here.
    payload = Column(JSON, nullable=False)

    signature_verified = Column(
        # Integer is intentionally not used: this is a true boolean column.
        # Imported locally below to keep the SQLAlchemy declaration explicit.
        __import__("sqlalchemy").Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    attempts = Column(Integer, nullable=False, default=0, server_default="0")
    last_error = Column(Text, nullable=True)

    received_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    processed_at = Column(DateTime(timezone=True), nullable=True)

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

    __table_args__ = (
        UniqueConstraint(
            "event_key",
            name="uq_taskvocal_webhook_event_key",
        ),
        Index(
            "ix_taskvocal_webhook_tenant_status",
            "tenant_id",
            "status",
        ),
        Index(
            "ix_taskvocal_webhook_provider_reference",
            "provider_reference",
        ),
    )
