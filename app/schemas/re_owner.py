
from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ReOwnerBase(BaseModel):
    # Owner identity
    full_name: str = Field(..., min_length=2, max_length=255)
    owner_type: str = Field(default="individual", max_length=30)

    # Contact information
    phone: str = Field(..., min_length=7, max_length=20)
    alternate_phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=255)
    whatsapp: Optional[str] = Field(default=None, max_length=20)

    # Address
    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    locality: Optional[str] = Field(default=None, max_length=150)

    # Ownership arrangement
    ownership_type: str = Field(
        default="non_exclusive",
        max_length=30,
    )

    # Brokerage terms
    brokerage_type: str = Field(
        default="negotiable",
        max_length=30,
    )
    brokerage_value: Optional[Decimal] = Field(default=None, ge=0)
    brokerage_notes: Optional[str] = None

    # Owner preferences
    preferred_tenant_type: Optional[str] = Field(
        default=None,
        max_length=100,
    )
    allows_non_veg: bool = True
    allows_pets: bool = False

    # CRM management
    source: Optional[str] = Field(default=None, max_length=50)
    assigned_agent_id: Optional[int] = Field(default=None, gt=0)
    status: str = Field(default="active", max_length=30)
    notes: Optional[str] = None


class ReOwnerCreate(ReOwnerBase):
    pass


class ReOwnerUpdate(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    owner_type: Optional[str] = Field(default=None, max_length=30)

    phone: Optional[str] = Field(default=None, min_length=7, max_length=20)
    alternate_phone: Optional[str] = Field(default=None, max_length=20)
    email: Optional[str] = Field(default=None, max_length=255)
    whatsapp: Optional[str] = Field(default=None, max_length=20)

    address: Optional[str] = None
    city: Optional[str] = Field(default=None, max_length=100)
    locality: Optional[str] = Field(default=None, max_length=150)

    ownership_type: Optional[str] = Field(default=None, max_length=30)

    brokerage_type: Optional[str] = Field(default=None, max_length=30)
    brokerage_value: Optional[Decimal] = Field(default=None, ge=0)
    brokerage_notes: Optional[str] = None

    preferred_tenant_type: Optional[str] = Field(
        default=None,
        max_length=100,
    )
    allows_non_veg: Optional[bool] = None
    allows_pets: Optional[bool] = None

    source: Optional[str] = Field(default=None, max_length=50)
    assigned_agent_id: Optional[int] = Field(default=None, gt=0)
    status: Optional[str] = Field(default=None, max_length=30)
    notes: Optional[str] = None


class ReOwnerOut(ReOwnerBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    uuid: UUID
    created_at: datetime
    updated_at: Optional[datetime] = None
