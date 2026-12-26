"""Payroll calculation and cycle processing.

AttendanceSummary is the attendance source of truth. Pending or review-required
attendance blocks calculation instead of being silently counted as absence.
This module never commits; callers own the transaction boundary.
"""

from __future__ import annotations

import ast
import operator
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.attendance_leave import AttendanceLeaveRequest, AttendanceLeaveType
from app.models.attendance_summary import AttendanceSummary
from app.models.employee_salary_structure import EmployeeSalaryStructure
from app.models.employee_salary_structure_component import EmployeeSalaryStructureComponent
from app.models.payroll_audit_log import PayrollAuditLog
from app.models.payroll_component import PayrollComponent
from app.models.payroll_cycle import PayrollCycle
from app.models.payroll_input import PayrollInput
from app.models.payroll_record import PayrollRecord
from app.models.payroll_record_component import PayrollRecordComponent
from app.models.user import User


CENT = Decimal("0.01")
ZERO = Decimal("0")


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(CENT, rounding=ROUND_HALF_UP)


def _now():
    return datetime.now(timezone.utc)


def _tenant(actor: User) -> int:
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="Tenant-scoped access is required.")
    return int(actor.tenant_id)


def _role(actor: User) -> str:
    return str(actor.role or "").strip().lower()


def _require_manager(actor: User):
    if _role(actor) not in {"admin", "manager"}:
        raise HTTPException(status_code=403, detail="Only a tenant Admin or Manager can process payroll.")


def _audit(db, actor, action, entity_type, entity_id, details=None):
    db.add(PayrollAuditLog(
        tenant_id=_tenant(actor),
        actor_user_id=actor.id,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=details,
    ))


def _cycle(db: Session, actor: User, cycle_id: int) -> PayrollCycle:
    cycle = db.query(PayrollCycle).filter(
        PayrollCycle.id == cycle_id,
        PayrollCycle.tenant_id == _tenant(actor),
    ).first()
    if cycle is None:
        raise HTTPException(status_code=404, detail="Payroll cycle not found.")
    return cycle


def get_payroll_cycle(db: Session, actor: User, cycle_id: int) -> PayrollCycle:
    """Fetch a payroll cycle while enforcing tenant isolation."""
    return _cycle(db, actor, cycle_id)


def _employee_allowed(db: Session, actor: User, employee_id: int) -> User:
    employee = db.query(User).filter(
        User.id == employee_id,
        User.tenant_id == _tenant(actor),
    ).first()
    if employee is None:
        raise HTTPException(status_code=404, detail="Employee not found in this tenant.")
    if _role(actor) == "manager" and employee.id != actor.id and employee.manager_id != actor.id:
        raise HTTPException(status_code=403, detail="Employee is outside your assigned team.")
    if _role(actor) == "executive" and employee.id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only your own payroll information.")
    return employee


# Formula grammar deliberately supports only numeric constants, names,
# parentheses and + - * / operators. No calls, attributes, indexing or eval.
_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARYOPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_formula(expression: str, variables: dict[str, Decimal]) -> Decimal:
    if not expression or len(expression) > 500:
        raise HTTPException(status_code=422, detail="Payroll formula is empty or too long.")
    try:
        root = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise HTTPException(status_code=422, detail="Invalid payroll formula syntax.") from exc

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return Decimal(str(node.value))
        if isinstance(node, ast.Name):
            if node.id not in variables:
                raise HTTPException(status_code=422, detail=f"Unknown payroll formula variable: {node.id}")
            return variables[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Div) and right == 0:
                raise HTTPException(status_code=422, detail="Payroll formula divides by zero.")
            return _BINOPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARYOPS:
            return _UNARYOPS[type(node.op)](visit(node.operand))
        raise HTTPException(status_code=422, detail="Payroll formula contains an unsupported operation.")

    try:
        result = visit(root)
    except (ArithmeticError, InvalidOperation) as exc:
        raise HTTPException(status_code=422, detail="Payroll formula could not be calculated.") from exc
    if not result.is_finite() or abs(result) > Decimal("999999999999"):
        raise HTTPException(status_code=422, detail="Payroll formula result is outside the supported range.")
    return result


