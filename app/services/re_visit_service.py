"""
Real Estate CRM — site visit service.

Handles scheduling, check-in/check-out, and post-visit feedback
capture for property tours.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import String, cast, or_
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.core.re_roles import get_re_role, ReRole
from app.core.re_scope import apply_user_scope, can_edit_record
from app.models.realestate import ReClient, ReDeal, ReProject, ReProperty, ReSiteVisit
from app.services.re_deal_service import move_deal_stage


# ---------------------------------------------------------------------------
# SHARED HELPERS
# ---------------------------------------------------------------------------
def _require_tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return tenant_id


def _get_client(
    db: Session,
    tenant_id: int,
    client_id: Optional[int],
) -> Optional[ReClient]:
    if client_id is None:
        return None
    return (
        db.query(ReClient)
        .filter(
            ReClient.id == client_id,
            ReClient.tenant_id == tenant_id,
        )
        .first()
    )


def _get_property(
    db: Session,
    tenant_id: int,
    property_id: Optional[int],
) -> Optional[ReProperty]:
    if property_id is None:
        return None
    return (
        db.query(ReProperty)
        .filter(
            ReProperty.id == property_id,
            ReProperty.tenant_id == tenant_id,
        )
        .first()
    )


def _get_project(
    db: Session,
    tenant_id: int,
    project_id: Optional[int],
) -> Optional[ReProject]:
    if project_id is None:
        return None
    return (
        db.query(ReProject)
        .filter(
            ReProject.id == project_id,
            ReProject.tenant_id == tenant_id,
        )
        .first()
    )


def _get_deal(
    db: Session,
    tenant_id: int,
    deal_id: Optional[int],
) -> Optional[ReDeal]:
    if deal_id is None:
        return None
    return (
        db.query(ReDeal)
        .filter(
            ReDeal.id == deal_id,
            ReDeal.tenant_id == tenant_id,
        )
        .first()
    )


def _ensure_can_edit(user: Any, visit: ReSiteVisit) -> None:
    if not can_edit_record(user, visit, owner_field="owner_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not permitted to modify this site visit.",
        )


def _advance_client_deals(
    db: Session,
    user: Any,
    tenant_id: int,
    client_id: Optional[int],
    stages: list[str],
    new_stage: str,
) -> None:
    """
    Advance only deals the current user is allowed to manage.

    This avoids a bulk update bypassing the normal agent row-scope rules.
    """
    if client_id is None:
        return

    query = apply_user_scope(
        db.query(ReDeal),
        ReDeal,
        user,
        owner_field="agent_id",
    ).filter(
        ReDeal.tenant_id == tenant_id,
        ReDeal.client_id == client_id,
        ReDeal.stage.in_(stages),
    )

    deal_ids = [deal.id for deal in query.all()]
    for deal_id in deal_ids:
        move_deal_stage(db, user, deal_id, new_stage)


# ---------------------------------------------------------------------------
# LIST / READ
# ---------------------------------------------------------------------------
def list_visits(
    db: Session,
    user: Any,
    status_filter: Optional[str] = None,
    deal_id: Optional[int] = None,
    property_id: Optional[int] = None,
    client_id: Optional[int] = None,
    skip: int = 0,
    limit: int = 500,
) -> list[ReSiteVisit]:
    """Return site visits visible to the caller."""
    query = apply_user_scope(
        db.query(ReSiteVisit),
        ReSiteVisit,
        user,
        owner_field="owner_id",
    )

    if status_filter:
        query = query.filter(ReSiteVisit.status == status_filter)
    if deal_id is not None:
        query = query.filter(ReSiteVisit.deal_id == deal_id)
    if property_id is not None:
        query = query.filter(ReSiteVisit.property_id == property_id)
    if client_id is not None:
        query = query.filter(ReSiteVisit.client_id == client_id)

    return (
        query.order_by(ReSiteVisit.scheduled_at.desc())
        .offset(skip)
        .limit(min(limit, 1000))
        .all()
    )



def _as_utc_naive(value: Optional[datetime]) -> Optional[datetime]:
    """Normalize offset-aware query timestamps to the database's naive UTC."""
    if value is None:
        return None
    from datetime import timezone

    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def list_visits_paginated(
    db: Session,
    user: Any,
    *,
    page: int = 1,
    page_size: int = 10,
    search: Optional[str] = None,
    status_filter: Optional[str] = None,
    agent_name: Optional[str] = None,
    interest: Optional[int] = None,
    scheduled_from: Optional[datetime] = None,
    scheduled_to: Optional[datetime] = None,
    upcoming_only: bool = False,
    sort_by: str = "scheduled_at",
    sort_order: str = "desc",
    deal_id: Optional[int] = None,
    property_id: Optional[int] = None,
    client_id: Optional[int] = None,
) -> dict[str, Any]:
    """
    Return a filtered, sorted and paginated set of site visits.

    The caller's normal tenant and owner visibility scope is applied before
    any filters, counts, agent options, or page selection are calculated.
    """
    page = max(1, page)
    page_size = min(max(1, page_size), 100)
    offset = (page - 1) * page_size

    base_query = apply_user_scope(
        db.query(ReSiteVisit),
        ReSiteVisit,
        user,
        owner_field="owner_id",
    )

    # Agent options are based on all visits visible to this caller, not just
    # the current page or the currently selected filters.
    available_agents = [
        row[0]
        for row in (
            base_query.with_entities(ReSiteVisit.agent_name)
            .filter(
                ReSiteVisit.agent_name.isnot(None),
                ReSiteVisit.agent_name != "",
            )
            .distinct()
            .order_by(ReSiteVisit.agent_name.asc())
            .all()
        )
        if row[0]
    ]

    query = (
        base_query
        .outerjoin(
            ReClient,
            (ReSiteVisit.client_id == ReClient.id)
            & (ReClient.tenant_id == ReSiteVisit.tenant_id),
        )
        .outerjoin(
            ReProperty,
            (ReSiteVisit.property_id == ReProperty.id)
            & (ReProperty.tenant_id == ReSiteVisit.tenant_id),
        )
    )

    if status_filter:
        query = query.filter(ReSiteVisit.status == status_filter)
    if agent_name:
        query = query.filter(ReSiteVisit.agent_name == agent_name)
    if interest is not None:
        query = query.filter(ReSiteVisit.interest == interest)
    if deal_id is not None:
        query = query.filter(ReSiteVisit.deal_id == deal_id)
    if property_id is not None:
        query = query.filter(ReSiteVisit.property_id == property_id)
    if client_id is not None:
        query = query.filter(ReSiteVisit.client_id == client_id)

    start_at = _as_utc_naive(scheduled_from)
    end_at = _as_utc_naive(scheduled_to)
    if start_at is not None:
        query = query.filter(ReSiteVisit.scheduled_at >= start_at)
    if end_at is not None:
        query = query.filter(ReSiteVisit.scheduled_at < end_at)
    if upcoming_only:
        query = query.filter(
            ReSiteVisit.scheduled_at >= datetime.utcnow(),
            ReSiteVisit.status.notin_(("Cancelled", "Completed")),
        )

    search_text = (search or "").strip()
    if search_text:
        pattern = f"%{search_text}%"
        query = query.filter(
            or_(
                ReClient.full_name.ilike(pattern),
                ReClient.phone.ilike(pattern),
                ReClient.email.ilike(pattern),
                ReProperty.title.ilike(pattern),
                ReProperty.city.ilike(pattern),
                ReProperty.location.ilike(pattern),
                ReSiteVisit.agent_name.ilike(pattern),
                ReSiteVisit.meeting_point.ilike(pattern),
                ReSiteVisit.notes.ilike(pattern),
                cast(ReSiteVisit.feedback, String).ilike(pattern),
            )
        )

    total_items = query.order_by(None).count()

    sort_columns = {
        "scheduled_at": ReSiteVisit.scheduled_at,
        "created_at": ReSiteVisit.created_at,
        "interest": ReSiteVisit.interest,
        "customer": ReClient.full_name,
        "property": ReProperty.title,
    }
    sort_column = sort_columns.get(sort_by, ReSiteVisit.scheduled_at)
    ordering = sort_column.asc() if sort_order.lower() == "asc" else sort_column.desc()

    # Stable tie-breaker prevents records moving unpredictably between pages.
    items = (
        query.order_by(ordering, ReSiteVisit.id.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )

    return {
        "items": items,
        "meta": {
            "page": page,
            "page_size": page_size,
            "total_items": total_items,
            "total_pages": max(1, (total_items + page_size - 1) // page_size),
            "available_agents": available_agents,
        },
    }


def get_visit(
    db: Session,
    user: Any,
    visit_id: int,
) -> Optional[ReSiteVisit]:
    """Return a single site visit if it is visible to the caller."""
    return (
        apply_user_scope(
            db.query(ReSiteVisit),
            ReSiteVisit,
            user,
            owner_field="owner_id",
        )
        .filter(ReSiteVisit.id == visit_id)
        .first()
    )


# ---------------------------------------------------------------------------
# CREATE
# ---------------------------------------------------------------------------
def create_visit(db: Session, user: Any, payload: Any) -> ReSiteVisit:
    """
    Schedule a new site visit.

    Related client, property, project, and deal references are checked
    against the caller's tenant. The project is inherited from the
    property when it is not supplied.
    """
    tenant_id = _require_tenant_id(user)
    data = payload.model_dump(exclude_unset=True)

    client_id = data.get("client_id")
    property_id = data.get("property_id")
    project_id = data.get("project_id")
    deal_id = data.get("deal_id")

    client = _get_client(db, tenant_id, client_id)
    if client_id is not None and client is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found.",
        )

    prop = _get_property(db, tenant_id, property_id)
    if property_id is not None and prop is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Property not found.",
        )

    deal = _get_deal(db, tenant_id, deal_id)
    if deal_id is not None and deal is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Deal not found.",
        )

    if deal:
        if client_id is not None and deal.client_id not in (None, client_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The selected deal does not belong to the selected client.",
            )
        if property_id is not None and deal.property_id not in (None, property_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The selected deal does not belong to the selected property.",
            )
        if client_id is None:
            data["client_id"] = deal.client_id
        if property_id is None:
            data["property_id"] = deal.property_id
        if project_id is None:
            project_id = deal.project_id

    if project_id is None and prop is not None:
        project_id = prop.project_id

    project = _get_project(db, tenant_id, project_id)
    if project_id is not None and project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found.",
        )

    data["project_id"] = project_id

    # The client may be supplied directly or inherited from the selected deal.
    # Enforce the caller's normal lead visibility rules in either case. This
    # prevents an executive from scheduling a visit against another executive's
    # lead merely by supplying its client_id (or by linking a deal to it).
    visible_client = None
    effective_client_id = data.get("client_id")
    if effective_client_id is not None:
        visible_client = (
            apply_user_scope(
                db.query(ReClient),
                ReClient,
                user,
                owner_field="agent_id",
            )
            .filter(
                ReClient.id == effective_client_id,
                ReClient.tenant_id == tenant_id,
            )
            .first()
        )
        if visible_client is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Client not found.",
            )

    # Executives can schedule visits only against deals they can access.
    if deal and not can_edit_record(user, deal, owner_field="agent_id"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to schedule a visit for this deal.",
        )

    visit = ReSiteVisit(
        tenant_id=tenant_id,
        owner_id=user.id,
        status="Scheduled",
        **data,
    )

    try:
        # Scheduling creates the appointment only. The transaction moves to
        # Visit Done after the visit has actually taken place and feedback is
        # submitted; scheduling alone must not advance the deal lifecycle.
        db.add(visit)
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# MUTATIONS
# ---------------------------------------------------------------------------
def update_visit(
    db: Session,
    user: Any,
    visit_id: int,
    payload: Any,
) -> Optional[ReSiteVisit]:
    """Update editable site-visit details."""
    visit = get_visit(db, user, visit_id)
    if not visit:
        return None

    _ensure_can_edit(user, visit)

    update_data = payload.model_dump(exclude_unset=True)

    # The edit endpoint is for rescheduling and cancellation, not for
    # bypassing the dedicated check-in, check-out, or feedback workflows.
    if visit.status in ("Completed", "Cancelled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Completed or cancelled visits cannot be modified.",
        )

    requested_status = update_data.get("status")
    if requested_status is not None:
        if requested_status != "Cancelled" or visit.status != "Scheduled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only a scheduled visit can be cancelled through this endpoint.",
            )
        if any(key != "status" for key in update_data):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cancellation cannot be combined with other changes.",
            )

    if "scheduled_at" in update_data:
        if visit.status != "Scheduled":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Only a scheduled visit can be rescheduled.",
            )
        scheduled_at = update_data["scheduled_at"]
        if scheduled_at is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A new appointment time is required.",
            )
        # The database uses naive UTC timestamps; Pydantic may parse an
        # offset-aware ISO string sent by the browser.
        from datetime import timezone
        if scheduled_at.tzinfo is not None:
            scheduled_at = scheduled_at.astimezone(timezone.utc).replace(tzinfo=None)
        if scheduled_at <= datetime.utcnow():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The appointment must be scheduled in the future.",
            )
        update_data["scheduled_at"] = scheduled_at

    protected_fields = {
        "checkin_at", "checkout_at", "checkin_method", "lat", "lng",
        "interest", "feedback", "notes", "next_action", "ai_summary",
    }
    if protected_fields.intersection(update_data):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use the dedicated check-in, check-out, or feedback endpoint for these fields.",
        )

    try:
        for field, value in update_data.items():
            setattr(visit, field, value)

        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise



