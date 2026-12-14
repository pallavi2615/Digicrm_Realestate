"""Pydantic schemas for system and tenant-owned email templates."""

from datetime import datetime
from typing import List, Optional
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


_VARIABLE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _validate_variables(values: List[str]) -> List[str]:
    normalized = []
    seen = set()
    for value in values:
        variable = value.strip()
        if not _VARIABLE_PATTERN.fullmatch(variable):
            raise ValueError(
                "Template variables must use lowercase letters, numbers, "
                "and underscores, and start with a letter."
            )
        if variable not in seen:
            normalized.append(variable)
            seen.add(variable)
    return normalized


class EmailTemplateCreate(BaseModel):
    """Input for creating a tenant-owned email template.

    tenant_id and is_system are deliberately omitted: ownership is always
    assigned by the authenticated backend context, never by the request body.
    """

    name: str = Field(..., min_length=1, max_length=150)
    category: Optional[str] = Field(default=None, max_length=80)
    subject: str = Field(..., min_length=1, max_length=500)
    html_body: str = Field(..., min_length=1)
    text_body: Optional[str] = None
    available_variables: List[str] = Field(default_factory=list)
    is_default: bool = False

    @field_validator("name", "subject")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("available_variables")
    @classmethod
    def validate_available_variables(cls, values: List[str]) -> List[str]:
        return _validate_variables(values)


class EmailTemplateUpdate(BaseModel):
    """Partial update for a tenant-owned template."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    category: Optional[str] = Field(default=None, max_length=80)
    subject: Optional[str] = Field(default=None, min_length=1, max_length=500)
    html_body: Optional[str] = Field(default=None, min_length=1)
    text_body: Optional[str] = None
    available_variables: Optional[List[str]] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("name", "subject")
    @classmethod
    def strip_optional_required_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value

    @field_validator("category")
    @classmethod
    def normalize_category(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("available_variables")
    @classmethod
    def validate_available_variables(
        cls, values: Optional[List[str]]
    ) -> Optional[List[str]]:
        if values is None:
            return values
        return _validate_variables(values)

    @model_validator(mode="after")
    def require_update_field(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be supplied for an update.")
        return self


class EmailTemplateResponse(BaseModel):
    id: int
    tenant_id: Optional[int] = None
    name: str
    category: Optional[str] = None
    subject: str
    html_body: str
    text_body: Optional[str] = None
    available_variables: List[str] = Field(default_factory=list)
    source_filename: Optional[str] = None
    is_system: bool
    is_default: bool
    is_active: bool
    created_by_user_id: Optional[int] = None
    updated_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class EmailTemplateListResponse(BaseModel):
    items: List[EmailTemplateResponse]
    total: int
