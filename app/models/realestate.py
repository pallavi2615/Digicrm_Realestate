"""
Real Estate CRM — ORM models.

Defines the twelve entities that make up the Real Estate CRM domain:

    ReProject          – a development project containing multiple units
    ReProperty         – an individual unit or standalone listing
    ReClient           – a lead or buyer record
    ReDeal             – a sales opportunity against a client and property
    ReSiteVisit        – a scheduled or completed property tour
    ReFollowup         – a scheduled task against a lead
    RePaymentSchedule  – a milestone payment attached to a deal
    ReDocument         – a document attached to a deal
    ReNegotiation      – a discount negotiation requiring approval
    ReLoan             – a home loan application linked to a deal
    ReChannelPartner   – an external partner who refers buyers
    ReCommission       – a commission payable to a channel partner
    ReAssignmentRule   – a rule used to auto-assign incoming leads

All models inherit from the project-wide declarative Base and are
isolated per tenant via the `tenant_id` foreign key.
"""

import uuid

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.database import Base


# ===========================================================================
# PROJECTS
# ===========================================================================
class ReProject(Base):
    """A real estate development project containing multiple units."""

    __tablename__ = "re_projects"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    name = Column(String(255), nullable=False)
    developer = Column(String(255))
    city = Column(String(100), index=True)
    location = Column(String(255))
    rera_number = Column(String(100), index=True)
    project_type = Column(String(50), default="Residential")

    total_units = Column(Integer)
    towers = Column(Integer)
    floors = Column(Integer)

    amenities = Column(Text)
    payment_plans = Column(Text)
    brochure_url = Column(String(500))

    possession_date = Column(Date)
    price_min = Column(Numeric(14, 2))
    price_max = Column(Numeric(14, 2))

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    properties = relationship("ReProperty", back_populates="project")


# ===========================================================================
# PROPERTIES
# ===========================================================================
class ReProperty(Base):
    """An individual unit or standalone listing."""

    __tablename__ = "re_properties"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)
    project_id = Column(Integer, ForeignKey("re_projects.id", ondelete="SET NULL"), nullable=True, index=True)

    title = Column(String(255), nullable=False)
    tower = Column(String(50))
    floor_no = Column(Integer)
    unit_no = Column(String(50), index=True)

    property_type = Column(String(50), default="Apartment", index=True)
    bhk = Column(Integer, index=True)
    bedrooms = Column(Integer)
    bathrooms = Column(Integer)
    balconies = Column(Integer)

    carpet_area = Column(Numeric(10, 2))
    super_area = Column(Numeric(10, 2))
    area_sqft = Column(Numeric(10, 2))

    facing = Column(String(30))
    furnishing = Column(String(50))
    parking = Column(Integer, default=1)
    construction_status = Column(String(50))

    price = Column(Numeric(14, 2), default=0, index=True)

    city = Column(String(100), index=True)
    location = Column(String(255))
    rera_number = Column(String(100))
    possession_date = Column(Date)

    inventory_status = Column(String(30), default="Available", index=True)
    status = Column(String(30), default="available", index=True)
    listing_type = Column(String(20), default="Sale")

    images = Column(JSON, default=list)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    re_owner_id = Column(Integer, ForeignKey("re_owners.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active = Column(Boolean, default=True)
    custom_fields = Column(JSON, default=dict)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    project = relationship("ReProject", back_populates="properties")
    property_owner = relationship("ReOwner", back_populates="properties", foreign_keys=[re_owner_id])
    deals = relationship("ReDeal", back_populates="property")
    site_visits = relationship("ReSiteVisit", back_populates="property")


# ===========================================================================
# CLIENTS
# ===========================================================================
class ReClient(Base):
    """A lead or buyer record."""

    __tablename__ = "re_clients"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    # Optional link to the shared CRM Lead. Keep the legacy ReClient record
    # because existing Real Estate deals, visits, and follow-ups reference it.
    # A shared Lead can have at most one Real Estate profile.
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
        unique=True,
        index=True,
    )

    full_name = Column(String(255), nullable=False)
    phone = Column(String(20), index=True)
    alt_phone = Column(String(20))
    whatsapp = Column(String(20))
    email = Column(String(255), index=True)
    occupation = Column(String(100))

    source = Column(String(50), index=True)
    channel_partner_id = Column(Integer, ForeignKey("re_channel_partners.id", ondelete="SET NULL"), nullable=True, index=True)
    referred_by = Column(String(255))

    intent = Column(String(20), default="Buy", index=True)
    segment = Column(String(30), default="Residential")
    preferred_city = Column(String(100), index=True)
    preferred_location = Column(String(255))
    bhk = Column(Integer)
    budget_min = Column(Numeric(14, 2), index=True)
    budget_max = Column(Numeric(14, 2), index=True)
    size_min = Column(Numeric(10, 2))
    possession_pref = Column(String(100))
    purpose = Column(String(30), default="Self-use")
    timeline_days = Column(Integer)
    loan_required = Column(Boolean, default=False)
    down_payment = Column(Numeric(14, 2))
    requirement = Column(Text)

    status = Column(String(30), default="New", index=True)
    temperature = Column(String(20), default="Cold", index=True)
    lost_reason = Column(String(100))
    last_contacted_at = Column(DateTime, nullable=True)
    assigned_team = Column(String(100), index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)

    ai_score = Column(Integer, nullable=True)
    ai_score_reason = Column(Text)

    kyc_status = Column(String(30), default="pending", index=True)
    kyc_documents = Column(JSON, default=list)

    converted_deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="SET NULL"), nullable=True)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    custom_fields = Column(JSON, default=dict)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    followups = relationship("ReFollowup", back_populates="client", cascade="all, delete-orphan")
    shared_lead = relationship("Lead", foreign_keys=[lead_id])


