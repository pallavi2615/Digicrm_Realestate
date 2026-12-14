"""Industry-neutral Site Visit model for shared CRM workflows.

This model is separate from the Real Estate-specific ``ReSiteVisit`` model.
It can be used by Service Industry tenants (including Digizene) without
requiring a property or project relationship.
"""

import uuid

from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    JSON,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.db.database import Base


class SiteVisit(Base):
    __tablename__ = "site_visits"

    __table_args__ = (
        Index("ix_site_visits_tenant_scheduled", "tenant_id", "scheduled_at"),
        Index("ix_site_visits_tenant_status", "tenant_id", "status"),
        Index("ix_site_visits_tenant_assignee", "tenant_id", "assigned_to_id"),
        Index("ix_site_visits_tenant_lead", "tenant_id", "lead_id"),
        CheckConstraint(
            "(checkin_lat IS NULL AND checkin_lng IS NULL) OR "
            "(checkin_lat IS NOT NULL AND checkin_lng IS NOT NULL)",
            name="ck_site_visits_checkin_coordinates_pair",
        ),
        CheckConstraint(
            "(checkout_lat IS NULL AND checkout_lng IS NULL) OR "
            "(checkout_lat IS NOT NULL AND checkout_lng IS NOT NULL)",
            name="ck_site_visits_checkout_coordinates_pair",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    uuid = Column(
        UUID(as_uuid=True),
        unique=True,
        nullable=False,
        default=uuid.uuid4,
        index=True,
    )

    # Tenant and industry context. The industry key is descriptive context,
    # not a foreign key, so this shared table is not coupled to a workspace.
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    industry_key = Column(String(80), nullable=True, index=True)

    # Shared CRM associations. All are optional so visits can also be created
    # for prospects or customer appointments not yet linked to a CRM record.
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    contact_id = Column(
        Integer,
        ForeignKey("contacts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    company_id = Column(
        Integer,
        ForeignKey("companies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Visit ownership and scheduling.
    assigned_to_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_by_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title = Column(String(200), nullable=True)
    purpose = Column(String(100), nullable=True)
    scheduled_at = Column(DateTime, nullable=True, index=True)
    duration_minutes = Column(Integer, nullable=True)
    status = Column(String(30), nullable=False, default="scheduled", server_default="scheduled")

    # Destination / meeting information. These fields are generic and do not
    # depend on Real Estate properties or projects.
    location_name = Column(String(255), nullable=True)
    location_address = Column(Text, nullable=True)
    meeting_point = Column(String(500), nullable=True)

    # Check-in capture. Coordinates are only populated when supplied by a
    # successful device GPS capture; manual actions must leave them NULL.
    checkin_at = Column(DateTime, nullable=True)
    checkin_method = Column(String(20), nullable=True)
    checkin_lat = Column(Numeric(10, 7), nullable=True)
    checkin_lng = Column(Numeric(10, 7), nullable=True)
    checkin_accuracy_m = Column(Numeric(10, 2), nullable=True)

    # Check-out capture is stored independently and never overwrites check-in.
    checkout_at = Column(DateTime, nullable=True)
    checkout_method = Column(String(20), nullable=True)
    checkout_lat = Column(Numeric(10, 7), nullable=True)
    checkout_lng = Column(Numeric(10, 7), nullable=True)
    checkout_accuracy_m = Column(Numeric(10, 2), nullable=True)

    # Outcome and follow-up information.
    outcome = Column(String(50), nullable=True)
    feedback = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    next_action = Column(Text, nullable=True)
    custom_fields = Column(JSON, nullable=False, default=dict, server_default="{}")

    created_at = Column(DateTime, nullable=False, server_default=func.now(), index=True)
    updated_at = Column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
