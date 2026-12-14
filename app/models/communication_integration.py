
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    JSON,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class TenantCommunicationIntegration(Base):
    """
    Stores communication provider configuration separately for each tenant.

    Supported providers:
        - dialshree
        - pipebot
        - smtp

    Credentials must be encrypted before being saved in
    credentials_encrypted. Encryption/decryption will be implemented
    in the dedicated security layer.
    """

    __tablename__ = "tenant_communication_integrations"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    provider = Column(String(50), nullable=False)

    is_enabled = Column(Boolean, nullable=False, default=False, server_default="false")

    # Encrypted provider credentials only. Never store plaintext secrets here.
    credentials_encrypted = Column(Text, nullable=True)

    # Non-secret configuration such as API base URL, source, campaign,
    # sender details and provider-specific options.
    settings = Column(JSON, nullable=False, default=dict)

    # Examples: not_configured, pending, connected, error, disabled.
    connection_status = Column(
        String(30),
        nullable=False,
        default="not_configured",
        server_default="not_configured",
    )

    last_verified_at = Column(DateTime(timezone=True), nullable=True)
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
            "provider",
            name="uq_tenant_communication_provider",
        ),
        Index(
            "ix_tenant_communication_provider_enabled",
            "tenant_id",
            "provider",
            "is_enabled",
        ),
    )


class DialShreeAgentMapping(Base):
    """
    Maps a DigiCRM user to their corresponding DialShree agent username.

    A user can have only one active mapping per tenant, and a DialShree
    agent username cannot be assigned to multiple DigiCRM users within
    the same tenant.
    """

    __tablename__ = "dialshree_agent_mappings"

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

    agent_user = Column(String(50), nullable=False)

    is_active = Column(Boolean, nullable=False, default=True, server_default="true")

    # Optional provider-specific information.
    metadata_json = Column(JSON, nullable=False, default=dict)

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
            "user_id",
            name="uq_dialshree_mapping_tenant_user",
        ),
        UniqueConstraint(
            "tenant_id",
            "agent_user",
            name="uq_dialshree_mapping_tenant_agent",
        ),
        Index(
            "ix_dialshree_mapping_tenant_active",
            "tenant_id",
            "is_active",
        ),
    )


class ExternalLeadMapping(Base):
    """
    Maps a DigiCRM lead to a lead record maintained by an external provider.

    This prevents assumptions that DigiCRM lead IDs and provider lead IDs
    are identical.

    The provider field allows this mapping structure to be reused by
    DialShree and future communication/CRM providers.
    """

    __tablename__ = "external_lead_mappings"

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    provider = Column(String(50), nullable=False)

    external_lead_id = Column(String(150), nullable=False)

    # Useful for DialShree list and campaign association.
    external_list_id = Column(String(100), nullable=True)
    external_campaign_id = Column(String(100), nullable=True)

    sync_status = Column(
        String(30),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    last_synced_at = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(Text, nullable=True)

    metadata_json = Column(JSON, nullable=False, default=dict)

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
            "provider",
            "lead_id",
            name="uq_external_lead_mapping_tenant_provider_lead",
        ),
        UniqueConstraint(
            "tenant_id",
            "provider",
            "external_lead_id",
            name="uq_external_lead_mapping_provider_external_id",
        ),
        Index(
            "ix_external_lead_mapping_tenant_provider",
            "tenant_id",
            "provider",
        ),
        Index(
            "ix_external_lead_mapping_sync_status",
            "tenant_id",
            "sync_status",
        ),
    )
