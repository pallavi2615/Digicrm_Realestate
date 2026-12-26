"""Tenant-safe service operations for the Payroll Inputs module.

Transaction boundaries belong to API callers. Functions flush changes but do
not commit or roll back. All reads and writes are scoped to the actor's tenant.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE
from app.models.employee_salary_structure import EmployeeSalaryStructure
from app.models.employee_salary_structure_component import EmployeeSalaryStructureComponent
from app.models.payroll_audit_log import PayrollAuditLog
from app.models.payroll_component import PayrollComponent
from app.models.payroll_cycle import PayrollCycle
from app.models.payroll_input import PayrollInput
from app.models.payroll_record import PayrollRecord
from app.models.payroll_record_component import PayrollRecordComponent
from app.models.user import User


ALLOWED_ROLES = {ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE}
MANAGER_ROLES = {ADMIN_ROLE, MANAGER_ROLE}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _tenant_id(actor: User) -> int:
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant-scoped user is required.")
    return int(actor.tenant_id)


def _role(actor: User) -> str:
    return str(actor.role or "").strip().lower()


def _json_safe(value):
    """Convert audit payload values to JSON-serializable primitives."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _require_role(actor: User, allowed: set[str] = ALLOWED_ROLES) -> None:
    if _role(actor) not in allowed:
        raise HTTPException(status_code=403, detail="You do not have permission to perform this payroll action.")


def _employee(db: Session, actor: User, user_id: int) -> User:
    tenant_id = _tenant_id(actor)
    employee = (
        db.query(User)
        .filter(User.id == user_id, User.tenant_id == tenant_id)
        .first()
    )
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found in this tenant.")

    role = _role(actor)
    if role == EXECUTIVE_ROLE and employee.id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only your own payroll information.")
    if role == MANAGER_ROLE and employee.id != actor.id and employee.manager_id != actor.id:
        raise HTTPException(status_code=403, detail="Employee is outside your assigned team.")
    return employee


def _manager_or_admin(actor: User) -> None:
    _require_role(actor, MANAGER_ROLES)


def _audit(
    db: Session,
    actor: User,
    action: str,
    entity_type: str,
    entity_id: Optional[int] = None,
    old_values: Optional[dict] = None,
    new_values: Optional[dict] = None,
    details: Optional[str] = None,
) -> None:
    db.add(
        PayrollAuditLog(
            tenant_id=_tenant_id(actor),
            actor_user_id=actor.id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            old_values=_json_safe(old_values),
            new_values=_json_safe(new_values),
            details=details,
        )
    )


def _payload(data, *, exclude_unset: bool = False) -> dict:
    if hasattr(data, "model_dump"):
        return data.model_dump(exclude_unset=exclude_unset)
    return dict(data)


