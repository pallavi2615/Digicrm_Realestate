"""Shared, industry-neutral Site Visit service.

This service operates on ``site_visits`` and shared CRM records only. It is
intentionally independent of the Real Estate ``ReSiteVisit`` model/service.

Transaction ownership: mutation functions commit and refresh their records,
matching the existing service-layer convention in the application.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SUPER_ADMIN_ROLE,
)
from app.models.company import Company
from app.models.contact import Contact
from app.models.lead import Lead
from app.models.site_visit import SiteVisit
from app.models.attendance_summary import AttendanceSummary
from app.models.user import User
from app.services.site_visit_attendance_service import (
    create_pending_site_visit_attendance,
)


VISIT_STATUSES = {"scheduled", "arrived", "completed", "cancelled"}
GPS_METHODS = {"gps", "manual"}
EDITABLE_FIELDS = {
    "industry_key",
    "lead_id",
    "contact_id",
    "company_id",
    "assigned_to_id",
    "title",
    "purpose",
    "scheduled_at",
    "duration_minutes",
    "location_name",
    "location_address",
    "meeting_point",
    "outcome",
    "feedback",
    "notes",
    "next_action",
    "custom_fields",
}


def _tenant_id(user: Any) -> int:
    tenant_id = getattr(user, "tenant_id", None)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required for this operation.",
        )
    return int(tenant_id)


def _role(user: Any) -> str:
    return str(getattr(user, "role", "") or "").strip().lower()


def _is_admin(user: Any) -> bool:
    return _role(user) in {ADMIN_ROLE, SUPER_ADMIN_ROLE}


def _team_user_ids(db: Session, user: Any, tenant_id: int) -> set[int]:
    """Return the manager and their direct reports in the same tenant."""
    user_id = getattr(user, "id", None)
    if user_id is None:
        return set()
    ids = {int(user_id)}
    reports = (
        db.query(User.id)
        .filter(
            User.tenant_id == tenant_id,
            User.manager_id == user_id,
        )
        .all()
    )
    ids.update(int(row[0]) for row in reports)
    return ids


def _visible_query(db: Session, user: Any):
    tenant_id = _tenant_id(user)
    query = db.query(SiteVisit).filter(SiteVisit.tenant_id == tenant_id)
    role = _role(user)

    if _is_admin(user):
        return query

    user_id = getattr(user, "id", None)
    if user_id is None:
        return query.filter(False)

    if role == MANAGER_ROLE:
        team_ids = _team_user_ids(db, user, tenant_id)
        return query.filter(
            (SiteVisit.assigned_to_id.in_(team_ids))
            | (SiteVisit.created_by_id == user_id)
        )

    if role == EXECUTIVE_ROLE:
        return query.filter(
            (SiteVisit.assigned_to_id == user_id)
            | (
                SiteVisit.assigned_to_id.is_(None)
                & (SiteVisit.created_by_id == user_id)
            )
        )

    # Unknown/customer roles receive no internal CRM visit access.
    return query.filter(False)


def _can_manage(user: Any, visit: SiteVisit, manager_team_ids: Optional[set[int]] = None) -> bool:
    role = _role(user)
    user_id = getattr(user, "id", None)

    if _is_admin(user):
        return True
    if user_id is None:
        return False
    if role == MANAGER_ROLE:
        allowed_ids = manager_team_ids or {int(user_id)}
        return (
            visit.assigned_to_id in allowed_ids
            or visit.created_by_id == user_id
        )
    if role == EXECUTIVE_ROLE:
        return visit.assigned_to_id == user_id or (
            visit.assigned_to_id is None and visit.created_by_id == user_id
        )
    return False


def _get_visible_visit(db: Session, user: Any, visit_id: int) -> Optional[SiteVisit]:
    return _visible_query(db, user).filter(SiteVisit.id == visit_id).first()


def _not_found() -> HTTPException:
    # Do not disclose whether a record exists in another tenant/team.
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Site visit not found.",
    )


def _validate_related_record(
    db: Session,
    model: Any,
    record_id: Optional[int],
    tenant_id: int,
    label: str,
) -> None:
    if record_id is None:
        return
    record = (
        db.query(model)
        .filter(model.id == record_id, model.tenant_id == tenant_id)
        .first()
    )
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{label} not found in this tenant.",
        )


def _validate_assignee(
    db: Session,
    user: Any,
    assigned_to_id: Optional[int],
    tenant_id: int,
) -> None:
    if assigned_to_id is None:
        return

    assignee = (
        db.query(User)
        .filter(User.id == assigned_to_id, User.tenant_id == tenant_id)
        .first()
    )
    if assignee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assigned user not found in this tenant.",
        )

    if getattr(assignee, "status", "active") != "active":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot assign a visit to an inactive user.",
        )

    role = _role(user)
    user_id = getattr(user, "id", None)
    if role == EXECUTIVE_ROLE and assigned_to_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Executives can assign visits only to themselves.",
        )
    if role == MANAGER_ROLE and assigned_to_id not in _team_user_ids(db, user, tenant_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Managers can assign visits only to themselves or their team.",
        )
    if not _is_admin(user) and role not in {MANAGER_ROLE, EXECUTIVE_ROLE}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not allowed to assign site visits.",
        )


def _validate_coordinates(lat: Optional[float], lng: Optional[float]) -> None:
    if (lat is None) != (lng is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Both latitude and longitude must be supplied together.",
        )
    if lat is not None and not -90 <= float(lat) <= 90:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Latitude must be between -90 and 90.",
        )
    if lng is not None and not -180 <= float(lng) <= 180:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Longitude must be between -180 and 180.",
        )


def _validate_accuracy(accuracy_m: Optional[float]) -> None:
    if accuracy_m is not None and float(accuracy_m) < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="GPS accuracy cannot be negative.",
        )


def _utc_naive(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def list_site_visits(
    db: Session,
    user: Any,
    *,
    status_filter: Optional[str] = None,
    industry_key: Optional[str] = None,
    assigned_to_id: Optional[int] = None,
    lead_id: Optional[int] = None,
    contact_id: Optional[int] = None,
    company_id: Optional[int] = None,
    scheduled_from: Optional[datetime] = None,
    scheduled_to: Optional[datetime] = None,
    search: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """List visits visible to the caller, with tenant and role scope applied first."""
    page = max(1, int(page))
    page_size = min(max(1, int(page_size)), 100)
    query = _visible_query(db, user)

    if status_filter:
        normalized = status_filter.strip().lower()
        if normalized not in VISIT_STATUSES:
            raise HTTPException(status_code=400, detail="Invalid site visit status filter.")
        query = query.filter(SiteVisit.status == normalized)
    if industry_key:
        query = query.filter(SiteVisit.industry_key == industry_key.strip().lower())
    if assigned_to_id is not None:
        query = query.filter(SiteVisit.assigned_to_id == assigned_to_id)
    if lead_id is not None:
        query = query.filter(SiteVisit.lead_id == lead_id)
    if contact_id is not None:
        query = query.filter(SiteVisit.contact_id == contact_id)
    if company_id is not None:
        query = query.filter(SiteVisit.company_id == company_id)

    start_at = _utc_naive(scheduled_from)
    end_at = _utc_naive(scheduled_to)
    if start_at is not None:
        query = query.filter(SiteVisit.scheduled_at >= start_at)
    if end_at is not None:
        query = query.filter(SiteVisit.scheduled_at <= end_at)

    if search and search.strip():
        term = f"%{search.strip()}%"
        query = query.filter(
            (SiteVisit.title.ilike(term))
            | (SiteVisit.purpose.ilike(term))
            | (SiteVisit.location_name.ilike(term))
            | (SiteVisit.location_address.ilike(term))
        )

    total = query.count()
    items = (
        query.order_by(SiteVisit.scheduled_at.desc().nullslast(), SiteVisit.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": items,
        "meta": {
            "page": page,
            "page_size": page_size,
            "total_items": total,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        },
    }


def get_site_visit(db: Session, user: Any, visit_id: int) -> SiteVisit:
    """Get one visit only when it is visible within the caller's tenant/team scope."""
    visit = _get_visible_visit(db, user, visit_id)
    if visit is None:
        raise _not_found()
    return visit


