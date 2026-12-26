from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ProductCategoryBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None
    product_type: Optional[str] = Field(default=None, max_length=40)
    parent_id: Optional[int] = Field(default=None, gt=0)
    is_active: bool = True
    display_order: int = 0

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Category name cannot be empty.")
        return value

    @field_validator("product_type")
    @classmethod
    def normalize_product_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip().lower()
        if not value:
            return None
        allowed = {"product", "service", "software", "property", "subscription", "other"}
        if value not in allowed:
            raise ValueError(
                "product_type must be product, service, software, property, "
                "subscription, or other."
            )
        return value


class ProductCategoryCreate(ProductCategoryBase):
    pass


class ProductCategoryUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    description: Optional[str] = None
    product_type: Optional[str] = Field(default=None, max_length=40)
    parent_id: Optional[int] = Field(default=None, gt=0)
    is_active: Optional[bool] = None
    display_order: Optional[int] = None

    @field_validator("name")
    @classmethod
    def normalize_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Category name cannot be empty.")
        return value

    @field_validator("product_type")
    @classmethod
    def normalize_product_type(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip().lower()
        if not value:
            return None
        allowed = {"product", "service", "software", "property", "subscription", "other"}
        if value not in allowed:
            raise ValueError(
                "product_type must be product, service, software, property, "
                "subscription, or other."
            )
        return value


class ProductCategoryResponse(BaseModel):
    id: int
    tenant_id: int
    name: str
    description: Optional[str] = None
    product_type: Optional[str] = None
    parent_id: Optional[int] = None
    is_active: bool
    display_order: int
    created_by: Optional[int] = None
    updated_by: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProductCategoryListResponse(BaseModel):
    items: list[ProductCategoryResponse]
    total: int
    page: int
    page_size: int
