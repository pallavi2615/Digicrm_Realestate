
"""
Workspace builder service.

Handles:
    - AI describe → template + industry match (rule-based for now)
    - Creating the IndustryWorkspace row
    - Assigning industries to the tenant
"""

import re
import logging
from typing import Optional, Dict, Any, List, Tuple
from sqlalchemy.orm import Session
from fastapi import HTTPException

from app.models.tenant import Tenant
from app.models.industry import Industry, TenantIndustry
from app.models.master import IndustryTemplate
from app.models.master import IndustryTemplate
from app.models.industry_workspace import IndustryWorkspace
from app.services.industry_templates import TEMPLATES

logger = logging.getLogger(__name__)


# ─── Simple rule-based matcher (replace with real AI later) ─
KEYWORD_MAP = [
    (["dental", "dentist", "clinic", "hospital", "doctor", "patient", "medical"], "healthcare_crm", "healthcare"),
    (["diagnostic", "pathology", "lab", "test"],                                     "diagnostics_crm", "healthcare"),
    (["restaurant", "cafe", "café", "hotel", "food", "dhaba"],                       "restaurant_crm",  "commerce"),
    (["salon", "spa", "beauty", "parlour", "parlor", "hair"],                        "salon_crm",       "commerce"),
    (["gym", "fitness", "yoga", "crossfit", "workout"],                              "gym_crm",         "commerce"),
    (["real estate", "property", "builders", "flats", "apartment", "plot"],          "real_estate_crm", "property"),
    (["agency", "retainer", "client services", "consultancy"],                       "agency_crm",      "professional_services"),
    (["retail", "shop", "store", "kirana", "supermarket"],                           "retail_crm",      "commerce"),
    (["coaching", "tuition", "institute"],                                           "coaching_institute_crm", "education"),
    (["college", "university", "campus"],                                            "college_crm",     "education"),
    (["study abroad", "consultant", "overseas"],                                     "education_consultant_crm", "education"),
]



# Workspace template keys and platform Industry.key values are separate
# namespaces. Only map templates whose industry is unambiguous.
WORKSPACE_TEMPLATE_INDUSTRY_KEYS = {
    "agency_crm": "agencies",
    "real_estate_crm": "real_estate",
    "diagnostics_crm": "diagnostics",
    "retail_crm": "retail",
    "coaching_institute_crm": "coaching",
    "college_crm": "higher_education",
}


def resolve_workspace_industry(db: Session, template_key: str) -> str:
    industry_key = WORKSPACE_TEMPLATE_INDUSTRY_KEYS.get(template_key)
    if not industry_key:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Workspace template '{template_key}' does not have an explicit, "
                "supported platform industry mapping. Choose a supported template."
            ),
        )

    industry = db.query(Industry).filter(Industry.key == industry_key).first()
    if not industry:
        raise HTTPException(404, detail=f"Industry '{industry_key}' was not found.")
    if not industry.is_active or industry.status != "available":
        raise HTTPException(409, detail=f"Industry '{industry_key}' is not currently available.")

    active_template = (
        db.query(IndustryTemplate)
        .filter(IndustryTemplate.key == industry_key, IndustryTemplate.is_active == True)
        .first()
    )
    if not active_template:
        raise HTTPException(
            409,
            detail=f"No active module template is configured for industry '{industry_key}'.",
        )
    return industry_key


def validate_workspace_configuration(template: Dict[str, Any], payload: Any) -> None:
    allowed_modules = {item["key"] for item in template.get("modules", [])}
    unknown_modules = set(payload.modules.keys()) - allowed_modules
    if unknown_modules:
        raise HTTPException(400, detail=f"Unsupported workspace modules: {', '.join(sorted(unknown_modules))}")

    allowed_fields = {item["key"] for item in template.get("fields", [])}
    unknown_fields = set(payload.fields) - allowed_fields
    if unknown_fields:
        raise HTTPException(400, detail=f"Unsupported workspace fields: {', '.join(sorted(unknown_fields))}")

    allowed_automations = {item["key"] for item in template.get("automations", [])}
    unknown_automations = set(payload.automations) - allowed_automations
    if unknown_automations:
        raise HTTPException(400, detail=f"Unsupported workspace automations: {', '.join(sorted(unknown_automations))}")

    allowed_agents = {item["key"] for item in template.get("ai_agents", [])}
    unknown_agents = set(payload.ai_agents) - allowed_agents
    if unknown_agents:
        raise HTTPException(400, detail=f"Unsupported workspace AI agents: {', '.join(sorted(unknown_agents))}")

    if payload.location_type not in {"single", "multi", "franchise"}:
        raise HTTPException(400, detail="Invalid location type.")

