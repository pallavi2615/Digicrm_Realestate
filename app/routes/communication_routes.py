
from typing import Any, Optional, Literal
from datetime import datetime, timezone
from copy import deepcopy
import hmac
import logging
from html import escape as html_escape
from email.utils import make_msgid
import uuid
import imaplib
import ssl
from urllib.parse import urlsplit

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.permissions import require_feature_permission, require_role
from app.core.config import settings
from app.core.constants import (
    ADMIN_ROLE,
    SUPER_ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import ensure_can_view_lead
from app.db.database import get_db
from app.models.communication_activity import CommunicationActivity
from app.models.lead import Lead
from app.models.user import User
from app.models.tenant import Tenant
from app.models.lead_channel_preference import (
    LeadChannelPreference,
    LeadChannelPreferenceHistory,
)
from app.services.communication_activity_service import (
    create_communication_activity,
    get_communication_activity,
    update_communication_activity,
)
from app.services.communication_integration_service import (
    get_tenant_integration,
    get_tenant_integrations,
    get_integration_credentials,
    save_tenant_integration,
    update_integration_connection_status,
)
from app.utils.email import verify_tenant_smtp, send_tenant_email
from app.services.tenant_email_service import get_tenant_smtp_config
from app.services.email_template_service import (
    EmailTemplateServiceError,
    get_email_template,
)
from app.services.email_template_renderer import (
    EmailTemplateRenderError,
    render_email_template,
)
from app.services.tenant_imap_sync_service import (
    TenantImapSyncError,
    sync_tenant_imap_mailbox,
)
from app.services.taskvocal_client import (
    TaskVocalClient,
    TaskVocalError,
    TaskVocalAPIError,
    TaskVocalConfigurationError,
)
from app.services.dialshree_service import (
    DialShreeClient,
    DialShreeError,
)
from app.services.dialshree_mapping_service import (
    list_dialshree_agent_mappings,
    get_user_dialshree_agent_mapping,
    save_dialshree_agent_mapping,
    deactivate_dialshree_agent_mapping,
)
from app.services.lead_channel_preference_service import (
    is_channel_consent_granted,
    set_channel_consent,
)
from app.services.pipebot_service import (
    PipebotError,
    send_text_message_for_lead,
    send_template_message_for_lead,
)
from app.schemas.pipebot_webhook import PipebotWebhookEnvelope
from app.services.pipebot_webhook_service import (
    PipebotWebhookMappingError,
    process_pipebot_webhook,
)
from app.services.whatsapp_window_service import (
    get_whatsapp_window_status,
)
from app.services.lead_tracking_service import (
    get_active_assignment,
    record_lead_activity,
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/communications",
    tags=["Communications"],
)


# ---------------------------------------------------------
# REQUEST SCHEMAS
# ---------------------------------------------------------

class LeadEmailRequest(BaseModel):
    # Existing manual-composition clients remain compatible. When template_id
    # is supplied, subject/body are rendered from the tenant-visible template.
    subject: Optional[str] = Field(default=None, min_length=1, max_length=255)
    message_body: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    template_id: Optional[int] = Field(default=None, gt=0)
    template_variables: dict[str, Any] = Field(default_factory=dict)
    in_reply_to: Optional[str] = Field(default=None, min_length=1, max_length=998)
    references: Optional[str] = Field(default=None, min_length=1, max_length=2000)

    @model_validator(mode="after")
    def validate_composition(self):
        if self.template_id is None and (not self.subject or not self.message_body):
            raise ValueError("Provide a template_id or both subject and message_body.")
        if self.template_id is not None and (self.subject is not None or self.message_body is not None):
            raise ValueError("Do not provide manual subject/body together with template_id.")
        for field_name in ("in_reply_to", "references"):
            value = getattr(self, field_name)
            if value is not None and ("\r" in value or "\n" in value):
                raise ValueError(f"{field_name} cannot contain line breaks.")
        return self


class WhatsAppTextRequest(BaseModel):
    phone_number: Optional[str] = Field(
        default=None,
        min_length=7,
        max_length=20,
    )
    message_body: str = Field(..., min_length=1, max_length=4096)


class WhatsAppTemplateRequest(BaseModel):
    phone_number: Optional[str] = Field(
        default=None,
        min_length=7,
        max_length=20,
    )
    template_name: str = Field(..., min_length=1, max_length=255)
    template_language: str = Field(
        default="en_US",
        min_length=2,
        max_length=20,
    )
    contact: dict[str, Any]
    fields: Optional[dict[str, Any]] = None


class WhatsAppConsentRequest(BaseModel):
    consent_status: Literal["opted_in", "opted_out"]
    notes: Optional[str] = Field(default=None, max_length=2000)


class CommunicationIntegrationRequest(BaseModel):
    is_enabled: bool
    credentials: Optional[dict[str, Any]] = None
    settings: Optional[dict[str, Any]] = None
    clear_credentials: bool = False


class DialShreeAgentMappingRequest(BaseModel):
    agent_user: str = Field(..., min_length=2, max_length=20)
    metadata_json: Optional[dict[str, Any]] = None



class DialShreeManualDialRequest(BaseModel):
    agent_user: str = Field(..., min_length=2, max_length=20)
    search: Literal["YES", "NO"]
    preview: Literal["YES", "NO"]
    focus: Literal["YES", "NO"]
    vendor_id: Optional[str] = None


class DialShreeExternalStatusRequest(BaseModel):
    value: str = Field(..., min_length=1)
    callback_datetime: Optional[str] = None
    callback_type: Literal["USERONLY", "ANYONE"] = "ANYONE"
    callback_comments: Optional[str] = Field(default=None, max_length=199)


class DialShreeParkCallRequest(BaseModel):
    value: Literal[
        "PARK_CUSTOMER",
        "GRAB_CUSTOMER",
        "PARK_IVR_CUSTOMER",
        "GRAB_IVR_CUSTOMER",
    ]


class DialShreePauseCodeRequest(BaseModel):
    value: str = Field(..., min_length=1, max_length=6)


class DialShreeListAgentsRequest(BaseModel):
    action: str = Field(..., min_length=1)
    agent_id: str = Field(..., min_length=2, max_length=20)
    campaign_id: str = Field(..., min_length=2, max_length=8)


class DialShreeChangeIngroupsRequest(BaseModel):
    value: str = Field(..., min_length=1)
    blended: Literal["YES", "NO"]
    agent_user: str = Field(..., min_length=2, max_length=20)
    ingroup_choices: str = Field(..., min_length=1)


class TaskVocalCallRequest(BaseModel):
    campaign_id: Optional[str] = Field(default=None, min_length=1, max_length=255)
    call_reason: Optional[str] = Field(default=None, max_length=4000)
    variables: Optional[dict[str, Any]] = None


# ---------------------------------------------------------
# SHARED VALIDATION HELPERS
# ---------------------------------------------------------

def _get_tenant_id(user: User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your user account is not associated with a tenant.",
        )

    return user.tenant_id


def _get_accessible_lead(
    db: Session,
    user: User,
    lead_id: int,
) -> Lead:
    tenant_id = _get_tenant_id(user)

    lead = (
        db.query(Lead)
        .filter(
            Lead.id == lead_id,
            Lead.tenant_id == tenant_id,
        )
        .first()
    )

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found.",
        )

    ensure_can_view_lead(user, lead, db)

    return lead


def _get_lead_phone(lead: Lead) -> str:
    """
    Always use the phone number saved against the selected CRM lead.
    Do not trust a recipient number supplied by the frontend.
    """
    phone_number = (lead.phone or "").strip()

    if not phone_number:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This lead does not have a registered phone number.",
        )

    return phone_number


def _ensure_whatsapp_enabled(
    db: Session,
    tenant_id: int,
) -> None:
    integration = get_tenant_integration(
        db,
        tenant_id,
        "pipebot",
    )

    if not integration or not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="WhatsApp communication is not enabled for this company.",
        )


def _ensure_whatsapp_consent(
    db: Session,
    tenant_id: int,
    lead_id: int,
) -> None:
    """
    WhatsApp messages can only be sent when the lead has
    explicitly opted in.

    Missing, unknown, or opted-out consent blocks sending.
    """
    consent_granted = is_channel_consent_granted(
        db,
        tenant_id,
        lead_id,
        "whatsapp",
    )

    if not consent_granted:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "WhatsApp message cannot be sent because this lead "
                "has not explicitly opted in to WhatsApp communication."
            ),
        )


def _serialize_whatsapp_consent(preference):
    """
    Serialize the current WhatsApp consent preference.
    A missing preference is represented as unknown.
    """
    if not preference:
        return {
            "lead_id": None,
            "channel": "whatsapp",
            "consent_status": "unknown",
            "consent_source": None,
            "consent_updated_by": None,
            "consent_updated_at": None,
            "notes": None,
        }

    return {
        "lead_id": preference.lead_id,
        "channel": preference.channel,
        "consent_status": preference.consent_status,
        "consent_source": preference.consent_source,
        "consent_updated_by": preference.consent_updated_by,
        "consent_updated_at": preference.consent_updated_at,
        "notes": preference.notes,
    }


# ---------------------------------------------------------
# TENANT COMMUNICATION INTEGRATIONS
# ---------------------------------------------------------

def _serialize_communication_integration(integration):
    """Return safe integration metadata without exposing credentials."""
    return {
        "id": integration.id,
        "provider": integration.provider,
        "is_enabled": integration.is_enabled,
        "credentials_configured": bool(integration.credentials_encrypted),
        "settings": integration.settings or {},
        "connection_status": integration.connection_status,
        "last_verified_at": integration.last_verified_at,
        "last_error": integration.last_error,
        "created_at": integration.created_at,
        "updated_at": integration.updated_at,
    }


