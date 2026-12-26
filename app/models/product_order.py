"""Tenant-scoped quotes, sales orders, line items and commissions."""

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
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db.database import Base


class ProductOrder(Base):
    __tablename__ = "product_orders"

    __table_args__ = (
        UniqueConstraint("tenant_id", "order_no", name="uq_product_orders_tenant_order_no"),
        Index("ix_product_orders_tenant_kind_status", "tenant_id", "kind", "status"),
        Index("ix_product_orders_tenant_owner", "tenant_id", "owner_id"),
        Index("ix_product_orders_tenant_created", "tenant_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    order_no = Column(String(40), nullable=False)
    kind = Column(String(20), nullable=False, default="quote", server_default="quote")  # quote | order
    customer_name = Column(String(200), nullable=False)
    customer_email = Column(String(255), nullable=True)
    customer_phone = Column(String(40), nullable=True)
    status = Column(String(20), nullable=False, default="draft", server_default="draft")
    currency = Column(String(3), nullable=False, default="INR", server_default="INR")
    subtotal = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    tax_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    discount_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    total = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    notes = Column(Text, nullable=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    assigned_to = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)
    fulfilled_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())

    items = relationship("ProductOrderItem", back_populates="order", cascade="all, delete-orphan")


class ProductOrderItem(Base):
    __tablename__ = "product_order_items"

    __table_args__ = (
        Index("ix_product_order_items_tenant_order", "tenant_id", "order_id"),
        Index("ix_product_order_items_product", "tenant_id", "product_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("product_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    product_name = Column(String(200), nullable=False)  # immutable sales-time snapshot
    sku = Column(String(80), nullable=True)
    quantity = Column(Numeric(14, 3), nullable=False, default=1, server_default="1")
    unit_price = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    tax_percent = Column(Numeric(7, 4), nullable=False, default=0, server_default="0")
    discount_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    line_subtotal = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    tax_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    line_total = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    commission_percent = Column(Numeric(7, 4), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())

    order = relationship("ProductOrder", back_populates="items")


class ProductCommission(Base):
    __tablename__ = "product_commissions"

    __table_args__ = (
        UniqueConstraint("tenant_id", "order_item_id", "user_id", name="uq_product_commission_item_user"),
        Index("ix_product_commissions_tenant_status", "tenant_id", "status"),
        Index("ix_product_commissions_tenant_user", "tenant_id", "user_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(Integer, ForeignKey("product_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    order_item_id = Column(Integer, ForeignKey("product_order_items.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    base_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    commission_percent = Column(Numeric(7, 4), nullable=False, default=0, server_default="0")
    commission_amount = Column(Numeric(14, 2), nullable=False, default=0, server_default="0")
    status = Column(String(20), nullable=False, default="pending", server_default="pending")
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    paid_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())