def _attendance_totals(db: Session, tenant_id: int, user_id: int, start: date, end: date):
    rows = db.query(AttendanceSummary).filter(
        AttendanceSummary.tenant_id == tenant_id,
        AttendanceSummary.user_id == user_id,
        AttendanceSummary.business_date >= start,
        AttendanceSummary.business_date <= end,
    ).order_by(AttendanceSummary.business_date).all()

    if not rows:
        raise HTTPException(
            status_code=409,
            detail=(
                "Payroll is blocked: no attendance summaries exist for this employee "
                "in the payroll period. Finalize attendance first."
            ),
        )

    pending = [
        r for r in rows
        if r.status == "pending" or r.review_required or r.missing_check_out
    ]
    if pending:
        dates = ", ".join(r.business_date.isoformat() for r in pending[:5])
        raise HTTPException(
            status_code=409,
            detail=f"Payroll is blocked: attendance has pending, incomplete, or review-required days ({dates}). Resolve attendance review first.",
        )

    # Only dates represented by finalized attendance summaries contribute to
    # working-day denominator. Holidays/week-offs are excluded explicitly.
    eligible = [r for r in rows if r.status not in {"holiday", "week_off"}]
    working_days = Decimal(len(eligible))
    present_days = Decimal("0")
    absent_days = Decimal("0")
    overtime_minutes = 0

    for row in eligible:
        if row.status == "present":
            present_days += Decimal("1")
        elif row.status == "half_day":
            present_days += Decimal("0.5")
            absent_days += Decimal("0.5")
        elif row.status == "absent":
            absent_days += Decimal("1")
        elif row.status == "on_leave":
            # Paid/unpaid leave is classified from approved leave requests below.
            pass
        else:
            raise HTTPException(
                status_code=409,
                detail=f"Unsupported finalized attendance status '{row.status}' on {row.business_date}.",
            )
        overtime_minutes += int(row.overtime_minutes or 0)

    leave_rows = (
        db.query(AttendanceLeaveRequest, AttendanceLeaveType)
        .join(
            AttendanceLeaveType,
            (AttendanceLeaveType.id == AttendanceLeaveRequest.leave_type_id)
            & (AttendanceLeaveType.tenant_id == AttendanceLeaveRequest.tenant_id),
        )
        .filter(
            AttendanceLeaveRequest.tenant_id == tenant_id,
            AttendanceLeaveRequest.user_id == user_id,
            AttendanceLeaveRequest.status == "approved",
            AttendanceLeaveRequest.start_date <= end,
            AttendanceLeaveRequest.end_date >= start,
        )
        .all()
    )
    paid_leave_days = ZERO
    unpaid_leave_days = ZERO
    for leave, leave_type in leave_rows:
        overlap_start = max(start, leave.start_date)
        overlap_end = min(end, leave.end_date)
        overlap_days = (overlap_end - overlap_start).days + 1
        requested_days = Decimal(str(leave.total_days or 0))
        full_span = (leave.end_date - leave.start_date).days + 1
        prorated_days = (requested_days * Decimal(overlap_days) / Decimal(full_span))
        if leave_type.is_paid:
            paid_leave_days += prorated_days
        else:
            unpaid_leave_days += prorated_days

    # on_leave attendance rows are not counted as paid until matched with
    # approved leave. Pending/rejected leave never earns paid-day credit.
    on_leave_count = sum(1 for r in eligible if r.status == "on_leave")
    approved_leave_credit = min(paid_leave_days, Decimal(on_leave_count))
    paid_days = min(working_days, present_days + approved_leave_credit)
    # Unpaid approved leave and absent/half-day fractions reduce paid days.
    lop_days = max(ZERO, working_days - paid_days)
    return {
        "working_days": working_days,
        "paid_days": paid_days,
        "lop_days": lop_days,
        "overtime_minutes": overtime_minutes,
        "attendance_summary_count": len(rows),
        "paid_leave_days": paid_leave_days,
        "unpaid_leave_days": unpaid_leave_days,
    }


