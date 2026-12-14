
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import require_role
from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import ensure_can_view_lead
from app.db.database import get_db
from app.models.user import User
from app.models.lead import Lead
from app.services.greeter_service import GreeterError
from app.services.greeter_call_service import (
    get_greeter_call_availability,
    initiate_greeter_lead_call,
)


router = APIRouter(
    prefix="/communications/greeter",
    tags=["Greeter Communications"],
)


ALLOWED_CALL_ROLES = (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)


def _get_tenant_id(user: User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your user account is not associated with a tenant.",
        )

    return user.tenant_id


@router.get(
    "/me",
    status_code=status.HTTP_200_OK,
)
def get_my_greeter_calling_status(
    user: User = Depends(require_role(*ALLOWED_CALL_ROLES)),
    db: Session = Depends(get_db),
):
    """Return the authenticated user's Greeter calling availability."""
    tenant_id = _get_tenant_id(user)

    return get_greeter_call_availability(
        db,
        tenant_id=tenant_id,
        user_id=user.id,
    )


@router.post(
    "/leads/{lead_id}/call",
    status_code=status.HTTP_200_OK,
)
async def call_greeter_lead(
    lead_id: int,
    user: User = Depends(require_role(*ALLOWED_CALL_ROLES)),
    db: Session = Depends(get_db),
):
    """
    Initiate a Greeter call for a lead accessible to the current user.

    The lead phone number and agent number are resolved on the server.
    The frontend cannot choose another user's agent number or supply
    an arbitrary customer phone number.
    """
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

    try:
        return await initiate_greeter_lead_call(
            db,
            tenant_id=tenant_id,
            user_id=user.id,
            lead_id=lead.id,
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    except GreeterError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