@router.get(
    "/integrations",
    status_code=status.HTTP_200_OK,
)
def list_communication_integrations(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List communication provider configurations for the current tenant."""
    tenant_id = _get_tenant_id(user)
    integrations = get_tenant_integrations(db, tenant_id)

    return {
        "items": [
            _serialize_communication_integration(item)
            for item in integrations
        ]
    }


@router.put(
    "/integrations/{provider}",
    status_code=status.HTTP_200_OK,
)
def save_communication_integration(
    provider: str,
    payload: CommunicationIntegrationRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Create or update a provider integration for the current tenant."""
    tenant_id = _get_tenant_id(user)
    normalized_provider = provider.strip().lower()

    # Pipebot uses the shared backend API key; it must not accept or store
    # tenant-specific credentials through this endpoint.
    if normalized_provider == "pipebot" and (
        payload.credentials is not None or payload.clear_credentials
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Pipebot uses the shared backend configuration. "
                "Tenant-specific Pipebot credentials are not accepted."
            ),
        )

    taskvocal_settings_to_save = payload.settings

    # TaskVocal credentials and Sub-Organization mappings are provisioned by
    # DigiCRM Super Admin. Tenant admins may toggle the integration and update
    # only the default campaign ID; all provisioning settings remain protected.
    if normalized_provider == "taskvocal":
        if payload.credentials is not None or payload.clear_credentials:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "TaskVocal API keys are managed by DigiCRM Super Admin "
                    "and cannot be edited here."
                ),
            )

        existing_taskvocal = get_tenant_integration(db, tenant_id, "taskvocal")
        existing_settings = dict(existing_taskvocal.settings or {}) if existing_taskvocal else {}

        if payload.settings is not None:
            if not existing_taskvocal:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="TaskVocal must be provisioned by DigiCRM Super Admin before its campaign can be configured.",
                )

            incoming_settings = payload.settings
            allowed_setting_keys = set(existing_settings) | {"campaign_id"}
            unexpected_keys = set(incoming_settings) - allowed_setting_keys
            if unexpected_keys:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Only the default TaskVocal campaign can be changed here. "
                        "Sub-Organization settings are managed by DigiCRM Super Admin."
                    ),
                )

            # The settings screen sends its currently displayed settings along
            # with campaign_id. Verify that no Super Admin-managed value changed.
            for key, existing_value in existing_settings.items():
                if key == "campaign_id":
                    continue
                if key in incoming_settings and incoming_settings[key] != existing_value:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            "TaskVocal API keys and Sub-Organization settings are "
                            "managed by DigiCRM Super Admin and cannot be edited here."
                        ),
                    )

            campaign_id = incoming_settings.get(
                "campaign_id",
                existing_settings.get("campaign_id", existing_settings.get("taskvocal_campaign_id")),
            )
            if campaign_id is not None:
                if not isinstance(campaign_id, str) or len(campaign_id.strip()) > 255:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="campaign_id must be a string of at most 255 characters or null.",
                    )
                campaign_id = campaign_id.strip() or None

            taskvocal_settings_to_save = {
                **existing_settings,
                "campaign_id": campaign_id,
            }

        if payload.is_enabled:
            if not existing_taskvocal or not existing_settings.get("sub_org_client_id"):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="TaskVocal must be provisioned by DigiCRM Super Admin before it can be enabled.",
                )
            if existing_settings.get("sub_org_status") != "active":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="The TaskVocal Sub-Organization is not active.",
                )
            try:
                existing_credentials = get_integration_credentials(
                    db, tenant_id, "taskvocal", require_enabled=False
                )
            except ValueError as exc:
                raise HTTPException(status_code=403, detail="TaskVocal tenant API credentials are not configured.") from exc
            if not isinstance(existing_credentials.get("api_key"), str) or not existing_credentials["api_key"].strip():
                raise HTTPException(status_code=403, detail="TaskVocal tenant API credentials are not configured.")

    try:
        integration = save_tenant_integration(
            db=db,
            tenant_id=tenant_id,
            provider=normalized_provider,
            is_enabled=payload.is_enabled,
            credentials=payload.credentials,
            settings=taskvocal_settings_to_save if normalized_provider == "taskvocal" else payload.settings,
            clear_credentials=payload.clear_credentials,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return _serialize_communication_integration(integration)


# ---------------------------------------------------------
# TENANT SMTP CONNECTION VERIFICATION
# ---------------------------------------------------------

@router.post(
    "/integrations/smtp/verify",
    status_code=status.HTTP_200_OK,
)
def verify_smtp_integration(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Verify the current tenant's saved SMTP credentials without sending mail."""
    tenant_id = _get_tenant_id(user)
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="smtp",
    )

    if integration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="SMTP has not been configured for this company.",
        )

    if not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enable the SMTP integration before verifying it.",
        )

    try:
        credentials = get_integration_credentials(
            db=db,
            tenant_id=tenant_id,
            provider="smtp",
            require_enabled=True,
        )
        smtp_config: dict[str, Any] = {}
        if isinstance(integration.settings, dict):
            smtp_config.update(integration.settings)
        smtp_config.update(credentials)
    except (ValueError, TypeError) as exc:
        safe_error = str(exc)[:300]
        try:
            update_integration_connection_status(
                db=db,
                tenant_id=tenant_id,
                provider="smtp",
                status="error",
                error_message=safe_error,
            )
        except Exception:
            logger.exception(
                "Failed to update SMTP connection status for tenant %s",
                tenant_id,
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=safe_error,
        ) from exc

    verified, error_message = verify_tenant_smtp(smtp_config)
    if not verified:
        safe_error = (error_message or "SMTP verification failed.")[:500]
        update_integration_connection_status(
            db=db,
            tenant_id=tenant_id,
            provider="smtp",
            status="error",
            error_message=safe_error,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        )

    update_integration_connection_status(
        db=db,
        tenant_id=tenant_id,
        provider="smtp",
        status="connected",
        error_message=None,
    )

    return {
        "provider": "smtp",
        "connection_status": "connected",
        "message": "SMTP connection verified successfully.",
    }


# ---------------------------------------------------------
# TENANT IMAP CONNECTION VERIFICATION
# ---------------------------------------------------------

def _verify_tenant_imap_connection(imap_config: dict[str, Any]) -> tuple[bool, str | None]:
    """Verify IMAP login using only the current tenant's saved configuration."""
    host = str(imap_config.get("host") or "").strip()
    username = str(imap_config.get("username") or "").strip()
    password = imap_config.get("password")
    encryption = str(imap_config.get("encryption") or "ssl").strip().lower()

    try:
        port = int(imap_config.get("port"))
    except (TypeError, ValueError):
        return False, "A valid IMAP port is required."

    if not host or not username or not isinstance(password, str) or not password:
        return False, "IMAP host, username, and password are required."
    if not 1 <= port <= 65535:
        return False, "IMAP port must be between 1 and 65535."
    if encryption not in {"ssl", "tls", "starttls", "none"}:
        return False, "IMAP encryption must be SSL, TLS/STARTTLS, or None."

    client = None
    try:
        ssl_context = ssl.create_default_context()
        if encryption == "ssl":
            client = imaplib.IMAP4_SSL(
                host=host,
                port=port,
                ssl_context=ssl_context,
                timeout=15,
            )
        else:
            client = imaplib.IMAP4(host=host, port=port, timeout=15)
            if encryption in {"tls", "starttls"}:
                client.starttls(ssl_context=ssl_context)

        client.login(username, password)
        return True, None
    except (imaplib.IMAP4.error, OSError, ssl.SSLError, TimeoutError) as exc:
        # Do not return server responses verbatim: they may contain mailbox
        # identifiers or other account-specific details.
        return False, f"IMAP connection or authentication failed ({type(exc).__name__})."
    except Exception as exc:
        logger.exception("Unexpected IMAP verification error for host %s", host)
        return False, f"IMAP verification failed ({type(exc).__name__})."
    finally:
        if client is not None:
            try:
                client.logout()
            except Exception:
                pass


@router.post(
    "/integrations/imap/verify",
    status_code=status.HTTP_200_OK,
)
def verify_imap_integration(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Verify this tenant's saved IMAP mailbox without fetching messages."""
    tenant_id = _get_tenant_id(user)
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="imap",
    )

    if integration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IMAP has not been configured for this company.",
        )

    if not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enable the IMAP integration before verifying it.",
        )

    try:
        credentials = get_integration_credentials(
            db=db,
            tenant_id=tenant_id,
            provider="imap",
            require_enabled=True,
        )
        imap_config: dict[str, Any] = {}
        if isinstance(integration.settings, dict):
            imap_config.update(integration.settings)
        imap_config.update(credentials)
    except (ValueError, TypeError) as exc:
        safe_error = str(exc)[:300]
        update_integration_connection_status(
            db=db,
            tenant_id=tenant_id,
            provider="imap",
            status="error",
            error_message=safe_error,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=safe_error,
        ) from exc

    verified, error_message = _verify_tenant_imap_connection(imap_config)
    if not verified:
        safe_error = (error_message or "IMAP verification failed.")[:300]
        update_integration_connection_status(
            db=db,
            tenant_id=tenant_id,
            provider="imap",
            status="error",
            error_message=safe_error,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        )

    update_integration_connection_status(
        db=db,
        tenant_id=tenant_id,
        provider="imap",
        status="connected",
        error_message=None,
    )

    return {
        "provider": "imap",
        "connection_status": "connected",
        "message": "IMAP connection verified successfully. No mailbox messages were fetched.",
    }


# ---------------------------------------------------------
# MANUAL TENANT IMAP MAILBOX SYNCHRONIZATION
# ---------------------------------------------------------

@router.post(
    "/integrations/imap/sync",
    status_code=status.HTTP_200_OK,
)
def sync_imap_integration(
    max_messages: int = Query(default=100, ge=1, le=500),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Manually synchronize a bounded batch from the current tenant mailbox."""
    tenant_id = _get_tenant_id(user)
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="imap",
    )

    if integration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IMAP has not been configured for this company.",
        )
    if not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enable the IMAP integration before synchronizing the mailbox.",
        )
    if integration.connection_status != "connected":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Verify the IMAP connection successfully before synchronizing the mailbox.",
        )

    try:
        result = sync_tenant_imap_mailbox(
            db=db,
            tenant_id=tenant_id,
            max_messages=max_messages,
        )
    except TenantImapSyncError as exc:
        safe_error = str(exc)[:500]
        logger.warning(
            "Manual IMAP sync failed for tenant_id=%s: %s",
            tenant_id,
            safe_error,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc)[:300],
        ) from exc
    except Exception as exc:
        logger.exception("Unexpected manual IMAP sync error for tenant_id=%s", tenant_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while synchronizing the tenant mailbox.",
        ) from exc

    return {
        "success": True,
        "message": "Tenant mailbox synchronization completed.",
        "processed": result.get("processed", 0),
        "stored": result.get("stored", 0),
        "ignored": result.get("ignored", 0),
        "mailbox_folder": result.get("mailbox_folder"),
        "last_processed_uid": result.get("last_processed_uid", 0),
        "last_synced_at": datetime.now(timezone.utc).isoformat(),
    }


# ---------------------------------------------------------
# TASKVOCAL CONNECTION VERIFICATION
# ---------------------------------------------------------

@router.post(
    "/integrations/taskvocal/verify",
    status_code=status.HTTP_200_OK,
)
async def verify_taskvocal_integration(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Verify the current tenant's TaskVocal API credentials."""
    tenant_id = _get_tenant_id(user)
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
    )

    if integration is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="TaskVocal has not been configured for this company.",
        )

    if not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Enable the TaskVocal integration before verifying it.",
        )

    try:
        client = _get_taskvocal_client(db, tenant_id)
        provider_response = await client.health_check()

        update_integration_connection_status(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
            status="connected",
            error_message=None,
        )

        return {
            "provider": "taskvocal",
            "connection_status": "connected",
            "message": "TaskVocal connection verified successfully.",
            "provider_response": (
                provider_response
                if isinstance(provider_response, (dict, list, str, int, float, bool))
                else None
            ),
        }

    except (ValueError, TypeError, TaskVocalError) as exc:
        safe_error = str(exc)[:500]
        try:
            update_integration_connection_status(
                db=db,
                tenant_id=tenant_id,
                provider="taskvocal",
                status="error",
                error_message=safe_error,
            )
        except Exception:
            logger.exception(
                "Failed to update TaskVocal connection status for tenant %s",
                tenant_id,
            )

        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL SUB-ORGANIZATIONS & API KEYS
# ---------------------------------------------------------


def _get_taskvocal_parent_client() -> TaskVocalClient:
    """Build a TaskVocal client using the platform's parent-account key.

    Sub-organization management is a platform-level operation. It must not
    use a tenant's sub-organization API key or expose another tenant's
    downstream workspaces to tenant administrators.
    """
    base_url = str(
        getattr(settings, "TASKVOCAL_API_BASE_URL", "") or ""
    ).strip()
    parent_api_key = str(
        getattr(settings, "TASKVOCAL_PARENT_API_KEY", "") or ""
    ).strip()

    if not base_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TaskVocal API base URL is not configured on the platform.",
        )

    if not parent_api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TaskVocal parent API key is not configured on the platform.",
        )

    try:
        return TaskVocalClient(
            base_url=base_url,
            api_key=parent_api_key,
            timeout=getattr(
                settings,
                "TASKVOCAL_REQUEST_TIMEOUT_SECONDS",
                20.0,
            ),
        )
    except (ValueError, TypeError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TaskVocal parent-account client is not configured correctly.",
        ) from exc


def _taskvocal_sub_org_values(provider_response: Any) -> tuple[Optional[str], Optional[str]]:
    """Extract the sub-org ID and its first API key from provider response envelopes."""
    if not isinstance(provider_response, dict):
        return None, None

    candidates = [provider_response]
    for envelope_key in ("data", "result", "sub_org", "organization"):
        nested = provider_response.get(envelope_key)
        if isinstance(nested, dict):
            candidates.append(nested)
            nested_data = nested.get("data")
            if isinstance(nested_data, dict):
                candidates.append(nested_data)

    client_id = None
    api_key = None
    for candidate in candidates:
        if client_id is None:
            for key in ("client_id", "sub_org_id", "sub_organization_id", "clientId", "id"):
                value = candidate.get(key)
                if isinstance(value, (str, int)) and str(value).strip():
                    client_id = str(value).strip()
                    break
        if api_key is None:
            for key in ("api_key", "apiKey", "access_token", "accessToken", "key"):
                value = candidate.get(key)
                if isinstance(value, str) and value.strip():
                    api_key = value.strip()
                    break
        if client_id and api_key:
            break

    return client_id, api_key