def create_site_visit(db: Session, user: Any, payload: Any) -> SiteVisit:
    """Create a generic CRM visit linked only to tenant-owned CRM records."""
    tenant_id = _tenant_id(user)
    data = payload.model_dump(exclude_unset=True) if hasattr(payload, "model_dump") else dict(payload)
    unknown = set(data) - EDITABLE_FIELDS
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported site visit fields: {', '.join(sorted(unknown))}.",
        )

    role = _role(user)
    if not _is_admin(user) and role not in {MANAGER_ROLE, EXECUTIVE_ROLE}:
        raise HTTPException(status_code=403, detail="You are not allowed to create site visits.")

    _validate_related_record(db, Lead, data.get("lead_id"), tenant_id, "Lead")
    _validate_related_record(db, Contact, data.get("contact_id"), tenant_id, "Contact")
    _validate_related_record(db, Company, data.get("company_id"), tenant_id, "Company")

    assigned_to_id = data.get("assigned_to_id")
    if assigned_to_id is None:
        assigned_to_id = getattr(user, "id", None)
    _validate_assignee(db, user, assigned_to_id, tenant_id)
    data["assigned_to_id"] = assigned_to_id

    scheduled_at = _utc_naive(data.get("scheduled_at"))
    if scheduled_at is not None:
        data["scheduled_at"] = scheduled_at
    if data.get("duration_minutes") is not None and int(data["duration_minutes"]) <= 0:
        raise HTTPException(status_code=400, detail="Duration must be greater than zero.")

    data["status"] = "scheduled"
    data["created_by_id"] = getattr(user, "id", None)
    data["tenant_id"] = tenant_id
    if data.get("industry_key"):
        data["industry_key"] = str(data["industry_key"]).strip().lower()

    visit = SiteVisit(**data)
    try:
        db.add(visit)
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def update_site_visit(db: Session, user: Any, visit_id: int, payload: Any) -> SiteVisit:
    """Update scheduling/details; lifecycle and GPS fields are protected."""
    visit = get_site_visit(db, user, visit_id)
    tenant_id = _tenant_id(user)
    team_ids = _team_user_ids(db, user, tenant_id) if _role(user) == MANAGER_ROLE else None
    if not _can_manage(user, visit, team_ids):
        raise HTTPException(status_code=403, detail="You are not allowed to modify this site visit.")

    data = payload.model_dump(exclude_unset=True) if hasattr(payload, "model_dump") else dict(payload)
    if "status" in data:
        requested = str(data.pop("status") or "").strip().lower()
        if requested != "cancelled" or visit.status != "scheduled":
            raise HTTPException(status_code=400, detail="Only a scheduled visit can be cancelled here.")
        if data:
            raise HTTPException(status_code=400, detail="Cancellation cannot be combined with other changes.")
        visit.status = "cancelled"
    else:
        unknown = set(data) - EDITABLE_FIELDS
        if unknown:
            raise HTTPException(status_code=400, detail=f"Unsupported or protected fields: {', '.join(sorted(unknown))}.")
        if visit.status in {"completed", "cancelled"}:
            raise HTTPException(status_code=400, detail="Completed or cancelled visits cannot be modified.")
        for field in ("lead_id", "contact_id", "company_id"):
            if field in data:
                model = {"lead_id": Lead, "contact_id": Contact, "company_id": Company}[field]
                _validate_related_record(db, model, data[field], tenant_id, field.removesuffix("_id").title())
        if "assigned_to_id" in data:
            _validate_assignee(db, user, data["assigned_to_id"], tenant_id)
        if "scheduled_at" in data:
            data["scheduled_at"] = _utc_naive(data["scheduled_at"])
        if data.get("duration_minutes") is not None and int(data["duration_minutes"]) <= 0:
            raise HTTPException(status_code=400, detail="Duration must be greater than zero.")
        if "industry_key" in data and data["industry_key"]:
            data["industry_key"] = str(data["industry_key"]).strip().lower()
        for field, value in data.items():
            setattr(visit, field, value)

    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def delete_site_visit(db: Session, user: Any, visit_id: int) -> bool:
    visit = get_site_visit(db, user, visit_id)
    tenant_id = _tenant_id(user)
    team_ids = _team_user_ids(db, user, tenant_id) if _role(user) == MANAGER_ROLE else None
    if not _can_manage(user, visit, team_ids):
        raise HTTPException(status_code=403, detail="You are not allowed to delete this site visit.")
    if visit.status == "arrived":
        raise HTTPException(status_code=400, detail="An in-progress visit cannot be deleted.")
    try:
        db.delete(visit)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def check_in_site_visit(
    db: Session,
    user: Any,
    visit_id: int,
    *,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    accuracy_m: Optional[float] = None,
) -> SiteVisit:
    """Check in with GPS coordinates or an explicitly marked manual fallback."""
    visit = get_site_visit(db, user, visit_id)
    tenant_id = _tenant_id(user)
    team_ids = _team_user_ids(db, user, tenant_id) if _role(user) == MANAGER_ROLE else None
    if not _can_manage(user, visit, team_ids):
        raise HTTPException(status_code=403, detail="You are not allowed to check in this visit.")
    _validate_coordinates(lat, lng)
    _validate_accuracy(accuracy_m)
    if visit.status != "scheduled" or visit.checkin_at is not None:
        raise HTTPException(status_code=400, detail="Only a scheduled visit can be checked in once.")

    visit.status = "arrived"
    visit.checkin_at = datetime.utcnow()
    visit.checkin_method = "gps" if lat is not None else "manual"
    visit.checkin_lat = lat
    visit.checkin_lng = lng
    visit.checkin_accuracy_m = accuracy_m if lat is not None else None

    # Submit the Executive's offsite attendance exception in the same database
    # transaction as the Site Visit check-in.  This preserves the original GPS
    # evidence and prevents a successful visit check-in from being committed
    # without its corresponding pending attendance review.
    create_pending_site_visit_attendance(db, visit=visit, actor=user)

    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def check_out_site_visit(
    db: Session,
    user: Any,
    visit_id: int,
    *,
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    accuracy_m: Optional[float] = None,
    outcome: Optional[str] = None,
    feedback: Optional[str] = None,
    notes: Optional[str] = None,
    next_action: Optional[str] = None,
) -> SiteVisit:
    """Check out independently from check-in; manual fallback stores no GPS."""
    visit = get_site_visit(db, user, visit_id)
    tenant_id = _tenant_id(user)
    team_ids = _team_user_ids(db, user, tenant_id) if _role(user) == MANAGER_ROLE else None
    if not _can_manage(user, visit, team_ids):
        raise HTTPException(status_code=403, detail="You are not allowed to check out this visit.")
    _validate_coordinates(lat, lng)
    _validate_accuracy(accuracy_m)
    if visit.status != "arrived" or visit.checkin_at is None:
        raise HTTPException(status_code=400, detail="Only an arrived visit can be checked out.")
    if visit.checkout_at is not None:
        raise HTTPException(status_code=400, detail="This visit has already been checked out.")

    visit.checkout_at = datetime.utcnow()
    visit.checkout_method = "gps" if lat is not None else "manual"
    visit.checkout_lat = lat
    visit.checkout_lng = lng
    visit.checkout_accuracy_m = accuracy_m if lat is not None else None
    visit.status = "completed"

    # Keep the attendance exception evidence synchronized with the completed
    # Site Visit.  This matters both when the Manager approves after checkout
    # and when an approved summary is recalculated later.
    custom = dict(visit.custom_fields or {}) if isinstance(visit.custom_fields, dict) else {}
    attendance_review = custom.get("attendance_review")
    if isinstance(attendance_review, dict):
        attendance_review = dict(attendance_review)
        attendance_review.update({
            "checkout_at": visit.checkout_at.isoformat(),
            "checkout_method": visit.checkout_method,
            "checkout_lat": float(visit.checkout_lat) if visit.checkout_lat is not None else None,
            "checkout_lng": float(visit.checkout_lng) if visit.checkout_lng is not None else None,
            "checkout_accuracy_m": float(visit.checkout_accuracy_m) if visit.checkout_accuracy_m is not None else None,
        })
        custom["attendance_review"] = attendance_review
        visit.custom_fields = custom
        flag_modified(visit, "custom_fields")

        business_date = attendance_review.get("business_date")
        employee_id = attendance_review.get("employee_id")
        if business_date and employee_id:
            summary = (
                db.query(AttendanceSummary)
                .filter(
                    AttendanceSummary.tenant_id == visit.tenant_id,
                    AttendanceSummary.user_id == int(employee_id),
                    AttendanceSummary.business_date == datetime.fromisoformat(str(business_date)).date(),
                )
                .with_for_update()
                .first()
            )
            if summary is not None:
                details = dict(summary.calculation_details or {}) if isinstance(summary.calculation_details, dict) else {}
                details["attendance_review"] = attendance_review
                summary.calculation_details = details
                summary.last_check_out_at = visit.checkout_at
                summary.calculated_at = datetime.now(timezone.utc)

    if outcome is not None:
        visit.outcome = outcome
    if feedback is not None:
        visit.feedback = feedback
    if notes is not None:
        visit.notes = notes
    if next_action is not None:
        visit.next_action = next_action

    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise


def submit_site_visit_feedback(
    db: Session,
    user: Any,
    visit_id: int,
    *,
    outcome: Optional[str] = None,
    feedback: Optional[str] = None,
    notes: Optional[str] = None,
    next_action: Optional[str] = None,
) -> SiteVisit:
    """Save visit feedback without changing GPS or check-in/out timestamps."""
    visit = get_site_visit(db, user, visit_id)
    tenant_id = _tenant_id(user)
    team_ids = _team_user_ids(db, user, tenant_id) if _role(user) == MANAGER_ROLE else None
    if not _can_manage(user, visit, team_ids):
        raise HTTPException(status_code=403, detail="You are not allowed to update this visit.")
    if visit.checkout_at is None:
        raise HTTPException(status_code=400, detail="Check out before submitting final visit feedback.")
    if outcome is not None:
        visit.outcome = outcome
    if feedback is not None:
        visit.feedback = feedback
    if notes is not None:
        visit.notes = notes
    if next_action is not None:
        visit.next_action = next_action
    try:
        db.commit()
        db.refresh(visit)
        return visit
    except Exception:
        db.rollback()
        raise
