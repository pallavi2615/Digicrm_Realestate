"""Real Estate brokerage and internal brokerage distribution models.

These models are deliberately separate from ReCommission, which represents
commissions payable to external channel partners.

The corresponding PostgreSQL tables are managed explicitly (like the other
Real Estate tables in this project); skip_create prevents Base.metadata
create_all from attempting to create them automatically.
"""

import uuid

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.database import Base


class ReBrokerage(Base):
    """An owner-side or tenant-side brokerage obligation for one deal."""

    __tablename__ = "re_brokerages"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "deal_id",
            "party_type",
            name="uq_re_brokerages_tenant_deal_party",
        ),
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    deal_id = Column(
        Integer,
        ForeignKey("re_deals.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    # owner = brokerage receivable from the property owner;
    # tenant = brokerage receivable from the buyer/renter/tenant.
    party_type = Column(String(20), nullable=False, index=True)
    re_owner_id = Column(
        Integer,
        ForeignKey("re_owners.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    party_name = Column(String(255))
    party_phone = Column(String(20))
    party_email = Column(String(255))

    # Snapshot the calculation so later edits to owner/property terms do not
    # silently change an already-generated brokerage obligation.
    calculation_type = Column(String(20), nullable=False, default="percentage")
    calculation_basis = Column(Numeric(14, 2), nullable=False, default=0)
    rate = Column(Numeric(7, 3), nullable=False, default=0)
    gross_amount = Column(Numeric(14, 2), nullable=False, default=0)

    tds_pct = Column(Numeric(7, 3), nullable=False, default=0)
    tds_amount = Column(Numeric(14, 2), nullable=False, default=0)
    net_amount = Column(Numeric(14, 2), nullable=False, default=0)
    received_amount = Column(Numeric(14, 2), nullable=False, default=0)

    status = Column(String(30), nullable=False, default="pending", index=True)
    due_date = Column(Date, nullable=True, index=True)
    last_received_on = Column(Date, nullable=True)
    payment_reference = Column(String(150))
    receipt_url = Column(String(1000))
    dispute_reason = Column(Text)
    notes = Column(Text)

    generated_at = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class ReBrokerageSplit(Base):
    """A snapshot of how a brokerage obligation is distributed internally."""

    __tablename__ = "re_brokerage_splits"
    __table_args__ = (
        UniqueConstraint(
            "brokerage_id",
            "beneficiary_type",
            "user_id",
            name="uq_re_brokerage_splits_beneficiary",
        ),
        {"info": {"skip_create": True}},
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brokerage_id = Column(
        Integer,
        ForeignKey("re_brokerages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    uuid = Column(UUID(as_uuid=True), unique=True, nullable=False, default=uuid.uuid4, index=True)

    # agent, team_lead, or company. user_id is nullable for company shares.
    beneficiary_type = Column(String(30), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    beneficiary_name = Column(String(255))

    split_pct = Column(Numeric(7, 3), nullable=False, default=0)
    amount = Column(Numeric(14, 2), nullable=False, default=0)
    paid_amount = Column(Numeric(14, 2), nullable=False, default=0)
    status = Column(String(30), nullable=False, default="pending", index=True)
    paid_on = Column(Date, nullable=True)
    payment_reference = Column(String(150))
    notes = Column(Text)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
