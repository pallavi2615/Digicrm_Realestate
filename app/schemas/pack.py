"""Pydantic schemas for industry pack configs."""

from datetime import datetime
from typing import Optional, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PackConfigCreate(BaseModel):
    """Payload for creating a global or tenant-scoped pack configuration.

    The API should determine tenant ownership from the authenticated user rather
    than accepting tenant_id from the request body.
    """
    group_slug: str = Field(..., min_length=1, max_length=100)
    pack_slug: str = Field(..., min_length=1, max_length=100)
    name: Optional[str] = Field(default=None, max_length=255)
    tagline: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    gradient: Optional[str] = Field(default=None, max_length=255)
    record_label: Optional[str] = Field(default=None, max_length=100)
    record_label_plural: Optional[str] = Field(default=None, max_length=100)
    party_label: Optional[str] = Field(default=None, max_length=100)
    value_label: Optional[str] = Field(default=None, max_length=100)
    stages: Optional[Any] = None
    won_stages: Optional[Any] = None
    lost_stages: Optional[Any] = None
    fields: Optional[Any] = None
    kpi_labels: Optional[Any] = None
    verifications: Optional[Any] = None
    agents: Optional[Any] = None
    is_custom: bool = False

    model_config = ConfigDict(extra="forbid")


class PackConfigUpdate(BaseModel):
    """Payload for partially updating an existing pack configuration.

    Use model_dump(exclude_unset=True) in the route so omitted fields remain
    unchanged while explicitly supplied null values can clear nullable fields.
    """

    name: Optional[str] = Field(default=None, max_length=255)
    tagline: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    gradient: Optional[str] = Field(default=None, max_length=255)
    record_label: Optional[str] = Field(default=None, max_length=100)
    record_label_plural: Optional[str] = Field(default=None, max_length=100)
    party_label: Optional[str] = Field(default=None, max_length=100)
    value_label: Optional[str] = Field(default=None, max_length=100)
    stages: Optional[Any] = None
    won_stages: Optional[Any] = None
    lost_stages: Optional[Any] = None
    fields: Optional[Any] = None
    kpi_labels: Optional[Any] = None
    verifications: Optional[Any] = None
    agents: Optional[Any] = None
    is_custom: Optional[bool] = None
    archived_at: Optional[datetime] = None

    model_config = ConfigDict(extra="forbid")


class PackConfigResponse(BaseModel):
    id: UUID
    tenant_id: Optional[int] = None
    group_slug: str
    pack_slug: str
    name: Optional[str] = None
    tagline: Optional[str] = None
    description: Optional[str] = None
    gradient: Optional[str] = None
    record_label: Optional[str] = None
    record_label_plural: Optional[str] = None
    party_label: Optional[str] = None
    value_label: Optional[str] = None
    stages: Optional[Any] = None
    won_stages: Optional[Any] = None
    lost_stages: Optional[Any] = None
    fields: Optional[Any] = None
    kpi_labels: Optional[Any] = None
    verifications: Optional[Any] = None
    agents: Optional[Any] = None
    is_custom: bool = False
    archived_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