def _resolve_base(name: Optional[str], totals: dict, calculated: dict) -> Decimal:
    key = (name or "basic").strip().lower()
    if key in calculated:
        return calculated[key]
    if key in {"gross", "gross_earnings"}:
        return sum(calculated.values(), ZERO)
    if key in {"ctc", "monthly_ctc"}:
        return totals["monthly_ctc"]
    if key in {"basic", "basic_salary"}:
        return calculated.get("basic", totals["monthly_ctc"])
    raise HTTPException(status_code=422, detail=f"Unknown payroll calculation base: {key}")


def _calculate_component(component, allocation, totals, calculated):
    calc_type = (allocation.calculation_type or component.calculation_type or "fixed").lower()
    amount = allocation.amount if allocation.amount is not None else component.amount
    percentage = allocation.percentage if allocation.percentage is not None else component.percentage
    formula = allocation.formula_expression or component.formula_expression
    base_name = allocation.calculation_base or component.calculation_base

    if calc_type == "fixed":
        if amount is None:
            raise HTTPException(status_code=422, detail=f"Fixed component {component.component_code} has no amount.")
        result = Decimal(str(amount))
    elif calc_type == "percentage":
        if percentage is None:
            raise HTTPException(status_code=422, detail=f"Percentage component {component.component_code} has no percentage.")
        base = _resolve_base(base_name, totals, calculated)
        result = base * Decimal(str(percentage)) / Decimal("100")
    elif calc_type == "formula":
        result = _safe_formula(formula or "", {
            **calculated,
            "monthly_ctc": totals["monthly_ctc"],
            "working_days": totals["working_days"],
            "paid_days": totals["paid_days"],
            "lop_days": totals["lop_days"],
            "overtime_minutes": Decimal(totals["overtime_minutes"]),
        })
    else:
        raise HTTPException(status_code=422, detail=f"Unsupported calculation type: {calc_type}")
    return _money(result), calc_type, base_name