def _taskvocal_sub_org_key_id(provider_response: Any) -> Optional[str]:
    """Extract a provider key identifier without mistaking the sub-org ID for it."""
    if not isinstance(provider_response, dict):
        return None

    candidates: list[tuple[dict[str, Any], bool]] = [(provider_response, False)]
    for envelope_key in ("data", "result", "organization", "sub_org"):
        nested = provider_response.get(envelope_key)
        if isinstance(nested, dict):
            candidates.append((nested, False))
            nested_data = nested.get("data")
            if isinstance(nested_data, dict):
                candidates.append((nested_data, False))
    for key_field in ("key", "api_key"):
        nested = provider_response.get(key_field)
        if isinstance(nested, dict):
            candidates.append((nested, True))
            nested_data = nested.get("data")
            if isinstance(nested_data, dict):
                candidates.append((nested_data, True))

    for candidate, is_key_object in candidates:
        fields = ("key_id", "keyId", "api_key_id", "apiKeyId")
        if is_key_object:
            fields = (*fields, "id")
        for field in fields:
            value = candidate.get(field)
            if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
                return str(value).strip()
    return None


def _redact_taskvocal_sub_org_api_key(provider_response: Any) -> Any:
    """Return provider response without any one-time API-key material."""
    if not isinstance(provider_response, dict):
        return provider_response

    safe_response = deepcopy(provider_response)
    secret_keys = {
        "api_key", "apiKey", "access_token", "accessToken", "key",
    }
    candidates = [safe_response]
    for envelope_key in ("data", "result", "sub_org", "organization"):
        nested = safe_response.get(envelope_key)
        if isinstance(nested, dict):
            candidates.append(nested)
            if isinstance(nested.get("data"), dict):
                candidates.append(nested["data"])
    for candidate in candidates:
        for key in secret_keys:
            if key in candidate:
                candidate[key] = "[REDACTED]"
    return safe_response


@router.post(
    "/taskvocal/sub-orgs",
    status_code=status.HTTP_201_CREATED,
)
async def create_taskvocal_sub_org(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Provision a TaskVocal sub-org and securely attach it to a DigiCRM tenant.

    Expected request shape: {"tenant_id": 123, "sub_org": { ...provider fields... }}.
    The first API key returned by TaskVocal is encrypted into that tenant's
    TaskVocal integration. The key is never returned in the HTTP response.
    """
    tenant_id = payload.get("tenant_id")
    sub_org_payload = payload.get("sub_org")
    if isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid DigiCRM tenant_id is required for provisioning.",
        )
    if not isinstance(sub_org_payload, dict) or not sub_org_payload:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A non-empty sub_org object containing TaskVocal fields is required.",
        )

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The specified DigiCRM tenant does not exist.",
        )

    existing_integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
    )
    existing_settings = dict(existing_integration.settings or {}) if existing_integration else {}
    existing_client_id = existing_settings.get("sub_org_client_id")
    if existing_client_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This DigiCRM tenant is already linked to a TaskVocal Sub-Organization. "
                "Delete or reconcile the existing Sub-Organization mapping before provisioning another one."
            ),
        )

    client = _get_taskvocal_parent_client()
    try:
        provider_response = await client.create_sub_org(sub_org_payload)
        client_id, api_key = _taskvocal_sub_org_values(provider_response)
        if not client_id or not api_key:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=(
                    "TaskVocal created or responded to the sub-organization request, "
                    "but its response did not contain both a client ID and initial API key. "
                    "The tenant was not linked; inspect the provider response in TaskVocal."
                ),
            )

        integration = get_tenant_integration(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
        )
        credentials: dict[str, Any] = {}
        if integration and integration.credentials_encrypted:
            credentials = get_integration_credentials(
                db=db,
                tenant_id=tenant_id,
                provider="taskvocal",
                require_enabled=False,
            )
        credentials["api_key"] = api_key

        tenant_settings = dict(integration.settings or {}) if integration else {}
        tenant_settings.update({
            "sub_org_client_id": client_id,
            "sub_org_status": "active",
            "sub_org_provisioned_at": datetime.now(timezone.utc).isoformat(),
            "credential_source": "platform_sub_org",
        })
        initial_key_id = _taskvocal_sub_org_key_id(provider_response)
        if initial_key_id:
            tenant_settings["sub_org_active_key_id"] = initial_key_id
        else:
            # Without a provider key ID, revocation must fail closed.
            tenant_settings.pop("sub_org_active_key_id", None)
        saved = save_tenant_integration(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
            is_enabled=bool(integration and integration.is_enabled),
            credentials=credentials,
            settings=tenant_settings,
        )

        return {
            "success": True,
            "message": "TaskVocal sub-organization provisioned and linked to the DigiCRM tenant.",
            "tenant_id": tenant_id,
            "client_id": client_id,
            "integration_id": saved.id,
            "integration_enabled": saved.is_enabled,
            "api_key_saved": True,
            "provider_response": _redact_taskvocal_sub_org_api_key(provider_response),
        }
    except HTTPException:
        raise
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception:
        db.rollback()
        logger.exception("TaskVocal sub-organization provisioning failed for tenant %s", tenant_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TaskVocal sub-organization was created but DigiCRM could not securely save its tenant mapping and credentials. Verify the provider workspace before retrying.",
        )


@router.get(
    "/taskvocal/sub-orgs",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_sub_orgs(
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List TaskVocal sub-organizations under DigiCRM's parent account."""
    client = _get_taskvocal_parent_client()
    try:
        return await client.list_sub_orgs()
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/sub-orgs/{client_id}",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_sub_org(
    client_id: str,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Retrieve one TaskVocal sub-organization by client ID."""
    client = _get_taskvocal_parent_client()
    try:
        return await client.get_sub_org(client_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.patch(
    "/taskvocal/sub-orgs/{client_id}",
    status_code=status.HTTP_200_OK,
)
async def update_taskvocal_sub_org(
    client_id: str,
    payload: dict[str, Any] = Body(...),
    tenant_id: Optional[int] = Query(None, gt=0),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Update a TaskVocal sub-org and synchronize an explicitly changed status.

    Include tenant_id when the PATCH changes the sub-org active state. A
    reactivated provider workspace is not automatically enabled in DigiCRM;
    an administrator may have independently disabled that tenant integration.
    """
    active_value = payload.get("is_active", payload.get("active"))
    if active_value is None and isinstance(payload.get("status"), str):
        normalized_status = payload["status"].strip().lower()
        if normalized_status in {"active", "inactive", "disabled", "suspended"}:
            active_value = normalized_status == "active"

    if active_value is not None and not isinstance(active_value, bool):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Sub-Organization active status must be a boolean or a supported status string.",
        )
    if active_value is not None and tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="tenant_id is required when changing Sub-Organization active status.",
        )

    integration = None
    tenant_settings = None
    if active_value is not None:
        integration = get_tenant_integration(db, tenant_id, "taskvocal")
        tenant_settings = dict(integration.settings or {}) if integration else {}
        if not integration or str(tenant_settings.get("sub_org_client_id")) != str(client_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No matching TaskVocal Sub-Organization is linked to this tenant.",
            )

    client = _get_taskvocal_parent_client()
    try:
        provider_response = await client.update_sub_org(client_id, payload)
        if active_value is not None and integration is not None:
            tenant_settings["sub_org_status"] = "active" if active_value else "inactive"
            save_tenant_integration(
                db=db,
                tenant_id=tenant_id,
                provider="taskvocal",
                is_enabled=integration.is_enabled if active_value else False,
                settings=tenant_settings,
            )
        return {
            "success": True,
            "provider_response": provider_response,
            "tenant_id": tenant_id if active_value is not None else None,
            "sub_org_status_synced": active_value is not None,
            "integration_enabled": (
                integration.is_enabled if active_value and integration is not None
                else False if active_value is False
                else None
            ),
        }
    except HTTPException:
        raise
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception:
        db.rollback()
        logger.exception("TaskVocal sub-org update succeeded but local status sync failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TaskVocal accepted the update, but DigiCRM could not synchronize the tenant status. Manual reconciliation is required.",
        )


@router.delete(
    "/taskvocal/sub-orgs/{client_id}",
    status_code=status.HTTP_200_OK,
)
async def delete_taskvocal_sub_org(
    client_id: str,
    tenant_id: int = Query(..., gt=0),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Delete a provider sub-org and disable its linked DigiCRM tenant."""
    integration = get_tenant_integration(db, tenant_id, "taskvocal")
    tenant_settings = dict(integration.settings or {}) if integration else {}
    if not integration or str(tenant_settings.get("sub_org_client_id")) != str(client_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching TaskVocal Sub-Organization is linked to this tenant.",
        )

    client = _get_taskvocal_parent_client()
    try:
        result = await client.delete_sub_org(client_id)
        credentials = {}
        if integration.credentials_encrypted:
            credentials = get_integration_credentials(
                db, tenant_id, "taskvocal", require_enabled=False
            )
        credentials.pop("api_key", None)
        tenant_settings.update({
            "sub_org_status": "deleted",
            "sub_org_deleted_at": datetime.now(timezone.utc).isoformat(),
        })
        tenant_settings.pop("sub_org_client_id", None)
        tenant_settings.pop("sub_org_active_key_id", None)
        save_tenant_integration(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
            is_enabled=False,
            credentials=credentials if credentials else None,
            settings=tenant_settings,
            clear_credentials=not bool(credentials),
        )
        return {
            "success": True,
            "message": "TaskVocal sub-organization deleted and tenant integration disabled.",
            "tenant_id": tenant_id,
            "provider_response": result,
        }
    except HTTPException:
        raise
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception("TaskVocal sub-org deletion succeeded but local cleanup failed for tenant %s", tenant_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Provider deletion was accepted, but DigiCRM could not disable the tenant integration. Manual reconciliation is required.",
        ) from exc


@router.post(
    "/taskvocal/sub-orgs/{client_id}/keys",
    status_code=status.HTTP_200_OK,
)
async def create_taskvocal_sub_org_key(
    client_id: str,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Rotate/create a sub-org key and persist it to its linked DigiCRM tenant.

    Expected body: {"tenant_id": 123, "key": { ...provider fields... }}.
    """
    tenant_id = payload.get("tenant_id")
    key_payload = payload.get("key")
    if isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0:
        raise HTTPException(status_code=400, detail="A valid tenant_id is required.")
    if not isinstance(key_payload, dict) or not key_payload:
        raise HTTPException(status_code=400, detail="A non-empty key object is required.")

    integration = get_tenant_integration(db, tenant_id, "taskvocal")
    tenant_settings = dict(integration.settings or {}) if integration else {}
    if not integration or str(tenant_settings.get("sub_org_client_id")) != str(client_id):
        raise HTTPException(status_code=404, detail="This Sub-Organization is not linked to the specified tenant.")

    client = _get_taskvocal_parent_client()
    try:
        provider_response = await client.create_sub_org_key(client_id, key_payload)
        _, api_key = _taskvocal_sub_org_values(provider_response)
        if not api_key:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="TaskVocal did not return a recognizable API key. The new key was not saved; inspect the provider response before retrying.",
            )
        credentials = get_integration_credentials(
            db, tenant_id, "taskvocal", require_enabled=False
        ) if integration.credentials_encrypted else {}
        credentials["api_key"] = api_key
        tenant_settings["credential_source"] = "platform_sub_org"
        tenant_settings["sub_org_key_rotated_at"] = datetime.now(timezone.utc).isoformat()
        rotated_key_id = _taskvocal_sub_org_key_id(provider_response)
        if rotated_key_id:
            tenant_settings["sub_org_active_key_id"] = rotated_key_id
        else:
            # The new secret is saved, but its ID is unknown; block all revokes
            # until the provider's key ID can be reconciled safely.
            tenant_settings.pop("sub_org_active_key_id", None)
        saved = save_tenant_integration(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
            is_enabled=integration.is_enabled,
            credentials=credentials,
            settings=tenant_settings,
        )
        return {
            "success": True,
            "message": "New TaskVocal Sub-Organization API key saved securely.",
            "tenant_id": tenant_id,
            "client_id": client_id,
            "integration_id": saved.id,
            "api_key_saved": True,
            "provider_response": _redact_taskvocal_sub_org_api_key(provider_response),
        }
    except HTTPException:
        raise
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except Exception:
        db.rollback()
        logger.exception("TaskVocal key rotation failed to persist for tenant %s", tenant_id)
        raise HTTPException(
            status_code=500,
            detail="TaskVocal may have created the new key, but DigiCRM could not save it. Verify the provider key state before retrying.",
        )


