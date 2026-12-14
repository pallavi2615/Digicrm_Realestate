"""Persistent lead activity and assignment-response history.

LeadActivity is the append-only timeline ledger for a lead.
LeadAssignmentHistory stores one independent response timer per assignment.

These models intentionally do not replace CommunicationActivity: communication
provider events remain in that table and can be referenced from LeadActivity.
"""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.sql import func

from app.db.database import Base


class LeadActivity(Base):
    __tablename__ = "lead_activities"

    __table_args__ = (
        Index("ix_lead_activities_tenant_lead_time", "tenant_id", "lead_id", "occurred_at"),
        Index("ix_lead_activities_tenant_type_time", "tenant_id", "event_type", "occurred_at"),
        Index("ix_lead_activities_assignment", "assignment_history_id"),
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Optional link to the assignment active when this event occurred.
    assignment_history_id = Column(
        Integer,
        ForeignKey("lead_assignment_history.id", ondelete="SET NULL"),
        nullable=True,
    )

    # User who performed the event; NULL is allowed for system-generated events.
    actor_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Stable machine-readable key, e.g. created, assigned, reassigned,
    # first_response, whatsapp_attempt, email_attempt, status_changed, escalation.
    event_type = Column(String(60), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)

    # Optional links to source records, such as communication_activities.id.
    source_type = Column(String(60), nullable=True)
    source_id = Column(Integer, nullable=True)

    # Structured event details (old/new values, channel, status, etc.).
    details = Column(JSON, nullable=True)

    occurred_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class LeadAssignmentHistory(Base):
    __tablename__ = "lead_assignment_history"

    __table_args__ = (
        Index("ix_lead_assignment_history_tenant_lead", "tenant_id", "lead_id"),
        Index("ix_lead_assignment_history_assignee", "tenant_id", "assigned_to_user_id"),
        Index("ix_lead_assignment_history_started_at", "started_at"),
    )

    id = Column(Integer, primary_key=True, index=True)

    tenant_id = Column(
        Integer,
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    lead_id = Column(
        Integer,
        ForeignKey("leads.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    assigned_to_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assigned_by_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # assignment | reassignment | unassigned
    assignment_type = Column(String(30), nullable=False, default="assignment")

    started_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        index=True,
    )
    ended_at = Column(DateTime(timezone=True), nullable=True)

    # Snapshot of the previous assignee for an auditable reassignment trail.
    previous_assigned_to_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Response tracking belongs to this assignment only; it is never reset by
    # a later assignment. The SLA duration/deadline can be populated per tenant.
    first_response_at = Column(DateTime(timezone=True), nullable=True)
    first_response_duration_seconds = Column(Integer, nullable=True)
    response_sla_seconds = Column(Integer, nullable=True)
    response_due_at = Column(DateTime(timezone=True), nullable=True)
    response_sla_breached_at = Column(DateTime(timezone=True), nullable=True)

    # Qualifying first response event and its source communication, if any.
    # Stores the corresponding lead_activities.id. Kept as a scalar rather
    # than a foreign key to avoid a circular dependency between the two tables.
    first_response_event_id = Column(Integer, nullable=True)
    first_response_communication_id = Column(
        Integer,
        ForeignKey("communication_activities.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