def calculate_employee_payroll(db: Session, actor: User, cycle_id: int, user_id: int):
    """Create/update a draft payroll record for one employee in a draft cycle."""
    _require_manager(actor)
    cycle = _cycle(db, actor, cycle_id)
    if cycle.status not in {"draft", "processing"}:
        raise HTTPException(status_code=409, detail="Payroll records can only be calculated in a draft or processing cycle.")
    employee = _employee_allowed(db, actor, user_id)

    structure = db.query(EmployeeSalaryStructure).filter(
        EmployeeSalaryStructure.tenant_id == _tenant(actor),
        EmployeeSalaryStructure.user_id == employee.id,
        EmployeeSalaryStructure.status == "active",
        EmployeeSalaryStructure.effective_from <= cycle.period_end,
        (EmployeeSalaryStructure.effective_to.is_(None) | (EmployeeSalaryStructure.effective_to >= cycle.period_start)),
    ).order_by(EmployeeSalaryStructure.effective_from.desc(), EmployeeSalaryStructure.version_number.desc()).first()
    if structure is None:
        raise HTTPException(status_code=409, detail="No approved salary structure covers this payroll period.")
    if structure.effective_from > cycle.period_start or (
        structure.effective_to is not None and structure.effective_to < cycle.period_end
    ):
        raise HTTPException(status_code=409, detail="Salary structure covers only part of the payroll period. Split-period salary proration is not configured.")

    attendance = _attendance_totals(db, _tenant(actor), employee.id, cycle.period_start, cycle.period_end)
    monthly_ctc = Decimal(str(structure.monthly_ctc or 0))
    if monthly_ctc <= 0:
        raise HTTPException(status_code=422, detail="Salary structure must contain a positive monthly_ctc for this calculation.")
    attendance["monthly_ctc"] = monthly_ctc

    existing = db.query(PayrollRecord).filter(
        PayrollRecord.tenant_id == _tenant(actor),
        PayrollRecord.payroll_cycle_id == cycle.id,
        PayrollRecord.user_id == employee.id,
    ).first()
    if existing and existing.status in {"approved", "finalized"}:
        raise HTTPException(status_code=409, detail="Approved or finalized payroll records are immutable.")
    if existing:
        db.query(PayrollRecordComponent).filter(
            PayrollRecordComponent.tenant_id == _tenant(actor),
            PayrollRecordComponent.payroll_record_id == existing.id,
        ).delete(synchronize_session=False)
        record = existing
        record.salary_structure_id = structure.id
        record.status = "draft"
    else:
        record = PayrollRecord(
            tenant_id=_tenant(actor),
            payroll_cycle_id=cycle.id,
            user_id=employee.id,
            salary_structure_id=structure.id,
            status="draft",
        )
        db.add(record)
        db.flush()

    lines = db.query(EmployeeSalaryStructureComponent).filter(
        EmployeeSalaryStructureComponent.tenant_id == _tenant(actor),
        EmployeeSalaryStructureComponent.salary_structure_id == structure.id,
    ).order_by(EmployeeSalaryStructureComponent.display_order, EmployeeSalaryStructureComponent.id).all()
    calculated = {}
    earnings = ZERO
    deductions = ZERO
    recurring_earnings = ZERO
    recurring_deductions = ZERO
    line_no = 0

    for allocation in lines:
        component = db.query(PayrollComponent).filter(
            PayrollComponent.id == allocation.payroll_component_id,
            PayrollComponent.tenant_id == _tenant(actor),
            PayrollComponent.is_active.is_(True),
        ).first()
        if component is None:
            raise HTTPException(status_code=409, detail="A salary structure references a missing or inactive payroll component.")
        value, calc_type, base_name = _calculate_component(component, allocation, attendance, calculated)
        line_no += 1
        if component.component_type == "earning":
            earnings += value
            recurring_earnings += value
            calculated[component.component_code.lower()] = value
            calculated[component.component_name.lower().replace(" ", "_")] = value
        elif component.component_type == "deduction":
            deductions += value
            recurring_deductions += value
        else:
            raise HTTPException(status_code=422, detail=f"Invalid component type for {component.component_code}.")
        db.add(PayrollRecordComponent(
            tenant_id=_tenant(actor),
            payroll_record_id=record.id,
            payroll_component_id=component.id,
            component_code=component.component_code,
            component_name=component.component_name,
            component_type=component.component_type,
            calculation_type=calc_type,
            calculation_base=base_name,
            rate=value,
            quantity=Decimal("1"),
            amount=value,
            line_number=line_no,
            description=component.description,
        ))

    # Approved variable inputs in the cycle are included once, and are linked
    # to the resulting payroll record after all lines have been validated.
    inputs = db.query(PayrollInput).filter(
        PayrollInput.tenant_id == _tenant(actor),
        PayrollInput.user_id == employee.id,
        PayrollInput.status == "approved",
        or_(
            PayrollInput.applied_payroll_record_id.is_(None),
            PayrollInput.applied_payroll_record_id == record.id,
        ),
        PayrollInput.effective_date >= cycle.period_start,
        PayrollInput.effective_date <= cycle.period_end,
    ).all()
    for item in inputs:
        value = _money(item.amount)
        line_no += 1
        is_deduction = item.input_type == "deduction"
        component = None
        if item.payroll_component_id:
            component = db.query(PayrollComponent).filter(
                PayrollComponent.id == item.payroll_component_id,
                PayrollComponent.tenant_id == _tenant(actor),
            ).first()
        component_type = "deduction" if is_deduction else "earning"
        if component and component.component_type in {"earning", "deduction"}:
            component_type = component.component_type
        if component_type == "deduction":
            deductions += value
        else:
            earnings += value
        db.add(PayrollRecordComponent(
            tenant_id=_tenant(actor),
            payroll_record_id=record.id,
            payroll_component_id=component.id if component else None,
            component_code=item.input_code or (component.component_code if component else item.input_type.upper()),
            component_name=item.title,
            component_type=component_type,
            calculation_type="fixed",
            rate=value,
            quantity=Decimal("1"),
            amount=value,
            line_number=line_no,
            description=item.description,
        ))
        # Reserve the input for this payroll record while keeping it approved.
        # It becomes "applied" only when the entire cycle is finalized.
        item.applied_payroll_record_id = record.id

    # Prorate only recurring salary-structure lines. Approved one-time inputs
    # (bonus, commission, reimbursement, deductions) retain their full value.
    if attendance["working_days"] > 0:
        factor = attendance["paid_days"] / attendance["working_days"]
        variable_earnings = earnings - recurring_earnings
        variable_deductions = deductions - recurring_deductions
        earnings = _money(recurring_earnings * factor + variable_earnings)
        deductions = _money(recurring_deductions * factor + variable_deductions)

    net = max(ZERO, _money(earnings - deductions))
    record.currency = structure.currency or "INR"
    record.working_days = attendance["working_days"]
    record.paid_days = attendance["paid_days"]
    record.lop_days = attendance["lop_days"]
    record.overtime_minutes = attendance["overtime_minutes"]
    record.gross_earnings = _money(earnings)
    record.total_deductions = _money(deductions)
    record.net_pay = net
    record.component_snapshot = {
        "salary_structure_id": structure.id,
        "salary_structure_version": structure.version_number,
        "monthly_ctc": str(monthly_ctc),
        "lines": [
            {"code": line.component_code, "name": line.component_name,
             "type": line.component_type, "amount": str(line.amount)}
            for line in db.query(PayrollRecordComponent).filter(
                PayrollRecordComponent.tenant_id == _tenant(actor),
                PayrollRecordComponent.payroll_record_id == record.id,
            ).order_by(PayrollRecordComponent.line_number).all()
        ],
    }
    record.source_snapshot = {
        "attendance": {key: str(value) for key, value in attendance.items()},
        "payroll_input_ids": [item.id for item in inputs],
        "proration_method": "paid_days_divided_by_finalized_working_days_for_recurring_salary_lines_only",
    }
    record.calculated_at = _now()
    db.flush()
    _audit(db, actor, "payroll_record_calculated", "payroll_record", record.id)
    db.flush()
    return record


