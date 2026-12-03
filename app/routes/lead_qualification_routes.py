
import uuid
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import ensure_can_view_lead

from app.models.user import User
from app.models.tenant import Tenant
from app.models.lead import Lead
from app.models.lead_qualification import (
    LeadQualificationForm,
    LeadQualificationResponse,
)


router = APIRouter(
    prefix="/lead-qualification",
    tags=["Lead Qualification"],
)


# ---------------------------------------------------------
# REQUEST SCHEMAS
# ---------------------------------------------------------
class QualificationFormCreate(BaseModel):
    tenant_id: Optional[int] = None
    industry: Optional[str] = None
    form_name: str
    fields: List[Dict[str, Any]] = Field(default_factory=list)


class QualificationFormUpdate(BaseModel):
    form_name: str
    fields: List[Dict[str, Any]] = Field(default_factory=list)


class QualificationSubmit(BaseModel):
    form_id: int
    answers: Dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------
# COMMON HELPERS
# ---------------------------------------------------------

# Only Super Admin and Admin can configure or customize qualification forms.
CUSTOMIZATION_ROLES = {
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
}

INITIAL_CONFIGURATION_ROLES = {
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
}

COMMON_QUALIFICATION_FIELDS = [
    {"key": "name", "label": "Name", "type": "text", "required": False, "readonly": True},
    {"key": "email", "label": "Email", "type": "email", "required": False, "readonly": True},
    {"key": "phone", "label": "Phone", "type": "phone", "required": False, "readonly": True},
]


def _normalize_industry(value: Any) -> str:
    """
    Normalize industry names so equivalent values match.

    Examples:
        Financial Services -> financial_services
        financial-services -> financial_services
        FINANCIAL_SERVICES -> financial_services
    """
    if not value:
        return ""

    normalized = str(value).strip().lower()
    normalized = re.sub(r"[\s\-]+", "_", normalized)
    normalized = re.sub(r"_+", "_", normalized)

    return normalized.strip("_")


def _get_tenant_industry(tenant: Tenant) -> str:
    """
    Industry is determined by tenant configuration,
    not by the Lead.industry field.
    """
    industry = (
        tenant.industry_template
        or tenant.industry
        or tenant.business_type
    )

    normalized = _normalize_industry(industry)

    if not normalized:
        raise HTTPException(
            status_code=400,
            detail="Industry is not configured for this tenant.",
        )

    return normalized


def _require_customization_permission(user: User):
    if user.role not in CUSTOMIZATION_ROLES:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to customize qualification forms.",
        )


def _require_initial_configuration_permission(user: User):
    if user.role not in INITIAL_CONFIGURATION_ROLES:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to configure a qualification form for the first time.",
        )


def _tenant_has_qualification_form(db: Session, tenant_id: int) -> bool:
    # Inactive and historical tenant-owned forms also count as configured.
    return (
        db.query(LeadQualificationForm.id)
        .filter(LeadQualificationForm.tenant_id == tenant_id)
        .first()
        is not None
    )


