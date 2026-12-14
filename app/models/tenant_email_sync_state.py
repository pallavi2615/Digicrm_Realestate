"""Per-tenant IMAP mailbox synchronization cursor state."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    BigInteger,
    String,
    Text,
    UniqueConstraint,
    CheckConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class TenantEmailSyncState(Base):
    __tablename__ = "tenant_email_sync_states"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )

    integration_id = Column(
        Integer,
        ForeignKey("tenant_communication_integrations.id", ondelete="CASCADE"),
        nullable=False,
    )

    mailbox_folder = Column(
        String(255),
        nullable=False,
        default="INBOX",
        server_default="INBOX",
    )

    uid_validity = Column(BigInteger, nullable=True)

    last_processed_uid = Column(
        BigInteger,
        nullable=False,
        default=0,
        server_default="0",
    )

    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)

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
            "tenant_id",
            name="uq_tenant_email_sync_states_tenant",
        ),
        UniqueConstraint(
            "integration_id",
            name="uq_tenant_email_sync_states_integration",
        ),
        CheckConstraint(
            "last_processed_uid >= 0",
            name="ck_tenant_email_sync_states_last_uid",
        ),
        Index(
            "ix_tenant_email_sync_states_tenant",
            "tenant_id",
        ),
        Index(
            "ix_tenant_email_sync_states_integration",
            "integration_id",
        ),
    )
