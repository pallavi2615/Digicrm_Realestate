"""Tenant Admin configuration for CRM activity and work/break tracking."""

from __future__ import annotations

from datetime import time
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE
from app.models.attendance_activity_policy import AttendanceActivityPolicy
from app.models.attendance_audit import AttendanceAuditLog
from app.models.user import User


DEFAULT_BREAK_RULES = [
    {"break_type": "lunch", "label": "Lunch", "duration_minutes": 45, "enabled": True},
    {"break_type": "tea_break_1", "label": "Tea Break 1", "duration_minutes": 15, "enabled": True},
    {"break_type": "tea_break_2", "label": "Tea Break 2", "duration_minutes": 15, "enabled": True},
]

ALLOWED_BREAK_TYPES = {"lunch", "tea_break_1", "tea_break_2", "other"}


def _tenant_admin(actor: User) -> int:
    if (actor.role or "").strip().lower() != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only the tenant Admin can manage activity tracking settings.")
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant Admin account is required.")
    return actor.tenant_id


def _serialize(policy: AttendanceActivityPolicy) -> Dict[str, Any]:
    return {
        "id": policy.id,
        "tenant_id": policy.tenant_id,
        "is_enabled": policy.is_enabled,
        "work_start_time": policy.work_start_time.strftime("%H:%M:%S"),
        "work_end_time": policy.work_end_time.strftime("%H:%M:%S"),
        "lunch_duration_minutes": policy.lunch_duration_minutes,
        "tea_break_duration_minutes": policy.tea_break_duration_minutes,
        "number_of_tea_breaks": policy.number_of_tea_breaks,
        "inactivity_threshold_minutes": policy.inactivity_threshold_minutes,
        "tracking_interval_seconds": policy.tracking_interval_seconds,
        "tracking_scope": policy.tracking_scope,
        "tracking_scope_config": policy.tracking_scope_config or {},
        "allowed_timing_rules": policy.allowed_timing_rules or {},
        "break_rules": policy.break_rules or [],
        "manager_visibility_enabled": policy.manager_visibility_enabled,
        "executive_can_manage_breaks": policy.executive_can_manage_breaks,
        "created_by": policy.created_by,
        "updated_by": policy.updated_by,
        "created_at": policy.created_at.isoformat() if policy.created_at else None,
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
    }


def _audit(
    db: Session,
    actor: User,
    tenant_id: int,
    action: str,
    old_values: Optional[Dict[str, Any]],
    new_values: Dict[str, Any],
) -> None:
    db.add(
        AttendanceAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action=action,
            entity_type="attendance_activity_policy",
            entity_id=str(tenant_id),
            description="Attendance activity tracking policy updated.",
            old_values=old_values,
            new_values=new_values,
        )
    )


def _validate_break_rules(rules: Any) -> list[dict]:
    if rules is None:
        return DEFAULT_BREAK_RULES.copy()
    if not isinstance(rules, list) or len(rules) > 20:
        raise HTTPException(status_code=422, detail="break_rules must be a list containing at most 20 rules.")
    normalized = []
    seen = set()
    for rule in rules:
        if not isinstance(rule, dict):
            raise HTTPException(status_code=422, detail="Each break rule must be an object.")
        break_type = rule.get("break_type")
        if break_type not in ALLOWED_BREAK_TYPES:
            raise HTTPException(status_code=422, detail=f"Unsupported break type: {break_type}.")
        if break_type in seen:
            raise HTTPException(status_code=422, detail=f"Duplicate break type: {break_type}.")
        seen.add(break_type)
        duration = rule.get("duration_minutes", 0)
        if not isinstance(duration, int) or isinstance(duration, bool) or duration < 0 or duration > 480:
            raise HTTPException(status_code=422, detail="Break duration must be an integer between 0 and 480 minutes.")
        label = str(rule.get("label") or break_type.replace("_", " ").title()).strip()
        if not label or len(label) > 80:
            raise HTTPException(status_code=422, detail="Break labels must contain 1 to 80 characters.")
        normalized.append({
            "break_type": break_type,
            "label": label,
            "duration_minutes": duration,
            "enabled": bool(rule.get("enabled", True)),
        })
    return normalized


def get_activity_policy(db: Session, actor: User) -> Dict[str, Any]:
    tenant_id = _tenant_admin(actor)
    policy = (
        db.query(AttendanceActivityPolicy)
        .filter(AttendanceActivityPolicy.tenant_id == tenant_id)
        .first()
    )
    if not policy:
        return {
            "configured": False,
            "defaults": {
                "is_enabled": False,
                "work_start_time": "09:00:00",
                "work_end_time": "18:00:00",
                "lunch_duration_minutes": 45,
                "tea_break_duration_minutes": 15,
                "number_of_tea_breaks": 2,
                "inactivity_threshold_minutes": 15,
                "tracking_interval_seconds": 60,
                "tracking_scope": "all",
                "tracking_scope_config": {},
                "allowed_timing_rules": {},
                "break_rules": DEFAULT_BREAK_RULES,
                "manager_visibility_enabled": True,
                "executive_can_manage_breaks": True,
            },
        }
    return {"configured": True, "policy": _serialize(policy)}


