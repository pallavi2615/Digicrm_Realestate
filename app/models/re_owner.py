import uuid

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.database import Base


class ReOwner(Base):
    """
    Real Estate property owner.

    Represents an individual or organization that owns
    one or more properties managed by the tenant.
    """

    __tablename__ = "re_owners"

    __table_args__ = (
        Index(
            "ix_re_owners_tenant_phone",
            "tenant_id",
            "phone",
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

    uuid = Column(
        UUID(as_uuid=True),
        unique=True,
        nullable=False,
        default=uuid.uuid4,
        index=True,
    )

    # Owner identity
    full_name = Column(String(255), nullable=False)
    owner_type = Column(String(30), default="individual", nullable=False)

    # Contact information
    phone = Column(String(20), nullable=False)
    alternate_phone = Column(String(20))
    email = Column(String(255))
    whatsapp = Column(String(20))

    # Address
    address = Column(Text)
    city = Column(String(100), index=True)
    locality = Column(String(150), index=True)

    # Ownership arrangement
    ownership_type = Column(
        String(30),
        default="non_exclusive",
        nullable=False,
    )

    # Brokerage terms
    brokerage_type = Column(
        String(30),
        default="negotiable",
        nullable=False,
    )

    brokerage_value = Column(Numeric(12, 2))
    brokerage_notes = Column(Text)

    # Owner preferences
    preferred_tenant_type = Column(String(100))
    allows_non_veg = Column(Boolean, default=True)
    allows_pets = Column(Boolean, default=False)

    # CRM management
    source = Column(String(50))
    assigned_agent_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status = Column(
        String(30),
        default="active",
        nullable=False,
        index=True,
    )

    notes = Column(Text)

    created_at = Column(
        DateTime,
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    updated_at = Column(
        DateTime,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Properties linked to this Real Estate owner.
    properties = relationship(
        "ReProperty",
        back_populates="property_owner",
        foreign_keys="ReProperty.re_owner_id",
    )
