
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core.communication_security import (
    encrypt_credentials,
    decrypt_credentials,
)
from app.models.platform_communication_integration import (
    PlatformCommunicationIntegration,
)


GREETER_PROVIDER = "greeter"

VALID_CONNECTION_STATUSES = {
    "not_configured",
    "pending",
    "connected",
    "error",
    "disabled",
}


def _validate_provider(provider: str) -> str:
    if not isinstance(provider, str):
        raise ValueError("Provider must be a string.")

    normalized = provider.strip().lower()

    if normalized != GREETER_PROVIDER:
        raise ValueError(
            f"Unsupported platform communication provider: {normalized}"
        )

    return normalized


def _validate_boolean(value: bool, field_name: str) -> None:
    if not isinstance(value, bool):
        raise ValueError(f"{field_name} must be a boolean.")


def _validate_optional_string(
    value: Optional[str],
    field_name: str,
) -> Optional[str]:
    if value is None:
        return None

    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")

    normalized = value.strip()

    return normalized or None


def get_platform_integration(
    db: Session,
    provider: str = GREETER_PROVIDER,
) -> Optional[PlatformCommunicationIntegration]:
    """
    Retrieve the centrally managed platform integration.

    This configuration is platform-wide and is not tenant-specific.
    """
    provider = _validate_provider(provider)

    return (
        db.query(PlatformCommunicationIntegration)
        .filter(
            PlatformCommunicationIntegration.provider == provider
        )
        .first()
    )


def save_platform_integration(
    db: Session,
    *,
    provider: str = GREETER_PROVIDER,
    account_id: Optional[str] = None,
    api_base_url: Optional[str] = None,
    is_enabled: bool,
    credentials: Optional[dict[str, Any]] = None,
    settings: Optional[dict[str, Any]] = None,
    clear_credentials: bool = False,
) -> PlatformCommunicationIntegration:
    """
    Create or update the central platform provider configuration.

    Credentials are encrypted before database storage.

    Existing encrypted credentials are preserved when credentials are
    omitted from an update.

    Set clear_credentials=True to explicitly remove stored credentials.

    This function does not contact Greeter or verify credentials.
    """
    provider = _validate_provider(provider)
    _validate_boolean(is_enabled, "is_enabled")

    account_id = _validate_optional_string(
        account_id,
        "account_id",
    )
    api_base_url = _validate_optional_string(
        api_base_url,
        "api_base_url",
    )

    if credentials is not None and not isinstance(credentials, dict):
        raise ValueError("credentials must be a dictionary.")

    if settings is not None and not isinstance(settings, dict):
        raise ValueError("settings must be a dictionary.")

    if clear_credentials and credentials is not None:
        raise ValueError(
            "Provide credentials or clear_credentials=True, not both."
        )

    integration = get_platform_integration(
        db=db,
        provider=provider,
    )

    if integration is None:
        integration = PlatformCommunicationIntegration(
            provider=provider,
            is_enabled=False,
            credentials_encrypted=None,
            settings={},
            connection_status="not_configured",
        )
        db.add(integration)

    if account_id is not None:
        integration.account_id = account_id

    if api_base_url is not None:
        integration.api_base_url = api_base_url

    if settings is not None:
        integration.settings = settings

    if clear_credentials:
        integration.credentials_encrypted = None
        integration.last_verified_at = None
        integration.last_error = None
        integration.connection_status = "not_configured"

    elif credentials is not None:
        integration.credentials_encrypted = encrypt_credentials(
            credentials
        )
        integration.last_verified_at = None
        integration.last_error = None
        integration.connection_status = "pending"

    elif not integration.credentials_encrypted:
        integration.connection_status = "not_configured"

    integration.is_enabled = is_enabled

    if not is_enabled:
        if integration.connection_status != "not_configured":
            integration.connection_status = "disabled"

    elif integration.connection_status == "disabled":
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


def get_platform_integration_credentials(
    db: Session,
    provider: str = GREETER_PROVIDER,
    *,
    require_enabled: bool = True,
) -> dict[str, Any]:
    """
    Retrieve and decrypt credentials for the central provider.

    By default, disabled integrations cannot be used.
    """
    integration = get_platform_integration(
        db=db,
        provider=provider,
    )

    if integration is None:
        raise ValueError(
            "The platform communication provider is not configured."
        )

    if require_enabled and not integration.is_enabled:
        raise ValueError(
            "The platform communication provider is disabled."
        )

    if not integration.credentials_encrypted:
        raise ValueError(
            "Platform provider credentials have not been configured."
        )

    return decrypt_credentials(
        integration.credentials_encrypted
    )


def update_platform_connection_status(
    db: Session,
    status: str,
    *,
    provider: str = GREETER_PROVIDER,
    error_message: Optional[str] = None,
) -> PlatformCommunicationIntegration:
    """
    Update the central provider's connection status.

    This records a status supplied by a trusted internal verification
    workflow. It does not itself perform a provider connection test.
    """
    provider = _validate_provider(provider)

    if status not in VALID_CONNECTION_STATUSES:
        raise ValueError("Invalid provider connection status.")

    integration = get_platform_integration(
        db=db,
        provider=provider,
    )

    if integration is None:
        raise ValueError(
            "The platform communication provider is not configured."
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