def _with_fixed_common_fields(fields: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    if fields is None:
        fields = []
    if not isinstance(fields, list):
        raise HTTPException(status_code=422, detail="Fields must be a list.")

    reserved = {"name", "email", "phone", "phone_number"}
    custom_fields = []
    for field in fields:
        if not isinstance(field, dict):
            raise HTTPException(status_code=422, detail="Every field definition must be an object.")
        key = field.get("key")
        if isinstance(key, str) and key.strip().lower() in reserved:
            continue
        custom_fields.append(field)

    return [dict(item) for item in COMMON_QUALIFICATION_FIELDS] + [
        dict(item) for item in custom_fields
    ]


def _validate_form_name(form_name: str) -> str:
    if not isinstance(form_name, str) or not form_name.strip():
        raise HTTPException(status_code=422, detail="Form name is required.")
    return form_name.strip()


def _get_tenant_for_user(
    db: Session,
    user: User,
    tenant_id: Optional[int] = None,
) -> Tenant:

    if user.role == SUPER_ADMIN_ROLE:
        if not tenant_id:
            raise HTTPException(
                status_code=400,
                detail="Super Admin must provide a tenant_id.",
            )

        tenant = db.query(Tenant).filter(
            Tenant.id == tenant_id
        ).first()

    else:
        if not user.tenant_id:
            raise HTTPException(
                status_code=400,
                detail="Your account is not associated with a tenant.",
            )

        if tenant_id and tenant_id != user.tenant_id:
            raise HTTPException(
                status_code=403,
                detail="You cannot access another tenant.",
            )

        tenant = db.query(Tenant).filter(
            Tenant.id == user.tenant_id
        ).first()

    if not tenant:
        raise HTTPException(
            status_code=404,
            detail="Tenant not found.",
        )

    return tenant


def _validate_field_definitions(fields: List[Dict[str, Any]]):

    if not isinstance(fields, list):
        raise HTTPException(
            status_code=422,
            detail="Fields must be a list.",
        )

    allowed_types = {
        "text",
        "email",
        "phone",
        "number",
        "date",
        "textarea",
        "select",
        "dropdown",
        "radio",
        "checkbox",
        "boolean",
    }

    seen_keys = set()

    for field in fields:

        if not isinstance(field, dict):
            raise HTTPException(
                status_code=422,
                detail="Every field definition must be an object.",
            )

        key = field.get("key")
        label = field.get("label")
        field_type = field.get("type")

        if not isinstance(key, str) or not re.fullmatch(
            r"[a-zA-Z][a-zA-Z0-9_]{0,99}",
            key,
        ):
            raise HTTPException(
                status_code=422,
                detail=f"Invalid field key: {key}",
            )

        if key in seen_keys:
            raise HTTPException(
                status_code=422,
                detail=f"Duplicate field key: {key}",
            )

        seen_keys.add(key)

        if not isinstance(label, str) or not label.strip():
            raise HTTPException(
                status_code=422,
                detail=f"Field '{key}' requires a label.",
            )

        if field_type not in allowed_types:
            raise HTTPException(
                status_code=422,
                detail=f"Unsupported field type for '{key}'.",
            )

        if field_type in {"select", "dropdown", "radio"}:
            options = field.get("options")

            if not isinstance(options, list) or not options:
                raise HTTPException(
                    status_code=422,
                    detail=f"Field '{key}' requires dropdown options.",
                )

            if not all(
                isinstance(option, str) and option.strip()
                for option in options
            ):
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid options for field '{key}'.",
                )


def _serialize_form(form: LeadQualificationForm):
    return {
        "id": form.id,
        "form_group_id": str(form.form_group_id),
        "tenant_id": form.tenant_id,
        "industry": form.industry,
        "form_name": form.form_name,
        "fields": form.fields,
        "version": form.version,
        "is_active": form.is_active,
        "created_by": form.created_by,
        "created_at": form.created_at,
        "updated_at": form.updated_at,
    }


def _get_lead_for_user(
    db: Session,
    user: User,
    lead_id: int,
) -> Lead:

    lead = db.query(Lead).filter(
        Lead.id == lead_id
    ).with_for_update().first()

    if not lead:
        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    ensure_can_view_lead(user, lead, db)

    return lead


def _get_active_form_for_tenant(
    db: Session,
    tenant: Tenant,
) -> LeadQualificationForm:

    industry = _get_tenant_industry(tenant)

    # Retrieve tenant-specific active forms and compare normalized industries.
    tenant_forms = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.tenant_id == tenant.id,
        LeadQualificationForm.is_active.is_(True),
    ).all()

    for form in tenant_forms:
        if _normalize_industry(form.industry) == industry:
            return form

    # Fall back to a matching global default template.
    global_forms = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.tenant_id.is_(None),
        LeadQualificationForm.is_active.is_(True),
    ).all()

    for form in global_forms:
        if _normalize_industry(form.industry) == industry:
            return form

    raise HTTPException(
        status_code=404,
        detail="No active qualification form is configured for this industry.",
    )


# ---------------------------------------------------------
# QUALIFICATION ANSWER VALIDATION
# ---------------------------------------------------------

