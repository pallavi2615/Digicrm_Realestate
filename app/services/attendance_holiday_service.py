"""Attendance holiday calendar management with tenant-scoped auditing."""

from datetime import date, datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_holiday import AttendanceHoliday
from app.models.user import User


def _require_tenant_actor(actor: User) -> int:
    if actor.role not in (ADMIN_ROLE, MANAGER_ROLE):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Attendance holiday calendar access is not permitted for this role.",
        )
    if not actor.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A tenant context is required.",
        )
    return actor.tenant_id


def _require_admin(actor: User) -> int:
    tenant_id = _require_tenant_actor(actor)
    if actor.role != ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a tenant Admin can manage the holiday calendar.",
        )
    return tenant_id


def _audit(
    db: Session,
    actor: User,
    tenant_id: int,
    action: str,
    holiday: Optional[AttendanceHoliday],
    description: str,
    old_values: Optional[Dict[str, Any]] = None,
    new_values: Optional[Dict[str, Any]] = None,
    reason: Optional[str] = None,
) -> None:
    db.add(
        AttendanceAuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor.id,
            actor_role=actor.role,
            action=action,
            entity_type="attendance_holiday",
            entity_id=str(holiday.id) if holiday else None,
            description=description,
            old_values=old_values,
            new_values=new_values,
            reason=reason,
        )
    )


def _serialize(holiday: AttendanceHoliday) -> Dict[str, Any]:
    return {
        "id": holiday.id,
        "name": holiday.name,
        "description": holiday.description,
        "holiday_date": holiday.holiday_date.isoformat(),
        "scope": holiday.scope,
        "branch_reference": holiday.branch_reference,
        "is_optional": holiday.is_optional,
        "status": holiday.status,
        "source": holiday.source,
        "import_batch_reference": holiday.import_batch_reference,
        "created_by": holiday.created_by,
        "published_by": holiday.published_by,
        "published_at": holiday.published_at.isoformat() if holiday.published_at else None,
        "cancelled_by": holiday.cancelled_by,
        "cancelled_at": holiday.cancelled_at.isoformat() if holiday.cancelled_at else None,
        "cancellation_reason": holiday.cancellation_reason,
    }


def list_holidays(
    db: Session,
    actor: User,
    year: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    holiday_status: Optional[str] = "published",
    scope: Optional[str] = None,
    branch_reference: Optional[str] = None,
) -> List[Dict[str, Any]]:
    tenant_id = _require_tenant_actor(actor)
    query = db.query(AttendanceHoliday).filter(
        AttendanceHoliday.tenant_id == tenant_id
    )

    if year is not None:
        query = query.filter(
            AttendanceHoliday.holiday_date >= date(year, 1, 1),
            AttendanceHoliday.holiday_date <= date(year, 12, 31),
        )
    if start_date:
        query = query.filter(AttendanceHoliday.holiday_date >= start_date)
    if end_date:
        query = query.filter(AttendanceHoliday.holiday_date <= end_date)
    if holiday_status:
        query = query.filter(AttendanceHoliday.status == holiday_status)
    if scope:
        query = query.filter(AttendanceHoliday.scope == scope)
    if branch_reference:
        query = query.filter(AttendanceHoliday.branch_reference == branch_reference)

    rows = query.order_by(AttendanceHoliday.holiday_date.asc(), AttendanceHoliday.id.asc()).all()
    return [_serialize(row) for row in rows]


