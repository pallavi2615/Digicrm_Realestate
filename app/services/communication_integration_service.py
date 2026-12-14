
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.communication_integration import (
    TenantCommunicationIntegration,
)
from app.core.communication_security import (
    encrypt_credentials,
    decrypt_credentials,
)


SUPPORTED_PROVIDERS = {
    "dialshree",
    "greeter",
    "imap",
    "pipebot",
    "smtp",
    "taskvocal",
}

VALID_CONNECTION_STATUSES = {
    "not_configured",
    "pending",
    "connected",
    "error",
    "disabled",
}


def _validate_tenant_id(tenant_id: int) -> None:
    if not isinstance(tenant_id, int) or tenant_id <= 0:
        raise ValueError("A valid tenant_id is required.")


def _normalize_provider(provider: str) -> str:
    if not isinstance(provider, str):
        raise ValueError("Provider must be a string.")

    normalized = provider.strip().lower()

    if normalized not in SUPPORTED_PROVIDERS:
        raise ValueError(
            f"Unsupported communication provider: {normalized}"
        )

    return normalized


def get_tenant_integration(
    db: Session,
    tenant_id: int,
    provider: str,
) -> Optional[TenantCommunicationIntegration]:
    """
    Retrieve one provider integration belonging to the specified tenant.
    """
    _validate_tenant_id(tenant_id)
    provider = _normalize_provider(provider)

    return (
        db.query(TenantCommunicationIntegration)
        .filter(
            TenantCommunicationIntegration.tenant_id == tenant_id,
            TenantCommunicationIntegration.provider == provider,
        )
        .first()
    )


def get_tenant_integrations(
    db: Session,
    tenant_id: int,
) -> list[TenantCommunicationIntegration]:
    """
    Retrieve all communication integrations for one tenant.
    """
    _validate_tenant_id(tenant_id)

    return (
        db.query(TenantCommunicationIntegration)
        .filter(
            TenantCommunicationIntegration.tenant_id == tenant_id
        )
        .order_by(TenantCommunicationIntegration.provider.asc())
        .all()
    )


def save_tenant_integration(
    db: Session,
    tenant_id: int,
    provider: str,
    *,
    is_enabled: bool,
    credentials: Optional[dict[str, Any]] = None,
    settings: Optional[dict[str, Any]] = None,
    clear_credentials: bool = False,
) -> TenantCommunicationIntegration:
    """
    Create or update a tenant's communication provider configuration.

    Credentials are encrypted before database storage.

    If credentials are omitted during an update, existing encrypted
    credentials are preserved.

    Set clear_credentials=True to explicitly remove stored credentials.
    """
    _validate_tenant_id(tenant_id)
    provider = _normalize_provider(provider)

    if not isinstance(is_enabled, bool):
        raise ValueError("is_enabled must be a boolean.")

    if credentials is not None and not isinstance(credentials, dict):
        raise ValueError("credentials must be a dictionary.")

    if settings is not None and not isinstance(settings, dict):
        raise ValueError("settings must be a dictionary.")

    if clear_credentials and credentials is not None:
        raise ValueError(
            "Provide credentials or clear_credentials=True, not both."
        )

    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider=provider,
    )

    if integration is None:
        integration = TenantCommunicationIntegration(
            tenant_id=tenant_id,
            provider=provider,
            is_enabled=is_enabled,
            credentials_encrypted=None,
            settings={},
            connection_status="not_configured",
        )
        db.add(integration)

    integration.is_enabled = is_enabled

    if settings is not None:
        integration.settings = settings

    if clear_credentials:
        integration.credentials_encrypted = None
        integration.connection_status = "not_configured"
        integration.last_verified_at = None
        integration.last_error = None

    elif credentials is not None:
        integration.credentials_encrypted = encrypt_credentials(
            credentials
        )
        integration.connection_status = "pending"
        integration.last_verified_at = None
        integration.last_error = None

    elif integration.credentials_encrypted is None:
        integration.connection_status = "not_configured"

    if not is_enabled and integration.connection_status != "not_configured":
        integration.connection_status = "disabled"

    elif is_enabled and integration.connection_status == "disabled":
        integration.connection_status = (
            "pending"
            if integration.credentials_encrypted
            else "not_configured"
        )

    try:
        db.commit()
        db.refresh(integration)
    except Exception:
        db.rollback()
        raise

    return integration


def get_integration_credentials(
    db: Session,
    tenant_id: int,
    provider: str,
    *,
    require_enabled: bool = True,
) -> dict[str, Any]:
    """
    Retrieve and decrypt credentials for a tenant's provider.

    By default, disabled integrations cannot be used.
    """
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider=provider,
    )

    if integration is None:
        raise ValueError(
            "Communication provider is not configured for this tenant."
        )

    if require_enabled and not integration.is_enabled:
        raise ValueError(
            "Communication provider is disabled for this tenant."
        )

    if not integration.credentials_encrypted:
        raise ValueError(
            "Provider credentials have not been configured."
        )

    return decrypt_credentials(
        integration.credentials_encrypted
    )


def update_integration_connection_status(
    db: Session,
    tenant_id: int,
    provider: str,
    status: str,
    *,
    error_message: Optional[str] = None,
) -> TenantCommunicationIntegration:
    """
    Update the provider connection status after a verification attempt.

    A successful verification records last_verified_at.
    Error messages are stored without provider credentials.
    """
    from datetime import datetime, timezone

    _validate_tenant_id(tenant_id)
    provider = _normalize_provider(provider)

    if status not in VALID_CONNECTION_STATUSES:
        raise ValueError("Invalid provider connection status.")

    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider=provider,
    )

    if integration is None:
        raise ValueError(
            "Communication provider is not configured for this tenant."
        )

    if status == "connected" and not integration.is_enabled:
        raise ValueError(
            "Cannot mark a disabled provider as connected."
        )

    integration.connection_status = status
    integration.last_error = error_message

    if status == "connected":
        integration.last_verified_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(integration)
    except Exception:
        db.rollback()
        raise

    return integration
