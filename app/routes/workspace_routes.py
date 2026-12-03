"""
Industry Workspace Setup wizard API.

Endpoints:
    POST /workspace/describe          — Step 1: AI parse
    GET  /workspace/templates         — Step 2: template gallery
    GET  /workspace/templates/{key}   — Step 2b: full template graph
    POST /workspace/preview           — Step 5 preview
    POST /workspace/create            — Step 5 finalize
    GET  /workspace/me                — Current tenant's workspace
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from app.db.database import get_db
from app.core.permissions import require_role
from app.core.constants import SUPER_ADMIN_ROLE, ADMIN_ROLE
from app.models.user import User
from app.models.tenant import Tenant
from app.models.industry_workspace import IndustryWorkspace
from app.schemas.industry_workspace import (
    DescribeBusinessRequest,
    DescribeBusinessResponse,
    TemplateCard,
    TemplateGraph,
    PreviewResponse,
    CreateWorkspaceRequest,
    WorkspaceOut,
)
from app.services.industry_templates import list_templates, get_template
from app.services.workspace_service import (
    describe_business,
    create_workspace,
    resolve_workspace_industry,
    validate_workspace_configuration,
)


router = APIRouter(prefix="/workspace", tags=["Industry Workspace"])


@router.post("/describe", response_model=DescribeBusinessResponse)
def describe(
    payload: DescribeBusinessRequest,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
):
    result = describe_business(payload.text)
    return DescribeBusinessResponse(**result)


@router.get("/templates", response_model=List[TemplateCard])
def templates(
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    # Expose only templates with a verified, available platform industry.
    available = []
    for item in list_templates():
        try:
            resolve_workspace_industry(db, item["key"])
        except HTTPException:
            continue
        available.append(item)
    return available


@router.get("/templates/{key}", response_model=TemplateGraph)
def template_detail(
    key: str,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    tpl = get_template(key)
    if not tpl:
        raise HTTPException(404, f"Template '{key}' not found")
    resolve_workspace_industry(db, key)

    return TemplateGraph(
        template_key=key,
        label=tpl["label"],
        description=tpl["description"],
        location_types=["single", "multi", "franchise"],
        pipeline_stages=tpl["pipeline_stages"],
        modules=tpl["modules"],
        fields=tpl["fields"],
        automations=tpl["automations"],
        ai_agents=tpl["ai_agents"],
        defaults=tpl["defaults"],
    )


@router.post("/preview", response_model=PreviewResponse)
def preview(
    payload: CreateWorkspaceRequest,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    tpl = get_template(payload.template_key)
    if not tpl:
        raise HTTPException(404, f"Template '{payload.template_key}' not found")
    resolve_workspace_industry(db, payload.template_key)
    validate_workspace_configuration(tpl, payload)

    location_labels = {
        "single": "Single location",
        "multi": "Multi-location",
        "franchise": "Franchise",
    }

    return PreviewResponse(
        summary=f"{tpl['label']} · B2B sales · {location_labels.get(payload.location_type, 'Single location')}",
        template_label=tpl["label"],
        location_label=location_labels.get(payload.location_type, "Single location"),
        module_count=sum(1 for v in payload.modules.values() if v),
        stage_count=len(payload.pipeline_stages),
        field_count=len(payload.fields),
        automation_count=len(payload.automations),
        ai_agent_count=len(payload.ai_agents),
    )


@router.post("/create", response_model=WorkspaceOut, status_code=201)
def create(
    payload: CreateWorkspaceRequest,
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    tenant_id = user.tenant_id
    if not tenant_id:
        raise HTTPException(400, "User has no tenant — create a tenant first")

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    tpl = get_template(payload.template_key)
    if not tpl:
        raise HTTPException(404, f"Template '{payload.template_key}' not found")

    validate_workspace_configuration(tpl, payload)
    industry_key = resolve_workspace_industry(db, payload.template_key)

    # Store only keys belonging to this selected workspace template.
    modules_dict = {
        item["key"]: bool(payload.modules.get(item["key"], item.get("enabled", False)))
        for item in tpl.get("modules", [])
    }

    ws = create_workspace(
        db,
        tenant=tenant,
        template_key=payload.template_key,
        industry_key=industry_key,
        location_type=payload.location_type,
        pipeline_stages=[s.model_dump() for s in payload.pipeline_stages],
        modules=modules_dict,
        fields=payload.fields,
        automations=payload.automations,
        ai_agents=payload.ai_agents,
        defaults=payload.defaults,
        description=payload.description,
        sample_deals=payload.sample_deals,
        granted_by=user.id,
    )
    db.commit()
    db.refresh(ws)
    return ws


@router.get("/me", response_model=WorkspaceOut | None)
def my_workspace(
    user: User = Depends(require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        return None

    ws = (
        db.query(IndustryWorkspace)
        .filter(
            IndustryWorkspace.tenant_id == user.tenant_id,
            IndustryWorkspace.is_active == True,
        )
        .order_by(IndustryWorkspace.created_at.desc())
        .first()
    )
    return ws
