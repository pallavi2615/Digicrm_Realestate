"""Shared Site Visits API with Manager/Admin attendance review endpoints."""

from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.core.deps import get_current_user, require_enabled_module
from app.db.database import get_db
from app.models.site_visit import SiteVisit
from app.models.user import User
from app.services import site_visit_service as service
from app.services.site_visit_attendance_service import review_site_visit_attendance

router = APIRouter(prefix="/site-visits", tags=["Site Visits"])


class SiteVisitCreate(BaseModel):
    industry_key: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    company_id: Optional[int] = None
    assigned_to_id: Optional[int] = None
    title: Optional[str] = Field(default=None, max_length=200)
    purpose: Optional[str] = Field(default=None, max_length=100)
    scheduled_at: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(default=None, gt=0)
    location_name: Optional[str] = Field(default=None, max_length=255)
    location_address: Optional[str] = None
    meeting_point: Optional[str] = Field(default=None, max_length=500)
    outcome: Optional[str] = Field(default=None, max_length=50)
    feedback: Optional[str] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None
    custom_fields: Dict[str, Any] = Field(default_factory=dict)


class SiteVisitUpdate(BaseModel):
    industry_key: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    company_id: Optional[int] = None
    assigned_to_id: Optional[int] = None
    title: Optional[str] = Field(default=None, max_length=200)
    purpose: Optional[str] = Field(default=None, max_length=100)
    scheduled_at: Optional[datetime] = None
    duration_minutes: Optional[int] = Field(default=None, gt=0)
    location_name: Optional[str] = Field(default=None, max_length=255)
    location_address: Optional[str] = None
    meeting_point: Optional[str] = Field(default=None, max_length=500)
    outcome: Optional[str] = Field(default=None, max_length=50)
    feedback: Optional[str] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None
    custom_fields: Optional[Dict[str, Any]] = None
    status: Optional[str] = None


class SiteVisitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    uuid: Any
    tenant_id: int
    industry_key: Optional[str] = None
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    company_id: Optional[int] = None
    assigned_to_id: Optional[int] = None
    created_by_id: Optional[int] = None
    title: Optional[str] = None
    purpose: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    duration_minutes: Optional[int] = None
    status: str
    location_name: Optional[str] = None
    location_address: Optional[str] = None
    meeting_point: Optional[str] = None
    checkin_at: Optional[datetime] = None
    checkin_method: Optional[str] = None
    checkin_lat: Optional[float] = None
    checkin_lng: Optional[float] = None
    checkin_accuracy_m: Optional[float] = None
    checkout_at: Optional[datetime] = None
    checkout_method: Optional[str] = None
    checkout_lat: Optional[float] = None
    checkout_lng: Optional[float] = None
    checkout_accuracy_m: Optional[float] = None
    outcome: Optional[str] = None
    feedback: Optional[str] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None
    custom_fields: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class SiteVisitListOut(BaseModel):
    items: List[SiteVisitOut]
    meta: Dict[str, int]


class SiteVisitFeedback(BaseModel):
    outcome: Optional[str] = Field(default=None, max_length=50)
    feedback: Optional[str] = None
    notes: Optional[str] = None
    next_action: Optional[str] = None


class SiteVisitAttendanceReviewRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    reason: Optional[str] = Field(default=None, max_length=500)


def _serialize_visit(visit):
    return visit


