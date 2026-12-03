
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List, Literal
from datetime import datetime
from uuid import UUID


# ============ QUALIFICATION FIELD ============

class QualificationField(BaseModel):
    key: str = Field(..., min_length=1, max_length=100)
    label: str = Field(..., min_length=1, max_length=200)

    type: Literal[
        "text",
        "email",
        "phone",
        "number",
        "date",
        "select",
        "radio",
        "checkbox",
        "textarea",
    ] = "text"

    required: bool = False
    options: List[str] = Field(default_factory=list)
    placeholder: Optional[str] = None

    # Common lead fields are read-only by default.
    readonly: bool = False

    # Identifies system-managed fields: name, email, phone.
    system_field: Optional[
        Literal["name", "email", "phone"]
    ] = None


# ============ CREATE / CUSTOMIZE FORM ============

class QualificationFormCreate(BaseModel):
    form_name: str = Field(..., min_length=1, max_length=200)
    industry: str = Field(..., min_length=1, max_length=100)
    fields: List[QualificationField] = Field(..., min_length=3)


# Customization creates a new version.
# It does not overwrite the previous form version.
class QualificationFormCustomize(BaseModel):
    form_name: str = Field(..., min_length=1, max_length=200)
    fields: List[QualificationField] = Field(..., min_length=3)


# ============ FORM RESPONSE ============

class QualificationFormResponse(BaseModel):
    id: int
    form_group_id: UUID
    tenant_id: int
    industry: str
    form_name: str
    fields: List[Dict[str, Any]]
    version: int
    is_active: bool
    created_by: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============ SUBMIT QUALIFICATION ============

class QualificationSubmissionCreate(BaseModel):
    answers: Dict[str, Any] = Field(default_factory=dict)


# ============ SUBMISSION RESPONSE ============

class QualificationSubmissionResponse(BaseModel):
    id: int
    tenant_id: int
    lead_id: int
    form_id: int
    form_version: int
    answers: Dict[str, Any]
    submitted_by: Optional[int] = None
    submitted_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ============ QUALIFICATION HISTORY ============

class QualificationHistoryResponse(BaseModel):
    lead_id: int
    submissions: List[QualificationSubmissionResponse] = Field(
        default_factory=list
    )