@router.get(
    "/taskvocal/sub-orgs/{client_id}/keys",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_sub_org_keys(
    client_id: str,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List API keys for a TaskVocal sub-organization."""
    client = _get_taskvocal_parent_client()
    try:
        return await client.list_sub_org_keys(client_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/taskvocal/sub-orgs/{client_id}/keys/{key_id}/revoke",
    status_code=status.HTTP_200_OK,
)
async def revoke_taskvocal_sub_org_key(
    client_id: str,
    key_id: str,
    tenant_id: int = Query(..., gt=0),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Revoke a key only when it is proven not to be the tenant's active key.

    DigiCRM records the provider key ID returned during provisioning/rotation.
    If TaskVocal did not return that ID, the route fails closed rather than risk
    revoking the only credential currently stored for the tenant.
    """
    integration = get_tenant_integration(db, tenant_id, "taskvocal")
    tenant_settings = dict(integration.settings or {}) if integration else {}
    if not integration or str(tenant_settings.get("sub_org_client_id")) != str(client_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="This Sub-Organization is not linked to the specified tenant.",
        )

    active_key_id = tenant_settings.get("sub_org_active_key_id")
    if not isinstance(active_key_id, (str, int)) or not str(active_key_id).strip():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "DigiCRM cannot safely identify the tenant's currently stored TaskVocal key. "
                "Key revocation is blocked until the active key ID is reconciled."
            ),
        )
    if str(active_key_id) == str(key_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This is the API key currently stored for the tenant. Rotate the tenant's "
                "Sub-Organization key and confirm the replacement is saved before revoking this key."
            ),
        )

    client = _get_taskvocal_parent_client()
    try:
        result = await client.revoke_sub_org_key(client_id, key_id)
        return {
            "success": True,
            "message": "TaskVocal sub-organization API key revocation request completed.",
            "tenant_id": tenant_id,
            "client_id": client_id,
            "revoked_key_id": key_id,
            "provider_response": result,
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL ASSISTANT MANAGEMENT
# ---------------------------------------------------------

def _get_taskvocal_client(
    db: Session,
    tenant_id: int,
) -> TaskVocalClient:
    """Build a TaskVocal client using only this tenant's linked Sub-Org key.

    The platform parent key is deliberately never used for tenant operations.
    A tenant must have a persisted Sub-Organization mapping and its own
    encrypted API key before assistants, campaigns, calls or webhooks can run.
    """
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
    )

    if integration is None or not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="TaskVocal is not enabled for this company.",
        )

    tenant_settings = integration.settings or {}
    sub_org_client_id = tenant_settings.get("sub_org_client_id")
    sub_org_status = tenant_settings.get("sub_org_status")

    if not isinstance(sub_org_client_id, (str, int)) or not str(sub_org_client_id).strip():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "This company is not linked to a TaskVocal Sub-Organization. "
                "Ask DigiCRM Super Admin to provision its TaskVocal workspace."
            ),
        )

    if sub_org_status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This company's TaskVocal Sub-Organization is not active.",
        )

    try:
        credentials = get_integration_credentials(
            db=db,
            tenant_id=tenant_id,
            provider="taskvocal",
            require_enabled=True,
        )
        api_key = credentials.get("api_key")
        if not isinstance(api_key, str) or not api_key.strip():
            raise TaskVocalConfigurationError(
                "The TaskVocal Sub-Organization API key is missing from the encrypted tenant credentials."
            )

        return TaskVocalClient(
            base_url=getattr(settings, "TASKVOCAL_API_BASE_URL", ""),
            api_key=api_key.strip(),
            timeout=getattr(
                settings,
                "TASKVOCAL_REQUEST_TIMEOUT_SECONDS",
                20.0,
            ),
        )
    except (ValueError, TypeError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.post(
    "/taskvocal/assistants",
    status_code=status.HTTP_200_OK,
)
async def create_taskvocal_assistant(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Create a TaskVocal assistant using the provider's request schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.create_assistant(payload)
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/assistants",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_assistants(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List TaskVocal assistants belonging to the configured API account."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.list_assistants()
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/assistants/{agent_id}",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_assistant(
    agent_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Retrieve one TaskVocal assistant by provider agent ID."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.get_assistant(agent_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.patch(
    "/taskvocal/assistants/{agent_id}",
    status_code=status.HTTP_200_OK,
)
async def update_taskvocal_assistant(
    agent_id: str,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Update a TaskVocal assistant using the provider's PATCH schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.update_assistant(agent_id, payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.delete(
    "/taskvocal/assistants/{agent_id}",
    status_code=status.HTTP_200_OK,
)
async def delete_taskvocal_assistant(
    agent_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Delete a TaskVocal assistant by provider agent ID."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        result = await client.delete_assistant(agent_id)
        return {
            "success": True,
            "message": "TaskVocal assistant deletion request completed.",
            "provider_response": result,
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL KNOWLEDGE BASE MANAGEMENT
# ---------------------------------------------------------

@router.post(
    "/taskvocal/knowledge/documents",
    status_code=status.HTTP_200_OK,
)
async def create_taskvocal_knowledge_document(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Ingest a TaskVocal knowledge document from the provider JSON schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.create_knowledge_document(payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/taskvocal/knowledge/files",
    status_code=status.HTTP_200_OK,
)
async def upload_taskvocal_knowledge_files(
    files: list[UploadFile] = File(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Upload one or more knowledge files using multipart form data."""
    if not files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one file is required.",
        )

    multipart_files = []
    try:
        for uploaded_file in files:
            content = await uploaded_file.read()
            if not content:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Uploaded file '{uploaded_file.filename or 'unnamed'}' is empty.",
                )
            multipart_files.append(
                (
                    "files",
                    (
                        uploaded_file.filename or "upload",
                        content,
                        uploaded_file.content_type or "application/octet-stream",
                    ),
                )
            )

        client = _get_taskvocal_client(db, _get_tenant_id(user))
        return await client.upload_knowledge_files(
            files=multipart_files,
        )
    except HTTPException:
        raise
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    finally:
        for uploaded_file in files:
            await uploaded_file.close()


@router.post(
    "/taskvocal/knowledge/search",
    status_code=status.HTTP_200_OK,
)
async def search_taskvocal_knowledge(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Search indexed TaskVocal knowledge using the provider JSON schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.search_knowledge(payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/knowledge/documents",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_knowledge_documents(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List the current tenant API account's TaskVocal knowledge documents."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.list_knowledge_documents()
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/knowledge/documents/{doc_name}",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_knowledge_document(
    doc_name: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Get one TaskVocal knowledge document by provider document name."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.get_knowledge_document(doc_name)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.put(
    "/taskvocal/knowledge/documents/{doc_name}",
    status_code=status.HTTP_200_OK,
)
async def replace_taskvocal_knowledge_document(
    doc_name: str,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Replace one TaskVocal knowledge document using provider JSON schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.replace_knowledge_document(doc_name, payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.delete(
    "/taskvocal/knowledge/documents/{doc_name}",
    status_code=status.HTTP_200_OK,
)
async def delete_taskvocal_knowledge_document(
    doc_name: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Delete one TaskVocal knowledge document by provider document name."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        result = await client.delete_knowledge_document(doc_name)
        return {
            "success": True,
            "message": "TaskVocal knowledge document deletion request completed.",
            "provider_response": result,
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL CAMPAIGN MANAGEMENT
# ---------------------------------------------------------

@router.post(
    "/taskvocal/campaigns",
    status_code=status.HTTP_200_OK,
)
async def create_taskvocal_campaign(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Create a TaskVocal campaign using the provider JSON schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.create_campaign(payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/campaigns",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_campaigns(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List campaigns for the current tenant's TaskVocal API account."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.list_campaigns()
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/campaigns/{campaign_id}",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_campaign(
    campaign_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Retrieve one TaskVocal campaign by provider campaign ID."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.get_campaign(campaign_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.get(
    "/taskvocal/campaigns/{campaign_id}/contacts",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_campaign_contacts(
    campaign_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List contacts attached to a TaskVocal campaign."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.list_campaign_contacts(campaign_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.patch(
    "/taskvocal/campaigns/{campaign_id}",
    status_code=status.HTTP_200_OK,
)
async def update_taskvocal_campaign(
    campaign_id: str,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Update TaskVocal campaign configuration using provider JSON."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.update_campaign(campaign_id, payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.delete(
    "/taskvocal/campaigns/{campaign_id}",
    status_code=status.HTTP_200_OK,
)
async def delete_taskvocal_campaign(
    campaign_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Delete a TaskVocal campaign by provider campaign ID."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        result = await client.delete_campaign(campaign_id)
        return {
            "success": True,
            "message": "TaskVocal campaign deletion request completed.",
            "provider_response": result,
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL WEBHOOK MANAGEMENT
# ---------------------------------------------------------


def _taskvocal_webhook_signing_secret(provider_response: Any) -> Optional[str]:
    """Extract a documented signing-secret field from common response envelopes."""
    if not isinstance(provider_response, dict):
        return None

    candidates = [provider_response]
    nested_data = provider_response.get("data")
    if isinstance(nested_data, dict):
        candidates.append(nested_data)

    for candidate in candidates:
        for key in (
            "webhook_signing_secret",
            "webhook_secret",
            "signing_secret",
        ):
            value = candidate.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return None


def _redact_taskvocal_webhook_secret(provider_response: Any) -> Any:
    """Return a response copy without provider signing-secret material."""
    if not isinstance(provider_response, dict):
        return provider_response

    safe_response = deepcopy(provider_response)
    secret_keys = {
        "webhook_signing_secret",
        "webhook_secret",
        "signing_secret",
    }
    for candidate in [safe_response, safe_response.get("data")]:
        if isinstance(candidate, dict):
            for key in secret_keys:
                candidate.pop(key, None)
    return safe_response


def _store_taskvocal_webhook_secret(
    db: Session,
    tenant_id: int,
    provider_response: Any,
) -> bool:
    """Persist a returned webhook secret inside the tenant's encrypted credentials."""
    signing_secret = _taskvocal_webhook_signing_secret(provider_response)
    if not signing_secret:
        return False

    credentials = get_integration_credentials(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
        require_enabled=True,
    )
    credentials["webhook_signing_secret"] = signing_secret
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
    )
    save_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
        is_enabled=True,
        credentials=credentials,
        settings=(integration.settings or {}) if integration else {},
    )
    return True


@router.post(
    "/taskvocal/webhooks",
    status_code=status.HTTP_200_OK,
)
async def create_taskvocal_webhook(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Register a TaskVocal webhook at DigiCRM's configured public receiver.

    The destination URL is platform-managed so tenant administrators cannot
    redirect provider events to an arbitrary endpoint. They may choose a subset
    of the documented call lifecycle events.
    """
    tenant_id = _get_tenant_id(user)
    client = _get_taskvocal_client(db, tenant_id)

    configured_url = getattr(settings, "TASKVOCAL_WEBHOOK_PUBLIC_URL", "")
    if not isinstance(configured_url, str) or not configured_url.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TASKVOCAL_WEBHOOK_PUBLIC_URL is not configured on the DigiCRM platform.",
        )
    configured_url = configured_url.strip()
    parsed_url = urlsplit(configured_url)
    if (
        parsed_url.scheme.lower() != "https"
        or not parsed_url.netloc
        or parsed_url.username is not None
        or parsed_url.password is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TASKVOCAL_WEBHOOK_PUBLIC_URL must be a valid public HTTPS URL.",
        )

    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Webhook configuration must be a JSON object.",
        )

    webhook_payload = dict(payload)
    # The receiver URL must always point to this DigiCRM installation.
    webhook_payload["url"] = configured_url
    allowed_events = {
        "call.ringing",
        "call.answered",
        "call.completed",
        "call.failed",
    }
    requested_events = webhook_payload.get("events")
    if requested_events is None:
        webhook_payload["events"] = sorted(allowed_events)
    elif (
        not isinstance(requested_events, list)
        or not requested_events
        or any(not isinstance(event, str) for event in requested_events)
        or not set(requested_events).issubset(allowed_events)
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="events must be a non-empty list containing only supported TaskVocal call events.",
        )

    try:
        result = await client.create_webhook(webhook_payload)
        secret_saved = _store_taskvocal_webhook_secret(db, tenant_id, result)
        return {
            "success": True,
            "message": (
                "TaskVocal webhook registered and its signing secret saved securely."
                if secret_saved
                else "TaskVocal webhook registration completed, but no signing secret was returned. Confirm the provider's webhook signing configuration before relying on delivery."
            ),
            "signing_secret_saved": secret_saved,
            "provider_response": _redact_taskvocal_webhook_secret(result),
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception("TaskVocal webhook was created but its signing secret could not be persisted for tenant %s", tenant_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TaskVocal may have registered the webhook, but DigiCRM could not securely persist its signing secret. Check the provider webhook before retrying.",
        ) from exc


@router.get(
    "/taskvocal/webhooks",
    status_code=status.HTTP_200_OK,
)
async def list_taskvocal_webhooks(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List webhooks registered against the current tenant's TaskVocal account."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.list_webhooks()
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.patch(
    "/taskvocal/webhooks/{webhook_id}",
    status_code=status.HTTP_200_OK,
)
async def update_taskvocal_webhook(
    webhook_id: str,
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Update a TaskVocal webhook using the provider's documented PATCH schema."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        return await client.update_webhook(webhook_id, payload)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.delete(
    "/taskvocal/webhooks/{webhook_id}",
    status_code=status.HTTP_200_OK,
)
async def delete_taskvocal_webhook(
    webhook_id: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Delete a TaskVocal webhook by its provider webhook ID."""
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        result = await client.delete_webhook(webhook_id)
        return {
            "success": True,
            "message": "TaskVocal webhook deletion request completed.",
            "provider_response": result,
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# TASKVOCAL CALL MANAGEMENT
# ---------------------------------------------------------


def _serialize_taskvocal_call_activity(activity: CommunicationActivity) -> dict[str, Any]:
    return {
        "activity_id": activity.id,
        "lead_id": activity.lead_id,
        "provider": activity.provider,
        "channel": activity.channel,
        "direction": activity.direction,
        "status": activity.status,
        "provider_status": activity.provider_status,
        "call_sid": activity.provider_reference,
        "recipient": activity.recipient,
        "duration_seconds": activity.duration_seconds,
        "call_disposition": activity.call_disposition,
        "error_message": activity.error_message,
        "metadata": activity.metadata_json or {},
        "attempted_at": activity.attempted_at,
        "provider_accepted_at": activity.provider_accepted_at,
        "connected_at": activity.connected_at,
        "completed_at": activity.completed_at,
        "created_at": activity.created_at,
        "updated_at": activity.updated_at,
    }


def _get_taskvocal_call_activity(
    db: Session,
    user: User,
    activity_id: int,
) -> CommunicationActivity:
    tenant_id = _get_tenant_id(user)
    activity = get_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity_id,
    )
    if (
        activity is None
        or activity.provider != "taskvocal"
        or activity.channel != "call"
        or activity.lead_id is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="TaskVocal call record not found.",
        )

    _get_accessible_lead(db, user, activity.lead_id)
    return activity


@router.post(
    "/taskvocal/leads/{lead_id}/calls",
    status_code=status.HTTP_202_ACCEPTED,
)
async def initiate_taskvocal_call_for_lead(
    lead_id: int,
    payload: TaskVocalCallRequest,
    user: User = Depends(require_feature_permission("ai_voice", "initiate_call")),
    db: Session = Depends(get_db),
):
    """Queue an outbound TaskVocal call using the phone saved on a CRM lead."""
    tenant_id = _get_tenant_id(user)
    lead = _get_accessible_lead(db, user, lead_id)
    phone_number = _get_lead_phone(lead)

    # TaskVocal documents E.164 destination numbers. Do not guess a country
    # code or silently rewrite the number stored in the CRM.
    normalized_phone = phone_number.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if not normalized_phone.startswith("+") or not normalized_phone[1:].isdigit() or not 8 <= len(normalized_phone[1:]) <= 15:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The lead phone number must be stored in E.164 format (for example, +919876543210).",
        )

    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
    )
    integration_settings = (integration.settings or {}) if integration else {}
    campaign_id = (
        payload.campaign_id
        or integration_settings.get("campaign_id")
        or integration_settings.get("taskvocal_campaign_id")
    )
    if not isinstance(campaign_id, str) or not campaign_id.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A TaskVocal campaign ID is required. Provide campaign_id or configure it in the TaskVocal integration settings.",
        )

    client = _get_taskvocal_client(db, tenant_id)

    activity = create_communication_activity(
        db=db,
        tenant_id=tenant_id,
        channel="call",
        provider="taskvocal",
        lead_id=lead.id,
        initiated_by_user_id=user.id,
        assigned_to_user_id=lead.assigned_to,
        direction="outbound",
        status="initiated",
        recipient=normalized_phone,
        content=payload.call_reason,
        metadata_json={
            "campaign_id": campaign_id.strip(),
            "request_source": "digicrm_ai",
        },
    )

    request_body: dict[str, Any] = {
        "campaign_id": campaign_id.strip(),
        "to_number": normalized_phone,
        "lead_name": lead.name,
        "variables": {
            **(payload.variables or {}),
            # These identifiers are reserved by DigiCRM and must never be
            # overridden by caller-supplied custom variables.
            "crm_lead_id": lead.id,
            "tenant_id": tenant_id,
        },
    }
    if payload.call_reason:
        request_body["call_reason"] = payload.call_reason

    idempotency_key = f"digicrm-taskvocal-{tenant_id}-{activity.id}"

    # Persist the provider idempotency key before making the network request.
    # If this process exits while waiting for TaskVocal, the CRM record still
    # contains the exact key needed to reconcile the request safely.
    activity_metadata = dict(activity.metadata_json or {})
    activity_metadata.update({
        "idempotency_key": idempotency_key,
        "dispatch_outcome": "pending",
    })
    activity = update_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity.id,
        metadata_json=activity_metadata,
    )

    def _latest_activity_metadata() -> tuple[CommunicationActivity, dict[str, Any]]:
        latest = get_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
        )
        if latest is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The TaskVocal call activity could not be found.",
            )
        return latest, dict(latest.metadata_json or {})

    def _record_uncertain_outcome(reason: str, provider_response: Any = None):
        latest, latest_metadata = _latest_activity_metadata()
        latest_metadata.update({
            "idempotency_key": idempotency_key,
            "dispatch_outcome": "unknown",
        })
        if provider_response is not None:
            latest_metadata["provider_response"] = provider_response

        # A webhook may have advanced the call while the HTTP request was in
        # flight. Preserve that newer state and its provider status/error.
        current_status = (latest.status or "").strip().lower()
        advanced_statuses = {
            "accepted", "queued", "ringing", "connected",
            "completed", "failed", "unanswered", "busy", "cancelled", "rejected",
        }
        updates: dict[str, Any] = {"metadata_json": latest_metadata}
        if current_status not in advanced_statuses:
            updates.update({
                "status": "submitted",
                "provider_status": "outcome_unknown",
                "error_message": reason[:1000],
            })
        return update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            **updates,
        )

    try:
        provider_response = await client.create_call(
            request_body,
            idempotency_key=idempotency_key,
        )

        if not isinstance(provider_response, dict):
            uncertain_activity = _record_uncertain_outcome(
                "TaskVocal returned an unexpected response. The call may have been accepted; reconcile it before retrying.",
                provider_response,
            )
            return {
                "success": False,
                "outcome": "unknown",
                "message": "TaskVocal returned an unexpected response. The call may have been accepted. Do not retry until this call is reconciled.",
                "call": _serialize_taskvocal_call_activity(uncertain_activity),
                "idempotency_key": idempotency_key,
            }

        call_sid = provider_response.get("call_sid")
        if not isinstance(call_sid, str) or not call_sid.strip():
            uncertain_activity = _record_uncertain_outcome(
                "TaskVocal response did not include a call_sid. The call may have been accepted; reconcile it before retrying.",
                provider_response,
            )
            return {
                "success": False,
                "outcome": "unknown",
                "message": "TaskVocal did not return a call_sid. The call may have been accepted. Do not retry until this call is reconciled.",
                "call": _serialize_taskvocal_call_activity(uncertain_activity),
                "idempotency_key": idempotency_key,
                "provider_response": provider_response,
            }

        latest, latest_metadata = _latest_activity_metadata()
        latest_metadata.update({
            "provider_response": provider_response,
            "idempotency_key": idempotency_key,
            "dispatch_outcome": "accepted",
        })
        current_status = (latest.status or "").strip().lower()
        advanced_statuses = {
            "accepted", "ringing", "connected", "completed",
            "failed", "unanswered", "busy", "cancelled", "rejected",
        }
        updates = {
            "provider_reference": call_sid.strip(),
            "metadata_json": latest_metadata,
        }
        if current_status not in advanced_statuses:
            updates.update({
                "status": "queued",
                "provider_status": str(provider_response.get("status") or "queued")[:100],
                "error_message": None,
            })
        activity = update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            **updates,
        )
        return {
            "success": True,
            "message": "TaskVocal call queued successfully.",
            "call": _serialize_taskvocal_call_activity(activity),
            "provider_response": provider_response,
        }

    except TaskVocalAPIError as exc:
        safe_error = str(exc)[:1000]
        # A timeout-like response, conflict, or server error can occur after
        # the provider has accepted the request. Treat those as uncertain.
        uncertain_http_statuses = {408, 409}
        if exc.status_code in uncertain_http_statuses or (
            exc.status_code is not None and exc.status_code >= 500
        ):
            uncertain_activity = _record_uncertain_outcome(safe_error)
            return {
                "success": False,
                "outcome": "unknown",
                "message": "TaskVocal could not confirm the call request outcome. Do not retry until this call is reconciled.",
                "call": _serialize_taskvocal_call_activity(uncertain_activity),
                "idempotency_key": idempotency_key,
            }

        # Other provider 4xx responses are explicit request rejections.
        latest, latest_metadata = _latest_activity_metadata()
        latest_metadata.update({"idempotency_key": idempotency_key, "dispatch_outcome": "rejected"})
        update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            status="failed",
            provider_status=f"http_{exc.status_code or 'error'}",
            error_message=safe_error,
            metadata_json=latest_metadata,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        ) from exc

    except TaskVocalError as exc:
        safe_error = str(exc)[:1000]
        # Transport failures and timeouts have an unknown provider-side result.
        uncertain_activity = _record_uncertain_outcome(safe_error)
        return {
            "success": False,
            "outcome": "unknown",
            "message": "TaskVocal did not confirm the call request outcome. Do not retry until this call is reconciled.",
            "call": _serialize_taskvocal_call_activity(uncertain_activity),
            "idempotency_key": idempotency_key,
        }

    except ValueError as exc:
        safe_error = str(exc)[:1000]
        latest, latest_metadata = _latest_activity_metadata()
        latest_metadata.update({"idempotency_key": idempotency_key, "dispatch_outcome": "rejected"})
        update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            status="failed",
            provider_status="dispatch_rejected",
            error_message=safe_error,
            metadata_json=latest_metadata,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=safe_error,
        ) from exc


