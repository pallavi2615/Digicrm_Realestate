"""Pydantic schemas for the tenant product catalogue."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


ProductType = Literal[
    "product",
    "service",
    "software",
    "property",
    "subscription",
    "other",
]


class ProductBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    sku: Optional[str] = Field(default=None, max_length=80)
    product_type: ProductType = "product"
    category: Optional[str] = Field(default=None, max_length=120)
    subcategory: Optional[str] = Field(default=None, max_length=120)
    brand: Optional[str] = Field(default=None, max_length=120)

    short_description: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    image_url: Optional[str] = Field(default=None, max_length=1000)
    gallery: List[str] = Field(default_factory=list)
    attributes: Dict[str, Any] = Field(default_factory=dict)
    tags: List[str] = Field(default_factory=list)

    currency: str = Field(default="INR", min_length=3, max_length=3)
    price: Decimal = Field(default=Decimal("0"), ge=0, max_digits=14, decimal_places=2)
    cost_price: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    tax_percent: Decimal = Field(
        default=Decimal("0"), ge=0, le=100, max_digits=7, decimal_places=4
    )
    discount_allowed: bool = True

    track_inventory: bool = False
    stock_quantity: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    low_stock_threshold: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    unit: Optional[str] = Field(default=None, max_length=40)

    commission_percent: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    is_active: bool = True
    is_featured: bool = False
    is_public: bool = False
    display_order: int = 0

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        return value.upper()

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() or None if value is not None else None


class ProductCreate(ProductBase):
    pass


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    sku: Optional[str] = Field(default=None, max_length=80)
    product_type: Optional[ProductType] = None
    category: Optional[str] = Field(default=None, max_length=120)
    subcategory: Optional[str] = Field(default=None, max_length=120)
    brand: Optional[str] = Field(default=None, max_length=120)

    short_description: Optional[str] = Field(default=None, max_length=500)
    description: Optional[str] = None
    image_url: Optional[str] = Field(default=None, max_length=1000)
    gallery: Optional[List[str]] = None
    attributes: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None

    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    price: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    cost_price: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    tax_percent: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    discount_allowed: Optional[bool] = None

    track_inventory: Optional[bool] = None
    stock_quantity: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    low_stock_threshold: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=3
    )
    unit: Optional[str] = Field(default=None, max_length=40)

    commission_percent: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    is_public: Optional[bool] = None
    display_order: Optional[int] = None

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: Optional[str]) -> Optional[str]:
        return value.upper() if value is not None else None

    @field_validator("sku")
    @classmethod
    def normalize_sku(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() or None if value is not None else None


class ProductResponse(ProductBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime


class ProductListResponse(BaseModel):
    items: List[ProductResponse]
    total: int
    page: int
    page_size: int
