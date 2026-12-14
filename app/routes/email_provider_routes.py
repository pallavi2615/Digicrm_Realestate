"""Authenticated read-only API for tenant email provider presets."""

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.deps import get_current_user
from app.models.user import User
from app.services.email_provider_presets import (
    get_email_provider_preset,
    list_email_provider_presets,
)


router = APIRouter(
    prefix="/email-providers",
    tags=["Email Provider Configuration"],
)


def _require_tenant_user(user: User) -> None:
    """Only authenticated tenant users may retrieve email setup metadata."""
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A tenant-associated user account is required.",
        )


@router.get("/presets")
def list_provider_presets(user: User = Depends(get_current_user)):
    """Return the available email providers and their editable defaults."""
    _require_tenant_user(user)
    return {"items": list_email_provider_presets(), "total": 4}


@router.get("/presets/{provider}")
def retrieve_provider_preset(
    provider: str,
    user: User = Depends(get_current_user),
):
    """Return one provider's editable SMTP/IMAP defaults and setup notes."""
    _require_tenant_user(user)
    try:
        return get_email_provider_preset(provider)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