def _validate_answers(
    form: LeadQualificationForm,
    answers: Dict[str, Any],
    lead: Lead,
) -> Dict[str, Any]:

    fields = form.fields or []

    if not isinstance(fields, list):
        raise HTTPException(
            status_code=500,
            detail="Qualification form configuration is invalid.",
        )

    valid_keys = set()
    validated_answers = {}

    # Common Lead fields are controlled by the Lead record.
    common_values = {
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "phone_number": lead.phone,
    }

    for field in fields:

        key = field["key"]
        valid_keys.add(key)

        field_type = field.get("type")
        required = field.get("required", False)
        readonly = field.get("readonly", False)

        # Common fields are prefilled from the Lead record.
        if key in common_values:
            validated_answers[key] = common_values[key]
            continue

        value = answers.get(key)

        if value is None or value == "":
            if required:
                raise HTTPException(
                    status_code=422,
                    detail=f"{field.get('label', key)} is required.",
                )

            validated_answers[key] = None
            continue

        if readonly:
            raise HTTPException(
                status_code=422,
                detail=f"Field '{key}' cannot be edited.",
            )

        if field_type in {
            "text", "textarea", "email", "phone", "date"
        }:
            if not isinstance(value, str):
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid value for {field.get('label', key)}.",
                )

        elif field_type == "number":
            if isinstance(value, bool) or not isinstance(
                value, (int, float)
            ):
                raise HTTPException(
                    status_code=422,
                    detail=f"{field.get('label', key)} must be a number.",
                )

        elif field_type in {"select", "dropdown", "radio"}:
            if value not in field.get("options", []):
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid option for {field.get('label', key)}.",
                )

        elif field_type in {"checkbox", "boolean"}:
            if not isinstance(value, bool):
                raise HTTPException(
                    status_code=422,
                    detail=f"{field.get('label', key)} must be true or false.",
                )

        validated_answers[key] = value

    unknown_keys = set(answers.keys()) - valid_keys

    if unknown_keys:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Unknown qualification fields submitted.",
                "fields": sorted(unknown_keys),
            },
        )

    return validated_answers


# ---------------------------------------------------------
# 1. GET ACTIVE QUALIFICATION FORM
# ---------------------------------------------------------

@router.get("/active")
def get_active_qualification_form(
    tenant_id: Optional[int] = None,
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):

    tenant = _get_tenant_for_user(
        db,
        user,
        tenant_id,
    )

    form = _get_active_form_for_tenant(db, tenant)

    return _serialize_form(form)


# ---------------------------------------------------------
# 1A. GET TENANT CONFIGURATION STATUS
# ---------------------------------------------------------

@router.get("/configuration-status")
def get_qualification_configuration_status(
    tenant_id: Optional[int] = None,
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    tenant = _get_tenant_for_user(db, user, tenant_id)
    configured = _tenant_has_qualification_form(db, tenant.id)
    return {
        "tenant_id": tenant.id,
        "industry": _get_tenant_industry(tenant),
        "configured": configured,
        "can_configure": user.role in INITIAL_CONFIGURATION_ROLES and not configured,
        "can_customize": user.role in CUSTOMIZATION_ROLES and configured,
    }


# ---------------------------------------------------------
# 2. LIST QUALIFICATION FORMS
# ---------------------------------------------------------

@router.get("/forms")
def list_qualification_forms(
    tenant_id: Optional[int] = None,
    include_inactive: bool = False,
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):

    tenant = _get_tenant_for_user(
        db,
        user,
        tenant_id,
    )

    query = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.tenant_id == tenant.id
    )

    if include_inactive and user.role == SUPER_ADMIN_ROLE:
        pass
    else:
        query = query.filter(
            LeadQualificationForm.is_active.is_(True)
        )

    forms = query.order_by(
        LeadQualificationForm.industry,
        LeadQualificationForm.form_name,
        LeadQualificationForm.version.desc(),
    ).all()

    return {
        "tenant_id": tenant.id,
        "forms": [_serialize_form(form) for form in forms],
    }


