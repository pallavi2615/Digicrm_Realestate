"""Tenant-scoped API routes for system and tenant email templates."""

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE
from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.email_template import (
    EmailTemplateCreate,
    EmailTemplateListResponse,
    EmailTemplateResponse,
    EmailTemplateUpdate,
)
from app.services.email_template_renderer import (
    EmailTemplateRenderError,
    render_email_template,
)
from app.services.email_template_service import (
    EmailTemplateServiceError,
    create_email_template,
    delete_email_template,
    get_email_template,
    list_email_templates,
    update_email_template,
)

router = APIRouter(prefix="/email-templates", tags=["Email Templates"])


class EmailTemplatePreviewRequest(BaseModel):
    """Variable values used to render a saved template for preview."""

    variables: dict[str, Any] = Field(default_factory=dict)


MANAGEMENT_ROLES = {ADMIN_ROLE, MANAGER_ROLE}


def _require_tenant_user(user: User) -> int:
    """Resolve tenant scope exclusively from the authenticated user."""
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A tenant-associated user account is required.",
        )
    return int(user.tenant_id)


def _require_template_manager(user: User) -> None:
    if user.role not in MANAGEMENT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only tenant Admins and Managers can manage email templates.",
        )


def _service_error(exc: EmailTemplateServiceError) -> HTTPException:
    message = str(exc)
    if "not found" in message.lower():
        return HTTPException(status_code=404, detail=message)
    if "cannot be modified" in message.lower() or "cannot be deleted" in message.lower():
        return HTTPException(status_code=403, detail=message)
    return HTTPException(status_code=400, detail=message)


@router.get("", response_model=EmailTemplateListResponse)
def list_templates(
    category: Optional[str] = Query(default=None, max_length=80),
    include_inactive: bool = Query(default=False),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List active system templates and this tenant's templates only."""
    tenant_id = _require_tenant_user(user)
    if include_inactive:
        _require_template_manager(user)

    templates = list_email_templates(
        db,
        tenant_id,
        category=category,
        include_inactive=include_inactive,
    )
    total = len(templates)
    return {"items": templates[skip : skip + limit], "total": total}


@router.get("/{template_id}", response_model=EmailTemplateResponse)
def get_template(
    template_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve one active system template or one owned by this tenant."""
    tenant_id = _require_tenant_user(user)
    try:
        return get_email_template(db, tenant_id, template_id)
    except EmailTemplateServiceError as exc:
        raise _service_error(exc) from exc


@router.post("", response_model=EmailTemplateResponse, status_code=status.HTTP_201_CREATED)
def create_template(
    payload: EmailTemplateCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a tenant-owned template; ownership cannot be supplied by clients."""
    tenant_id = _require_tenant_user(user)
    _require_template_manager(user)
    try:
        return create_email_template(
            db,
            tenant_id,
            user.id,
            name=payload.name,
            category=payload.category,
            subject=payload.subject,
            html_body=payload.html_body,
            text_body=payload.text_body,
            available_variables=payload.available_variables,
            is_default=payload.is_default,
        )
    except EmailTemplateServiceError as exc:
        raise _service_error(exc) from exc


@router.patch("/{template_id}", response_model=EmailTemplateResponse)
def update_template(
    template_id: int,
    payload: EmailTemplateUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update a tenant-owned template. System templates remain read-only."""
    tenant_id = _require_tenant_user(user)
    _require_template_manager(user)
    try:
        return update_email_template(
            db,
            tenant_id,
            template_id,
            user.id,
            payload.model_dump(exclude_unset=True),
        )
    except EmailTemplateServiceError as exc:
        raise _service_error(exc) from exc


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_template(
    template_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a tenant-owned template; system templates cannot be deleted."""
    tenant_id = _require_tenant_user(user)
    _require_template_manager(user)
    try:
        delete_email_template(db, tenant_id, template_id)
    except EmailTemplateServiceError as exc:
        raise _service_error(exc) from exc
    return None

@router.post("/{template_id}/preview")
def preview_template(
    template_id: int,
    payload: EmailTemplatePreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Render a system or tenant-owned template without sending an email."""
    tenant_id = _require_tenant_user(user)
    try:
        template = get_email_template(db, tenant_id, template_id)
        rendered = render_email_template(template, payload.variables)
        return {
            "template_id": template.id,
            "template_name": template.name,
            "subject": rendered["subject"],
            "html_body": rendered["html_body"],
            "text_body": rendered["text_body"],
            "available_variables": template.available_variables or [],
        }
    except EmailTemplateServiceError as exc:
        raise _service_error(exc) from exc
    except EmailTemplateRenderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