def describe_business(text: str) -> Dict[str, Any]:
    """
    Parse free-form text into a template + industry + location guess.
    Replace this body with a real LLM call later.
    """
    t = text.lower()
    matched_template = "default_crm"
    matched_industry = "general"
    confidence = 0.4

    for keywords, tpl, ind in KEYWORD_MAP:
        if any(k in t for k in keywords):
            matched_template = tpl
            matched_industry = ind
            confidence = 0.85
            break

    # Location detection
    location_type = "single"
    location_count = None
    if re.search(r"\b\d+\s*(location|branch|outlet|store|clinic|centre|center)", t):
        m = re.search(r"\b(\d+)\s*(location|branch|outlet|store|clinic|centre|center)", t)
        if m:
            location_count = int(m.group(1))
            location_type = "multi" if location_count > 1 else "single"
    if "franchise" in t:
        location_type = "franchise"

    return {
        "matched_template": matched_template,
        "matched_industry": matched_industry,
        "location_type": location_type,
        "location_count": location_count,
        "confidence": confidence,
        "reasoning": f"Matched on keywords → {matched_template}",
    }


def create_workspace(
    db: Session,
    *,
    tenant: Tenant,
    template_key: str,
    industry_key: str,
    location_type: str,
    pipeline_stages: List[Dict[str, Any]],
    modules: Dict[str, bool],
    fields: List[str],
    automations: List[str],
    ai_agents: List[str],
    defaults: Dict[str, Any],
    description: Optional[str],
    sample_deals: bool,
    granted_by: Optional[int] = None,
) -> IndustryWorkspace:
    """Create one active workspace and synchronize tenant industry access."""

    # Re-resolve rather than trusting an industry key supplied by the caller.
    resolved_industry_key = resolve_workspace_industry(db, template_key)
    if industry_key != resolved_industry_key:
        raise HTTPException(400, detail="Workspace template and industry do not match.")

    industry = db.query(Industry).filter(Industry.key == resolved_industry_key).first()
    if not industry:
        raise HTTPException(404, detail=f"Industry '{resolved_industry_key}' was not found.")

    subscription = (
        db.query(TenantIndustry)
        .filter(
            TenantIndustry.tenant_id == tenant.id,
            TenantIndustry.industry_id == industry.id,
        )
        .first()
    )
    if subscription:
        subscription.status = "active"
        subscription.revoked_at = None
        if granted_by is not None:
            subscription.granted_by = granted_by
    else:
        db.add(TenantIndustry(
            tenant_id=tenant.id,
            industry_id=industry.id,
            granted_by=granted_by,
            status="active",
        ))

    tenant.industry = resolved_industry_key

    # Retain previous workspace records, but allow only one active workspace.
    db.query(IndustryWorkspace).filter(
        IndustryWorkspace.tenant_id == tenant.id,
        IndustryWorkspace.is_active == True,
    ).update({IndustryWorkspace.is_active: False}, synchronize_session=False)

    ws = IndustryWorkspace(
        tenant_id=tenant.id,
        template_key=template_key,
        industry_key=resolved_industry_key,
        location_type=location_type,
        pipeline_stages=pipeline_stages,
        modules=modules,
        fields=fields,
        automations=automations,
        ai_agents=ai_agents,
        defaults=defaults,
        description=description,
        sample_deals=sample_deals,
        is_active=True,
    )
    db.add(ws)
    db.flush()
    return ws
