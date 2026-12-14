"""
Real Estate CRM — Pydantic schemas.

Request and response models for all Real Estate CRM entities. Response
models use `from_attributes` so ORM instances can be serialized
directly.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ===========================================================================
# PROJECT
# ===========================================================================
class ProjectBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    developer: Optional[str] = None
    city: Optional[str] = None
    location: Optional[str] = None
    rera_number: Optional[str] = None
    project_type: Optional[str] = "Residential"
    total_units: Optional[int] = None
    towers: Optional[int] = None
    floors: Optional[int] = None
    amenities: Optional[str] = None
    payment_plans: Optional[str] = None
    brochure_url: Optional[str] = None
    possession_date: Optional[date] = None
    price_min: Optional[Decimal] = None
    price_max: Optional[Decimal] = None


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    developer: Optional[str] = None
    city: Optional[str] = None
    location: Optional[str] = None
    rera_number: Optional[str] = None
    project_type: Optional[str] = None
    total_units: Optional[int] = None
    towers: Optional[int] = None
    floors: Optional[int] = None
    amenities: Optional[str] = None
    payment_plans: Optional[str] = None
    brochure_url: Optional[str] = None
    possession_date: Optional[date] = None
    price_min: Optional[Decimal] = None
    price_max: Optional[Decimal] = None


class ProjectOut(ProjectBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    created_at: datetime


# ===========================================================================
# PROPERTY
# ===========================================================================
class PropertyBase(BaseModel):
    project_id: Optional[int] = None
    re_owner_id: Optional[int] = Field(default=None, gt=0)
    title: Optional[str] = None
    tower: Optional[str] = None
    floor_no: Optional[int] = None
    unit_no: Optional[str] = None
    property_type: Optional[str] = "Apartment"
    bhk: Optional[int] = None
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    balconies: Optional[int] = None
    carpet_area: Optional[Decimal] = None
    super_area: Optional[Decimal] = None
    area_sqft: Optional[Decimal] = None
    facing: Optional[str] = None
    furnishing: Optional[str] = None
    parking: Optional[int] = 1
    construction_status: Optional[str] = None
    price: Optional[Decimal] = Decimal("0")
    city: Optional[str] = None
    location: Optional[str] = None
    rera_number: Optional[str] = None
    possession_date: Optional[date] = None
    inventory_status: Optional[str] = "Available"
    status: Optional[str] = "available"
    listing_type: Optional[str] = "Sale"
    images: Optional[List[Any]] = None


class PropertyCreate(PropertyBase):
    # ReProperty.title is NOT NULL in the database.
    title: str = Field(..., min_length=1, max_length=255)


class PropertyUpdate(BaseModel):
    project_id: Optional[int] = None
    re_owner_id: Optional[int] = Field(default=None, gt=0)
    # Reject an explicitly blank title while still allowing partial updates.
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    tower: Optional[str] = None
    floor_no: Optional[int] = None
    unit_no: Optional[str] = None
    property_type: Optional[str] = None
    bhk: Optional[int] = None
    bedrooms: Optional[int] = None
    bathrooms: Optional[int] = None
    balconies: Optional[int] = None
    carpet_area: Optional[Decimal] = None
    super_area: Optional[Decimal] = None
    area_sqft: Optional[Decimal] = None
    facing: Optional[str] = None
    furnishing: Optional[str] = None
    parking: Optional[int] = None
    construction_status: Optional[str] = None
    price: Optional[Decimal] = None
    city: Optional[str] = None
    location: Optional[str] = None
    rera_number: Optional[str] = None
    possession_date: Optional[date] = None
    inventory_status: Optional[str] = None
    status: Optional[str] = None
    listing_type: Optional[str] = None
    images: Optional[List[Any]] = None


class PropertyOut(PropertyBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    # Expose existing JSON listing attributes for matching and detail views.
    custom_fields: Optional[dict] = None
    created_at: datetime


# ===========================================================================
# CLIENT / LEAD
# ===========================================================================
class ClientBase(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=255)
    phone: Optional[str] = None
    alt_phone: Optional[str] = None
    whatsapp: Optional[str] = None
    email: Optional[str] = None
    occupation: Optional[str] = None
    source: Optional[str] = None
    channel_partner_id: Optional[int] = None
    referred_by: Optional[str] = None
    intent: Optional[str] = "Buy"
    segment: Optional[str] = "Residential"
    preferred_city: Optional[str] = None
    preferred_location: Optional[str] = None
    bhk: Optional[int] = None
    budget_min: Optional[Decimal] = None
    budget_max: Optional[Decimal] = None
    size_min: Optional[Decimal] = None
    possession_pref: Optional[str] = None
    purpose: Optional[str] = "Self-use"
    timeline_days: Optional[int] = None
    loan_required: Optional[bool] = False
    down_payment: Optional[Decimal] = None
    requirement: Optional[str] = None
    status: Optional[str] = "New"
    temperature: Optional[str] = None
    lost_reason: Optional[str] = None
    assigned_team: Optional[str] = None
    agent_id: Optional[int] = None
    kyc_status: Optional[str] = "pending"
    kyc_documents: Optional[List[Any]] = None


class ClientCreate(ClientBase):
    pass


class ClientUpdate(BaseModel):
    # ReClient.full_name is NOT NULL in the database.
    full_name: Optional[str] = Field(None, min_length=1, max_length=255)
    phone: Optional[str] = None
    alt_phone: Optional[str] = None
    whatsapp: Optional[str] = None
    email: Optional[str] = None
    occupation: Optional[str] = None
    source: Optional[str] = None
    channel_partner_id: Optional[int] = None
    referred_by: Optional[str] = None
    intent: Optional[str] = None
    segment: Optional[str] = None
    preferred_city: Optional[str] = None
    preferred_location: Optional[str] = None
    bhk: Optional[int] = None
    budget_min: Optional[Decimal] = None
    budget_max: Optional[Decimal] = None
    size_min: Optional[Decimal] = None
    possession_pref: Optional[str] = None
    purpose: Optional[str] = None
    timeline_days: Optional[int] = None
    loan_required: Optional[bool] = None
    down_payment: Optional[Decimal] = None
    requirement: Optional[str] = None
    status: Optional[str] = None
    temperature: Optional[str] = None
    lost_reason: Optional[str] = None
    assigned_team: Optional[str] = None
    agent_id: Optional[int] = None
    kyc_status: Optional[str] = None
    kyc_documents: Optional[List[Any]] = None
    ai_score: Optional[int] = None
    ai_score_reason: Optional[str] = None


class ClientOut(ClientBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    # Expose existing JSON requirement attributes (e.g. occupant type and pets).
    custom_fields: Optional[dict] = None
    # Shared CRM Lead linked to this Real Estate client profile, if any.
    lead_id: Optional[int] = None
    ai_score: Optional[int] = None
    ai_score_reason: Optional[str] = None
    last_contacted_at: Optional[datetime] = None
    created_at: datetime


# ===========================================================================
# DEAL
# ===========================================================================
class DealBase(BaseModel):
    client_id: Optional[int] = None
    property_id: Optional[int] = None
    project_id: Optional[int] = None
    buyer_user_id: Optional[int] = None
    buyer_email: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_phone: Optional[str] = None
    expected_value: Optional[Decimal] = Decimal("0")
    final_value: Optional[Decimal] = Decimal("0")
    discount: Optional[Decimal] = Decimal("0")
    discount_pct: Optional[Decimal] = Decimal("0")
    booking_amount: Optional[Decimal] = Decimal("0")
    stage: Optional[str] = "inquiry"
    doc_status: Optional[str] = "Pending"
    channel_partner_id: Optional[int] = None
    agent_id: Optional[int] = None
    booking_date: Optional[date] = None
    next_action_at: Optional[datetime] = None
    notes: Optional[str] = None


class DealCreate(DealBase):
    pass


class DealUpdate(BaseModel):
    client_id: Optional[int] = None
    property_id: Optional[int] = None
    project_id: Optional[int] = None
    buyer_user_id: Optional[int] = None
    buyer_email: Optional[str] = None
    buyer_name: Optional[str] = None
    buyer_phone: Optional[str] = None
    expected_value: Optional[Decimal] = None
    final_value: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    discount_pct: Optional[Decimal] = None
    booking_amount: Optional[Decimal] = None
    stage: Optional[str] = None
    doc_status: Optional[str] = None
    channel_partner_id: Optional[int] = None
    agent_id: Optional[int] = None
    booking_date: Optional[date] = None
    next_action_at: Optional[datetime] = None
    notes: Optional[str] = None


class DealOut(DealBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    client_name: Optional[str] = None
    client_phone: Optional[str] = None
    property_title: Optional[str] = None
    property_tower: Optional[str] = None
    property_unit_no: Optional[str] = None
    property_location: Optional[str] = None
    property_city: Optional[str] = None
    owner_id: Optional[int] = None
    closed_at: Optional[datetime] = None
    created_at: datetime


# ===========================================================================
# NEGOTIATION
# ===========================================================================
class NegotiationCreate(BaseModel):
    list_price: Optional[Decimal] = None
    customer_offer: Optional[Decimal] = None
    seller_quote: Optional[Decimal] = None
    final_price: Decimal
    note: Optional[str] = None


class NegotiationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    deal_id: int
    list_price: Optional[Decimal] = None
    customer_offer: Optional[Decimal] = None
    seller_quote: Optional[Decimal] = None
    final_price: Decimal
    discount_pct: Optional[Decimal] = None
    status: str
    approval_level: Optional[str] = None
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    note: Optional[str] = None
    created_at: datetime


# ===========================================================================
# SITE VISIT
# ===========================================================================
class SiteVisitBase(BaseModel):
    client_id: Optional[int] = None
    property_id: Optional[int] = None
    project_id: Optional[int] = None
    deal_id: Optional[int] = None
    scheduled_at: Optional[datetime] = None
    agent_name: Optional[str] = None
    meeting_point: Optional[str] = None


class SiteVisitCreate(SiteVisitBase):
    pass


class SiteVisitUpdate(BaseModel):
    scheduled_at: Optional[datetime] = None
    checkin_at: Optional[datetime] = None
    checkout_at: Optional[datetime] = None
    checkin_method: Optional[str] = None
    lat: Optional[Decimal] = None
    lng: Optional[Decimal] = None
    checkout_method: Optional[str] = None
    checkout_lat: Optional[Decimal] = None
    checkout_lng: Optional[Decimal] = None
    status: Optional[str] = None
    interest: Optional[int] = None
    feedback: Optional[dict] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None
    ai_summary: Optional[str] = None


class SiteVisitFeedback(BaseModel):
    """Validated customer and property feedback submitted after a visit."""

    interest: int = Field(..., ge=1, le=5)
    feedback: Optional[dict] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None

    @model_validator(mode="after")
    def require_reason_for_low_interest(self):
        if self.interest <= 2:
            reason = (self.feedback or {}).get("rejection_reason")
            if not isinstance(reason, str) or not reason.strip():
                raise ValueError(
                    "A rejection reason is required when customer interest is 1 or 2."
                )
        return self


class SiteVisitOut(SiteVisitBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    status: str
    checkin_at: Optional[datetime] = None
    checkout_at: Optional[datetime] = None
    # Expose both independently captured locations in visit list/detail responses.
    checkin_method: Optional[str] = None
    lat: Optional[Decimal] = None
    lng: Optional[Decimal] = None
    checkout_method: Optional[str] = None
    checkout_lat: Optional[Decimal] = None
    checkout_lng: Optional[Decimal] = None
    interest: Optional[int] = None
    feedback: Optional[dict] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None
    ai_summary: Optional[str] = None
    created_at: datetime


# ===========================================================================
# FOLLOW-UP
# ===========================================================================
class FollowupCreate(BaseModel):
    client_id: int
    kind: Optional[str] = "Call"
    due_at: datetime
    notes: Optional[str] = None


class FollowupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    client_id: int
    kind: str
    due_at: Optional[datetime] = None
    done: bool
    done_at: Optional[datetime] = None
    notes: Optional[str] = None
    owner_id: Optional[int] = None
    created_at: datetime


# ===========================================================================
# PAYMENT
# ===========================================================================
class PaymentCreate(BaseModel):
    deal_id: int
    milestone: str = Field(..., min_length=1, max_length=255)
    amount: Decimal = Field(..., gt=0)
    due_date: Optional[date] = None
    notes: Optional[str] = None


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    deal_id: int
    milestone: str
    amount: Decimal
    paid_amount: Decimal
    due_date: Optional[date] = None
    paid_on: Optional[date] = None
    reference: Optional[str] = None
    status: str
    reported_at: Optional[datetime] = None
    reported_amount: Optional[Decimal] = None
    reported_ref: Optional[str] = None
    confirmed_at: Optional[datetime] = None
    notes: Optional[str] = None


class PaymentConfirm(BaseModel):
    payment_id: int
    action: str = Field(..., pattern="^(confirm|reject)$")
    notes: Optional[str] = None


# ===========================================================================
# DOCUMENT
# ===========================================================================
class DocumentCreate(BaseModel):
    deal_id: int
    doc_type: str = Field(..., min_length=1, max_length=100)
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    deal_id: int
    doc_type: str
    file_url: Optional[str] = None
    file_name: Optional[str] = None
    file_size: Optional[int] = None
    status: str
    uploaded_by: Optional[int] = None
    verified_by: Optional[int] = None
    verified_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    created_at: datetime


# ===========================================================================
# LOAN
# ===========================================================================
class LoanCreate(BaseModel):
    deal_id: int
    client_id: Optional[int] = None
    bank: str = Field(..., min_length=1, max_length=255)
    amount: Optional[Decimal] = None
    officer: Optional[str] = None
    notes: Optional[str] = None


class LoanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    deal_id: int
    client_id: Optional[int] = None
    bank: str
    amount: Optional[Decimal] = None
    officer: Optional[str] = None
    status: str
    notes: Optional[str] = None
    created_at: datetime


# ===========================================================================
# CHANNEL PARTNER
# ===========================================================================
class ChannelPartnerBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    company: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    city: Optional[str] = None
    rera_number: Optional[str] = None
    specialization: Optional[str] = None
    commission_pct: Optional[Decimal] = Decimal("2.0")


class ChannelPartnerCreate(ChannelPartnerBase):
    pass


class ChannelPartnerOut(ChannelPartnerBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    uuid: UUID
    is_active: bool
    created_at: datetime


# ===========================================================================
# COMMISSION
# ===========================================================================
class CommissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    deal_id: int
    partner_id: int
    booking_value: Decimal
    pct: Decimal
    amount: Decimal
    tds_pct: Decimal
    status: str
    paid_on: Optional[date] = None
    reference: Optional[str] = None
    created_at: datetime


class CommissionAction(BaseModel):
    commission_id: int
    action: str = Field(..., pattern="^(approve|pay|reject)$")
    reference: Optional[str] = None


# ===========================================================================
# ASSIGNMENT RULE
# ===========================================================================
class AssignmentRuleBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    city: Optional[str] = None
    segment: Optional[str] = None
    budget_min: Optional[Decimal] = None
    budget_max: Optional[Decimal] = None
    team: str = Field(..., min_length=1, max_length=100)
    agent_id: Optional[int] = None
    priority: Optional[int] = 10
    active: Optional[bool] = True


class AssignmentRuleCreate(AssignmentRuleBase):
    pass


class AssignmentRuleOut(AssignmentRuleBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ===========================================================================
# DASHBOARD
# ===========================================================================
class DashboardOut(BaseModel):
    active_listings: int
    total_listings: int
    total_clients: int
    kyc_verified: int
    deals_won: int
    total_deals: int
    gmv_closed: float
    site_visits: int
    visit_to_close_pct: float
    avg_ticket_size: float
    kyc_verified_pct: float
    listings_by_status: dict
    inventory_by_type: dict
    deals_by_stage: dict