@router.get(
    "/taskvocal/calls/{activity_id}",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_call_record(
    activity_id: int,
    user: User = Depends(require_feature_permission("ai_voice", "view")),
    db: Session = Depends(get_db),
):
    """Get the tenant- and lead-scoped CRM record for a TaskVocal call."""
    activity = _get_taskvocal_call_activity(db, user, activity_id)
    return _serialize_taskvocal_call_activity(activity)


def _extract_taskvocal_call_artifacts(value: Any) -> dict[str, Any]:
    """Extract recognized call artifacts without assuming one response shape."""
    aliases = {
        "recording_url": {"recording_url", "recordingurl", "recording"},
        "transcript": {"transcript", "transcript_text", "transcripttext"},
        "summary": {"summary", "call_summary", "callsummary"},
        "duration_seconds": {"duration_seconds", "durationseconds", "duration"},
        "call_disposition": {"call_disposition", "calldisposition", "disposition"},
    }
    extracted: dict[str, Any] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                normalized = str(key).replace("-", "_").lower()
                compact = normalized.replace("_", "")
                for canonical, accepted in aliases.items():
                    if normalized in accepted or compact in accepted:
                        if item is not None and isinstance(item, (str, int, float, bool, dict, list)):
                            extracted[canonical] = item
                        break
                if isinstance(item, (dict, list)):
                    walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return extracted


@router.get(
    "/taskvocal/calls/{activity_id}/logs",
    status_code=status.HTTP_200_OK,
)
async def get_taskvocal_call_logs(
    activity_id: int,
    user: User = Depends(require_feature_permission("ai_voice", "view")),
    db: Session = Depends(get_db),
):
    """Fetch call logs and persist recognized artifacts for Lead 360 history."""
    activity = _get_taskvocal_call_activity(db, user, activity_id)
    if not activity.provider_reference:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The TaskVocal call has not received a provider call ID yet.",
        )
    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        provider_response = await client.get_call_logs(activity.provider_reference)
        artifacts = _extract_taskvocal_call_artifacts(provider_response)
        metadata = dict(activity.metadata_json or {})
        if isinstance(provider_response, (dict, list)):
            metadata["taskvocal_call_logs"] = provider_response
        for key, value in artifacts.items():
            metadata[f"taskvocal_{key}"] = value

        updates: dict[str, Any] = {"metadata_json": metadata}
        duration = artifacts.get("duration_seconds")
        if isinstance(duration, int) and not isinstance(duration, bool) and duration >= 0:
            updates["duration_seconds"] = duration
        disposition = artifacts.get("call_disposition")
        if isinstance(disposition, str) and disposition.strip():
            updates["call_disposition"] = disposition.strip()[:100]

        updated_activity = update_communication_activity(
            db=db,
            tenant_id=_get_tenant_id(user),
            activity_id=activity.id,
            **updates,
        )
        return {
            "success": True,
            "provider_response": provider_response,
            "call": _serialize_taskvocal_call_activity(updated_activity or activity),
        }
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/taskvocal/calls/{activity_id}/stop",
    status_code=status.HTTP_200_OK,
)
async def stop_taskvocal_call(
    activity_id: int,
    user: User = Depends(require_feature_permission("ai_voice", "initiate_call")),
    db: Session = Depends(get_db),
):
    """Request that TaskVocal stop an active call."""
    activity = _get_taskvocal_call_activity(db, user, activity_id)
    if not activity.provider_reference:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The TaskVocal call has not received a provider call ID yet.",
        )
    if activity.status in {"completed", "failed", "unanswered", "busy", "cancelled", "rejected"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"This call is already in a terminal state: {activity.status}.",
        )

    client = _get_taskvocal_client(db, _get_tenant_id(user))
    try:
        provider_response = await client.stop_call(activity.provider_reference)
        return {
            "success": True,
            "message": "TaskVocal stop request submitted. Final status will be synchronized by webhook.",
            "provider_response": provider_response,
            "call": _serialize_taskvocal_call_activity(activity),
        }
    except TaskVocalAPIError as exc:
        if exc.status_code in {408, 409} or exc.status_code >= 500:
            detail = (
                "TaskVocal did not provide a definitive response to the stop request. "
                "The call may already be stopping; do not submit another stop request "
                "until the call status is checked or a webhook is received."
            )
        else:
            detail = f"TaskVocal rejected the stop request: {exc}"
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=detail,
        ) from exc
    except TaskVocalError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=(
                "The outcome of the TaskVocal stop request is unknown because the "
                "connection failed or timed out. The call may already be stopping; "
                "check its status or wait for a webhook before trying again."
            ),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# DIALSHREE AGENT APIs
