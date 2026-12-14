"""Service helpers for persistent lead activity and assignment tracking.

This module deliberately does not commit transactions. Callers should invoke
these helpers inside the same SQLAlchemy transaction as the lead mutation.
"""

from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.models.lead import Lead
from app.models.lead_activity import LeadActivity, LeadAssignmentHistory


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def record_lead_activity(
    db: Session,
    *,
    lead: Lead,
    event_type: str,
    title: str,
    actor_user_id: Optional[int] = None,
    description: Optional[str] = None,
    assignment_history_id: Optional[int] = None,
    source_type: Optional[str] = None,
    source_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
    occurred_at: Optional[datetime] = None,
) -> LeadActivity:
    """Append one event to the lead's activity timeline."""
    activity = LeadActivity(
        tenant_id=lead.tenant_id,
        lead_id=lead.id,
        assignment_history_id=assignment_history_id,
        actor_user_id=actor_user_id,
        event_type=event_type,
        title=title,
        description=description,
        source_type=source_type,
        source_id=source_id,
        details=details,
        occurred_at=occurred_at or _utc_now(),
    )
    db.add(activity)
    db.flush()
    return activity


def get_active_assignment(
    db: Session,
    *,
    lead_id: int,
    tenant_id: int,
) -> Optional[LeadAssignmentHistory]:
    """Return the current open assignment-history row, if one exists."""
    return (
        db.query(LeadAssignmentHistory)
        .filter(
            LeadAssignmentHistory.lead_id == lead_id,
            LeadAssignmentHistory.tenant_id == tenant_id,
            LeadAssignmentHistory.ended_at.is_(None),
        )
        .order_by(LeadAssignmentHistory.started_at.desc(), LeadAssignmentHistory.id.desc())
        .first()
    )


def record_lead_created(
    db: Session,
    *,
    lead: Lead,
    actor_user_id: Optional[int],
    assigned_by_user_id: Optional[int] = None,
    occurred_at: Optional[datetime] = None,
) -> Optional[LeadAssignmentHistory]:
    """Record creation and, when applicable, the initial assignment."""
    event_time = occurred_at or _utc_now()
    record_lead_activity(
        db,
        lead=lead,
        event_type="created",
        title="Lead created",
        actor_user_id=actor_user_id,
        description="Lead was created.",
        details={"source": lead.source, "status": lead.status},
        occurred_at=event_time,
    )

    if not lead.assigned_to:
        return None

    assignment = LeadAssignmentHistory(
        tenant_id=lead.tenant_id,
        lead_id=lead.id,
        assigned_to_user_id=lead.assigned_to,
        assigned_by_user_id=assigned_by_user_id if assigned_by_user_id is not None else actor_user_id,
        assignment_type="assignment",
        started_at=event_time,
    )
    db.add(assignment)
    db.flush()

    record_lead_activity(
        db,
        lead=lead,
        event_type="assigned",
        title="Lead assigned",
        actor_user_id=actor_user_id,
        description="Initial lead assignment was created.",
        assignment_history_id=assignment.id,
        details={"assigned_to_user_id": lead.assigned_to},
        occurred_at=event_time,
    )
    return assignment


def record_lead_assignment_change(
    db: Session,
    *,
    lead: Lead,
    previous_assigned_to_user_id: Optional[int],
    new_assigned_to_user_id: Optional[int],
    actor_user_id: Optional[int],
    occurred_at: Optional[datetime] = None,
) -> Optional[LeadAssignmentHistory]:
    """Close the previous assignment and append a new assignment event.

    Existing response timestamps and durations are never overwritten. An
    unassignment closes the current assignment but does not create a new one.
    """
    if previous_assigned_to_user_id == new_assigned_to_user_id:
        return get_active_assignment(
            db, lead_id=lead.id, tenant_id=lead.tenant_id
        )

    event_time = occurred_at or _utc_now()
    previous = get_active_assignment(
        db, lead_id=lead.id, tenant_id=lead.tenant_id
    )

    if previous is not None:
        previous.ended_at = event_time
        # Keep the historical assignee even if the current Lead row changed.
        if previous.assigned_to_user_id is None:
            previous.assigned_to_user_id = previous_assigned_to_user_id

    if new_assigned_to_user_id is None:
        record_lead_activity(
            db,
            lead=lead,
            event_type="unassigned",
            title="Lead unassigned",
            actor_user_id=actor_user_id,
            description="Lead was removed from its previous assignee.",
            assignment_history_id=previous.id if previous else None,
            details={"previous_assigned_to_user_id": previous_assigned_to_user_id},
            occurred_at=event_time,
        )
        db.flush()
        return None

    assignment_type = "reassignment" if previous_assigned_to_user_id else "assignment"
    assignment = LeadAssignmentHistory(
        tenant_id=lead.tenant_id,
        lead_id=lead.id,
        assigned_to_user_id=new_assigned_to_user_id,
        assigned_by_user_id=actor_user_id,
        previous_assigned_to_user_id=previous_assigned_to_user_id,
        assignment_type=assignment_type,
        started_at=event_time,
    )
    db.add(assignment)
    db.flush()

    record_lead_activity(
        db,
        lead=lead,
        event_type="reassigned" if assignment_type == "reassignment" else "assigned",
        title="Lead reassigned" if assignment_type == "reassignment" else "Lead assigned",
        actor_user_id=actor_user_id,
        description="Lead assignment changed.",
        assignment_history_id=assignment.id,
        details={
            "previous_assigned_to_user_id": previous_assigned_to_user_id,
            "assigned_to_user_id": new_assigned_to_user_id,
        },
        occurred_at=event_time,
    )
    return assignment
