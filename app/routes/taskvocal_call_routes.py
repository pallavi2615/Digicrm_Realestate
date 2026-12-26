"""Tenant-scoped TaskVocal AI call history endpoints."""

from math import ceil
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SUPER_ADMIN_ROLE,
)
from app.core.permissions import require_feature_permission
from app.core.scoping import _team_user_ids
from app.db.database import get_db
from app.models.communication_activity import CommunicationActivity
from app.models.lead import Lead
from app.models.user import User

router = APIRouter(prefix="/communications", tags=["TaskVocal Calls"])


def _serialize_call_activity(activity: CommunicationActivity) -> dict:
    """Return the CRM call fields consumed by the TaskVocal call-log UI."""
    metadata = activity.metadata_json
    if not isinstance(metadata, dict):
        metadata = {}

    return {
        "activity_id": activity.id,
        "id": activity.id,
        "lead_id": activity.lead_id,
        "provider": activity.provider,
        "channel": activity.channel,
        "direction": activity.direction,
        "status": activity.status,
        "provider_status": activity.provider_status,
        "call_sid": activity.provider_reference,
        "provider_reference": activity.provider_reference,
        "recipient": activity.recipient,
        "duration_seconds": activity.duration_seconds,
        "call_disposition": activity.call_disposition,
        "error_message": activity.error_message,
        "metadata": metadata,
        "attempted_at": activity.attempted_at,
        "provider_accepted_at": activity.provider_accepted_at,
        "connected_at": activity.connected_at,
        "completed_at": activity.completed_at,
        "created_at": activity.created_at,
        "updated_at": activity.updated_at,
    }


def _apply_lead_visibility(query, db: Session, user: User):
    """Match the same lead-ownership rules used by the call-detail endpoint."""
    if user.role in {ADMIN_ROLE, SUPER_ADMIN_ROLE}:
        return query

    if user.role == MANAGER_ROLE:
        team_user_ids = _team_user_ids(db, user)
        return query.filter(
            or_(
                Lead.assigned_to.in_(team_user_ids),
                Lead.assigned_to.is_(None),
            )
        )

    if user.role == EXECUTIVE_ROLE:
        return query.filter(Lead.assigned_to == user.id)

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Your role cannot view TaskVocal call history.",
    )


@router.get("/taskvocal/calls")
def list_taskvocal_call_activities(
    page: int = Query(1, ge=1),
    limit: int = Query(25, ge=1, le=100),
    lead_id: Optional[int] = Query(None, ge=1),
    status_filter: Optional[str] = Query(None, alias="status", min_length=1, max_length=40),
    user: User = Depends(require_feature_permission("ai_voice", "view")),
    db: Session = Depends(get_db),
):
    """List locally recorded TaskVocal calls with tenant and lead-role isolation."""
    if user.tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A tenant context is required to view TaskVocal call history.",
        )

    query = (
        db.query(CommunicationActivity)
        .join(Lead, Lead.id == CommunicationActivity.lead_id)
        .filter(
            CommunicationActivity.tenant_id == user.tenant_id,
            Lead.tenant_id == user.tenant_id,
            CommunicationActivity.provider == "taskvocal",
            CommunicationActivity.channel == "call",
        )
    )
    query = _apply_lead_visibility(query, db, user)

    if lead_id is not None:
        query = query.filter(CommunicationActivity.lead_id == lead_id)
    if status_filter:
        query = query.filter(
            CommunicationActivity.status == status_filter.strip().lower()
        )

    total = query.count()
    total_pages = max(1, ceil(total / limit))
    activities = (
        query.order_by(
            CommunicationActivity.created_at.desc(),
            CommunicationActivity.id.desc(),
        )
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )

    return {
        "items": [_serialize_call_activity(activity) for activity in activities],
        "pagination": {
            "page": page,
            "limit": limit,
            "total": total,
            "total_pages": total_pages,
        },
    }