# ---------------------------------------------------------

def _get_dialshree_client(
    db: Session,
    tenant_id: int,
) -> DialShreeClient:
    """Build a DialShree client from the current tenant's saved credentials."""
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="dialshree",
    )

    if not integration or not integration.is_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="DialShree is not enabled for this company.",
        )

    try:
        credentials = get_integration_credentials(
            db=db,
            tenant_id=tenant_id,
            provider="dialshree",
            require_enabled=True,
        )
        return DialShreeClient(
            credentials=credentials,
            settings=integration.settings or {},
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


@router.get(
    "/dialshree/me",
    status_code=status.HTTP_200_OK,
)
def get_my_dialshree_calling_status(
    user: User = Depends(
        require_role(
            SUPER_ADMIN_ROLE,
            ADMIN_ROLE,
            MANAGER_ROLE,
            EXECUTIVE_ROLE,
        )
    ),
    db: Session = Depends(get_db),
):
    """Return only the authenticated user's tenant-scoped calling status."""
    tenant_id = _get_tenant_id(user)
    integration = get_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="dialshree",
    )
    mapping = get_user_dialshree_agent_mapping(
        db=db,
        tenant_id=tenant_id,
        user_id=user.id,
        active_only=True,
    )

    enabled = bool(integration and integration.is_enabled)
    credentials_configured = bool(
        integration and integration.credentials_encrypted
    )
    return {
        "provider": "dialshree",
        "is_enabled": enabled,
        "credentials_configured": credentials_configured,
        "connection_status": (
            integration.connection_status if integration else "not_configured"
        ),
        "agent_mapped": mapping is not None,
        "agent_user": mapping.agent_user if mapping else None,
        "can_call": bool(enabled and credentials_configured and mapping),
    }