@router.get("", response_model=SiteVisitListOut)
def list_site_visits(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    industry_key: Optional[str] = None,
    assigned_to_id: Optional[int] = None,
    lead_id: Optional[int] = None,
    contact_id: Optional[int] = None,
    company_id: Optional[int] = None,
    scheduled_from: Optional[datetime] = None,
    scheduled_to: Optional[datetime] = None,
    search: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return service.list_site_visits(
        db, user,
        status_filter=status_filter,
        industry_key=industry_key,
        assigned_to_id=assigned_to_id,
        lead_id=lead_id,
        contact_id=contact_id,
        company_id=company_id,
        scheduled_from=scheduled_from,
        scheduled_to=scheduled_to,
        search=search,
        page=page,
        page_size=page_size,
    )


@router.get("/attendance-reviews")
def list_site_visit_attendance_reviews(
    review_status: str = Query(default="pending", pattern="^(pending|approved|rejected|all)$"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _attendance_module: User = Depends(require_enabled_module("attendance")),
):
    """List Site Visit attendance decisions visible to this tenant reviewer."""
    role = str(user.role or "").strip().lower()
    if role == SUPER_ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Super Admin cannot review tenant employee attendance.")
    if role not in {ADMIN_ROLE, MANAGER_ROLE}:
        raise HTTPException(status_code=403, detail="Only a tenant Manager or Admin can view attendance reviews.")

    visits = (
        db.query(SiteVisit)
        .filter(SiteVisit.tenant_id == user.tenant_id)
        .order_by(SiteVisit.checkin_at.desc(), SiteVisit.id.desc())
        .all()
    )
    employee_ids = {v.assigned_to_id for v in visits if v.assigned_to_id is not None}
    employees = {}
    if employee_ids:
        employees = {
            employee.id: employee
            for employee in db.query(User).filter(
                User.tenant_id == user.tenant_id,
                User.id.in_(employee_ids),
            ).all()
        }

    items = []
    for visit in visits:
        custom = visit.custom_fields if isinstance(visit.custom_fields, dict) else {}
        review = custom.get("attendance_review")
        if not isinstance(review, dict):
            continue
        current_status = str(review.get("status") or "").lower()
        if review_status != "all" and current_status != review_status:
            continue
        employee = employees.get(visit.assigned_to_id)
        if employee is None:
            continue
        if role == MANAGER_ROLE and employee.manager_id != user.id:
            continue
        items.append({
            "site_visit_id": visit.id,
            "site_visit_title": visit.title,
            "employee_id": employee.id,
            "employee_name": employee.full_name,
            "employee_email": employee.email,
            "business_date": review.get("business_date"),
            "review_status": current_status,
            "checkin_at": visit.checkin_at,
            "checkout_at": visit.checkout_at,
            "location_name": visit.location_name,
            "location_address": visit.location_address,
            "checkin_lat": float(visit.checkin_lat) if visit.checkin_lat is not None else None,
            "checkin_lng": float(visit.checkin_lng) if visit.checkin_lng is not None else None,
            "checkin_accuracy_m": float(visit.checkin_accuracy_m) if visit.checkin_accuracy_m is not None else None,
            "checkout_lat": float(visit.checkout_lat) if visit.checkout_lat is not None else None,
            "checkout_lng": float(visit.checkout_lng) if visit.checkout_lng is not None else None,
            "checkout_accuracy_m": float(visit.checkout_accuracy_m) if visit.checkout_accuracy_m is not None else None,
            "reviewed_by": review.get("reviewed_by"),
            "reviewed_at": review.get("reviewed_at"),
            "review_reason": review.get("review_reason"),
        })

    return {"items": items, "total": len(items)}


@router.post("/{visit_id}/attendance-review")
def decide_site_visit_attendance_review(
    visit_id: int,
    payload: SiteVisitAttendanceReviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _attendance_module: User = Depends(require_enabled_module("attendance")),
):
    summary = review_site_visit_attendance(
        db,
        visit_id=visit_id,
        reviewer=user,
        decision=payload.decision,
        reason=payload.reason,
    )
    db.commit()
    db.refresh(summary)
    return {
        "message": f"Site Visit attendance {payload.decision} successfully.",
        "site_visit_id": visit_id,
        "attendance": {
            "id": summary.id,
            "user_id": summary.user_id,
            "business_date": summary.business_date,
            "status": summary.status,
            "review_required": summary.review_required,
            "review_reason": summary.review_reason,
            "worked_minutes": summary.worked_minutes,
            "calculated_at": summary.calculated_at,
        },
    }


@router.post("", response_model=SiteVisitOut, status_code=status.HTTP_201_CREATED)
def create_site_visit(
    payload: SiteVisitCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_visit(service.create_site_visit(db, user, payload))


@router.get("/{visit_id}", response_model=SiteVisitOut)
def get_site_visit(
    visit_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_visit(service.get_site_visit(db, user, visit_id))


@router.put("/{visit_id}", response_model=SiteVisitOut)
def update_site_visit(
    visit_id: int,
    payload: SiteVisitUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_visit(service.update_site_visit(db, user, visit_id, payload))


@router.delete("/{visit_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_site_visit(
    visit_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    service.delete_site_visit(db, user, visit_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{visit_id}/check-in", response_model=SiteVisitOut)
def check_in_site_visit(
    visit_id: int,
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lng: Optional[float] = Query(default=None, ge=-180, le=180),
    accuracy_m: Optional[float] = Query(default=None, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_visit(
        service.check_in_site_visit(
            db, user, visit_id, lat=lat, lng=lng, accuracy_m=accuracy_m
        )
    )


@router.post("/{visit_id}/check-out", response_model=SiteVisitOut)
def check_out_site_visit(
    visit_id: int,
    lat: Optional[float] = Query(default=None, ge=-90, le=90),
    lng: Optional[float] = Query(default=None, ge=-180, le=180),
    accuracy_m: Optional[float] = Query(default=None, ge=0),
    payload: Optional[SiteVisitFeedback] = Body(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    feedback = payload or SiteVisitFeedback()
    return _serialize_visit(
        service.check_out_site_visit(
            db, user, visit_id,
            lat=lat,
            lng=lng,
            accuracy_m=accuracy_m,
            outcome=feedback.outcome,
            feedback=feedback.feedback,
            notes=feedback.notes,
            next_action=feedback.next_action,
        )
    )


@router.patch("/{visit_id}/feedback", response_model=SiteVisitOut)
def submit_site_visit_feedback(
    visit_id: int,
    payload: SiteVisitFeedback,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _serialize_visit(
        service.submit_site_visit_feedback(
            db, user, visit_id, **payload.model_dump(exclude_unset=True)
        )
    )