def process_payroll_cycle(db: Session, actor: User, cycle_id: int):
    """Calculate records for active employees with effective salary structures."""
    _require_manager(actor)
    cycle = _cycle(db, actor, cycle_id)
    if cycle.status not in {"draft", "processing"}:
        raise HTTPException(status_code=409, detail="This payroll cycle cannot be processed.")
    employees = db.query(User).join(
        EmployeeSalaryStructure,
        (EmployeeSalaryStructure.user_id == User.id)
        & (EmployeeSalaryStructure.tenant_id == User.tenant_id),
    ).filter(
        User.tenant_id == _tenant(actor),
        EmployeeSalaryStructure.tenant_id == _tenant(actor),
        EmployeeSalaryStructure.status == "active",
        EmployeeSalaryStructure.effective_from <= cycle.period_end,
        (EmployeeSalaryStructure.effective_to.is_(None) | (EmployeeSalaryStructure.effective_to >= cycle.period_start)),
    ).distinct().all()

    if _role(actor) == "manager":
        employees = [e for e in employees if e.id == actor.id or e.manager_id == actor.id]
    if not employees:
        raise HTTPException(status_code=409, detail="No employees with an active salary structure cover this payroll period.")

    cycle.status = "processing"
    db.flush()
    results = []
    for employee in employees:
        results.append(calculate_employee_payroll(db, actor, cycle.id, employee.id))
    cycle.employee_count = len(results)
    cycle.status = "review"
    db.flush()
    _audit(db, actor, "payroll_cycle_processed", "payroll_cycle", cycle.id, details=f"Calculated {len(results)} employee records.")
    db.flush()
    return {"cycle": cycle, "records": results}


