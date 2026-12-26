"""Employee work/break state sessions and CRM activity event recording.

This service records explicit employee state changes and CRM-originated events.
It does not monitor foreground applications, mouse/keyboard activity, or run
background heartbeats. Inactivity is reported as a derived signal only.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE
from app.models.attendance_activity import AttendanceActivityEvent
from app.models.attendance_activity_policy import AttendanceActivityPolicy
from app.models.attendance_activity_session import AttendanceActivitySession
from app.models.attendance_audit import AttendanceAuditLog
from app.models.tenant import Tenant
from app.models.user import User


VALID_BREAK_TYPES = {"lunch", "tea_break_1", "tea_break_2", "other"}
BREAK_STATUSES = {
    "lunch": "lunch",
    "tea_break_1": "tea_break_1",
    "tea_break_2": "tea_break_2",
    "other": "other_break",
}


def _role(actor: User) -> str:
    return (actor.role or "").strip().lower()


def _require_employee(actor: User) -> int:
    if _role(actor) not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
        raise HTTPException(status_code=403, detail="Your role cannot use attendance activity tracking.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant employee account is required.")
    return actor.tenant_id


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _business_date(db: Session, tenant_id: int, now: datetime) -> date:
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    timezone_name = tenant.timezone if tenant and tenant.timezone else "UTC"
    try:
        return now.astimezone(ZoneInfo(timezone_name)).date()
    except ZoneInfoNotFoundError:
        raise HTTPException(status_code=500, detail="Tenant timezone is invalid. Ask an Admin to correct it.")


def _get_policy(db: Session, tenant_id: int) -> AttendanceActivityPolicy:
    policy = (
        db.query(AttendanceActivityPolicy)
        .filter(AttendanceActivityPolicy.tenant_id == tenant_id)
        .first()
    )
    if not policy or not policy.is_enabled:
        raise HTTPException(status_code=403, detail="CRM activity tracking is not enabled by your tenant Admin.")
    return policy


def _get_or_create_session(
    db: Session,
    *,
    actor: User,
    business_date: date,
) -> AttendanceActivitySession:
    session = (
        db.query(AttendanceActivitySession)
        .filter(
            AttendanceActivitySession.tenant_id == actor.tenant_id,
            AttendanceActivitySession.user_id == actor.id,
            AttendanceActivitySession.business_date == business_date,
        )
        .with_for_update()
        .first()
    )
    if session is None:
        session = AttendanceActivitySession(
            tenant_id=actor.tenant_id,
            user_id=actor.id,
            business_date=business_date,
            current_status="not_started",
            worked_minutes=0,
            break_minutes=0,
        )
        db.add(session)
        db.flush()
    return session


def _minutes_between(started_at: Optional[datetime], ended_at: datetime) -> int:
    if started_at is None:
        return 0
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    seconds = max(0, (ended_at - started_at).total_seconds())
    return int(seconds // 60)


def _event(
    db: Session,
    *,
    actor: User,
    session: AttendanceActivitySession,
    event_type: str,
    occurred_at: datetime,
    activity_source: str = "employee",
    break_type: Optional[str] = None,
    module_name: Optional[str] = None,
    action_name: Optional[str] = None,
    description: Optional[str] = None,
    event_reference: Optional[str] = None,
    event_metadata: Optional[Dict[str, Any]] = None,
) -> AttendanceActivityEvent:
    event = AttendanceActivityEvent(
        tenant_id=actor.tenant_id,
        user_id=actor.id,
        attendance_summary_id=session.attendance_summary_id,
        event_type=event_type,
        activity_source=activity_source,
        module_name=module_name,
        action_name=action_name,
        break_type=break_type,
        description=description,
        occurred_at=occurred_at,
        event_reference=event_reference,
        event_metadata=event_metadata or {},
    )
    db.add(event)
    db.flush()
    session.last_event_id = event.id
    return event


def _audit_state_change(
    db: Session,
    *,
    actor: User,
    session: AttendanceActivitySession,
    old_status: str,
    new_status: str,
    reason: Optional[str] = None,
) -> None:
    db.add(
        AttendanceAuditLog(
            tenant_id=actor.tenant_id,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action="attendance_activity_state_changed",
            entity_type="attendance_activity_session",
            entity_id=str(session.id),
            description=f"Activity state changed from {old_status} to {new_status}.",
            old_values={"current_status": old_status},
            new_values={"current_status": new_status},
            reason=reason,
        )
    )


def _close_current_state(session: AttendanceActivitySession, now: datetime) -> None:
    elapsed = _minutes_between(session.state_started_at, now)
    if session.current_status == "working":
        session.worked_minutes = (session.worked_minutes or 0) + elapsed
    elif session.current_status in BREAK_STATUSES.values():
        session.break_minutes = (session.break_minutes or 0) + elapsed


def _break_allowed(policy: AttendanceActivityPolicy, break_type: str) -> bool:
    rules = policy.break_rules or []
    matching = [item for item in rules if item.get("break_type") == break_type]
    if matching:
        return bool(matching[0].get("enabled", True))
    if break_type == "lunch":
        return policy.lunch_duration_minutes > 0
    if break_type.startswith("tea_break_"):
        return policy.number_of_tea_breaks >= int(break_type[-1]) and policy.tea_break_duration_minutes > 0
    return break_type == "other"


def _serialize_session(
    session: AttendanceActivitySession,
    *,
    now: Optional[datetime] = None,
    inactivity_threshold_minutes: Optional[int] = None,
) -> Dict[str, Any]:
    now = now or _now()
    current_elapsed = _minutes_between(session.state_started_at, now)
    worked = session.worked_minutes or 0
    breaks = session.break_minutes or 0
    if session.current_status == "working":
        worked += current_elapsed
    elif session.current_status in BREAK_STATUSES.values():
        breaks += current_elapsed

    last_activity = session.last_crm_activity_at
    inactive = False
    inactive_minutes = None
    if session.current_status == "working" and last_activity and inactivity_threshold_minutes:
        inactive_minutes = _minutes_between(last_activity, now)
        inactive = inactive_minutes >= inactivity_threshold_minutes

    return {
        "id": session.id,
        "employee_id": session.user_id,
        "business_date": session.business_date.isoformat(),
        "current_status": session.current_status,
        "state_started_at": session.state_started_at.isoformat() if session.state_started_at else None,
        "work_started_at": session.work_started_at.isoformat() if session.work_started_at else None,
        "last_crm_activity_at": last_activity.isoformat() if last_activity else None,
        "worked_minutes": worked,
        "break_minutes": breaks,
        "current_state_elapsed_minutes": current_elapsed,
        "inactive_signal": inactive,
        "minutes_since_crm_activity": inactive_minutes,
        "ended_at": session.ended_at.isoformat() if session.ended_at else None,
        "last_event_id": session.last_event_id,
    }


def change_activity_state(
    db: Session,
    *,
    actor: User,
    action: str,
    break_type: Optional[str] = None,
    reason: Optional[str] = None,
    business_date: Optional[date] = None,
) -> Dict[str, Any]:
    tenant_id = _require_employee(actor)
    policy = _get_policy(db, tenant_id)
    now = _now()
    # Attendance punch routes may supply the check-in's business date so an
    # overnight checkout closes the same activity session that was started.
    business_date = business_date or _business_date(db, tenant_id, now)
    session = _get_or_create_session(db, actor=actor, business_date=business_date)
    old_status = session.current_status

    if action == "start":
        if old_status != "not_started":
            raise HTTPException(status_code=409, detail="Today's activity session has already started.")
        session.current_status = "working"
        session.work_started_at = now
        session.state_started_at = now
        event_type = "work_started"
        event_break_type = None

    elif action == "start_break":
        if old_status != "working":
            raise HTTPException(status_code=409, detail="A break can be started only while working.")
        if break_type not in VALID_BREAK_TYPES:
            raise HTTPException(status_code=422, detail="Select a valid break type.")
        if not _break_allowed(policy, break_type):
            raise HTTPException(status_code=403, detail="This break type is not enabled in the tenant activity policy.")
        session.worked_minutes = (session.worked_minutes or 0) + _minutes_between(session.state_started_at, now)
        session.current_status = BREAK_STATUSES[break_type]
        session.state_started_at = now
        event_type = "break_started"
        event_break_type = break_type

    elif action == "end_break":
        if old_status not in BREAK_STATUSES.values():
            raise HTTPException(status_code=409, detail="There is no active break to end.")
        active_break = next((key for key, value in BREAK_STATUSES.items() if value == old_status), "other")
        session.break_minutes = (session.break_minutes or 0) + _minutes_between(session.state_started_at, now)
        session.current_status = "working"
        session.state_started_at = now
        event_type = "break_ended"
        event_break_type = active_break

    elif action == "end":
        if old_status == "not_started" or old_status == "ended":
            raise HTTPException(status_code=409, detail="There is no active work session to end.")
        _close_current_state(session, now)
        session.current_status = "ended"
        session.state_started_at = None
        session.ended_at = now
        event_type = "work_ended"
        event_break_type = old_status if old_status in BREAK_STATUSES.values() else None

    else:
        raise HTTPException(status_code=422, detail="action must be start, start_break, end_break, or end.")

    event = _event(
        db,
        actor=actor,
        session=session,
        event_type=event_type,
        occurred_at=now,
        break_type=event_break_type,
        description=reason.strip() if reason and reason.strip() else None,
    )
    session.last_event_id = event.id
    _audit_state_change(
        db,
        actor=actor,
        session=session,
        old_status=old_status,
        new_status=session.current_status,
        reason=reason,
    )
    db.flush()
    return _serialize_session(
        session,
        now=now,
        inactivity_threshold_minutes=policy.inactivity_threshold_minutes,
    )


def get_my_activity_status(db: Session, actor: User) -> Dict[str, Any]:
    tenant_id = _require_employee(actor)
    policy = _get_policy(db, tenant_id)
    now = _now()
    business_date = _business_date(db, tenant_id, now)
    # Prefer an active session from an earlier tenant-local business date.
    # This keeps the global bar accurate for employees on overnight shifts.
    session = (
        db.query(AttendanceActivitySession)
        .filter(
            AttendanceActivitySession.tenant_id == tenant_id,
            AttendanceActivitySession.user_id == actor.id,
            AttendanceActivitySession.current_status.notin_(["not_started", "ended"]),
        )
        .order_by(AttendanceActivitySession.business_date.desc())
        .first()
    )
    if session is None:
        session = (
            db.query(AttendanceActivitySession)
            .filter(
                AttendanceActivitySession.tenant_id == tenant_id,
                AttendanceActivitySession.user_id == actor.id,
                AttendanceActivitySession.business_date == business_date,
            )
            .first()
        )
    # Return only employee-safe policy settings needed by the global bar.
    # The full policy endpoint remains restricted to tenant Admins.
    enabled_break_rules = [
        rule
        for rule in (policy.break_rules or [])
        if isinstance(rule, dict) and rule.get("enabled", True)
    ]
    policy_metadata = {
        "break_rules": enabled_break_rules,
        "executive_can_manage_breaks": bool(policy.executive_can_manage_breaks),
    }

    if not session:
        return {
            "business_date": business_date.isoformat(),
            "current_status": "not_started",
            "worked_minutes": 0,
            "break_minutes": 0,
            "inactive_signal": False,
            "minutes_since_crm_activity": None,
            **policy_metadata,
        }
    return {
        **_serialize_session(
            session,
            now=now,
            inactivity_threshold_minutes=policy.inactivity_threshold_minutes,
        ),
        **policy_metadata,
    }


def record_crm_activity(
    db: Session,
    *,
    user: User,
    module_name: str,
    action_name: str,
    description: Optional[str] = None,
    event_reference: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[AttendanceActivityEvent]:
    """Called by CRM business services; duplicate references are idempotent."""
    tenant_id = _require_employee(user)
    policy = (
        db.query(AttendanceActivityPolicy)
        .filter(AttendanceActivityPolicy.tenant_id == tenant_id)
        .first()
    )
    if not policy or not policy.is_enabled:
        return None

    now = _now()
    business_date = _business_date(db, tenant_id, now)
    session = (
        db.query(AttendanceActivitySession)
        .filter(
            AttendanceActivitySession.tenant_id == tenant_id,
            AttendanceActivitySession.user_id == user.id,
            AttendanceActivitySession.business_date == business_date,
        )
        .with_for_update()
        .first()
    )
    if not session or session.current_status != "working":
        return None

    if event_reference:
        existing = db.query(AttendanceActivityEvent.id).filter(
            AttendanceActivityEvent.tenant_id == tenant_id,
            AttendanceActivityEvent.event_reference == event_reference,
        ).first()
        if existing:
            return None

    event = _event(
        db,
        actor=user,
        session=session,
        event_type="crm_activity",
        occurred_at=now,
        activity_source="crm_system",
        module_name=module_name[:100],
        action_name=action_name[:100],
        description=description[:1000] if description else None,
        event_reference=event_reference[:150] if event_reference else None,
        event_metadata=metadata or {},
    )
    session.last_crm_activity_at = now
    db.flush()
    return event


def list_activity_sessions(
    db: Session,
    *,
    actor: User,
    business_date: date,
) -> List[Dict[str, Any]]:
    tenant_id = _require_employee(actor)
    policy = _get_policy(db, tenant_id)
    role = _role(actor)
    query = db.query(AttendanceActivitySession).filter(
        AttendanceActivitySession.tenant_id == tenant_id,
        AttendanceActivitySession.business_date == business_date,
    )

    if role == EXECUTIVE_ROLE:
        query = query.filter(AttendanceActivitySession.user_id == actor.id)
    elif role == MANAGER_ROLE:
        # When the tenant Admin enables Activity & Break, Managers are allowed
        # to monitor their own activity and their directly assigned reports.
        # The feature-level policy gate is enforced by _get_policy above;
        # manager_visibility_enabled is intentionally not an additional gate.
        direct_reports = db.query(User.id).filter(
            User.tenant_id == tenant_id,
            User.manager_id == actor.id,
        )
        query = query.filter(
            (AttendanceActivitySession.user_id == actor.id)
            | AttendanceActivitySession.user_id.in_(direct_reports)
        )
    elif role == ADMIN_ROLE:
        query = query.join(User, User.id == AttendanceActivitySession.user_id).filter(
            User.tenant_id == tenant_id,
            User.role != "super_admin",
        )
    else:
        raise HTTPException(status_code=403, detail="Your role cannot view activity sessions.")

    rows = query.order_by(AttendanceActivitySession.user_id.asc()).all()
    now = _now()
    return [
        {
            **_serialize_session(
                row,
                now=now,
                inactivity_threshold_minutes=policy.inactivity_threshold_minutes,
            ),
            "employee_name": db.query(User.full_name).filter(User.id == row.user_id).scalar(),
        }
        for row in rows
    ]