# ---------------------------------------------------------
# 3. LIST GLOBAL DEFAULT TEMPLATES
# SUPER ADMIN ONLY
# ---------------------------------------------------------

@router.get("/templates")
def list_global_templates(
    include_inactive: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    if user.role not in {SUPER_ADMIN_ROLE, ADMIN_ROLE}:
        raise HTTPException(
            status_code=403,
            detail="You do not have permission to view global templates.",
        )

    if include_inactive and user.role != SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Only Super Admin can view inactive global templates.",
        )

    query = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.tenant_id.is_(None)
    )

    if not include_inactive:
        query = query.filter(
            LeadQualificationForm.is_active.is_(True)
        )

    forms = query.order_by(
        LeadQualificationForm.industry,
        LeadQualificationForm.form_name,
        LeadQualificationForm.version.desc(),
    ).all()

    return {
        "templates": [_serialize_form(form) for form in forms]
    }


# ---------------------------------------------------------
# 4. CREATE GLOBAL DEFAULT TEMPLATE
# SUPER ADMIN ONLY
# ---------------------------------------------------------

@router.post("/templates", status_code=201)
def create_global_template(
    payload: QualificationFormCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    if user.role != SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Only Super Admin can create global templates.",
        )

    if payload.tenant_id is not None:
        raise HTTPException(
            status_code=422,
            detail="Global templates cannot have a tenant_id.",
        )

    fields = _with_fixed_common_fields(payload.fields)
    _validate_field_definitions(fields)

    industry = _normalize_industry(payload.industry)

    if not industry:
        raise HTTPException(
            status_code=422,
            detail="Industry is required.",
        )

    existing_templates = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.tenant_id.is_(None),
        LeadQualificationForm.is_active.is_(True),
    ).all()

    if any(
        _normalize_industry(form.industry) == industry
        for form in existing_templates
    ):
        raise HTTPException(
            status_code=409,
            detail="An active global template already exists for this industry. Create a new version instead.",
        )

    form = LeadQualificationForm(
        form_group_id=uuid.uuid4(),
        tenant_id=None,
        industry=industry,
        form_name=_validate_form_name(payload.form_name),
        fields=fields,
        version=1,
        is_active=True,
        created_by=user.id,
    )

    try:
        db.add(form)
        db.commit()
        db.refresh(form)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A conflicting active template already exists.",
        )

    return _serialize_form(form)


# ---------------------------------------------------------
# 5. CREATE TENANT FORM FROM SCRATCH
# FIRST-TIME CONFIGURATION ONLY
# ---------------------------------------------------------

@router.post("/tenants/{tenant_id}/forms", status_code=201)
def create_tenant_form_from_scratch(
    tenant_id: int,
    payload: QualificationFormCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _require_initial_configuration_permission(user)
    tenant = _get_tenant_for_user(db, user, tenant_id)

    if _tenant_has_qualification_form(db, tenant.id):
        raise HTTPException(
            status_code=409,
            detail="This tenant has already configured its qualification form.",
        )

    # Tenant identity and industry are derived from the tenant record.
    fields = _with_fixed_common_fields(payload.fields)
    _validate_field_definitions(fields)
    industry = _get_tenant_industry(tenant)

    form = LeadQualificationForm(
        form_group_id=uuid.uuid4(),
        tenant_id=tenant.id,
        industry=industry,
        form_name=_validate_form_name(payload.form_name),
        fields=fields,
        version=1,
        is_active=True,
        created_by=user.id,
    )

    try:
        db.add(form)
        db.commit()
        db.refresh(form)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A tenant qualification form already exists.")

    return _serialize_form(form)


# ---------------------------------------------------------
# 5. CREATE TENANT FORM FROM GLOBAL TEMPLATE
# ---------------------------------------------------------

@router.post(
    "/tenants/{tenant_id}/forms/from-template/{template_id}",
    status_code=201,
)
def create_tenant_form_from_template(
    tenant_id: int,
    template_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    _require_initial_configuration_permission(user)

    tenant = _get_tenant_for_user(
        db,
        user,
        tenant_id,
    )

    template = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.id == template_id,
        LeadQualificationForm.tenant_id.is_(None),
        LeadQualificationForm.is_active.is_(True),
    ).first()

    if not template:
        raise HTTPException(
            status_code=404,
            detail="Active global template not found.",
        )

    tenant_industry = _get_tenant_industry(tenant)
    template_industry = _normalize_industry(template.industry)

    if template_industry != tenant_industry:
        raise HTTPException(
            status_code=400,
            detail="The template industry does not match the tenant industry.",
        )

    # First-time setup is permanent: inactive/historical rows count too.
    if _tenant_has_qualification_form(db, tenant.id):
        raise HTTPException(
            status_code=409,
            detail="This tenant has already configured its qualification form.",
        )

    # Independent copy: tenant customization never changes the template.
    cloned_fields = _with_fixed_common_fields(template.fields or [])
    _validate_field_definitions(cloned_fields)
    form = LeadQualificationForm(
        form_group_id=uuid.uuid4(),
        tenant_id=tenant.id,
        industry=template_industry,
        form_name=template.form_name,
        fields=cloned_fields,
        version=1,
        is_active=True,
        created_by=user.id,
    )

    try:
        db.add(form)
        db.commit()
        db.refresh(form)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A tenant form already exists for this industry.",
        )

    return _serialize_form(form)