# ===========================================================================
# DEALS
# ===========================================================================
class ReDeal(Base):
    """A sales opportunity linking a client to a property."""

    __tablename__ = "re_deals"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    client_id = Column(Integer, ForeignKey("re_clients.id", ondelete="SET NULL"), nullable=True, index=True)
    property_id = Column(Integer, ForeignKey("re_properties.id", ondelete="SET NULL"), nullable=True, index=True)
    project_id = Column(Integer, ForeignKey("re_projects.id", ondelete="SET NULL"), nullable=True, index=True)

    # Buyer linkage for the buyer portal
    buyer_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    buyer_email = Column(String(255), index=True)
    buyer_name = Column(String(255))
    buyer_phone = Column(String(20))

    # Snapshots
    client_name = Column(String(255))
    client_phone = Column(String(20))
    property_title = Column(String(255))
    property_tower = Column(String(50))
    property_unit_no = Column(String(50))
    property_location = Column(String(255))
    property_city = Column(String(100))

    expected_value = Column(Numeric(14, 2), default=0)
    final_value = Column(Numeric(14, 2), default=0)
    discount = Column(Numeric(14, 2), default=0)
    discount_pct = Column(Numeric(5, 2), default=0)
    booking_amount = Column(Numeric(14, 2), default=0)

    stage = Column(String(40), default="inquiry", index=True)
    doc_status = Column(String(20), default="Pending", index=True)

    channel_partner_id = Column(Integer, ForeignKey("re_channel_partners.id", ondelete="SET NULL"), nullable=True, index=True)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), index=True)

    booking_date = Column(Date)
    closed_at = Column(DateTime, nullable=True)
    next_action_at = Column(DateTime, nullable=True)

    notes = Column(Text)
    custom_fields = Column(JSON, default=dict)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    property = relationship("ReProperty", back_populates="deals")
    client = relationship("ReClient", foreign_keys=[client_id])
    payments = relationship("RePaymentSchedule", back_populates="deal", cascade="all, delete-orphan")
    documents = relationship("ReDocument", back_populates="deal", cascade="all, delete-orphan")
    negotiations = relationship("ReNegotiation", back_populates="deal", cascade="all, delete-orphan")
    loans = relationship("ReLoan", back_populates="deal", cascade="all, delete-orphan")


# ===========================================================================
# SITE VISITS
# ===========================================================================
class ReSiteVisit(Base):
    """A scheduled or completed property tour for a client."""

    __tablename__ = "re_site_visits"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    client_id = Column(Integer, ForeignKey("re_clients.id", ondelete="SET NULL"), nullable=True, index=True)
    property_id = Column(Integer, ForeignKey("re_properties.id", ondelete="SET NULL"), nullable=True, index=True)
    project_id = Column(Integer, ForeignKey("re_projects.id", ondelete="SET NULL"), nullable=True, index=True)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="SET NULL"), nullable=True, index=True)

    scheduled_at = Column(DateTime, index=True)
    checkin_at = Column(DateTime, nullable=True)
    checkout_at = Column(DateTime, nullable=True)
    # Check-in location. Existing lat/lng columns are retained for backwards
    # compatibility and represent the coordinates captured at check-in.
    checkin_method = Column(String(20))
    lat = Column(Numeric(10, 6))
    lng = Column(Numeric(10, 6))

    # Check-out location is stored separately so it never overwrites check-in.
    # Method is GPS when coordinates were captured, otherwise Manual.
    checkout_method = Column(String(20))
    checkout_lat = Column(Numeric(10, 6))
    checkout_lng = Column(Numeric(10, 6))

    agent_name = Column(String(255))
    meeting_point = Column(String(255))

    status = Column(String(30), default="Scheduled", index=True)

    interest = Column(Integer)
    feedback = Column(JSON, default=dict)
    notes = Column(Text)
    next_action = Column(String(255))
    ai_summary = Column(Text)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    property = relationship("ReProperty", back_populates="site_visits")
    client = relationship("ReClient")


