"""Payroll Inputs API routes.

All writes commit at the route boundary; failures roll back the request.
The router is gated by the tenant's Payroll Inputs module entitlement.
"""

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_enabled_module
from app.db.database import get_db
from app.models.user import User
from app.schemas.payroll import (
    EmployeeSalaryStructureCreate,
    EmployeeSalaryStructureResponse,
    EmployeeSalaryStructureUpdate,
    PayrollAuditLogResponse,
    PayrollComponentCreate,
    PayrollComponentResponse,
    PayrollComponentUpdate,
    PayrollCycleCreate,
    PayrollCycleResponse,
    PayrollCycleUpdate,
    PayrollDecisionRequest,
    PayrollFinalizeRequest,
    PayrollInputCreate,
    PayrollInputResponse,
    PayrollInputUpdate,
    PayrollRecordResponse,
)
from app.services.payroll_service import (
    approve_salary_structure,
    create_payroll_component,
    create_payroll_input,
    create_payroll_cycle,
    create_salary_structure,
    decide_payroll_input,
    list_payroll_components,
    list_payroll_audit_logs,
    list_payroll_inputs,
    list_payroll_cycles,
    list_salary_structures,
    submit_payroll_input,
    update_payroll_component,
    update_payroll_input,
    update_payroll_cycle,
    update_salary_structure,
)
from app.services.payroll_calculation_service import (
    approve_payroll_cycle,
    calculate_employee_payroll,
    finalize_payroll_cycle,
    get_payroll_cycle,
    process_payroll_cycle,
    submit_payroll_cycle_for_approval,
)

router = APIRouter(
    prefix="/payroll",
    tags=["Payroll Inputs"],
    dependencies=[Depends(require_enabled_module("payroll_inputs"))],
)


def _commit(db: Session, operation):
    try:
        result = operation()
        db.commit()
        if hasattr(result, "id"):
            db.refresh(result)
        return result
    except Exception:
        db.rollback()
        raise


@router.get("/components", response_model=list[PayrollComponentResponse])
def get_components(
    include_inactive: bool = Query(default=False),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_payroll_components(db, user, include_inactive)


@router.post("/components", response_model=PayrollComponentResponse)
def post_component(
    payload: PayrollComponentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: create_payroll_component(db, user, payload))


@router.patch("/components/{component_id}", response_model=PayrollComponentResponse)
def patch_component(
    component_id: int,
    payload: PayrollComponentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: update_payroll_component(db, user, component_id, payload))


@router.get("/salary-structures", response_model=list[EmployeeSalaryStructureResponse])
def get_salary_structures(
    employee_id: Optional[int] = Query(default=None, ge=1),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_salary_structures(db, user, user_id=employee_id, status=status)


@router.post("/salary-structures", response_model=EmployeeSalaryStructureResponse)
def post_salary_structure(
    payload: EmployeeSalaryStructureCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: create_salary_structure(db, user, payload))


@router.patch("/salary-structures/{structure_id}", response_model=EmployeeSalaryStructureResponse)
def patch_salary_structure(
    structure_id: int,
    payload: EmployeeSalaryStructureUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: update_salary_structure(db, user, structure_id, payload))


@router.post("/salary-structures/{structure_id}/approve", response_model=EmployeeSalaryStructureResponse)
def post_salary_structure_approval(
    structure_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: approve_salary_structure(db, user, structure_id))


@router.get("/cycles", response_model=list[PayrollCycleResponse])
def get_cycles(
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_payroll_cycles(db, user, status)


@router.post("/cycles", response_model=PayrollCycleResponse)
def post_cycle(
    payload: PayrollCycleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: create_payroll_cycle(db, user, payload))


@router.patch("/cycles/{cycle_id}", response_model=PayrollCycleResponse)
def patch_cycle(
    cycle_id: int,
    payload: PayrollCycleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: update_payroll_cycle(db, user, cycle_id, payload))


@router.post("/cycles/{cycle_id}/process")
def post_cycle_process(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    def operation():
        result = process_payroll_cycle(db, user, cycle_id)
        db.commit()
        return {
            "cycle": PayrollCycleResponse.model_validate(result["cycle"]),
            "records": [PayrollRecordResponse.model_validate(row) for row in result["records"]],
        }
    try:
        return operation()
    except Exception:
        db.rollback()
        raise


@router.post("/cycles/{cycle_id}/submit", response_model=PayrollCycleResponse)
def post_cycle_submit(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: submit_payroll_cycle_for_approval(db, user, cycle_id))


@router.post("/cycles/{cycle_id}/approve", response_model=PayrollCycleResponse)
def post_cycle_approve(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: approve_payroll_cycle(db, user, cycle_id))


@router.post("/cycles/{cycle_id}/finalize", response_model=PayrollCycleResponse)
def post_cycle_finalize(
    cycle_id: int,
    payload: PayrollFinalizeRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if not payload.confirm:
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="Explicit confirmation is required to finalize payroll.")
    return _commit(db, lambda: finalize_payroll_cycle(db, user, cycle_id))


@router.get("/cycles/{cycle_id}/records", response_model=list[PayrollRecordResponse])
def get_cycle_records(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from app.models.payroll_record import PayrollRecord
    get_payroll_cycle(db, user, cycle_id)
    query = db.query(PayrollRecord).filter(
        PayrollRecord.tenant_id == user.tenant_id,
        PayrollRecord.payroll_cycle_id == cycle_id,
    )
    role = str(user.role or "").strip().lower()
    if role == "executive":
        query = query.filter(PayrollRecord.user_id == user.id)
    elif role == "manager":
        from app.models.user import User as UserModel
        team_ids = [r.id for r in db.query(UserModel.id).filter(
            UserModel.tenant_id == user.tenant_id,
            UserModel.manager_id == user.id,
        ).all()]
        query = query.filter(PayrollRecord.user_id.in_([user.id, *team_ids]))
    return query.order_by(PayrollRecord.user_id).all()


@router.post("/cycles/{cycle_id}/employees/{employee_id}/calculate", response_model=PayrollRecordResponse)
def post_employee_calculation(
    cycle_id: int,
    employee_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: calculate_employee_payroll(db, user, cycle_id, employee_id))


@router.get("/inputs", response_model=list[PayrollInputResponse])
def get_inputs(
    employee_id: Optional[int] = Query(default=None, ge=1),
    cycle_id: Optional[int] = Query(default=None, ge=1),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_payroll_inputs(db, user, user_id=employee_id, cycle_id=cycle_id, status=status)


@router.post("/inputs", response_model=PayrollInputResponse)
def post_input(
    payload: PayrollInputCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: create_payroll_input(db, user, payload))


@router.patch("/inputs/{input_id}", response_model=PayrollInputResponse)
def patch_input(
    input_id: int,
    payload: PayrollInputUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: update_payroll_input(db, user, input_id, payload))


@router.post("/inputs/{input_id}/submit", response_model=PayrollInputResponse)
def post_input_submit(
    input_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: submit_payroll_input(db, user, input_id))


@router.post("/inputs/{input_id}/decision", response_model=PayrollInputResponse)
def post_input_decision(
    input_id: int,
    payload: PayrollDecisionRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return _commit(db, lambda: decide_payroll_input(
        db, user, input_id, payload.decision, payload.decision_reason
    ))


@router.get("/audit-logs", response_model=list[PayrollAuditLogResponse])
def get_payroll_audit_logs(
    entity_type: Optional[str] = Query(default=None, max_length=80),
    entity_id: Optional[str] = Query(default=None, max_length=80),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return list_payroll_audit_logs(
        db,
        user,
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
    )