# ---------------------------------------------------------
# 6. CUSTOMIZE FORM
# CREATES A NEW VERSION; DOES NOT OVERWRITE OLD VERSION
# ---------------------------------------------------------

@router.put("/forms/{form_id}")
def customize_qualification_form(
    form_id: int,
    payload: QualificationFormUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):

    _require_customization_permission(user)
    fields = _with_fixed_common_fields(payload.fields)
    _validate_field_definitions(fields)

    form = db.query(LeadQualificationForm).filter(
        LeadQualificationForm.id == form_id
    ).with_for_update().first()

    if not form:
        raise HTTPException(
            status_code=404,
            detail="Qualification form not found.",
        )

    # Global templates can only be customized by Super Admin.
    if form.tenant_id is None:
        if user.role != SUPER_ADMIN_ROLE:
            raise HTTPException(
                status_code=403,
                detail="Only Super Admin can customize global templates.",
            )

    else:
        if user.role != SUPER_ADMIN_ROLE:
            if user.tenant_id != form.tenant_id:
                raise HTTPException(
                    status_code=403,
                    detail="You cannot customize another tenant's form.",
                )

    if not form.is_active:
        raise HTTPException(
            status_code=409,
            detail="Only the active form version can be customized.",
        )

    # Preserve the previous version.
    new_version = form.version + 1

    new_form = LeadQualificationForm(
        form_group_id=form.form_group_id,
        tenant_id=form.tenant_id,
        industry=_normalize_industry(form.industry),
        form_name=_validate_form_name(payload.form_name),
        fields=fields,
        version=new_version,
        is_active=True,
        created_by=user.id,
    )

    try:
        form.is_active = False
        db.add(new_form)
        db.flush()
        db.commit()
        db.refresh(new_form)

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not create the new form version. Please retry.",
        )

    return _serialize_form(new_form)


# ---------------------------------------------------------
# 7. SUBMIT QUALIFICATION
# SAVES RESPONSE + UPDATES LEAD STATUS ATOMICALLY
# ---------------------------------------------------------