def submit_payroll_cycle_for_approval(db: Session, actor: User, cycle_id: int):
    _require_manager(actor)
    cycle = _cycle(db, actor, cycle_id)
    if cycle.status != "review":
        raise HTTPException(status_code=409, detail="Only a processed cycle in review can be submitted for approval.")
    records = db.query(PayrollRecord).filter(
        PayrollRecord.tenant_id == _tenant(actor),
        PayrollRecord.payroll_cycle_id == cycle.id,
    ).all()
    if not records:
        raise HTTPException(status_code=409, detail="The payroll cycle has no calculated records.")
    if any(record.status != "draft" for record in records):
        raise HTTPException(status_code=409, detail="All payroll records must be in draft status before approval.")
    for record in records:
        record.status = "review"
    db.flush()
    _audit(db, actor, "payroll_cycle_submitted_for_approval", "payroll_cycle", cycle.id)
    db.flush()
    return cycle


def approve_payroll_cycle(db: Session, actor: User, cycle_id: int):
    if _role(actor) != "admin":
        raise HTTPException(status_code=403, detail="Only the tenant Admin can approve a payroll cycle.")
    cycle = _cycle(db, actor, cycle_id)
    if cycle.status != "review":
        raise HTTPException(status_code=409, detail="Only a cycle in review can be approved.")
    records = db.query(PayrollRecord).filter(
        PayrollRecord.tenant_id == _tenant(actor),
        PayrollRecord.payroll_cycle_id == cycle.id,
    ).all()
    if not records or any(record.status != "review" for record in records):
        raise HTTPException(status_code=409, detail="Every payroll record must be in review before cycle approval.")
    for record in records:
        record.status = "approved"
        record.approved_by_user_id = actor.id
        record.approved_at = _now()
    cycle.status = "approved"
    cycle.approved_by_user_id = actor.id
    cycle.approved_at = _now()
    db.flush()
    _audit(db, actor, "payroll_cycle_approved", "payroll_cycle", cycle.id)
    db.flush()
    return cycle


def finalize_payroll_cycle(db: Session, actor: User, cycle_id: int):
    if _role(actor) != "admin":
        raise HTTPException(status_code=403, detail="Only the tenant Admin can finalize payroll.")
    cycle = _cycle(db, actor, cycle_id)
    if cycle.status != "approved":
        raise HTTPException(status_code=409, detail="Only an approved payroll cycle can be finalized.")
    records = db.query(PayrollRecord).filter(
        PayrollRecord.tenant_id == _tenant(actor),
        PayrollRecord.payroll_cycle_id == cycle.id,
    ).all()
    if not records or any(record.status != "approved" for record in records):
        raise HTTPException(status_code=409, detail="Every payroll record must be approved before finalization.")
    now = _now()
    record_ids = [record.id for record in records]
    linked_inputs = db.query(PayrollInput).filter(
        PayrollInput.tenant_id == _tenant(actor),
        PayrollInput.applied_payroll_record_id.in_(record_ids),
        PayrollInput.status == "approved",
    ).all()
    for item in linked_inputs:
        item.status = "applied"
        item.applied_at = now

    for record in records:
        record.status = "finalized"
        record.finalized_by_user_id = actor.id
        record.finalized_at = now
    cycle.status = "finalized"
    cycle.finalized_by_user_id = actor.id
    cycle.finalized_at = now
    db.flush()
    _audit(db, actor, "payroll_cycle_finalized", "payroll_cycle", cycle.id)
    db.flush()
    return cycle
