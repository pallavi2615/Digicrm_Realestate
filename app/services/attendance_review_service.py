"""System-generated daily attendance review lifecycle and notifications.

This service is intentionally separate from employee-initiated attendance
correction requests. It does not commit or roll back; API/service callers own
transaction boundaries.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_review import AttendanceReview
from app.models.attendance_summary import AttendanceSummary
from app.models.notification import Notification
from app.models.user import User

logger = logging.getLogger(__name__)

REVIEW_NOTIFICATION_TYPE = "attendance_review_required"
REVIEW_ENTITY_TYPE = "attendance_review"
REVIEW_ACTION_URL = "/attendance/reviews"
VALID_REVIEW_STATUSES = {"pending", "approved", "rejected"}


def _utc_now(value: Optional[datetime] = None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _actor_tenant_id(actor: User) -> int:
    if not getattr(actor, "tenant_id", None):
        raise PermissionError("A tenant-scoped user is required.")
    return int(actor.tenant_id)


def _active_tenant_admins(db: Session, tenant_id: int) -> list[User]:
    """Return active tenant Admins; platform Super Admins are excluded."""
    return (
        db.query(User)
        .filter(
            User.tenant_id == tenant_id,
            User.status == "active",
            User.role == ADMIN_ROLE,
        )
        .order_by(User.id.asc())
        .all()
    )


def _review_recipients(
    db: Session,
    *,
    tenant_id: int,
    assigned_manager_id: Optional[int],
) -> list[User]:
    recipients: dict[int, User] = {}
    if assigned_manager_id is not None:
        manager = (
            db.query(User)
            .filter(
                User.id == assigned_manager_id,
                User.tenant_id == tenant_id,
                User.status == "active",
                User.role == MANAGER_ROLE,
            )
            .first()
        )
        if manager is not None:
            recipients[manager.id] = manager
    for admin in _active_tenant_admins(db, tenant_id):
        recipients[admin.id] = admin
    return [recipients[user_id] for user_id in sorted(recipients)]


def ensure_attendance_review(
    db: Session,
    summary: AttendanceSummary,
    *,
    now: Optional[datetime] = None,
) -> Optional[AttendanceReview]:
    """Create one review for a pending summary explicitly requiring review.

    Ordinary open check-ins are ignored. Site-visit attendance exceptions keep
    their existing dedicated approval workflow and are not duplicated here.
    Decided reviews are immutable and are never reopened by this helper.
    """
    if not summary.id:
        db.flush()
    if summary.status != "pending" or not summary.review_required:
        return None

    reason = (summary.review_reason or "Attendance requires review.").strip()
    if "site_visit_attendance_" in reason:
        return None

    employee = (
        db.query(User)
        .filter(User.id == summary.user_id, User.tenant_id == summary.tenant_id)
        .first()
    )
    if employee is None:
        logger.warning(
            "Cannot create attendance review: employee %s not found in tenant %s",
            summary.user_id,
            summary.tenant_id,
        )
        return None

    review = (
        db.query(AttendanceReview)
        .filter(
            AttendanceReview.tenant_id == summary.tenant_id,
            AttendanceReview.attendance_summary_id == summary.id,
        )
        .with_for_update()
        .first()
    )
    if review is not None and review.status in {"approved", "rejected"}:
        return review

    if review is None:
        review = AttendanceReview(
            tenant_id=summary.tenant_id,
            attendance_summary_id=summary.id,
            user_id=summary.user_id,
            business_date=summary.business_date,
            assigned_manager_id=employee.manager_id,
            status="pending",
            review_reason=reason,
        )
        db.add(review)
        db.flush()
    else:
        review.review_reason = reason
        if review.assigned_manager_id is None:
            review.assigned_manager_id = employee.manager_id

    if review.notifications_created_at is None:
        recipients = _review_recipients(
            db,
            tenant_id=summary.tenant_id,
            assigned_manager_id=review.assigned_manager_id,
        )
        employee_name = employee.full_name or employee.email
        date_label = summary.business_date.strftime("%d %b %Y")
        for recipient in recipients:
            db.add(
                Notification(
                    user_id=recipient.id,
                    tenant_id=summary.tenant_id,
                    type=REVIEW_NOTIFICATION_TYPE,
                    title="Attendance requires review",
                    message=(
                        f"{employee_name}'s attendance for {date_label} is pending review. "
                        f"Reason: {reason[:300]}"
                    ),
                    entity_type=REVIEW_ENTITY_TYPE,
                    entity_id=review.id,
                    action_url=REVIEW_ACTION_URL,
                    extra_data={
                        "attendance_review_id": review.id,
                        "attendance_summary_id": summary.id,
                        "employee_id": summary.user_id,
                        "business_date": summary.business_date.isoformat(),
                    },
                )
            )
        review.notifications_created_at = _utc_now(now)
    db.flush()
    return review


def ensure_reviews_for_pending_summaries(
    db: Session,
    summaries: Iterable[AttendanceSummary],
    *,
    now: Optional[datetime] = None,
) -> list[AttendanceReview]:
    """Batch helper for callers recalculating multiple daily summaries."""
    reviews: list[AttendanceReview] = []
    for summary in summaries:
        review = ensure_attendance_review(db, summary, now=now)
        if review is not None:
            reviews.append(review)
    return reviews


def list_attendance_reviews(
    db: Session,
    actor: User,
    *,
    status: Optional[str] = "pending",
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    skip: int = 0,
    limit: int = 100,
) -> list[AttendanceReview]:
    """List attendance reviews with role-specific visibility.

    Admin sees all reviews in the tenant; Manager sees assigned employees;
    Executive sees only their own reviews. Executive access is read-only;
    decisions remain restricted by decide_attendance_review().
    """
    tenant_id = _actor_tenant_id(actor)
    query = db.query(AttendanceReview).filter(AttendanceReview.tenant_id == tenant_id)

    if actor.role == MANAGER_ROLE:
        query = query.filter(AttendanceReview.assigned_manager_id == actor.id)
    elif actor.role == EXECUTIVE_ROLE:
        query = query.filter(AttendanceReview.user_id == actor.id)
    elif actor.role != ADMIN_ROLE:
        raise PermissionError("Only tenant Admins, Managers, and Executives can view attendance reviews.")

    if status is not None:
        normalized_status = status.strip().lower()
        if normalized_status not in VALID_REVIEW_STATUSES:
            raise ValueError("Invalid attendance review status.")
        query = query.filter(AttendanceReview.status == normalized_status)
    if start_date is not None:
        query = query.filter(AttendanceReview.business_date >= start_date)
    if end_date is not None:
        query = query.filter(AttendanceReview.business_date <= end_date)

    safe_skip = max(0, int(skip))
    safe_limit = min(max(1, int(limit)), 200)
    return (
        query.order_by(
            AttendanceReview.business_date.desc(),
            AttendanceReview.created_at.desc(),
            AttendanceReview.id.desc(),
        )
        .offset(safe_skip)
        .limit(safe_limit)
        .all()
    )


def decide_attendance_review(
    db: Session,
    actor: User,
    review_id: int,
    *,
    decision: str,
    reason: str,
    now: Optional[datetime] = None,
) -> AttendanceReview:
    """Approve/reject a system-generated review with a mandatory audit reason.

    Approval classifies only as Present or Half Day using the thresholds stored
    in the summary calculation snapshot. Below-threshold or incomplete punches
    remain Pending; this workflow never marks an employee Absent.
    """
    tenant_id = _actor_tenant_id(actor)
    if actor.role not in {ADMIN_ROLE, MANAGER_ROLE}:
        raise PermissionError("Only tenant Admins and Managers can decide attendance reviews.")

    normalized_decision = (decision or "").strip().lower()
    if normalized_decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be 'approved' or 'rejected'.")
    decision_reason = (reason or "").strip()
    if not decision_reason:
        raise ValueError("A decision reason is required.")

    review = (
        db.query(AttendanceReview)
        .filter(
            AttendanceReview.id == int(review_id),
            AttendanceReview.tenant_id == tenant_id,
        )
        .with_for_update()
        .first()
    )
    if review is None:
        raise LookupError("Attendance review not found.")
    if actor.role == MANAGER_ROLE and review.assigned_manager_id != actor.id:
        raise PermissionError("Managers can review only employees assigned to them.")
    if review.status != "pending":
        raise ValueError("This attendance review has already been decided.")

    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.id == review.attendance_summary_id,
            AttendanceSummary.tenant_id == tenant_id,
            AttendanceSummary.user_id == review.user_id,
        )
        .with_for_update()
        .first()
    )
    if summary is None:
        raise LookupError("The attendance summary linked to this review no longer exists.")

    old_values = {
        "review_status": review.status,
        "attendance_status": summary.status,
        "review_required": bool(summary.review_required),
    }

    if normalized_decision == "approved":
        details = summary.calculation_details or {}
        classification = details.get("classification") or {}
        full_threshold = classification.get("full_day_threshold_minutes")
        half_threshold = classification.get("half_day_threshold_minutes")
        try:
            full_threshold = int(full_threshold or 0)
            half_threshold = int(half_threshold or 0)
        except (TypeError, ValueError):
            raise ValueError("Attendance thresholds are invalid; this review cannot be approved.")

        if summary.missing_check_out or summary.last_check_out_at is None:
            raise ValueError("A completed check-out is required before approving attendance.")
        if full_threshold <= 0:
            raise ValueError("The full-day threshold is not configured for this attendance summary.")

        worked_minutes = int(summary.worked_minutes or 0)
        if worked_minutes >= full_threshold:
            summary.status = "present"
            summary.is_half_day = False
        elif half_threshold > 0 and worked_minutes >= half_threshold:
            summary.status = "half_day"
            summary.is_half_day = True
        else:
            raise ValueError(
                "Worked time is below the configured half-day threshold. "
                "Attendance must remain Pending for further review."
            )
        summary.review_required = False
        summary.review_reason = None

    review.status = normalized_decision
    review.reviewed_by_user_id = actor.id
    review.reviewed_by_role = actor.role
    review.reviewed_at = _utc_now(now)
    review.decision_reason = decision_reason

    db.add(
        AttendanceAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action=f"attendance_review_{normalized_decision}",
            entity_type="attendance_review",
            entity_id=str(review.id),
            description=(
                f"Attendance review {normalized_decision} for user {review.user_id} "
                f"on {review.business_date.isoformat()}."
            ),
            old_values=old_values,
            new_values={
                "review_status": review.status,
                "attendance_status": summary.status,
                "review_required": bool(summary.review_required),
            },
            reason=decision_reason,
        )
    )
    db.flush()
    return review


def _review_classification(summary: AttendanceSummary) -> Optional[str]:
    """Return a safe status when a completed summary meets saved shift thresholds."""
    if summary.missing_check_out or summary.last_check_out_at is None:
        return None
    details = summary.calculation_details or {}
    classification = details.get("classification") or {}
    try:
        full_threshold = int(classification.get("full_day_threshold_minutes") or 0)
        half_threshold = int(classification.get("half_day_threshold_minutes") or 0)
        worked_minutes = int(summary.worked_minutes or 0)
    except (TypeError, ValueError):
        return None

    if full_threshold <= 0:
        return None
    if worked_minutes >= full_threshold:
        return "present"
    if half_threshold > 0 and worked_minutes >= half_threshold:
        return "half_day"
    return None


def process_overdue_attendance_reviews(
    db: Session,
    *,
    now: Optional[datetime] = None,
    deadline_hours: int = 24,
    batch_size: int = 250,
) -> dict[str, int]:
    """Process system reviews past the 24-hour SLA.

    Eligible, fully checked-out summaries are system-resolved from the saved
    shift thresholds. Cases that cannot be safely classified remain Pending
    and are escalated to active tenant Admins. This function never marks
    attendance Absent and never changes a review already decided by a person.

    The caller owns commit/rollback. Safe to run repeatedly from a scheduler.
    """
    if deadline_hours < 1:
        raise ValueError("deadline_hours must be at least 1.")

    current_time = _utc_now(now)
    deadline = current_time.replace(microsecond=0)  # stable timestamp for logs
    from datetime import timedelta
    overdue_before = deadline - timedelta(hours=deadline_hours)

    reviews = (
        db.query(AttendanceReview)
        .filter(
            AttendanceReview.status == "pending",
            AttendanceReview.created_at <= overdue_before,
        )
        .order_by(AttendanceReview.created_at.asc(), AttendanceReview.id.asc())
        .with_for_update(skip_locked=True)
        .limit(min(max(int(batch_size), 1), 1000))
        .all()
    )

    auto_resolved = 0
    escalated = 0
    skipped = 0

    for review in reviews:
        summary = (
            db.query(AttendanceSummary)
            .filter(
                AttendanceSummary.id == review.attendance_summary_id,
                AttendanceSummary.tenant_id == review.tenant_id,
                AttendanceSummary.user_id == review.user_id,
            )
            .with_for_update()
            .first()
        )
        if summary is None:
            skipped += 1
            continue

        # A human may have finalized the summary through another supported
        # workflow. Do not overwrite it or a review decision.
        if review.status != "pending":
            skipped += 1
            continue

        classification = _review_classification(summary)
        if classification is not None:
            old_status = summary.status
            summary.status = classification
            summary.is_half_day = classification == "half_day"
            summary.review_required = False
            summary.review_reason = None

            review.status = "approved"
            review.reviewed_by_user_id = None
            review.reviewed_by_role = "system"
            review.reviewed_at = current_time
            review.decision_reason = (
                f"Automatically resolved after {deadline_hours} hours: "
                "completed check-out met the configured attendance threshold."
            )

            db.add(
                AttendanceAuditLog(
                    tenant_id=review.tenant_id,
                    actor_user_id=None,
                    actor_role="system",
                    action="attendance_review_auto_resolved",
                    entity_type=REVIEW_ENTITY_TYPE,
                    entity_id=str(review.id),
                    description=(
                        f"System resolved attendance for user {review.user_id} "
                        f"on {review.business_date.isoformat()} as {classification}."
                    ),
                    old_values={"review_status": "pending", "attendance_status": old_status},
                    new_values={"review_status": "approved", "attendance_status": classification},
                    reason=review.decision_reason,
                )
            )
            auto_resolved += 1
            continue

        admins = _active_tenant_admins(db, review.tenant_id)
        if not admins:
            skipped += 1
            continue

        for admin in admins:
            already_notified = (
                db.query(Notification.id)
                .filter(
                    Notification.user_id == admin.id,
                    Notification.tenant_id == review.tenant_id,
                    Notification.type == "attendance_review_escalated",
                    Notification.entity_type == REVIEW_ENTITY_TYPE,
                    Notification.entity_id == review.id,
                )
                .first()
            )
            if already_notified:
                continue

            employee = (
                db.query(User)
                .filter(User.id == review.user_id, User.tenant_id == review.tenant_id)
                .first()
            )
            employee_name = (
                (employee.full_name or employee.email)
                if employee is not None
                else f"Employee #{review.user_id}"
            )
            db.add(
                Notification(
                    user_id=admin.id,
                    tenant_id=review.tenant_id,
                    type="attendance_review_escalated",
                    title="Attendance review overdue",
                    message=(
                        f"{employee_name}'s attendance review for "
                        f"{review.business_date.strftime('%d %b %Y')} has exceeded "
                        f"the {deadline_hours}-hour review window and needs Admin attention. "
                        "It remains Pending because the saved attendance evidence "
                        "does not support automatic classification."
                    ),
                    entity_type=REVIEW_ENTITY_TYPE,
                    entity_id=review.id,
                    action_url=REVIEW_ACTION_URL,
                    extra_data={
                        "attendance_review_id": review.id,
                        "employee_id": review.user_id,
                        "business_date": review.business_date.isoformat(),
                        "escalated_after_hours": deadline_hours,
                    },
                )
            )
        escalated += 1

    db.flush()
    return {
        "processed": len(reviews),
        "auto_resolved": auto_resolved,
        "escalated": escalated,
        "skipped": skipped,
    }