def save_activity_policy(
    db: Session,
    *,
    actor: User,
    values: Dict[str, Any],
) -> AttendanceActivityPolicy:
    tenant_id = _tenant_admin(actor)
    allowed = {
        "is_enabled",
        "work_start_time",
        "work_end_time",
        "lunch_duration_minutes",
        "tea_break_duration_minutes",
        "number_of_tea_breaks",
        "inactivity_threshold_minutes",
        "tracking_interval_seconds",
        "tracking_scope",
        "tracking_scope_config",
        "allowed_timing_rules",
        "break_rules",
        "manager_visibility_enabled",
        "executive_can_manage_breaks",
    }
    unknown = set(values) - allowed
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unsupported activity policy fields: {', '.join(sorted(unknown))}.")

    start = values.get("work_start_time", time(9, 0))
    end = values.get("work_end_time", time(18, 0))
    if isinstance(start, str):
        try:
            start = time.fromisoformat(start)
        except ValueError:
            raise HTTPException(status_code=422, detail="work_start_time must be a valid HH:MM time.")
    if isinstance(end, str):
        try:
            end = time.fromisoformat(end)
        except ValueError:
            raise HTTPException(status_code=422, detail="work_end_time must be a valid HH:MM time.")
    if not isinstance(start, time) or not isinstance(end, time) or end <= start:
        raise HTTPException(status_code=422, detail="work_end_time must be later than work_start_time on the same day.")

    integer_limits = {
        "lunch_duration_minutes": (0, 480),
        "tea_break_duration_minutes": (0, 480),
        "number_of_tea_breaks": (0, 4),
        "inactivity_threshold_minutes": (1, 720),
        "tracking_interval_seconds": (15, 3600),
    }
    for field, (minimum, maximum) in integer_limits.items():
        if field in values:
            value = values[field]
            if not isinstance(value, int) or isinstance(value, bool) or not minimum <= value <= maximum:
                raise HTTPException(
                    status_code=422,
                    detail=f"{field} must be an integer between {minimum} and {maximum}.",
                )

    scope = values.get("tracking_scope", "all")
    if scope not in {"all", "department", "selected"}:
        raise HTTPException(status_code=422, detail="tracking_scope must be all, department, or selected.")

    scope_config = values.get("tracking_scope_config", {})
    timing_rules = values.get("allowed_timing_rules", {})
    if not isinstance(scope_config, dict) or not isinstance(timing_rules, dict):
        raise HTTPException(status_code=422, detail="tracking_scope_config and allowed_timing_rules must be JSON objects.")

    break_rules = _validate_break_rules(values.get("break_rules", DEFAULT_BREAK_RULES))

    policy = (
        db.query(AttendanceActivityPolicy)
        .filter(AttendanceActivityPolicy.tenant_id == tenant_id)
        .with_for_update()
        .first()
    )
    creating = policy is None
    if creating:
        policy = AttendanceActivityPolicy(
            tenant_id=tenant_id,
            created_by=actor.id,
        )
        db.add(policy)
        old_values = None
    else:
        old_values = _serialize(policy)

    policy.is_enabled = values.get("is_enabled", policy.is_enabled if not creating else False)
    policy.work_start_time = start
    policy.work_end_time = end
    policy.lunch_duration_minutes = values.get("lunch_duration_minutes", policy.lunch_duration_minutes if not creating else 45)
    policy.tea_break_duration_minutes = values.get("tea_break_duration_minutes", policy.tea_break_duration_minutes if not creating else 15)
    policy.number_of_tea_breaks = values.get("number_of_tea_breaks", policy.number_of_tea_breaks if not creating else 2)
    policy.inactivity_threshold_minutes = values.get("inactivity_threshold_minutes", policy.inactivity_threshold_minutes if not creating else 15)
    policy.tracking_interval_seconds = values.get("tracking_interval_seconds", policy.tracking_interval_seconds if not creating else 60)
    policy.tracking_scope = scope if "tracking_scope" in values or creating else policy.tracking_scope
    policy.tracking_scope_config = scope_config if "tracking_scope_config" in values or creating else policy.tracking_scope_config
    policy.allowed_timing_rules = timing_rules if "allowed_timing_rules" in values or creating else policy.allowed_timing_rules
    policy.break_rules = break_rules if "break_rules" in values or creating else policy.break_rules
    policy.manager_visibility_enabled = values.get(
        "manager_visibility_enabled",
        policy.manager_visibility_enabled if not creating else True,
    )
    policy.executive_can_manage_breaks = values.get(
        "executive_can_manage_breaks",
        policy.executive_can_manage_breaks if not creating else True,
    )
    policy.updated_by = actor.id

    db.flush()
    new_values = _serialize(policy)
    _audit(
        db,
        actor,
        tenant_id,
        "attendance_activity_policy_created" if creating else "attendance_activity_policy_updated",
        old_values,
        new_values,
    )
    db.flush()
    return policy
