"""Attendance exception workflow for offsite Site Visit check-ins.

Site Visit GPS evidence remains on the existing ``site_visits`` row.  The
workflow state is stored in ``SiteVisit.custom_fields`` and the daily result in
``AttendanceSummary``; no new table or database migration is required.

Transaction ownership: these helpers flush changes but do not commit.  The
calling Site Visit / Attendance route owns the transaction.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_punch import AttendancePunchEvent
from app.models.attendance_summary import AttendanceSummary
from app.models.site_visit import SiteVisit
from app.models.tenant import Tenant
from app.models.user import User


REVIEW_KEY = "attendance_review"


def _role(user: Any) -> str:
    return str(getattr(user, "role", "") or "").strip().lower()


def _tenant_local_business_date(db: Session, tenant_id: int, value: datetime):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Tenant was not found.")
    try:
        tz = ZoneInfo(tenant.timezone or "UTC")
    except ZoneInfoNotFoundError:
        raise HTTPException(status_code=500, detail="Tenant timezone is invalid.")
    if value.tzinfo is None:
        # Site Visit timestamps in the existing service are stored as UTC-naive.
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(tz).date()


def _review_data(visit: SiteVisit) -> Dict[str, Any]:
    custom = visit.custom_fields if isinstance(visit.custom_fields, dict) else {}
    review = custom.get(REVIEW_KEY)
    return dict(review) if isinstance(review, dict) else {}


def create_pending_site_visit_attendance(
    db: Session,
    *,
    visit: SiteVisit,
    actor: Any,
) -> Optional[AttendanceSummary]:
    """Create a pending attendance exception for an Executive's own visit.

    Called during Site Visit check-in, before the Site Visit transaction commits.
    A normal attendance punch already recorded for the same day takes precedence
    and is not overwritten by the offsite exception.

    Attendance is an optional tenant module. Site Visits must remain usable when
    Attendance is disabled, so this integration quietly skips exception creation
    unless the tenant has explicitly activated Attendance.
    """
    tenant = db.query(Tenant).filter(Tenant.id == visit.tenant_id).first()
    enabled_modules = tenant.enabled_modules if tenant is not None else []
    if not isinstance(enabled_modules, list) or "attendance" not in enabled_modules:
        return None

    if _role(actor) != EXECUTIVE_ROLE:
        return None
    actor_id = getattr(actor, "id", None)
    if actor_id is None or visit.assigned_to_id != int(actor_id):
        return None
    if visit.checkin_at is None:
        return None

    business_date = _tenant_local_business_date(db, visit.tenant_id, visit.checkin_at)
    existing_review = _review_data(visit)
    if existing_review.get("status") in {"pending", "approved", "rejected"}:
        return None

    punches = (
        db.query(AttendancePunchEvent.id)
        .filter(
            AttendancePunchEvent.tenant_id == visit.tenant_id,
            AttendancePunchEvent.user_id == int(actor_id),
            AttendancePunchEvent.business_date == business_date,
        )
        .first()
    )
    if punches:
        return None

    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == visit.tenant_id,
            AttendanceSummary.user_id == int(actor_id),
            AttendanceSummary.business_date == business_date,
        )
        .with_for_update()
        .first()
    )
    if summary is None:
        summary = AttendanceSummary(
            tenant_id=visit.tenant_id,
            user_id=int(actor_id),
            business_date=business_date,
        )
        db.add(summary)

    now = datetime.now(timezone.utc)
    details = dict(summary.calculation_details or {}) if isinstance(summary.calculation_details, dict) else {}
    details[REVIEW_KEY] = {
        "status": "pending",
        "source": "site_visit",
        "site_visit_id": visit.id,
        "employee_id": int(actor_id),
        "business_date": business_date.isoformat(),
        "checkin_at": visit.checkin_at.isoformat(),
        "checkin_method": visit.checkin_method,
        "checkin_lat": float(visit.checkin_lat) if visit.checkin_lat is not None else None,
        "checkin_lng": float(visit.checkin_lng) if visit.checkin_lng is not None else None,
        "checkin_accuracy_m": float(visit.checkin_accuracy_m) if visit.checkin_accuracy_m is not None else None,
        "reviewed_by": None,
        "reviewed_at": None,
        "review_reason": None,
    }
    summary.status = "pending"
    summary.review_required = True
    summary.review_reason = "site_visit_attendance_pending_manager_approval"
    summary.calculation_details = details
    summary.calculated_at = now

    custom = dict(visit.custom_fields or {}) if isinstance(visit.custom_fields, dict) else {}
    custom[REVIEW_KEY] = details[REVIEW_KEY]
    visit.custom_fields = custom
    flag_modified(visit, "custom_fields")

    db.add(AttendanceAuditLog(
        tenant_id=visit.tenant_id,
        actor_user_id=int(actor_id),
        actor_role=_role(actor),
        action="site_visit_attendance_submitted_for_review",
        entity_type="site_visit",
        entity_id=str(visit.id),
        description="Offsite Site Visit check-in submitted for attendance approval.",
        new_values={"business_date": business_date.isoformat(), "review_status": "pending"},
    ))
    db.flush()
    return summary


def review_site_visit_attendance(
    db: Session,
    *,
    visit_id: int,
    reviewer: Any,
    decision: str,
    reason: Optional[str] = None,
) -> AttendanceSummary:
    """Approve/reject a pending Site Visit attendance exception.

    Tenant Admin can review any tenant employee. A Manager can review only a
    directly assigned report, matching the current user manager hierarchy.
    """
    decision = str(decision or "").strip().lower()
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Decision must be approved or rejected.")

    role = _role(reviewer)
    tenant_id = getattr(reviewer, "tenant_id", None)
    reviewer_id = getattr(reviewer, "id", None)
    if tenant_id is None or reviewer_id is None:
        raise HTTPException(status_code=400, detail="A tenant user is required.")
    if role not in {ADMIN_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Only a Manager or Admin can review Site Visit attendance.")

    visit = (
        db.query(SiteVisit)
        .filter(SiteVisit.id == visit_id, SiteVisit.tenant_id == int(tenant_id))
        .with_for_update()
        .first()
    )
    if visit is None:
        raise HTTPException(status_code=404, detail="Site Visit not found.")
    if visit.assigned_to_id is None:
        raise HTTPException(status_code=409, detail="This Site Visit has no assigned employee.")

    employee = (
        db.query(User)
        .filter(User.id == visit.assigned_to_id, User.tenant_id == int(tenant_id))
        .first()
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Assigned employee was not found.")

    if role == MANAGER_ROLE and employee.manager_id != int(reviewer_id):
        raise HTTPException(status_code=403, detail="You can review only your directly assigned employees.")
    if role == SUPER_ADMIN_ROLE:
        # Super Admin manages the platform, not tenant employee attendance.
        raise HTTPException(status_code=403, detail="Tenant attendance reviews must be handled by the tenant Manager or Admin.")

    review = _review_data(visit)
    if review.get("status") != "pending":
        raise HTTPException(status_code=409, detail="This Site Visit has no pending attendance review.")
    if visit.checkin_at is None:
        raise HTTPException(status_code=409, detail="The Site Visit has no recorded check-in.")

    business_date = _tenant_local_business_date(db, int(tenant_id), visit.checkin_at)
    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == int(tenant_id),
            AttendanceSummary.user_id == employee.id,
            AttendanceSummary.business_date == business_date,
        )
        .with_for_update()
        .first()
    )
    if summary is None:
        raise HTTPException(status_code=409, detail="The pending attendance summary could not be found.")

    now = datetime.now(timezone.utc)
    review.update({
        "status": decision,
        "reviewed_by": int(reviewer_id),
        "reviewed_at": now.isoformat(),
        "review_reason": (reason or "").strip() or None,
    })
    custom = dict(visit.custom_fields or {}) if isinstance(visit.custom_fields, dict) else {}
    custom[REVIEW_KEY] = review
    visit.custom_fields = custom
    flag_modified(visit, "custom_fields")

    details = dict(summary.calculation_details or {}) if isinstance(summary.calculation_details, dict) else {}
    details[REVIEW_KEY] = review
    summary.calculation_details = details
    summary.calculated_at = now
    summary.review_required = decision != "approved"
    summary.review_reason = None if decision == "approved" else (
        (reason or "Site Visit attendance was rejected by the reviewer.")[:500]
    )
    if decision == "approved":
        summary.status = "present"
        summary.is_half_day = False
        summary.missing_check_out = False
        summary.first_check_in_at = visit.checkin_at
        summary.last_check_out_at = visit.checkout_at
        # This is an approved offsite exception, not a shift-duration calculation.
        summary.worked_minutes = 0
        summary.scheduled_working_minutes = 0
        summary.late_minutes = 0
        summary.overtime_minutes = 0
        summary.is_late = False
    else:
        summary.status = "pending"

    db.add(AttendanceAuditLog(
        tenant_id=int(tenant_id),
        actor_user_id=int(reviewer_id),
        actor_role=role,
        action=f"site_visit_attendance_{decision}",
        entity_type="site_visit",
        entity_id=str(visit.id),
        description=f"Site Visit attendance {decision} by reviewer.",
        old_values={"review_status": "pending"},
        new_values={"review_status": decision, "business_date": business_date.isoformat()},
        reason=(reason or "").strip() or None,
    ))
    db.flush()
    return summary
