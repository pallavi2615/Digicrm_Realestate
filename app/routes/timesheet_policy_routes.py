"""Tenant Admin configuration endpoints for Timesheets."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE
from app.core.deps import get_current_user, require_enabled_module
from app.db.database import get_db
from app.models.timesheet_policy import TimesheetPolicy
from app.models.user import User
from app.schemas.timesheet import (
    TimesheetPolicyCreate,
    TimesheetPolicyResponse,
    TimesheetPolicyUpdate,
)


router = APIRouter(
    prefix="/timesheets/config",
    tags=["Timesheet Configuration"],
    dependencies=[Depends(require_enabled_module("timesheets"))],
)


def _require_tenant_admin(user: User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="A tenant-scoped user is required to configure Timesheets.",
        )
    if str(user.role or "").strip().lower() != ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Only the tenant Admin can configure Timesheets.",
        )
    return int(user.tenant_id)


def _validate_policy_values(values: dict) -> None:
    manager_approval = values.get("require_manager_approval")
    admin_approval = values.get("allow_admin_approval")

    if manager_approval is False and admin_approval is False:
        raise HTTPException(
            status_code=422,
            detail="At least one approval route must be enabled: Manager or Admin.",
        )

    start_time = values.get("default_work_start_time")
    end_time = values.get("default_work_end_time")
    if start_time is not None and end_time is not None and start_time >= end_time:
        raise HTTPException(
            status_code=422,
            detail="Default work start time must be earlier than default work end time.",
        )


@router.get("/policy", response_model=TimesheetPolicyResponse | None)
def get_timesheet_configuration(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the tenant's Timesheet policy, or null before initial setup."""
    tenant_id = _require_tenant_admin(user)
    return (
        db.query(TimesheetPolicy)
        .filter(TimesheetPolicy.tenant_id == tenant_id)
        .first()
    )


@router.post("/policy", response_model=TimesheetPolicyResponse, status_code=201)
def create_timesheet_configuration(
    payload: TimesheetPolicyCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create the initial Timesheet policy for the current tenant."""
    tenant_id = _require_tenant_admin(user)
    values = payload.model_dump()
    _validate_policy_values(values)

    existing = (
        db.query(TimesheetPolicy)
        .filter(TimesheetPolicy.tenant_id == tenant_id)
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="Timesheet configuration already exists. Use PATCH to update it.",
        )

    policy = TimesheetPolicy(
        tenant_id=tenant_id,
        created_by_user_id=user.id,
        updated_by_user_id=user.id,
        **values,
    )
    try:
        db.add(policy)
        db.commit()
        db.refresh(policy)
        return policy
    except Exception:
        db.rollback()
        raise


@router.patch("/policy", response_model=TimesheetPolicyResponse)
def update_timesheet_configuration(
    payload: TimesheetPolicyUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Update only supplied policy fields for the current tenant."""
    tenant_id = _require_tenant_admin(user)
    policy = (
        db.query(TimesheetPolicy)
        .filter(TimesheetPolicy.tenant_id == tenant_id)
        .with_for_update()
        .first()
    )
    if policy is None:
        raise HTTPException(
            status_code=404,
            detail="Timesheet configuration has not been created yet. Use POST first.",
        )

    changes = payload.model_dump(exclude_unset=True)
    proposed = {
        column.name: getattr(policy, column.name)
        for column in TimesheetPolicy.__table__.columns
    }
    proposed.update(changes)
    _validate_policy_values(proposed)

    for field, value in changes.items():
        setattr(policy, field, value)
    policy.updated_by_user_id = user.id

    try:
        db.commit()
        db.refresh(policy)
        return policy
    except Exception:
        db.rollback()
        raise
