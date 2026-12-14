"""Tenant-scoped SMTP delivery for DigiCRM AI.

This service is the guarded entry point for tenant-originated email. Platform
emails (password resets, onboarding and account notifications) must continue
to use app.utils.email.send_email instead.
"""

import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.services.communication_integration_service import (
    get_integration_credentials,
    get_tenant_integration,
)
from app.utils.email import send_tenant_email

logger = logging.getLogger(__name__)


def get_tenant_smtp_config(db: Session, tenant_id: int) -> dict[str, Any]:
    """Return a verified tenant SMTP configuration, or raise ValueError.

    Secret values are decrypted only after looking up the integration using
    the supplied tenant_id. Non-secret sender/encryption options are read
    from the integration's settings JSON. Credentials may also contain
    those options for compatibility with existing saved configurations.
    """
    if not isinstance(tenant_id, int) or tenant_id <= 0:
        raise ValueError("A valid tenant_id is required to send tenant email.")

    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="smtp",
    )

    if integration is None:
        raise ValueError("SMTP is not configured for this tenant.")

    if not integration.is_enabled:
        raise ValueError("Tenant SMTP is disabled.")

    if integration.connection_status != "connected":
        raise ValueError("Tenant SMTP has not been successfully verified.")

    if not integration.last_verified_at:
        raise ValueError("Tenant SMTP verification is required before sending.")

    credentials = get_integration_credentials(
        db=db,
        tenant_id=tenant_id,
        provider="smtp",
        require_enabled=True,
    )

    # Credentials take precedence for secret/login values. Settings carry
    # sender identity and transport options; merging supports either storage
    # arrangement without exposing the credentials in API responses.
    config: dict[str, Any] = {}
    if isinstance(integration.settings, dict):
        config.update(integration.settings)
    config.update(credentials)

    required_fields = ("host", "port", "username", "password")
    missing = [field for field in required_fields if not config.get(field)]
    if missing:
        raise ValueError(
            "Tenant SMTP configuration is incomplete: " + ", ".join(missing)
        )

    return config


def send_tenant_email_for_tenant(
    db: Session,
    tenant_id: int,
    to_email: str,
    subject: str,
    html_body: str,
    text_body: Optional[str] = None,
) -> bool:
    """Send email through the verified SMTP account of exactly one tenant.

    Returns False if SMTP delivery fails. Configuration/authorization errors
    are raised as ValueError so the calling route can return a clear response.
    This function never attempts platform SMTP as a fallback.
    """
    smtp_config = get_tenant_smtp_config(db=db, tenant_id=tenant_id)
    sent = send_tenant_email(
        to_email=to_email,
        subject=subject,
        html_body=html_body,
        smtp_config=smtp_config,
        text_body=text_body,
    )

    if not sent:
        logger.error(
            "Tenant SMTP delivery failed for tenant_id=%s", tenant_id
        )

    return sent