def create_holiday_calendar(
    db: Session,
    actor: User,
    holidays: Iterable[Dict[str, Any]],
    source: str = "manual",
    import_batch_reference: Optional[str] = None,
) -> List[AttendanceHoliday]:
    """Create a batch of draft holidays; publishing is a separate explicit action."""
    tenant_id = _require_admin(actor)
    items = list(holidays)
    if not items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one holiday is required.",
        )
    if len(items) > 500:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A single holiday batch cannot exceed 500 entries.",
        )
    if source not in ("manual", "import"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Holiday source must be 'manual' or 'import'.",
        )

    seen = set()
    for item in items:
        holiday_date = item.get("holiday_date")
        name = (item.get("name") or "").strip()
        scope = item.get("scope", "tenant")
        branch_reference = item.get("branch_reference")
        if isinstance(holiday_date, str):
            try:
                holiday_date = date.fromisoformat(holiday_date)
                item["holiday_date"] = holiday_date
            except ValueError:
                raise HTTPException(status_code=422, detail="Holiday dates must use YYYY-MM-DD.")
        if not isinstance(holiday_date, date):
            raise HTTPException(status_code=422, detail="Each holiday requires a valid date.")
        if not name or len(name) > 150:
            raise HTTPException(status_code=422, detail="Holiday name must contain 1 to 150 characters.")
        if scope not in ("tenant", "branch"):
            raise HTTPException(status_code=422, detail="Holiday scope must be 'tenant' or 'branch'.")
        if scope == "tenant" and branch_reference is not None:
            raise HTTPException(status_code=422, detail="Tenant-wide holidays cannot specify a branch.")
        if scope == "branch" and not branch_reference:
            raise HTTPException(status_code=422, detail="Branch holidays require a branch reference.")
        key = (holiday_date, scope, branch_reference if scope == "branch" else None)
        if key in seen:
            raise HTTPException(status_code=409, detail="The batch contains duplicate holiday dates for the same scope.")
        seen.add(key)

        existing = db.query(AttendanceHoliday.id).filter(
            AttendanceHoliday.tenant_id == tenant_id,
            AttendanceHoliday.holiday_date == holiday_date,
            AttendanceHoliday.scope == scope,
            AttendanceHoliday.branch_reference == (branch_reference if scope == "branch" else None),
        ).first()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"A holiday already exists for {holiday_date.isoformat()} in the requested scope.",
            )

    created = []
    for item in items:
        row = AttendanceHoliday(
            tenant_id=tenant_id,
            name=item["name"].strip(),
            description=item.get("description"),
            holiday_date=item["holiday_date"],
            scope=item.get("scope", "tenant"),
            branch_reference=item.get("branch_reference"),
            is_optional=bool(item.get("is_optional", False)),
            status="draft",
            source=source,
            import_batch_reference=import_batch_reference,
            created_by=actor.id,
        )
        db.add(row)
        created.append(row)

    db.flush()
    for row in created:
        _audit(
            db,
            actor,
            tenant_id,
            "holiday_created",
            row,
            f"Created draft holiday '{row.name}' for {row.holiday_date.isoformat()}.",
            new_values={
                "name": row.name,
                "holiday_date": row.holiday_date.isoformat(),
                "scope": row.scope,
                "branch_reference": row.branch_reference,
                "status": row.status,
            },
        )
    return created


def publish_holidays(
    db: Session,
    actor: User,
    holiday_ids: Iterable[int],
) -> List[AttendanceHoliday]:
    tenant_id = _require_admin(actor)
    ids = list(dict.fromkeys(holiday_ids))
    if not ids:
        raise HTTPException(status_code=400, detail="Select at least one holiday to publish.")
    rows = db.query(AttendanceHoliday).filter(
        AttendanceHoliday.tenant_id == tenant_id,
        AttendanceHoliday.id.in_(ids),
    ).all()
    if len(rows) != len(ids):
        raise HTTPException(status_code=404, detail="One or more holidays were not found in this tenant.")
    now = datetime.now(timezone.utc)
    for row in rows:
        if row.status == "cancelled":
            raise HTTPException(status_code=409, detail="Cancelled holidays cannot be published.")
        old_status = row.status
        row.status = "published"
        row.published_by = actor.id
        row.published_at = now
        _audit(
            db, actor, tenant_id, "holiday_published", row,
            f"Published holiday '{row.name}'.",
            old_values={"status": old_status},
            new_values={"status": "published"},
        )
    db.flush()
    return rows


def cancel_holiday(
    db: Session,
    actor: User,
    holiday_id: int,
    reason: str,
) -> AttendanceHoliday:
    tenant_id = _require_admin(actor)
    reason = (reason or "").strip()
    if not reason:
        raise HTTPException(status_code=422, detail="A cancellation reason is required.")
    row = db.query(AttendanceHoliday).filter(
        AttendanceHoliday.tenant_id == tenant_id,
        AttendanceHoliday.id == holiday_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Holiday not found.")
    if row.status == "cancelled":
        raise HTTPException(status_code=409, detail="Holiday is already cancelled.")

    old_status = row.status
    row.status = "cancelled"
    row.cancelled_by = actor.id
    row.cancelled_at = datetime.now(timezone.utc)
    row.cancellation_reason = reason
    _audit(
        db, actor, tenant_id, "holiday_cancelled", row,
        f"Cancelled holiday '{row.name}'.",
        old_values={"status": old_status},
        new_values={"status": "cancelled"},
        reason=reason,
    )
    db.flush()
    return row
