
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


class PipebotWebhookEvent(BaseModel):
    """Pipebot event envelope."""

    id: str
    type: str
    timestamp: datetime
    version: Optional[str] = None


class PipebotWebhookTenant(BaseModel):
    """Pipebot-side tenant information."""

    id: Optional[int] = None
    name: Optional[str] = None


class PipebotMessageAttributes(BaseModel):
    """Message or message-status attributes."""

    message_id: Optional[str] = None
    status: Optional[str] = None
    timestamp: Optional[str] = None

    # Incoming message fields
    from_: Optional[str] = Field(default=None, alias="from")
    recipient_id: Optional[str] = None
    type: Optional[str] = None
    text: Optional[str] = None
    context: Optional[dict[str, Any]] = None

    # Outgoing message status fields
    conversation: Optional[dict[str, Any]] = None
    pricing: Optional[dict[str, Any]] = None
    errors: Optional[Any] = None

    class Config:
        populate_by_name = True
        extra = "allow"


class PipebotWebhookResource(BaseModel):
    """Resource containing the message or status."""

    type: Optional[str] = None
    id: Optional[str] = None
    attributes: Optional[PipebotMessageAttributes] = None

    class Config:
        extra = "allow"


class PipebotWebhookContact(BaseModel):
    """WhatsApp contact information."""

    wa_id: Optional[str] = None
    name: Optional[str] = None

    class Config:
        extra = "allow"


class PipebotWebhookMetadata(BaseModel):
    """WhatsApp business-number metadata."""

    phone_number_id: Optional[str] = None
    display_phone_number: Optional[str] = None

    class Config:
        extra = "allow"


class PipebotWebhookRelationships(BaseModel):
    """Related contact and receiving business number."""

    contact: Optional[PipebotWebhookContact] = None
    metadata: Optional[PipebotWebhookMetadata] = None

    class Config:
        extra = "allow"


class PipebotWebhookData(BaseModel):
    """Main event data."""

    resource: Optional[PipebotWebhookResource] = None
    relationships: Optional[PipebotWebhookRelationships] = None

    class Config:
        extra = "allow"


class PipebotWebhookEnvelope(BaseModel):
    """Complete Pipebot webhook request."""

    event: PipebotWebhookEvent
    tenant: Optional[PipebotWebhookTenant] = None
    data: Optional[PipebotWebhookData] = None

    # Preserve the original WhatsApp Business Platform payload.
    whatsapp: Optional[dict[str, Any]] = None

    # Pipebot forwarding metadata.
    metadata: Optional[dict[str, Any]] = None

    class Config:
        extra = "allow"
