
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    JSON,
    Text,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class PlatformCommunicationIntegration(Base):
    """
    Stores centrally managed communication provider configuration
    for the DigiCRM platform.

    Unlike TenantCommunicationIntegration, this model is not
    tenant-specific.

    Greeter is configured once by DigiCRM Super Admin and shared
    across tenants through centrally managed agent mappings.

    Security:
        - Never store plaintext provider secrets.
        - Store encrypted credentials in credentials_encrypted.
        - Use the dedicated communication security service.
    """

    __tablename__ = "platform_communication_integrations"

    id = Column(Integer, primary_key=True, index=True)

    # Provider identifier. Currently used for the central Greeter account.
    provider = Column(
        String(50),
        nullable=False,
        default="greeter",
        server_default="greeter",
    )

    # Greeter account identifier, e.g. 15886.
    account_id = Column(String(100), nullable=True)

    # Provider API endpoint/base URL.
    api_base_url = Column(String(500), nullable=True)

    # Central integration switch. Disabled until configured and verified.
    is_enabled = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )

    # Encrypted credentials only. Never store plaintext secrets.
    credentials_encrypted = Column(Text, nullable=True)

    # Non-secret provider settings, such as webhook configuration
    # preferences and other provider-specific options.
    settings = Column(
        JSON,
        nullable=False,
        default=dict,
    )

    # Examples:
    # not_configured, pending, connected, error, disabled.
    connection_status = Column(
        String(30),
        nullable=False,
        default="not_configured",
        server_default="not_configured",
    )

    last_verified_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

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
        # One central configuration per provider.
        UniqueConstraint(
            "provider",
            name="uq_platform_communication_provider",
        ),
        Index(
            "ix_platform_communication_provider_enabled",
            "provider",
            "is_enabled",
        ),
    )

    def __repr__(self) -> str:
        return (
            "<PlatformCommunicationIntegration("
            f"id={self.id}, "
            f"provider={self.provider!r}, "
            f"account_id={self.account_id!r}, "
            f"is_enabled={self.is_enabled}"
            ")>"
        )