def _get_component(db: Session, actor: User, component_id: int) -> PayrollComponent:
    item = (
        db.query(PayrollComponent)
        .filter(
            PayrollComponent.id == component_id,
            PayrollComponent.tenant_id == _tenant_id(actor),
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Payroll component not found.")
    return item


def list_payroll_components(db: Session, actor: User, include_inactive: bool = False):
    _require_role(actor)
    query = db.query(PayrollComponent).filter(PayrollComponent.tenant_id == _tenant_id(actor))
    if not include_inactive:
        query = query.filter(PayrollComponent.is_active.is_(True))
    return query.order_by(PayrollComponent.display_order, PayrollComponent.component_name).all()


def create_payroll_component(db: Session, actor: User, data):
    _manager_or_admin(actor)
    values = _payload(data)
    values["component_code"] = values["component_code"].strip().upper()
    values["component_name"] = values["component_name"].strip()
    if values.get("calculation_type") == "fixed" and values.get("amount") is None:
        raise HTTPException(status_code=422, detail="A fixed component requires an amount.")
    if values.get("calculation_type") == "percentage" and values.get("percentage") is None:
        raise HTTPException(status_code=422, detail="A percentage component requires a percentage.")
    if values.get("calculation_type") == "formula" and not values.get("formula_expression"):
        raise HTTPException(status_code=422, detail="A formula component requires a formula expression.")

    duplicate = (
        db.query(PayrollComponent)
        .filter(
            PayrollComponent.tenant_id == _tenant_id(actor),
            PayrollComponent.component_code == values["component_code"],
        )
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="A payroll component with this code already exists.")

    item = PayrollComponent(tenant_id=_tenant_id(actor), created_by_user_id=actor.id, **values)
    db.add(item)
    db.flush()
    _audit(db, actor, "component_created", "payroll_component", item.id, new_values=values)
    db.flush()
    return item


def update_payroll_component(db: Session, actor: User, component_id: int, data):
    _manager_or_admin(actor)
    item = _get_component(db, actor, component_id)
    values = _payload(data, exclude_unset=True)
    old_values = {key: getattr(item, key) for key in values}
    if "component_code" in values and values["component_code"] is not None:
        values["component_code"] = values["component_code"].strip().upper()
        duplicate = (
            db.query(PayrollComponent)
            .filter(
                PayrollComponent.tenant_id == _tenant_id(actor),
                PayrollComponent.component_code == values["component_code"],
                PayrollComponent.id != item.id,
            )
            .first()
        )
        if duplicate:
            raise HTTPException(status_code=409, detail="A payroll component with this code already exists.")
    for key, value in values.items():
        setattr(item, key, value)
    item.updated_by_user_id = actor.id
    db.flush()
    _audit(db, actor, "component_updated", "payroll_component", item.id, old_values=old_values, new_values=values)
    db.flush()
    return item


def _get_salary_structure(db: Session, actor: User, structure_id: int) -> EmployeeSalaryStructure:
    item = (
        db.query(EmployeeSalaryStructure)
        .filter(
            EmployeeSalaryStructure.id == structure_id,
            EmployeeSalaryStructure.tenant_id == _tenant_id(actor),
        )
        .first()
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Salary structure not found.")
    _employee(db, actor, item.user_id)
    return item


def list_salary_structures(
    db: Session,
    actor: User,
    user_id: Optional[int] = None,
    status: Optional[str] = None,
):
    _require_role(actor)
    query = db.query(EmployeeSalaryStructure).filter(
        EmployeeSalaryStructure.tenant_id == _tenant_id(actor)
    )
    if _role(actor) == EXECUTIVE_ROLE:
        query = query.filter(EmployeeSalaryStructure.user_id == actor.id)
    elif user_id is not None:
        _employee(db, actor, user_id)
        query = query.filter(EmployeeSalaryStructure.user_id == user_id)
    elif _role(actor) == MANAGER_ROLE:
        team_ids = [
            row.id for row in db.query(User.id).filter(
                User.tenant_id == _tenant_id(actor), User.manager_id == actor.id
            ).all()
        ]
        query = query.filter(EmployeeSalaryStructure.user_id.in_([actor.id, *team_ids]))
    if status:
        query = query.filter(EmployeeSalaryStructure.status == status)
    return query.order_by(EmployeeSalaryStructure.user_id, EmployeeSalaryStructure.effective_from.desc()).all()


def create_salary_structure(db: Session, actor: User, data):
    _manager_or_admin(actor)
    values = _payload(data)
    user_id = values.pop("user_id")
    components = values.pop("components", [])
    employee = _employee(db, actor, user_id)
    if values.get("effective_to") and values["effective_to"] < values["effective_from"]:
        raise HTTPException(status_code=422, detail="effective_to cannot be earlier than effective_from.")

    latest = (
        db.query(EmployeeSalaryStructure)
        .filter(
            EmployeeSalaryStructure.tenant_id == _tenant_id(actor),
            EmployeeSalaryStructure.user_id == employee.id,
        )
        .order_by(EmployeeSalaryStructure.version_number.desc())
        .first()
    )
    version = (latest.version_number + 1) if latest else 1

    structure = EmployeeSalaryStructure(
        tenant_id=_tenant_id(actor),
        user_id=employee.id,
        version_number=version,
        status="draft",
        created_by_user_id=actor.id,
        **values,
    )
    db.add(structure)
    db.flush()

    for line in components:
        line_values = _payload(line)
        component = _get_component(db, actor, line_values["payroll_component_id"])
        if not component.is_active:
            raise HTTPException(status_code=422, detail=f"Payroll component {component.component_code} is inactive.")
        db.add(
            EmployeeSalaryStructureComponent(
                tenant_id=_tenant_id(actor),
                salary_structure_id=structure.id,
                created_by_user_id=actor.id,
                **line_values,
            )
        )
    db.flush()
    _audit(db, actor, "salary_structure_created", "employee_salary_structure", structure.id, new_values={"user_id": employee.id, "version_number": version})
    db.flush()
    return structure


def update_salary_structure(db: Session, actor: User, structure_id: int, data):
    _manager_or_admin(actor)
    structure = _get_salary_structure(db, actor, structure_id)
    if structure.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft salary structures can be edited.")
    values = _payload(data, exclude_unset=True)
    components = values.pop("components", None)
    if "effective_from" in values and values.get("effective_to", structure.effective_to):
        if values.get("effective_from", structure.effective_from) > values.get("effective_to", structure.effective_to):
            raise HTTPException(status_code=422, detail="effective_to cannot be earlier than effective_from.")
    old_values = {key: getattr(structure, key) for key in values}
    for key, value in values.items():
        setattr(structure, key, value)

    if components is not None:
        db.query(EmployeeSalaryStructureComponent).filter(
            EmployeeSalaryStructureComponent.tenant_id == _tenant_id(actor),
            EmployeeSalaryStructureComponent.salary_structure_id == structure.id,
        ).delete(synchronize_session=False)
        for line in components:
            line_values = _payload(line)
            component = _get_component(db, actor, line_values["payroll_component_id"])
            if not component.is_active:
                raise HTTPException(status_code=422, detail=f"Payroll component {component.component_code} is inactive.")
            db.add(EmployeeSalaryStructureComponent(
                tenant_id=_tenant_id(actor),
                salary_structure_id=structure.id,
                created_by_user_id=actor.id,
                **line_values,
            ))
    db.flush()
    _audit(db, actor, "salary_structure_updated", "employee_salary_structure", structure.id, old_values=old_values, new_values=values)
    db.flush()
    return structure


def approve_salary_structure(db: Session, actor: User, structure_id: int):
    _manager_or_admin(actor)
    structure = _get_salary_structure(db, actor, structure_id)
    if structure.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft salary structures can be approved.")
    overlap = (
        db.query(EmployeeSalaryStructure)
        .filter(
            EmployeeSalaryStructure.tenant_id == _tenant_id(actor),
            EmployeeSalaryStructure.user_id == structure.user_id,
            EmployeeSalaryStructure.id != structure.id,
            EmployeeSalaryStructure.status == "active",
            EmployeeSalaryStructure.effective_from <= (structure.effective_to or structure.effective_from),
        )
        .filter(
            (EmployeeSalaryStructure.effective_to.is_(None))
            | (EmployeeSalaryStructure.effective_to >= structure.effective_from)
        )
        .first()
    )
    if overlap:
        raise HTTPException(status_code=409, detail="This salary structure overlaps an existing active structure.")
    structure.status = "active"
    structure.approved_by_user_id = actor.id
    structure.approved_at = _now()
    db.flush()
    _audit(db, actor, "salary_structure_approved", "employee_salary_structure", structure.id)
    db.flush()
    return structure


def create_payroll_cycle(db: Session, actor: User, data):
    _manager_or_admin(actor)
    values = _payload(data)
    if values["period_end"] < values["period_start"]:
        raise HTTPException(status_code=422, detail="period_end cannot be earlier than period_start.")
    duplicate = db.query(PayrollCycle).filter(
        PayrollCycle.tenant_id == _tenant_id(actor),
        PayrollCycle.period_year == values["period_year"],
        PayrollCycle.period_month == values["period_month"],
    ).first()
    if duplicate:
        raise HTTPException(status_code=409, detail="A payroll cycle already exists for this month.")
    cycle = PayrollCycle(
        tenant_id=_tenant_id(actor),
        status="draft",
        created_by_user_id=actor.id,
        **values,
    )
    db.add(cycle)
    db.flush()
    _audit(db, actor, "payroll_cycle_created", "payroll_cycle", cycle.id, new_values=values)
    db.flush()
    return cycle


def list_payroll_cycles(db: Session, actor: User, status: Optional[str] = None):
    _require_role(actor)
    query = db.query(PayrollCycle).filter(PayrollCycle.tenant_id == _tenant_id(actor))
    if status:
        query = query.filter(PayrollCycle.status == status)
    return query.order_by(PayrollCycle.period_year.desc(), PayrollCycle.period_month.desc()).all()


def get_payroll_cycle(db: Session, actor: User, cycle_id: int) -> PayrollCycle:
    _require_role(actor)
    cycle = db.query(PayrollCycle).filter(
        PayrollCycle.id == cycle_id,
        PayrollCycle.tenant_id == _tenant_id(actor),
    ).first()
    if cycle is None:
        raise HTTPException(status_code=404, detail="Payroll cycle not found.")
    return cycle


def update_payroll_cycle(db: Session, actor: User, cycle_id: int, data):
    _manager_or_admin(actor)
    cycle = get_payroll_cycle(db, actor, cycle_id)
    if cycle.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft payroll cycles can be edited.")
    values = _payload(data, exclude_unset=True)
    start = values.get("period_start", cycle.period_start)
    end = values.get("period_end", cycle.period_end)
    if end < start:
        raise HTTPException(status_code=422, detail="period_end cannot be earlier than period_start.")
    old_values = {key: getattr(cycle, key) for key in values}
    for key, value in values.items():
        setattr(cycle, key, value)
    db.flush()
    _audit(db, actor, "payroll_cycle_updated", "payroll_cycle", cycle.id, old_values=old_values, new_values=values)
    db.flush()
    return cycle


def _get_payroll_input(db: Session, actor: User, input_id: int) -> PayrollInput:
    item = db.query(PayrollInput).filter(
        PayrollInput.id == input_id,
        PayrollInput.tenant_id == _tenant_id(actor),
    ).first()
    if item is None:
        raise HTTPException(status_code=404, detail="Payroll input not found.")
    _employee(db, actor, item.user_id)
    return item


def list_payroll_inputs(
    db: Session,
    actor: User,
    user_id: Optional[int] = None,
    cycle_id: Optional[int] = None,
    status: Optional[str] = None,
):
    _require_role(actor)
    query = db.query(PayrollInput).filter(PayrollInput.tenant_id == _tenant_id(actor))
    if _role(actor) == EXECUTIVE_ROLE:
        query = query.filter(PayrollInput.user_id == actor.id)
    elif user_id is not None:
        _employee(db, actor, user_id)
        query = query.filter(PayrollInput.user_id == user_id)
    elif _role(actor) == MANAGER_ROLE:
        team_ids = [
            row.id for row in db.query(User.id).filter(
                User.tenant_id == _tenant_id(actor), User.manager_id == actor.id
            ).all()
        ]
        query = query.filter(PayrollInput.user_id.in_([actor.id, *team_ids]))
    if cycle_id is not None:
        query = query.filter(PayrollInput.payroll_cycle_id == cycle_id)
    if status:
        query = query.filter(PayrollInput.status == status)
    return query.order_by(PayrollInput.effective_date.desc(), PayrollInput.created_at.desc()).all()


def create_payroll_input(db: Session, actor: User, data):
    values = _payload(data)
    employee = _employee(db, actor, values["user_id"])
    if _role(actor) == EXECUTIVE_ROLE and employee.id != actor.id:
        raise HTTPException(status_code=403, detail="You can submit inputs only for yourself.")
    if values.get("payroll_cycle_id") is not None:
        get_payroll_cycle(db, actor, values["payroll_cycle_id"])
    component_id = values.get("payroll_component_id")
    if component_id is not None:
        component = _get_component(db, actor, component_id)
        if not component.is_active:
            raise HTTPException(status_code=422, detail="The selected payroll component is inactive.")
    item = PayrollInput(
        tenant_id=_tenant_id(actor),
        status="draft",
        created_by_user_id=actor.id,
        **values,
    )
    db.add(item)
    db.flush()
    _audit(db, actor, "payroll_input_created", "payroll_input", item.id, new_values={"user_id": employee.id, "amount": str(item.amount), "input_type": item.input_type})
    db.flush()
    return item


def update_payroll_input(db: Session, actor: User, input_id: int, data):
    item = _get_payroll_input(db, actor, input_id)
    if item.status not in {"draft", "rejected"}:
        raise HTTPException(status_code=409, detail="Only draft or rejected payroll inputs can be edited.")
    values = _payload(data, exclude_unset=True)
    if "user_id" in values:
        _employee(db, actor, values["user_id"])
    if values.get("payroll_cycle_id") is not None:
        get_payroll_cycle(db, actor, values["payroll_cycle_id"])
    if values.get("payroll_component_id") is not None:
        _get_component(db, actor, values["payroll_component_id"])
    old_values = {key: getattr(item, key) for key in values}
    for key, value in values.items():
        setattr(item, key, value)
    item.status = "draft"
    item.decision_reason = None
    db.flush()
    _audit(db, actor, "payroll_input_updated", "payroll_input", item.id, old_values=old_values, new_values=values)
    db.flush()
    return item


def submit_payroll_input(db: Session, actor: User, input_id: int):
    item = _get_payroll_input(db, actor, input_id)
    if item.status not in {"draft", "rejected"}:
        raise HTTPException(status_code=409, detail="This payroll input cannot be submitted in its current status.")
    if _role(actor) == EXECUTIVE_ROLE and item.user_id != actor.id:
        raise HTTPException(status_code=403, detail="You can submit inputs only for yourself.")
    item.status = "submitted"
    item.submitted_by_user_id = actor.id
    item.submitted_at = _now()
    item.decision_reason = None
    db.flush()
    _audit(db, actor, "payroll_input_submitted", "payroll_input", item.id)
    db.flush()
    return item


def decide_payroll_input(db: Session, actor: User, input_id: int, decision: str, reason: Optional[str] = None):
    _manager_or_admin(actor)
    item = _get_payroll_input(db, actor, input_id)
    if item.status != "submitted":
        raise HTTPException(status_code=409, detail="Only submitted payroll inputs can be reviewed.")
    if decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=422, detail="Decision must be approved or rejected.")
    item.decision_reason = reason
    if decision == "approved":
        item.status = "approved"
        item.approved_by_user_id = actor.id
        item.approved_at = _now()
    else:
        item.status = "rejected"
        item.rejected_by_user_id = actor.id
        item.rejected_at = _now()
    db.flush()
    _audit(db, actor, f"payroll_input_{decision}", "payroll_input", item.id, details=reason)
    db.flush()
    return item


def list_payroll_audit_logs(
    db: Session,
    actor: User,
    *,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    limit: int = 100,
):
    """Return tenant payroll audit history to the tenant Admin only."""
    if _role(actor) != ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Only the tenant Admin can view the complete payroll audit history.",
        )

    safe_limit = max(1, min(int(limit), 200))
    query = db.query(PayrollAuditLog).filter(
        PayrollAuditLog.tenant_id == _tenant_id(actor)
    )
    if entity_type:
        query = query.filter(PayrollAuditLog.entity_type == entity_type.strip())
    if entity_id:
        query = query.filter(PayrollAuditLog.entity_id == str(entity_id).strip())

    return query.order_by(
        PayrollAuditLog.created_at.desc(),
        PayrollAuditLog.id.desc(),
    ).limit(safe_limit).all()
