"""Real Estate brokerage request and response schemas.

These schemas are intentionally separate from the existing channel-partner
Commission schemas. They cover brokerage payable by the owner or tenant and
internal agent/team/company allocation splits.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class BrokerageBase(BaseModel):
    party_type: str = Field(..., pattern="^(owner|tenant)$")
    re_owner_id: Optional[int] = None
    party_name: str = Field(..., min_length=1, max_length=255)
    party_phone: Optional[str] = Field(None, max_length=20)
    party_email: Optional[str] = Field(None, max_length=255)
    calculation_type: str = Field(..., pattern="^(percentage|fixed)$")
    calculation_basis: Decimal = Field(default=Decimal("0"), ge=0)
    rate: Decimal = Field(..., ge=0)
    gross_amount: Decimal = Field(..., ge=0)
    tds_pct: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    due_date: Optional[date] = None
    notes: Optional[str] = None


class BrokerageCreate(BrokerageBase):
    deal_id: int = Field(..., gt=0)


class BrokerageUpdate(BaseModel):
    party_name: Optional[str] = Field(None, min_length=1, max_length=255)
    party_phone: Optional[str] = Field(None, max_length=20)
    party_email: Optional[str] = Field(None, max_length=255)
    calculation_type: Optional[str] = Field(None, pattern="^(percentage|fixed)$")
    calculation_basis: Decimal = Field(default=Decimal("0"), ge=0)
    rate: Optional[Decimal] = Field(None, ge=0)
    gross_amount: Optional[Decimal] = Field(None, ge=0)
    tds_pct: Optional[Decimal] = Field(None, ge=0, le=100)
    due_date: Optional[date] = None
    notes: Optional[str] = None


class BrokerageReceiptCreate(BaseModel):
    amount: Decimal = Field(..., gt=0)
    received_on: date
    payment_reference: Optional[str] = Field(None, max_length=150)
    receipt_url: Optional[str] = Field(None, max_length=1000)
    notes: Optional[str] = None


class BrokerageStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(pending|partially_received|received|disputed|waived)$")
    dispute_reason: Optional[str] = None
    notes: Optional[str] = None


class BrokerageSplitBase(BaseModel):
    beneficiary_type: str = Field(..., pattern="^(agent|team_lead|company)$")
    user_id: Optional[int] = Field(None, gt=0)
    beneficiary_name: str = Field(..., min_length=1, max_length=255)
    split_pct: Decimal = Field(..., ge=0, le=100)
    notes: Optional[str] = None


class BrokerageSplitCreate(BrokerageSplitBase):
    pass


class BrokerageSplitUpdate(BaseModel):
    beneficiary_name: Optional[str] = Field(None, min_length=1, max_length=255)
    split_pct: Optional[Decimal] = Field(None, ge=0, le=100)
    notes: Optional[str] = None


class BrokerageSplitOut(BrokerageSplitBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    tenant_id: int
    brokerage_id: int
    amount: Decimal
    paid_amount: Decimal
    status: str
    paid_on: Optional[date] = None
    payment_reference: Optional[str] = Field(None, max_length=150)
    created_at: datetime
    updated_at: datetime


class BrokerageOut(BrokerageBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    tenant_id: int
    deal_id: int
    tds_amount: Decimal
    net_amount: Decimal
    received_amount: Decimal
    status: str
    last_received_on: Optional[date] = None
    payment_reference: Optional[str] = Field(None, max_length=150)
    receipt_url: Optional[str] = Field(None, max_length=1000)
    dispute_reason: Optional[str] = None
    generated_at: Optional[datetime] = None
    created_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime
    splits: List[BrokerageSplitOut] = Field(default_factory=list)


class BrokerageSummaryOut(BaseModel):
    total_gross: Decimal = Decimal("0")
    total_net: Decimal = Decimal("0")
    total_received: Decimal = Decimal("0")
    total_pending: Decimal = Decimal("0")
    total_disputed: Decimal = Decimal("0")
    owner_brokerage: Decimal = Decimal("0")
    tenant_brokerage: Decimal = Decimal("0")
    brokerage_count: int = 0
    pending_count: int = 0
    received_count: int = 0
    disputed_count: int = 0
