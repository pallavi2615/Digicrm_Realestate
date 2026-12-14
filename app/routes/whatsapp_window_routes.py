
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import require_feature_permission
from app.core.scoping import ensure_can_view_lead
from app.db.database import get_db
from app.models.lead import Lead
from app.models.user import User
from app.services.whatsapp_window_service import (
    get_whatsapp_window_status,
)


router = APIRouter(
    prefix="/communications",
    tags=["WhatsApp"],
)


def _get_tenant_id(user: User) -> int:
    """Return the authenticated user's tenant ID."""

    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your user account is not associated with a tenant.",
        )

    return user.tenant_id


def _get_accessible_lead(
    db: Session,
    user: User,
    lead_id: int,
) -> Lead:
    """Fetch a lead within the user's tenant and enforce lead-level access."""

    tenant_id = _get_tenant_id(user)

    lead = (
        db.query(Lead)
        .filter(
            Lead.id == lead_id,
            Lead.tenant_id == tenant_id,
        )
        .first()
    )

    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found.",
        )

    ensure_can_view_lead(user, lead, db)

    return lead


@router.get(
    "/whatsapp/leads/{lead_id}/window",
    status_code=status.HTTP_200_OK,
)
def get_lead_whatsapp_window(
    lead_id: int,
    user: User = Depends(
        require_feature_permission("whatsapp", "view")
    ),
    db: Session = Depends(get_db),
):
    """
    Return WhatsApp 24-hour customer-service window eligibility.

    This endpoint is read-only. It does not send messages or modify
    WhatsApp activities.

    The response tells the frontend whether normal text messaging
    is currently available or an approved template is required.
    """

    tenant_id = _get_tenant_id(user)

    lead = _get_accessible_lead(
        db=db,
        user=user,
        lead_id=lead_id,
    )

    try:
        return get_whatsapp_window_status(
            db=db,
            tenant_id=tenant_id,
            lead_id=lead.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
