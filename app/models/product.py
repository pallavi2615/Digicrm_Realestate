from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    Boolean,
    DateTime,
    ForeignKey,
    Numeric,
    JSON,
    UniqueConstraint,
    Index,
)
from sqlalchemy.sql import func

from app.db.database import Base


class Product(Base):
    """
    Tenant-owned product/service catalogue item.

    Product attributes are intentionally JSON-backed so each tenant can
    configure fields appropriate to its offering type (software, services,
    real estate, etc.) without requiring schema changes.
    """

    __tablename__ = "products"

    __table_args__ = (
        UniqueConstraint("tenant_id", "sku", name="uq_products_tenant_sku"),
        Index("ix_products_tenant_active", "tenant_id", "is_active"),
        Index("ix_products_tenant_category", "tenant_id", "category"),
        Index("ix_products_tenant_type", "tenant_id", "product_type"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Identity and classification
    name = Column(String(200), nullable=False)
    sku = Column(String(80), nullable=True)
    product_type = Column(
        String(40),
        nullable=False,
        default="product",
        server_default="product",
    )  # product, service, software, property, subscription, other
    category = Column(String(120), nullable=True, index=True)
    subcategory = Column(String(120), nullable=True)
    brand = Column(String(120), nullable=True)

    # Catalogue content
    short_description = Column(String(500), nullable=True)
    description = Column(Text, nullable=True)
    image_url = Column(String(1000), nullable=True)
    gallery = Column(JSON, nullable=False, default=list)
    attributes = Column(JSON, nullable=False, default=dict)
    tags = Column(JSON, nullable=False, default=list)

    # Commercial details
    currency = Column(String(3), nullable=False, default="INR", server_default="INR")
    price = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    cost_price = Column(Numeric(14, 2), nullable=True)
    tax_percent = Column(Numeric(7, 4), nullable=False, default=0, server_default="0")
    discount_allowed = Column(Boolean, nullable=False, default=True, server_default="true")

    # Inventory is optional; service/software/property items may not be stock based.
    track_inventory = Column(Boolean, nullable=False, default=False, server_default="false")
    stock_quantity = Column(Numeric(14, 3), nullable=True)
    low_stock_threshold = Column(Numeric(14, 3), nullable=True)
    unit = Column(String(40), nullable=True)

    # Sales and visibility
    commission_percent = Column(Numeric(7, 4), nullable=True)
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    is_featured = Column(Boolean, nullable=False, default=False, server_default="false")
    is_public = Column(Boolean, nullable=False, default=False, server_default="false")
    display_order = Column(Integer, nullable=False, default=0, server_default="0")

    # Ownership and audit metadata
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
