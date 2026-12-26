"""Super Admin operations for linking an existing TaskVocal Sub-Organization."""

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import SUPER_ADMIN_ROLE
from app.core.permissions import require_role
from app.db.database import get_db
from app.models.communication_integration import TenantCommunicationIntegration
from app.models.tenant import Tenant
from app.models.user import User
from app.services.communication_integration_service import (
    get_tenant_integration,
    save_tenant_integration,
)
from app.services.taskvocal_client import TaskVocalClient, TaskVocalError

router = APIRouter(
    prefix="/communications/taskvocal",
    tags=["TaskVocal Provisioning"],
)


def _parent_client() -> TaskVocalClient:
    base_url = str(getattr(settings, "TASKVOCAL_API_BASE_URL", "") or "").strip()
    api_key = str(getattr(settings, "TASKVOCAL_PARENT_API_KEY", "") or "").strip()
    if not base_url or not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TaskVocal parent API configuration is missing.",
        )
    try:
        return TaskVocalClient(
            base_url=base_url,
            api_key=api_key,
            timeout=getattr(settings, "TASKVOCAL_REQUEST_TIMEOUT_SECONDS", 20.0),
        )
    except (ValueError, TypeError, TaskVocalError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="TaskVocal parent API configuration is invalid.",
        ) from exc


def _unwrap_sub_org(response: Any) -> dict[str, Any] | None:
    if not isinstance(response, dict):
        return None
    candidate = response
    for key in ("data", "result", "sub_org", "organization"):
        nested = candidate.get(key)
        if isinstance(nested, dict):
            candidate = nested
            break
    return candidate


@router.post("/sub-orgs/link-existing", status_code=status.HTTP_200_OK)
async def link_existing_taskvocal_sub_org(
    payload: dict[str, Any] = Body(...),
    user: User = Depends(require_role(SUPER_ADMIN_ROLE)),
    db: Session = Depends(get_db),
):
    """Attach an already-created provider Sub-Organization to one DigiCRM tenant.

    This operation does not create a provider workspace, create/revoke keys,
    store a secret, or enable the tenant integration. It only verifies and
    saves the existing client_id mapping, leaving the integration disabled.
    """
    tenant_id = payload.get("tenant_id")
    client_id = payload.get("client_id")
    if isinstance(tenant_id, bool) or not isinstance(tenant_id, int) or tenant_id <= 0:
        raise HTTPException(status_code=400, detail="A valid tenant_id is required.")
    if not isinstance(client_id, str) or not client_id.strip():
        raise HTTPException(status_code=400, detail="A valid TaskVocal client_id is required.")
    client_id = client_id.strip()

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="DigiCRM tenant not found.")

    integration = get_tenant_integration(db, tenant_id, "taskvocal")
    existing_settings = dict(integration.settings or {}) if integration else {}
    current_client_id = existing_settings.get("sub_org_client_id")
    if current_client_id and str(current_client_id) != client_id:
        raise HTTPException(
            status_code=409,
            detail="This tenant is already linked to a different TaskVocal Sub-Organization.",
        )

    # Prevent linking one provider workspace to multiple DigiCRM tenants.
    all_taskvocal_integrations = (
        db.query(TenantCommunicationIntegration)
        .filter(TenantCommunicationIntegration.provider == "taskvocal")
        .all()
    )
    for other in all_taskvocal_integrations:
        if other.tenant_id == tenant_id:
            continue
        other_settings = other.settings or {}
        if str(other_settings.get("sub_org_client_id") or "") == client_id:
            raise HTTPException(
                status_code=409,
                detail="This TaskVocal Sub-Organization is already linked to another DigiCRM tenant.",
            )

    parent = _parent_client()
    try:
        provider_response = await parent.get_sub_org(client_id)
    except (ValueError, TaskVocalError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    provider_sub_org = _unwrap_sub_org(provider_response)
    if not provider_sub_org:
        raise HTTPException(
            status_code=502,
            detail="TaskVocal returned an unexpected Sub-Organization response.",
        )

    returned_client_id = provider_sub_org.get("client_id") or provider_sub_org.get("clientId")
    if returned_client_id and str(returned_client_id) != client_id:
        raise HTTPException(
            status_code=502,
            detail="TaskVocal returned a different client ID than requested.",
        )

    provider_name = str(provider_sub_org.get("name") or "").strip().casefold()
    tenant_name = str(tenant.name or "").strip().casefold()
    if provider_name and provider_name != tenant_name:
        raise HTTPException(
            status_code=409,
            detail=(
                "The TaskVocal Sub-Organization name does not match the DigiCRM tenant. "
                "No mapping was saved. Verify the tenant identity before proceeding."
            ),
        )

    saved_settings = dict(existing_settings)
    saved_settings.update({
        "sub_org_client_id": client_id,
        "sub_org_status": str(provider_sub_org.get("status") or "active").lower(),
        "credential_source": "platform_sub_org",
    })

    saved = save_tenant_integration(
        db=db,
        tenant_id=tenant_id,
        provider="taskvocal",
        is_enabled=False,
        credentials=None,
        settings=saved_settings,
    )

    return {
        "success": True,
        "message": "Existing TaskVocal Sub-Organization linked. Tenant integration remains disabled until its API key is securely saved and verified.",
        "tenant_id": tenant_id,
        "integration_id": saved.id,
        "client_id": client_id,
        "sub_org_name": provider_sub_org.get("name"),
        "sub_org_status": provider_sub_org.get("status"),
        "integration_enabled": saved.is_enabled,
        "api_key_saved": bool(saved.credentials_encrypted),
    }