# ===========================================================================
# FOLLOW-UPS
# ===========================================================================
class ReFollowup(Base):
    """A scheduled task against a lead, such as a call or message."""

    __tablename__ = "re_followups"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    client_id = Column(Integer, ForeignKey("re_clients.id", ondelete="CASCADE"), index=True, nullable=False)

    kind = Column(String(50), default="Call")
    due_at = Column(DateTime, index=True)
    done = Column(Boolean, default=False, index=True)
    done_at = Column(DateTime, nullable=True)
    notes = Column(Text)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)

    client = relationship("ReClient", back_populates="followups")


# ===========================================================================
# PAYMENT SCHEDULE
# ===========================================================================
class RePaymentSchedule(Base):
    """A milestone payment attached to a deal."""

    __tablename__ = "re_payment_schedule"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="CASCADE"), index=True, nullable=False)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)

    milestone = Column(String(255), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    paid_amount = Column(Numeric(14, 2), default=0)
    due_date = Column(Date, index=True)
    paid_on = Column(Date, nullable=True)
    reference = Column(String(100))

    status = Column(String(30), default="pending", index=True)

    reported_at = Column(DateTime, nullable=True)
    reported_amount = Column(Numeric(14, 2), nullable=True)
    reported_ref = Column(String(100))
    confirmed_at = Column(DateTime, nullable=True)
    confirmed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    notes = Column(Text)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    deal = relationship("ReDeal", back_populates="payments")


# ===========================================================================
# DOCUMENTS
# ===========================================================================
class ReDocument(Base):
    """A document attached to a deal (KYC, agreement, NOC, etc.)."""

    __tablename__ = "re_documents"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="CASCADE"), index=True, nullable=False)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)

    doc_type = Column(String(100), nullable=False)
    file_url = Column(String(500))
    file_name = Column(String(255))
    file_size = Column(Integer)

    status = Column(String(30), default="Pending", index=True)
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    verified_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text)

    created_at = Column(DateTime, server_default=func.now(), index=True)

    deal = relationship("ReDeal", back_populates="documents")


# ===========================================================================
# NEGOTIATIONS
# ===========================================================================
class ReNegotiation(Base):
    """A discount negotiation on a deal requiring approval."""

    __tablename__ = "re_negotiations"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="CASCADE"), index=True, nullable=False)

    list_price = Column(Numeric(14, 2))
    customer_offer = Column(Numeric(14, 2))
    seller_quote = Column(Numeric(14, 2))
    final_price = Column(Numeric(14, 2), nullable=False)
    discount_pct = Column(Numeric(5, 2))

    status = Column(String(30), default="Pending", index=True)
    approval_level = Column(String(30))

    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)

    note = Column(Text)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)

    deal = relationship("ReDeal", back_populates="negotiations")


# ===========================================================================
# LOANS
# ===========================================================================
class ReLoan(Base):
    """A home loan application linked to a deal."""

    __tablename__ = "re_loans"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="CASCADE"), index=True, nullable=False)
    client_id = Column(Integer, ForeignKey("re_clients.id", ondelete="SET NULL"), nullable=True)

    bank = Column(String(255), nullable=False)
    amount = Column(Numeric(14, 2))
    officer = Column(String(255))
    status = Column(String(30), default="Applied", index=True)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    notes = Column(Text)

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    deal = relationship("ReDeal", back_populates="loans")


# ===========================================================================
# CHANNEL PARTNERS
# ===========================================================================
class ReChannelPartner(Base):
    """An external partner who refers buyers and earns a commission."""

    __tablename__ = "re_channel_partners"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    name = Column(String(255), nullable=False)
    company = Column(String(255))
    phone = Column(String(20))
    email = Column(String(255))
    city = Column(String(100))
    rera_number = Column(String(100))
    specialization = Column(String(255))
    commission_pct = Column(Numeric(5, 2), default=2.0)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    is_active = Column(Boolean, default=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# ===========================================================================
# COMMISSIONS
# ===========================================================================
class ReCommission(Base):
    """A commission payable to a channel partner for a booked deal."""

    __tablename__ = "re_commissions"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    deal_id = Column(Integer, ForeignKey("re_deals.id", ondelete="CASCADE"), index=True, nullable=False)
    partner_id = Column(Integer, ForeignKey("re_channel_partners.id", ondelete="CASCADE"), index=True, nullable=False)

    booking_value = Column(Numeric(14, 2), nullable=False)
    pct = Column(Numeric(5, 2), nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    tds_pct = Column(Numeric(5, 2), default=5.0)

    status = Column(String(30), default="Pending approval", index=True)
    paid_on = Column(Date, nullable=True)
    reference = Column(String(100))

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)


# ===========================================================================
# ASSIGNMENT RULES
# ===========================================================================
class ReAssignmentRule(Base):
    """A rule used to route new leads to the correct team or agent."""

    __tablename__ = "re_assignment_rules"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)

    name = Column(String(255), nullable=False)
    city = Column(String(100))
    segment = Column(String(30))
    budget_min = Column(Numeric(14, 2))
    budget_max = Column(Numeric(14, 2))

    team = Column(String(100), nullable=False)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    priority = Column(Integer, default=10, index=True)
    active = Column(Boolean, default=True)

    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))

    created_at = Column(DateTime, server_default=func.now(), index=True)