@router.post("/leads/{lead_id}/submit", status_code=201)
def submit_qualification(
    lead_id: int,
    payload: QualificationSubmit,
    user: User = Depends(
        require_feature_permission("leads", "edit")
    ),
    db: Session = Depends(get_db),
):

    try:
        lead = _get_lead_for_user(
            db,
            user,
            lead_id,
        )

        current_status = (
            lead.status.value
            if hasattr(lead.status, "value")
            else lead.status
        )

        if str(current_status).strip().lower() == "qualified":
            raise HTTPException(
                status_code=409,
                detail="This lead is already qualified. No new submission is required.",
            )

        tenant = db.query(Tenant).filter(
            Tenant.id == lead.tenant_id
        ).first()

        if not tenant:
            raise HTTPException(
                status_code=404,
                detail="Lead tenant not found.",
            )

        industry = _get_tenant_industry(tenant)

        form = db.query(LeadQualificationForm).filter(
            LeadQualificationForm.id == payload.form_id,
            LeadQualificationForm.is_active.is_(True),
        ).with_for_update().first()

        if not form:
            raise HTTPException(
                status_code=404,
                detail="Active qualification form not found.",
            )

        # Only this tenant's form or its matching global template is valid.
        if form.tenant_id not in (None, lead.tenant_id):
            raise HTTPException(
                status_code=403,
                detail="This qualification form does not belong to the lead's tenant.",
            )

        if _normalize_industry(form.industry) != industry:
            raise HTTPException(
                status_code=400,
                detail="Qualification form industry does not match the lead's tenant.",
            )

        # If the tenant has its own active form, do not accept
        # an older global template in its place.
        tenant_forms = db.query(LeadQualificationForm).filter(
            LeadQualificationForm.tenant_id == lead.tenant_id,
            LeadQualificationForm.is_active.is_(True),
        ).all()

        tenant_form = next(
            (
                item for item in tenant_forms
                if _normalize_industry(item.industry) == industry
            ),
            None,
        )

        if tenant_form and tenant_form.id != form.id:
            raise HTTPException(
                status_code=409,
                detail="The tenant's active qualification form must be used.",
            )

        validated_answers = _validate_answers(
            form,
            payload.answers,
            lead,
        )

        response = LeadQualificationResponse(
            tenant_id=lead.tenant_id,
            lead_id=lead.id,
            form_id=form.id,
            form_version=form.version,
            answers=validated_answers,
            submitted_by=user.id,
        )

        db.add(response)

        # Keep qualification answers available on the shared Lead record.
        # Name, Email, and Phone remain in their dedicated Lead columns.
        existing_custom_fields = lead.custom_fields or {}
        if not isinstance(existing_custom_fields, dict):
            existing_custom_fields = {}

        qualification_custom_fields = {
            key: value
            for key, value in validated_answers.items()
            if key not in {"name", "email", "phone", "phone_number"}
        }
        lead.custom_fields = {
            **existing_custom_fields,
            **qualification_custom_fields,
        }

        # Qualification status changes only after valid form submission.
        lead.status = "qualified"

        db.flush()
        db.commit()
        db.refresh(response)

        return {
            "message": "Qualification details saved successfully.",
            "lead_id": lead.id,
            "lead_status": lead.status,
            "response": {
                "id": response.id,
                "form_id": response.form_id,
                "form_version": response.form_version,
                "answers": response.answers,
                "submitted_by": response.submitted_by,
                "submitted_at": response.submitted_at,
            },
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------
# 8. GET LEAD QUALIFICATION HISTORY
# ---------------------------------------------------------

@router.get("/leads/{lead_id}/history")
def get_qualification_history(
    lead_id: int,
    user: User = Depends(
        require_feature_permission("leads", "view")
    ),
    db: Session = Depends(get_db),
):

    lead = db.query(Lead).filter(
        Lead.id == lead_id
    ).first()

    if not lead:
        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    ensure_can_view_lead(user, lead, db)

    responses = db.query(
        LeadQualificationResponse
    ).filter(
        LeadQualificationResponse.lead_id == lead.id,
        LeadQualificationResponse.tenant_id == lead.tenant_id,
    ).order_by(
        LeadQualificationResponse.submitted_at.desc()
    ).all()

    history = []

    for response in responses:

        form = db.query(LeadQualificationForm).filter(
            LeadQualificationForm.id == response.form_id
        ).first()

        history.append({
            "id": response.id,
            "lead_id": response.lead_id,
            "form_id": response.form_id,
            "form_name": form.form_name if form else None,
            "form_version": response.form_version,
            "answers": response.answers,
            "submitted_by": response.submitted_by,
            "submitted_at": response.submitted_at,
        })

    return {
        "lead_id": lead.id,
        "total_submissions": len(history),
        "history": history,
    }
