from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Date,
    ForeignKey, JSON, Numeric, Boolean, UniqueConstraint
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from app.db.database import Base
import uuid


# ============================================================
# BRAND ACCOUNT (brand profile)
# ============================================================
class BrandAccount(Base):
    __tablename__ = "brand_accounts"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, unique=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    company = Column(String(255), nullable=False)
    contact_name = Column(String(255))
    website = Column(String(500))
    category = Column(String(100))

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# ============================================================
# CREATOR PROFILES (from creator side)
# ============================================================
class CreatorProfile(Base):
    __tablename__ = "creator_profiles"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    display_name = Column(String(255), nullable=False)
    handle = Column(String(100), unique=True, nullable=False, index=True)
    bio = Column(Text)
    niche = Column(String(100), index=True)
    location = Column(String(100), index=True)
    avatar_url = Column(String(500))

    followers = Column(Integer, default=0, index=True)
    engagement_rate = Column(Numeric(5, 2), default=0, index=True)
    categories = Column(JSON, default=[])

    is_active = Column(Boolean, default=True, index=True)
    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())


# ============================================================
# BRAND CAMPAIGNS (open campaigns posted by brand)
# ============================================================
class BrandCampaign(Base):
    __tablename__ = "brand_campaigns"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    brand_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    title = Column(String(255), nullable=False)
    brief = Column(Text)
    budget = Column(Numeric(14, 2), default=0)
    platform = Column(String(50), default="Any")
    category = Column(String(100))
    min_followers = Column(Integer, default=0)
    deadline = Column(Date)

    status = Column(String(20), default="Open", index=True)  # Open | Closed

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    applications = relationship(
        "CampaignApplication",
        back_populates="campaign",
        cascade="all, delete-orphan",
    )


# ============================================================
# CAMPAIGN APPLICATIONS
# ============================================================
class CampaignApplication(Base):
    __tablename__ = "campaign_applications"

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    campaign_id = Column(Integer, ForeignKey("brand_campaigns.id", ondelete="CASCADE"), index=True, nullable=False)
    creator_id = Column(Integer, ForeignKey("creator_profiles.id", ondelete="CASCADE"), index=True, nullable=False)

    pitch = Column(Text)
    quote = Column(Numeric(14, 2))
    status = Column(String(20), default="Applied", index=True)  # Applied | Shortlisted | Accepted | Declined

    deal_id = Column(Integer, nullable=True)  # link to actual deal when accepted

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    campaign = relationship("BrandCampaign", back_populates="applications")
    creator = relationship("CreatorProfile")

    __table_args__ = (
        UniqueConstraint("campaign_id", "creator_id", name="uq_campaign_creator"),
        {"info": {"skip_create": True}},
    )


# ============================================================
# DEALS (actual running campaigns, after acceptance)
# ============================================================
class BrandDeal(Base):
    __tablename__ = "brand_deals"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    brand_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)
    creator_id = Column(Integer, ForeignKey("creator_profiles.id", ondelete="CASCADE"), index=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    campaign = Column(String(255), nullable=False)
    platform = Column(String(50))
    value = Column(Numeric(14, 2), default=0)
    stage = Column(String(50), default="In Progress", index=True)
    start_date = Column(Date)
    end_date = Column(Date)

    objective = Column(Text)
    usage_rights = Column(Text)
    exclusivity = Column(Text)

    approved = Column(Integer, default=0)
    total = Column(Integer, default=0)
    pending = Column(Integer, default=0)

    created_at = Column(DateTime, server_default=func.now(), index=True)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    deliverables = relationship("DealDeliverable", back_populates="deal", cascade="all, delete-orphan")
    comments = relationship("DealComment", back_populates="deal", cascade="all, delete-orphan")
    invoices = relationship("DealInvoice", back_populates="deal", cascade="all, delete-orphan")
    creator = relationship("CreatorProfile")


# ============================================================
# DELIVERABLES
# ============================================================
class DealDeliverable(Base):
    __tablename__ = "deal_deliverables"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("brand_deals.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    content_type = Column(String(50))
    quantity = Column(Integer, default=1)
    platform = Column(String(50))
    due_date = Column(Date)
    status = Column(String(30), default="Pending", index=True)
    revision_count = Column(Integer, default=0)
    posted_at = Column(Date)

    caption = Column(Text)
    script = Column(Text)
    draft_url = Column(String(500))

    reach = Column(Integer, default=0)
    views = Column(Integer, default=0)
    engagements = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    conversions = Column(Integer, default=0)

    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

    deal = relationship("BrandDeal", back_populates="deliverables")


# ============================================================
# COMMENTS
# ============================================================
class DealComment(Base):
    __tablename__ = "deal_comments"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("brand_deals.id", ondelete="CASCADE"), index=True, nullable=False)
    deliverable_id = Column(Integer, ForeignKey("deal_deliverables.id", ondelete="CASCADE"), nullable=True, index=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)

    author_role = Column(String(20), nullable=False)   # brand | creator
    author_name = Column(String(255))
    body = Column(Text, nullable=False)

    created_at = Column(DateTime, server_default=func.now(), index=True)

    deal = relationship("BrandDeal", back_populates="comments")


# ============================================================
# INVOICES
# ============================================================
class DealInvoice(Base):
    __tablename__ = "deal_invoices"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    deal_id = Column(Integer, ForeignKey("brand_deals.id", ondelete="CASCADE"), index=True, nullable=False)
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)

    number = Column(String(50), unique=True, nullable=False)
    amount = Column(Numeric(14, 2), nullable=False)
    tax_pct = Column(Numeric(5, 2), default=0)
    due_date = Column(Date)
    status = Column(String(20), default="Pending", index=True)  # Pending | Paid | Overdue

    created_at = Column(DateTime, server_default=func.now())

    deal = relationship("BrandDeal", back_populates="invoices")


# ============================================================
# CREATOR BRIEFS
# ============================================================
class CreatorBrief(Base):
    __tablename__ = "creator_briefs"
    __table_args__ = {"info": {"skip_create": True}}

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True)
    brand_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), index=True)

    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4)

    creator_id = Column(Integer, ForeignKey("creator_profiles.id", ondelete="CASCADE"), index=True, nullable=False)
    campaign_id = Column(Integer, ForeignKey("brand_campaigns.id", ondelete="SET NULL"), nullable=True)

    campaign_name = Column(String(255))
    budget = Column(Numeric(14, 2))
    platform = Column(String(50))
    deadline = Column(Date)
    brief = Column(Text)

    deal_id = Column(Integer, ForeignKey("brand_deals.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(20), default="sent", index=True)

    created_at = Column(DateTime, server_default=func.now(), index=True)