def delete_visit(db: Session, user: Any, visit_id: int) -> bool:
    """Permanently delete a site visit the caller is allowed to manage."""
    visit = get_visit(db, user, visit_id)
    if not visit:
        return False

    _ensure_can_edit(user, visit)

    try:
        db.delete(visit)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def check_in(
    db: Session,
    user: Any,
    visit_id: int,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> Optional[ReSiteVisit]:
    """Record a check-in, capturing the method and optional GPS coordinates."""
    visit = get_visit(db, user, visit_id)
    if not visit:
        return None

    _ensure_can_edit(user, visit)

    if (lat is None) != (lng is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both latitude and longitude must be supplied together.",
        )

    if lat is not None and not -90 <= lat <= 90:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Latitude must be between -90 and 90.",
        )
    if lng is not None and not -180 <= lng <= 180:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Longitude must be between -180 and 180.",
        )

    if visit.status != "Scheduled" or visit.checkin_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only a scheduled visit that has not been checked in can be checked in.",
        )

    visit.status = "Arrived"
    visit.checkin_at = datetime.utcnow()
    visit.checkin_method = "GPS" if lat is not None else "Manual"
    visit.lat = lat
    visit.lng = lng

    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def check_out(
    db: Session,
    user: Any,
    visit_id: int,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
) -> Optional[ReSiteVisit]:
    """Record check-out time and its independently captured GPS location.

    If GPS is unavailable, the check-out is still allowed and explicitly
    recorded as Manual with no coordinates.
    """
    visit = get_visit(db, user, visit_id)
    if not visit:
        return None

    _ensure_can_edit(user, visit)

    if (lat is None) != (lng is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both latitude and longitude must be supplied together.",
        )

    if lat is not None and not -90 <= lat <= 90:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Latitude must be between -90 and 90.",
        )
    if lng is not None and not -180 <= lng <= 180:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Longitude must be between -180 and 180.",
        )

    if visit.status != "Arrived":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only an arrived visit can be checked out.",
        )

    if not visit.checkin_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Check-in must be recorded before check-out.",
        )

    if visit.checkout_at:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This visit has already been checked out.",
        )

    visit.checkout_at = datetime.utcnow()
    visit.checkout_method = "GPS" if lat is not None else "Manual"
    visit.checkout_lat = lat
    visit.checkout_lng = lng

    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def submit_feedback(
    db: Session,
    user: Any,
    visit_id: int,
    payload: Any,
) -> Optional[ReSiteVisit]:
    """
    Submit post-visit feedback.

    Marks the visit Completed and advances the related deal(s) based
    on the reported interest level.
    """
    visit = get_visit(db, user, visit_id)
    if not visit:
        return None

    _ensure_can_edit(user, visit)

    if visit.status in ("Completed", "Cancelled"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Feedback cannot be submitted for a completed or cancelled visit.",
        )

    # Feedback is only valid after the agent has checked in and checked out.
    # Keep this rule in the service as well as the UI so direct API requests
    # cannot complete an appointment that never took place.
    if visit.status != "Arrived" or visit.checkin_at is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The agent must check in before submitting visit feedback.",
        )
    if visit.checkout_at is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Check out of the visit before submitting feedback.",
        )

    data = payload.model_dump(exclude_unset=True)
    interest = data.get("interest")
    if interest is None or not 1 <= interest <= 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A customer interest rating from 1 to 5 is required.",
        )

    # Only feedback fields are accepted here. Appointment and attendance
    # timestamps/status are controlled by their dedicated endpoints.
    allowed_fields = {"interest", "feedback", "notes", "next_action"}
    unexpected_fields = set(data) - allowed_fields
    if unexpected_fields:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only feedback, notes, and next action can be submitted here.",
        )

    try:
        for field, value in data.items():
            setattr(visit, field, value)

        visit.status = "Completed"

        eligible_visit_stages = [
            "shortlisted",
            # Legacy stage values are included so existing deals can progress
            # while the remaining application references are being updated.
            "contacted",
            "qualified",
            "property_shared",
            "site_visit_scheduled",
        ]

        if visit.deal_id:
            deal = _get_deal(db, visit.tenant_id, visit.deal_id)
            if (
                deal
                and deal.stage in eligible_visit_stages
                and can_edit_record(user, deal, owner_field="agent_id")
            ):
                move_deal_stage(db, user, deal.id, "visit_done")
        elif visit.client_id:
            _advance_client_deals(
                db,
                user,
                visit.tenant_id,
                visit.client_id,
                eligible_visit_stages,
                "visit_done",
            )

        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise
