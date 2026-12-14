
from typing import Any, Optional

from pydantic import BaseModel, Field


class GreeterPlatformConfigUpdate(BaseModel):
    account_id: Optional[str] = Field(
        default=None,
        max_length=100,
    )
    api_base_url: Optional[str] = Field(
        default=None,
        max_length=500,
    )
    is_enabled: bool = False
    credentials: Optional[dict[str, Any]] = None
    settings: Optional[dict[str, Any]] = None
    clear_credentials: bool = False


class GreeterPlatformConfigResponse(BaseModel):
    provider: str
    account_id: Optional[str] = None
    api_base_url: Optional[str] = None
    is_enabled: bool
    connection_status: str
    has_credentials: bool
    last_verified_at: Optional[str] = None
    last_error: Optional[str] = None


class GreeterAgentMappingCreate(BaseModel):
    tenant_id: int = Field(gt=0)
    user_id: int = Field(gt=0)
    agent_number: str = Field(min_length=1, max_length=50)
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class GreeterAgentMappingResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    agent_number: str
    is_active: bool
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class GreeterCallRequestResponse(BaseModel):
    activity_id: int
    lead_id: int
    provider: str = "greeter"
    status: str
    request_accepted: bool = False
    message: str


class GreeterCallAvailabilityResponse(BaseModel):
    available: bool
    reason: Optional[str] = None
    agent_number: Optional[str] = None