@router.get(
    "/dialshree/agents/logged-in",
    status_code=status.HTTP_200_OK,
)
async def get_dialshree_logged_in_agents(
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Return agents currently logged in to this tenant's DialShree account."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.get_logged_in_agents()
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/status",
    status_code=status.HTTP_200_OK,
)
async def set_dialshree_agent_external_status(
    agent_user: str,
    payload: DialShreeExternalStatusRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Set an agent's external status in DialShree."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.external_status(
            agent_user=agent_user,
            value=payload.value,
            callback_datetime=payload.callback_datetime,
            callback_type=payload.callback_type,
            callback_comments=payload.callback_comments,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/pause",
    status_code=status.HTTP_200_OK,
)
async def pause_dialshree_agent(
    agent_user: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Pause one agent in the tenant's DialShree account."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.set_agent_pause(agent_user, "PAUSE")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/resume",
    status_code=status.HTTP_200_OK,
)
async def resume_dialshree_agent(
    agent_user: str,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Resume one paused agent in the tenant's DialShree account."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.set_agent_pause(agent_user, "RESUME")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/hangup",
    status_code=status.HTTP_200_OK,
)
async def hangup_dialshree_agent_call(
    agent_user: str,
    user: User = Depends(
        require_role(
            SUPER_ADMIN_ROLE,
            ADMIN_ROLE,
            MANAGER_ROLE,
            EXECUTIVE_ROLE,
        )
    ),
    db: Session = Depends(get_db),
):
    """Request hangup for the active call of one DialShree agent."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.hangup_call(agent_user)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# ADDITIONAL DIALSHREE AGENT APIs
# ---------------------------------------------------------

@router.post(
    "/dialshree/leads/{lead_id}/manual-dial",
    status_code=status.HTTP_200_OK,
)
async def manual_dial_dialshree_lead(
    lead_id: int,
    payload: DialShreeManualDialRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Request a DialShree manual dial using the selected CRM lead's phone."""
    tenant_id = _get_tenant_id(user)
    lead = _get_accessible_lead(db, user, lead_id)
    phone_number = _get_lead_phone(lead)

    # Use the authenticated CRM user's active mapping. Never trust a
    # browser-supplied agent username to select another agent's extension.
    mapping = get_user_dialshree_agent_mapping(
        db=db,
        tenant_id=tenant_id,
        user_id=user.id,
        active_only=True,
    )
    if mapping is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your CRM user is not mapped to an active DialShree agent.",
        )
    if payload.agent_user != mapping.agent_user:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only initiate calls using your own DialShree agent mapping.",
        )

    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.manual_dial(
            phone_number=phone_number,
            agent_user=mapping.agent_user,
            lead_id=str(lead.id),
            search=payload.search,
            preview=payload.preview,
            focus=payload.focus,
            vendor_id=payload.vendor_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/park-call",
    status_code=status.HTTP_200_OK,
)
async def park_dialshree_agent_call(
    agent_user: str,
    payload: DialShreeParkCallRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Park or retrieve a customer call for a DialShree agent."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.park_call(agent_user, payload.value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/{agent_user}/pause-code",
    status_code=status.HTTP_200_OK,
)
async def set_dialshree_agent_pause_code(
    agent_user: str,
    payload: DialShreePauseCodeRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Set the pause code for a DialShree agent."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.set_pause_code(agent_user, payload.value)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/list",
    status_code=status.HTTP_200_OK,
)
async def list_dialshree_agents(
    payload: DialShreeListAgentsRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Retrieve the agent list from DialShree."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.list_agents(
            action=payload.action,
            agent_id=payload.agent_id,
            campaign_id=payload.campaign_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


@router.post(
    "/dialshree/agents/change-ingroups",
    status_code=status.HTTP_200_OK,
)
async def change_dialshree_agent_ingroups(
    payload: DialShreeChangeIngroupsRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Change the ingroups assigned to a DialShree agent."""
    tenant_id = _get_tenant_id(user)
    client = _get_dialshree_client(db, tenant_id)

    try:
        return await client.change_ingroups(
            value=payload.value,
            blended=payload.blended,
            agent_user=payload.agent_user,
            ingroup_choices=payload.ingroup_choices,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except DialShreeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# DIALSHREE CRM USER ↔ AGENT MAPPING APIs
# ---------------------------------------------------------

def _serialize_dialshree_agent_mapping(mapping):
    return {
        "id": mapping.id,
        "tenant_id": mapping.tenant_id,
        "user_id": mapping.user_id,
        "agent_user": mapping.agent_user,
        "is_active": mapping.is_active,
        "metadata_json": mapping.metadata_json or {},
        "created_at": mapping.created_at,
        "updated_at": mapping.updated_at,
    }


@router.get(
    "/dialshree/agents/mappings",
    status_code=status.HTTP_200_OK,
)
def list_dialshree_agent_mapping_records(
    active_only: bool = Query(default=False),
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """List CRM-to-DialShree agent mappings for the current tenant."""
    tenant_id = _get_tenant_id(user)

    mappings = list_dialshree_agent_mappings(
        db=db,
        tenant_id=tenant_id,
        active_only=active_only,
    )

    return {
        "items": [
            _serialize_dialshree_agent_mapping(mapping)
            for mapping in mappings
        ]
    }


@router.put(
    "/dialshree/agents/mappings/{user_id}",
    status_code=status.HTTP_200_OK,
)
def save_dialshree_agent_mapping_record(
    user_id: int,
    payload: DialShreeAgentMappingRequest,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Create or update the DialShree agent mapping for a tenant CRM user."""
    tenant_id = _get_tenant_id(user)

    try:
        mapping = save_dialshree_agent_mapping(
            db=db,
            tenant_id=tenant_id,
            user_id=user_id,
            agent_user=payload.agent_user,
            metadata_json=payload.metadata_json,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return _serialize_dialshree_agent_mapping(mapping)


@router.delete(
    "/dialshree/agents/mappings/{mapping_id}",
    status_code=status.HTTP_200_OK,
)
def deactivate_dialshree_agent_mapping_record(
    mapping_id: int,
    user: User = Depends(require_role(ADMIN_ROLE, SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Deactivate a mapping belonging to the current tenant."""
    tenant_id = _get_tenant_id(user)

    mapping = deactivate_dialshree_agent_mapping(
        db=db,
        tenant_id=tenant_id,
        mapping_id=mapping_id,
    )

    if mapping is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="DialShree agent mapping not found.",
        )

    return _serialize_dialshree_agent_mapping(mapping)


def _record_whatsapp_in_lead_tracker(
    db: Session,
    *,
    lead: Lead,
    user: User,
    activity_id: Optional[int],
) -> None:
    """Append a submitted WhatsApp message and qualify the active assignment response.

    Provider-accepted messages are responses only when the assigned user sent
    them. Unknown outcomes and failed attempts remain visible as communication
    history but do not stop the assignment response timer.
    """
    if not activity_id:
        return

    communication = (
        db.query(CommunicationActivity)
        .filter(
            CommunicationActivity.id == activity_id,
            CommunicationActivity.tenant_id == lead.tenant_id,
            CommunicationActivity.lead_id == lead.id,
            CommunicationActivity.channel == "whatsapp",
            CommunicationActivity.direction == "outbound",
        )
        .first()
    )
    if communication is None:
        return

    response_at = (
        communication.provider_accepted_at
        or communication.attempted_at
        or datetime.now(timezone.utc)
    )
    assignment = get_active_assignment(
        db,
        lead_id=lead.id,
        tenant_id=lead.tenant_id,
    )

    record_lead_activity(
        db,
        lead=lead,
        event_type="whatsapp_sent",
        title="WhatsApp message sent",
        actor_user_id=user.id,
        description="An outbound WhatsApp message was submitted to the provider.",
        assignment_history_id=assignment.id if assignment else None,
        source_type="communication_activity",
        source_id=communication.id,
        details={
            "channel": "whatsapp",
            "status": communication.status,
            "provider_status": communication.provider_status,
            "recipient": communication.recipient,
            "subject": communication.subject,
        },
        occurred_at=response_at,
    )

    provider_accepted = (
        communication.status in {"submitted", "accepted", "delivered", "read"}
        and bool(communication.provider_status)
        and communication.provider_status.startswith("http_")
    )
    is_assigned_user = (
        assignment is not None
        and assignment.assigned_to_user_id == user.id
    )

    if provider_accepted and is_assigned_user and assignment.first_response_at is None:
        assignment_started_at = assignment.started_at
        if response_at.tzinfo is None:
            response_at = response_at.replace(tzinfo=timezone.utc)
        if assignment_started_at.tzinfo is None:
            assignment_started_at = assignment_started_at.replace(tzinfo=timezone.utc)
        elapsed = int((response_at - assignment_started_at).total_seconds())
        elapsed = max(0, elapsed)

        first_response = record_lead_activity(
            db,
            lead=lead,
            event_type="first_response",
            title="First response sent",
            actor_user_id=user.id,
            description="The assigned user sent the first WhatsApp response for this assignment.",
            assignment_history_id=assignment.id,
            source_type="communication_activity",
            source_id=communication.id,
            details={
                "channel": "whatsapp",
                "duration_seconds": elapsed,
                "communication_activity_id": communication.id,
            },
            occurred_at=response_at,
        )
        assignment.first_response_at = response_at
        assignment.first_response_duration_seconds = elapsed
        assignment.first_response_event_id = first_response.id
        assignment.first_response_communication_id = communication.id

    db.commit()


# ---------------------------------------------------------
# SEND EMAIL TO LEAD
# ---------------------------------------------------------

@router.post(
    "/email/leads/{lead_id}/send",
    status_code=status.HTTP_200_OK,
)
def send_lead_email(
    lead_id: int,
    payload: LeadEmailRequest,
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):
    """Send an outbound email to a lead using only its tenant's verified SMTP."""
    tenant_id = _get_tenant_id(user)
    lead = _get_accessible_lead(db, user, lead_id)

    recipient = (lead.email or "").strip()
    if not recipient:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This lead does not have an email address.",
        )

    if payload.template_id is not None:
        try:
            template = get_email_template(
                db,
                tenant_id,
                payload.template_id,
            )
            rendered = render_email_template(template, payload.template_variables)
        except EmailTemplateServiceError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The selected email template is not available.",
            ) from exc
        except EmailTemplateRenderError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

        subject = rendered["subject"].strip()
        message_body = rendered["text_body"].strip() or rendered["html_body"].strip()
        html_body = rendered["html_body"]
        text_body = rendered["text_body"] or None
        template_metadata = {
            "template_id": template.id,
            "template_name": template.name,
            "template_is_system": bool(template.is_system),
        }
    else:
        subject = (payload.subject or "").strip()
        message_body = (payload.message_body or "").strip()
        if not subject or not message_body:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Email subject and message are required.",
            )
        escaped_body = html_escape(message_body).replace("\n", "<br>")
        html_body = f"<html><body><p>{escaped_body}</p></body></html>"
        text_body = message_body
        template_metadata = {}

    if not subject or not (message_body or html_body):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The rendered email must include a subject and message body.",
        )

    # Generate the RFC Message-ID before sending so the same identifier can
    # be persisted and later matched against incoming In-Reply-To/References.
    outbound_message_id = make_msgid()
    threading_headers = {"Message-ID": outbound_message_id}
    if payload.in_reply_to:
        threading_headers["In-Reply-To"] = payload.in_reply_to.strip()
    if payload.references:
        threading_headers["References"] = payload.references.strip()

    # Keep outbound and inbound activities on the same conversation-root
    # convention: first References ID, then In-Reply-To, then this Message-ID.
    if payload.references and payload.references.strip():
        thread_id = payload.references.strip().split()[0][:998]
    elif payload.in_reply_to and payload.in_reply_to.strip():
        thread_id = payload.in_reply_to.strip().split()[0][:998]
    else:
        thread_id = outbound_message_id[:998]

    activity = create_communication_activity(
        db=db,
        tenant_id=tenant_id,
        channel="email",
        provider="smtp",
        lead_id=lead.id,
        initiated_by_user_id=user.id,
        assigned_to_user_id=lead.assigned_to,
        direction="outbound",
        status="initiated",
        recipient=recipient,
        subject=subject,
        content=message_body,
        metadata_json={
            "request_source": "digicrm_ai",
            **template_metadata,
            "message_id": outbound_message_id,
            "in_reply_to": payload.in_reply_to.strip() if payload.in_reply_to else None,
            "references": payload.references.strip() if payload.references else None,
            "thread_id": thread_id,
        },
    )

    try:
        smtp_config = get_tenant_smtp_config(db=db, tenant_id=tenant_id)
    except ValueError as exc:
        update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            status="failed",
            error_message=str(exc),
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    sent = send_tenant_email(
        to_email=recipient,
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        smtp_config=smtp_config,
        headers=threading_headers,
    )

    if not sent:
        update_communication_activity(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            status="failed",
            error_message="Tenant SMTP delivery failed. Check the tenant SMTP configuration and mail server logs.",
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Email delivery failed. Please check the tenant SMTP configuration and try again.",
        )

    update_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity.id,
        status="accepted",
        provider_status="smtp_accepted",
    )

    return {
        "success": True,
        "message": "Email submitted successfully.",
        "activity_id": activity.id,
        "recipient": recipient,
        "status": "accepted",
    }


# ---------------------------------------------------------
# SEND WHATSAPP TEXT MESSAGE
# ---------------------------------------------------------

@router.post(
    "/whatsapp/leads/{lead_id}/text",
    status_code=status.HTTP_200_OK,
)
async def send_lead_whatsapp_text(
    lead_id: int,
    payload: WhatsAppTextRequest,
    user: User = Depends(
        require_feature_permission("whatsapp", "send_message")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    _ensure_whatsapp_consent(
        db,
        tenant_id,
        lead.id,
    )

    _ensure_whatsapp_enabled(
        db,
        tenant_id,
    )

    # Enforce Meta's 24-hour customer-service window on the backend.
    # The frontend eligibility check is informational; this check is
    # authoritative and prevents direct API calls outside the window.
    try:
        window_status = get_whatsapp_window_status(
            db=db,
            tenant_id=tenant_id,
            lead_id=lead.id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if not window_status["can_send_text"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "WHATSAPP_WINDOW_CLOSED",
                "message": (
                    "The 24-hour WhatsApp customer-service window is closed. "
                    "Send an approved WhatsApp template to continue."
                ),
                "window": window_status,
            },
        )

    phone_number = _get_lead_phone(lead)

    try:
        result = await send_text_message_for_lead(
            db=db,
            tenant_id=tenant_id,
            lead_id=lead.id,
            phone_number=phone_number,
            message_body=payload.message_body,
            initiated_by_user_id=user.id,
            assigned_to_user_id=lead.assigned_to,
        )

        try:
            _record_whatsapp_in_lead_tracker(
                db,
                lead=lead,
                user=user,
                activity_id=result.get("activity_id"),
            )
        except Exception:
            db.rollback()
            logger.exception(
                "WhatsApp was submitted, but its lead-tracker event could not be saved "
                "(tenant_id=%s, lead_id=%s).",
                tenant_id,
                lead.id,
            )

        return result

    except PipebotError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# SEND WHATSAPP TEMPLATE MESSAGE
# ---------------------------------------------------------

@router.post(
    "/whatsapp/leads/{lead_id}/template",
    status_code=status.HTTP_200_OK,
)
async def send_lead_whatsapp_template(
    lead_id: int,
    payload: WhatsAppTemplateRequest,
    user: User = Depends(
        require_feature_permission("whatsapp", "send_template")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    _ensure_whatsapp_consent(
        db,
        tenant_id,
        lead.id,
    )

    _ensure_whatsapp_enabled(
        db,
        tenant_id,
    )

    phone_number = _get_lead_phone(lead)

    try:
        result = await send_template_message_for_lead(
            db=db,
            tenant_id=tenant_id,
            lead_id=lead.id,
            phone_number=phone_number,
            template_name=payload.template_name,
            template_language=payload.template_language,
            contact=payload.contact,
            fields=payload.fields,
            initiated_by_user_id=user.id,
            assigned_to_user_id=lead.assigned_to,
        )

        try:
            _record_whatsapp_in_lead_tracker(
                db,
                lead=lead,
                user=user,
                activity_id=result.get("activity_id"),
            )
        except Exception:
            db.rollback()
            logger.exception(
                "WhatsApp template was submitted, but its lead-tracker event could not be saved "
                "(tenant_id=%s, lead_id=%s).",
                tenant_id,
                lead.id,
            )

        return result

    except PipebotError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc


# ---------------------------------------------------------
# GET LEAD COMMUNICATION HISTORY
# ---------------------------------------------------------

@router.get(
    "/leads/{lead_id}/activities",
    status_code=status.HTTP_200_OK,
)
def get_lead_communication_activities(
    lead_id: int,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=200),
    channel: Optional[str] = Query(
        default=None,
        pattern="^(call|whatsapp|email)$",
    ),
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    query = db.query(CommunicationActivity).filter(
        CommunicationActivity.tenant_id == tenant_id,
        CommunicationActivity.lead_id == lead.id,
    )

    if channel:
        query = query.filter(
            CommunicationActivity.channel == channel
        )

    total = query.count()

    activities = (
        query
        # IMAP replies are imported later than they were originally received.
        # attempted_at stores the message's Date header for inbound email and
        # the communication attempt time for outbound activity. Fall back to
        # created_at for older records without attempted_at.
        .order_by(
            func.coalesce(
                CommunicationActivity.attempted_at,
                CommunicationActivity.created_at,
            ).desc(),
            CommunicationActivity.id.desc(),
        )
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    return {
        "items": [
            {
                "id": activity.id,
                "lead_id": activity.lead_id,
                "channel": activity.channel,
                "direction": activity.direction,
                "provider": activity.provider,
                "status": activity.status,
                "provider_status": activity.provider_status,
                "provider_reference": activity.provider_reference,
                "recipient": activity.recipient,
                "subject": activity.subject,
                "content": activity.content,
                "call_disposition": activity.call_disposition,
                "duration_seconds": activity.duration_seconds,
                "initiated_by_user_id": activity.initiated_by_user_id,
                "assigned_to_user_id": activity.assigned_to_user_id,
                "error_message": activity.error_message,
                "metadata_json": activity.metadata_json or {},
                "attempted_at": activity.attempted_at,
                "provider_accepted_at": activity.provider_accepted_at,
                "connected_at": activity.connected_at,
                "completed_at": activity.completed_at,
                "delivered_at": activity.delivered_at,
                "read_at": activity.read_at,
                "created_at": activity.created_at,
                "updated_at": activity.updated_at,
            }
            for activity in activities
        ],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": (total + limit - 1) // limit,
        },
    }


# ---------------------------------------------------------
# GET LEAD EMAIL INBOX (THREADED CONVERSATIONS)
# ---------------------------------------------------------

@router.get(
    "/leads/{lead_id}/email-threads",
    status_code=status.HTTP_200_OK,
)
def get_lead_email_threads(
    lead_id: int,
    folder: Literal["all", "sent", "received"] = Query(default="all"),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):
    """Return a lead's tenant-scoped email inbox grouped by email thread."""
    tenant_id = _get_tenant_id(user)
    lead = _get_accessible_lead(db, user, lead_id)

    query = db.query(CommunicationActivity).filter(
        CommunicationActivity.tenant_id == tenant_id,
        CommunicationActivity.lead_id == lead.id,
        CommunicationActivity.channel == "email",
    )

    if folder == "sent":
        query = query.filter(CommunicationActivity.direction == "outbound")
    elif folder == "received":
        query = query.filter(CommunicationActivity.direction == "inbound")

    # A hard cap protects the inbox endpoint from unbounded history reads.
    # Normal pagination is applied to conversation threads after grouping.
    activities = (
        query
        .order_by(
            func.coalesce(
                CommunicationActivity.attempted_at,
                CommunicationActivity.created_at,
            ).desc(),
            CommunicationActivity.id.desc(),
        )
        .limit(5000)
        .all()
    )

    grouped: dict[str, list[CommunicationActivity]] = {}
    for activity in activities:
        metadata = activity.metadata_json or {}
        if not isinstance(metadata, dict):
            metadata = {}

        # Use the stored conversation root where available. Legacy records
        # get a unique fallback so unrelated messages are never merged.
        thread_id = (
            metadata.get("thread_id")
            or metadata.get("message_id")
            or activity.provider_reference
            or f"activity:{activity.id}"
        )
        thread_key = str(thread_id).strip() or f"activity:{activity.id}"
        grouped.setdefault(thread_key, []).append(activity)

    conversations = []
    for thread_key, thread_activities in grouped.items():
        def _activity_time_key(item):
            value = item.attempted_at or item.created_at
            if value is None:
                value = datetime.min.replace(tzinfo=timezone.utc)
            elif value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            return value.astimezone(timezone.utc).timestamp(), item.id

        thread_activities.sort(key=_activity_time_key)

        messages = []
        for activity in thread_activities:
            metadata = activity.metadata_json or {}
            if not isinstance(metadata, dict):
                metadata = {}
            message_id = metadata.get("message_id") or (
                activity.provider_reference if activity.provider in {"smtp", "imap"} else None
            )
            messages.append({
                "id": activity.id,
                "lead_id": activity.lead_id,
                "thread_id": metadata.get("thread_id") or thread_key,
                "message_id": message_id,
                "in_reply_to": metadata.get("in_reply_to"),
                "references": metadata.get("references"),
                "direction": activity.direction,
                "provider": activity.provider,
                "status": activity.status,
                "provider_status": activity.provider_status,
                "sender_name": metadata.get("from_name") if activity.direction == "inbound" else None,
                "sender_email": metadata.get("from_email") if activity.direction == "inbound" else None,
                "recipient": activity.recipient,
                "to": metadata.get("to"),
                "cc": metadata.get("cc"),
                "subject": activity.subject,
                "content": activity.content,
                "sent_or_received_at": activity.attempted_at or activity.created_at,
                "attempted_at": activity.attempted_at,
                "provider_accepted_at": activity.provider_accepted_at,
                "delivered_at": activity.delivered_at,
                "created_at": activity.created_at,
                "metadata": {
                    key: metadata.get(key)
                    for key in (
                        "from_name", "from_email", "to", "cc", "message_date",
                        "imap_uid", "mailbox_folder", "template_id", "template_name",
                        "is_system_template",
                    )
                    if metadata.get(key) is not None
                },
            })

        latest = thread_activities[-1]
        latest_metadata = latest.metadata_json or {}
        if not isinstance(latest_metadata, dict):
            latest_metadata = {}
        first = thread_activities[0]
        first_metadata = first.metadata_json or {}
        if not isinstance(first_metadata, dict):
            first_metadata = {}

        conversations.append({
            "thread_id": first_metadata.get("thread_id") or thread_key,
            "lead_id": lead.id,
            "subject": next((item.subject for item in reversed(thread_activities) if item.subject), None),
            "latest_message_at": latest.attempted_at or latest.created_at,
            "first_message_at": first.attempted_at or first.created_at,
            "message_count": len(thread_activities),
            "sent_count": sum(1 for item in thread_activities if item.direction == "outbound"),
            "received_count": sum(1 for item in thread_activities if item.direction == "inbound"),
            "last_direction": latest.direction,
            "last_message_preview": (latest.content or "")[:240],
            "messages": messages,
        })

    def _conversation_time_key(item):
        value = item["latest_message_at"]
        if value is None:
            value = datetime.min.replace(tzinfo=timezone.utc)
        elif value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).timestamp(), str(item["thread_id"])

    conversations.sort(key=_conversation_time_key, reverse=True)

    total = len(conversations)
    start = (page - 1) * limit
    page_items = conversations[start:start + limit]

    return {
        "lead": {
            "id": lead.id,
            "name": getattr(lead, "name", None),
            "email": getattr(lead, "email", None),
        },
        "folder": folder,
        "items": page_items,
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": (total + limit - 1) // limit,
        },
        "message_totals": {
            "sent": sum(item["sent_count"] for item in conversations),
            "received": sum(item["received_count"] for item in conversations),
            "all": sum(item["message_count"] for item in conversations),
        },
        "truncated": len(activities) == 5000,
    }


# ---------------------------------------------------------
# GET LEAD WHATSAPP CONSENT
# ---------------------------------------------------------

@router.get(
    "/whatsapp/leads/{lead_id}/consent",
    status_code=status.HTTP_200_OK,
)
def get_lead_whatsapp_consent(
    lead_id: int,
    user: User = Depends(
        require_feature_permission("whatsapp", "view")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    preference = (
        db.query(LeadChannelPreference)
        .filter(
            LeadChannelPreference.tenant_id == tenant_id,
            LeadChannelPreference.lead_id == lead.id,
            LeadChannelPreference.channel == "whatsapp",
        )
        .first()
    )

    result = _serialize_whatsapp_consent(preference)
    result["lead_id"] = lead.id

    return result


# ---------------------------------------------------------
# UPDATE LEAD WHATSAPP CONSENT
# ---------------------------------------------------------

@router.put(
    "/whatsapp/leads/{lead_id}/consent",
    status_code=status.HTTP_200_OK,
)
def update_lead_whatsapp_consent(
    lead_id: int,
    payload: WhatsAppConsentRequest,
    user: User = Depends(
        require_feature_permission("whatsapp", "manage_consent")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    try:
        set_channel_consent(
            db,
            tenant_id=tenant_id,
            lead_id=lead.id,
            channel="whatsapp",
            consent_status=payload.consent_status,
            consent_source="crm_manual",
            changed_by_user_id=user.id,
            notes=payload.notes,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    preference = (
        db.query(LeadChannelPreference)
        .filter(
            LeadChannelPreference.tenant_id == tenant_id,
            LeadChannelPreference.lead_id == lead.id,
            LeadChannelPreference.channel == "whatsapp",
        )
        .first()
    )

    result = _serialize_whatsapp_consent(preference)
    result["lead_id"] = lead.id

    return result


# ---------------------------------------------------------
# GET LEAD WHATSAPP CONSENT HISTORY
# ---------------------------------------------------------

@router.get(
    "/whatsapp/leads/{lead_id}/consent/history",
    status_code=status.HTTP_200_OK,
)
def get_lead_whatsapp_consent_history(
    lead_id: int,
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=200),
    user: User = Depends(
        require_feature_permission("whatsapp", "view")
    ),
    db: Session = Depends(get_db),
):
    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db,
        user,
        lead_id,
    )

    query = db.query(LeadChannelPreferenceHistory).filter(
        LeadChannelPreferenceHistory.tenant_id == tenant_id,
        LeadChannelPreferenceHistory.lead_id == lead.id,
        LeadChannelPreferenceHistory.channel == "whatsapp",
    )

    total = query.count()

    history = (
        query
        .order_by(
            LeadChannelPreferenceHistory.changed_at.desc(),
            LeadChannelPreferenceHistory.id.desc(),
        )
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    return {
        "items": [
            {
                "id": item.id,
                "lead_id": item.lead_id,
                "channel": item.channel,
                "previous_status": item.previous_status,
                "new_status": item.new_status,
                "consent_source": item.consent_source,
                "changed_by_user_id": item.changed_by_user_id,
                "notes": item.notes,
                "changed_at": item.changed_at,
            }
            for item in history
        ],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": (total + limit - 1) // limit,
        },
    }

# ---------------------------------------------------------
# PIPEBOT WHATSAPP WEBHOOK
# ---------------------------------------------------------

@router.post(
    "/webhooks/pipebot/{webhook_secret}",
    status_code=status.HTTP_200_OK,
    include_in_schema=False,
)
def receive_pipebot_webhook(
    webhook_secret: str,
    payload: PipebotWebhookEnvelope,
    db: Session = Depends(get_db),
):
    """Receive authenticated Pipebot WhatsApp message/status events."""
    expected_secret = (settings.PIPEBOT_WEBHOOK_SECRET or "").strip()

    if not expected_secret:
        logger.error("PIPEBOT_WEBHOOK_SECRET is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Webhook endpoint is not configured.",
        )

    if not hmac.compare_digest(webhook_secret, expected_secret):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Webhook endpoint not found.",
        )

    try:
        return process_pipebot_webhook(db=db, payload=payload)

    except PipebotWebhookMappingError as exc:
        db.rollback()
        logger.exception(
            "Pipebot webhook tenant mapping failed. Event ID: %s",
            payload.event.id,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Pipebot tenant mapping is not configured correctly.",
        ) from exc

    except ValueError as exc:
        db.rollback()
        logger.exception(
            "Invalid Pipebot webhook payload. Event ID: %s",
            payload.event.id,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Pipebot webhook payload.",
        ) from exc

    except Exception as exc:
        db.rollback()
        logger.exception(
            "Pipebot webhook processing failed. Event ID: %s",
            payload.event.id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Webhook processing failed.",
        ) from exc

