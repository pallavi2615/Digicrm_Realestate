"""Tenant-safe service functions for Performance & Appraisals and bank details."""

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE, MANAGER_ROLE, SUPER_ADMIN_ROLE
from app.core.communication_security import encrypt_credentials, decrypt_credentials
from app.models.user import User
from app.models.performance_review import (
    PerformanceReviewCycle,
    PerformanceGoal,
    PerformanceReview,
    PerformanceReviewGoal,
    PerformanceFeedback,
)
from app.models.employee_bank_account import EmployeeBankAccount


def _require_tenant(actor: User) -> int:
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant account is required.")
    return actor.tenant_id


def _require_admin(actor: User) -> int:
    tenant_id = _require_tenant(actor)
    if actor.role != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only the Tenant Admin can perform this action.")
    return tenant_id


def _require_employee_role(actor: User) -> int:
    tenant_id = _require_tenant(actor)
    if actor.role not in (ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE):
        raise HTTPException(status_code=403, detail="This role cannot access Performance & Appraisals.")
    return tenant_id


def _get_tenant_user(db: Session, tenant_id: int, employee_id: int) -> User:
    employee = (
        db.query(User)
        .filter(User.id == employee_id, User.tenant_id == tenant_id, User.status == "active")
        .first()
    )
    if not employee:
        raise HTTPException(status_code=404, detail="Employee not found in this tenant.")
    return employee


def _require_team_member(db: Session, actor: User, employee_id: int) -> User:
    tenant_id = _require_employee_role(actor)
    employee = _get_tenant_user(db, tenant_id, employee_id)
    if actor.role == MANAGER_ROLE and employee.manager_id != actor.id:
        raise HTTPException(status_code=403, detail="You can access performance records only for your assigned team.")
    if actor.role == EXECUTIVE_ROLE and employee.id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only your own performance records.")
    return employee


def list_review_cycles(db: Session, actor: User):
    tenant_id = _require_employee_role(actor)
    query = db.query(PerformanceReviewCycle).filter(
        PerformanceReviewCycle.tenant_id == tenant_id
    )
    if actor.role == EXECUTIVE_ROLE:
        query = query.filter(PerformanceReviewCycle.status.in_(["active", "closed"]))
    return query.order_by(PerformanceReviewCycle.period_start.desc()).all()


def create_review_cycle(db: Session, actor: User, payload):
    tenant_id = _require_admin(actor)
    if payload.period_end < payload.period_start:
        raise HTTPException(status_code=422, detail="Review period end cannot be before start.")
    cycle = PerformanceReviewCycle(
        tenant_id=tenant_id,
        created_by_user_id=actor.id,
        status="draft",
        **payload.model_dump(),
    )
    db.add(cycle)
    db.commit()
    db.refresh(cycle)
    return cycle


def update_review_cycle(db: Session, actor: User, cycle_id: int, payload):
    tenant_id = _require_admin(actor)
    cycle = db.query(PerformanceReviewCycle).filter(
        PerformanceReviewCycle.id == cycle_id,
        PerformanceReviewCycle.tenant_id == tenant_id,
    ).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Review cycle not found.")
    if cycle.status in ("closed", "cancelled"):
        raise HTTPException(status_code=409, detail="Closed or cancelled cycles cannot be edited.")
    values = payload.model_dump(exclude_unset=True)
    start = values.get("period_start", cycle.period_start)
    end = values.get("period_end", cycle.period_end)
    if end < start:
        raise HTTPException(status_code=422, detail="Review period end cannot be before start.")
    for key, value in values.items():
        setattr(cycle, key, value)
    db.commit()
    db.refresh(cycle)
    return cycle


def launch_review_cycle(db: Session, actor: User, cycle_id: int):
    tenant_id = _require_admin(actor)
    cycle = db.query(PerformanceReviewCycle).filter(
        PerformanceReviewCycle.id == cycle_id,
        PerformanceReviewCycle.tenant_id == tenant_id,
    ).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Review cycle not found.")
    if cycle.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft cycles can be launched.")

    employees = db.query(User).filter(
        User.tenant_id == tenant_id,
        User.status == "active",
        User.role.in_([MANAGER_ROLE, EXECUTIVE_ROLE]),
    ).all()
    now = datetime.now(timezone.utc)
    for employee in employees:
        existing = db.query(PerformanceReview.id).filter(
            PerformanceReview.tenant_id == tenant_id,
            PerformanceReview.cycle_id == cycle.id,
            PerformanceReview.employee_id == employee.id,
        ).first()
        if existing:
            continue
        reviewer_id = employee.manager_id
        if reviewer_id:
            manager = db.query(User.id).filter(
                User.id == reviewer_id,
                User.tenant_id == tenant_id,
                User.role == MANAGER_ROLE,
                User.status == "active",
            ).first()
            if not manager:
                reviewer_id = None
        db.add(PerformanceReview(
            tenant_id=tenant_id,
            cycle_id=cycle.id,
            employee_id=employee.id,
            reviewer_id=reviewer_id,
            status="self_assessment",
        ))
    cycle.status = "active"
    cycle.launched_at = now
    db.commit()
    db.refresh(cycle)
    return cycle


def close_review_cycle(db: Session, actor: User, cycle_id: int):
    tenant_id = _require_admin(actor)
    cycle = db.query(PerformanceReviewCycle).filter(
        PerformanceReviewCycle.id == cycle_id,
        PerformanceReviewCycle.tenant_id == tenant_id,
    ).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Review cycle not found.")
    if cycle.status != "active":
        raise HTTPException(status_code=409, detail="Only active cycles can be closed.")
    cycle.status = "closed"
    cycle.closed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cycle)
    return cycle


def list_goals(db: Session, actor: User, employee_id=None, status=None):
    tenant_id = _require_employee_role(actor)
    target_id = actor.id if actor.role == EXECUTIVE_ROLE else employee_id
    query = db.query(PerformanceGoal).filter(PerformanceGoal.tenant_id == tenant_id)
    if target_id is not None:
        _require_team_member(db, actor, target_id)
        query = query.filter(PerformanceGoal.employee_id == target_id)
    elif actor.role == MANAGER_ROLE:
        team_ids = db.query(User.id).filter(
            User.tenant_id == tenant_id, User.manager_id == actor.id
        )
        query = query.filter(PerformanceGoal.employee_id.in_(team_ids))
    if status:
        query = query.filter(PerformanceGoal.status == status)
    return query.order_by(PerformanceGoal.due_date.asc(), PerformanceGoal.created_at.desc()).all()


def create_goal(db: Session, actor: User, payload):
    tenant_id = _require_employee_role(actor)
    employee_id = payload.employee_id
    if actor.role == EXECUTIVE_ROLE:
        if employee_id != actor.id:
            raise HTTPException(status_code=403, detail="You can create goals only for yourself.")
        # Employees may propose/update their own goals; Admin/Manager assigns formal goals.
        raise HTTPException(status_code=403, detail="Ask your Manager or Admin to assign a formal performance goal.")
    if actor.role == MANAGER_ROLE:
        _require_team_member(db, actor, employee_id)
    else:
        _get_tenant_user(db, tenant_id, employee_id)
    values = payload.model_dump(exclude={"employee_id"})
    goal = PerformanceGoal(
        tenant_id=tenant_id,
        employee_id=employee_id,
        created_by_user_id=actor.id,
        status="not_started",
        **values,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return goal


def update_goal(db: Session, actor: User, goal_id: int, payload):
    tenant_id = _require_employee_role(actor)
    goal = db.query(PerformanceGoal).filter(
        PerformanceGoal.id == goal_id,
        PerformanceGoal.tenant_id == tenant_id,
    ).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Goal not found.")
    _require_team_member(db, actor, goal.employee_id)
    values = payload.model_dump(exclude_unset=True)
    if actor.role == EXECUTIVE_ROLE:
        allowed = {"achieved_value", "employee_notes", "status"}
        if set(values) - allowed:
            raise HTTPException(status_code=403, detail="You can update only your goal progress and employee notes.")
    elif actor.role == MANAGER_ROLE:
        allowed = {"achieved_value", "manager_notes", "status"}
        if set(values) - allowed:
            raise HTTPException(status_code=403, detail="Managers can update team goal progress and manager notes only.")
    for key, value in values.items():
        setattr(goal, key, value)
    if values.get("status") == "completed" and not goal.completed_at:
        goal.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(goal)
    return goal


def list_reviews(db: Session, actor: User, cycle_id=None, employee_id=None, status=None):
    tenant_id = _require_employee_role(actor)
    query = db.query(PerformanceReview).options(
        joinedload(PerformanceReview.cycle)
    ).filter(PerformanceReview.tenant_id == tenant_id)
    if actor.role == EXECUTIVE_ROLE:
        query = query.filter(PerformanceReview.employee_id == actor.id)
    elif actor.role == MANAGER_ROLE:
        query = query.filter(PerformanceReview.reviewer_id == actor.id)
        if employee_id:
            query = query.filter(PerformanceReview.employee_id == employee_id)
    elif employee_id:
        query = query.filter(PerformanceReview.employee_id == employee_id)
    if cycle_id:
        query = query.filter(PerformanceReview.cycle_id == cycle_id)
    if status:
        query = query.filter(PerformanceReview.status == status)
    return query.order_by(PerformanceReview.created_at.desc()).all()


def get_review(db: Session, actor: User, review_id: int):
    tenant_id = _require_employee_role(actor)
    review = db.query(PerformanceReview).filter(
        PerformanceReview.id == review_id,
        PerformanceReview.tenant_id == tenant_id,
    ).first()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if actor.role == EXECUTIVE_ROLE and review.employee_id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only your own review.")
    if actor.role == MANAGER_ROLE and review.reviewer_id != actor.id:
        raise HTTPException(status_code=403, detail="You can access only reviews assigned to you.")
    return review


def submit_self_assessment(db: Session, actor: User, review_id: int, payload):
    review = get_review(db, actor, review_id)
    if actor.role != EXECUTIVE_ROLE or review.employee_id != actor.id:
        raise HTTPException(status_code=403, detail="Only the employee can submit their self-assessment.")
    if review.status not in ("self_assessment", "not_started"):
        raise HTTPException(status_code=409, detail="Self-assessment is not open.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(review, key, value)
    review.employee_submitted_at = datetime.now(timezone.utc)
    review.status = "manager_review"
    db.commit()
    db.refresh(review)
    return review


def submit_manager_assessment(db: Session, actor: User, review_id: int, payload):
    review = get_review(db, actor, review_id)
    if actor.role != MANAGER_ROLE or review.reviewer_id != actor.id:
        raise HTTPException(status_code=403, detail="Only the assigned Manager can submit this assessment.")
    if review.status != "manager_review":
        raise HTTPException(status_code=409, detail="This review is not ready for Manager assessment.")
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(review, key, value)
    review.manager_submitted_at = datetime.now(timezone.utc)
    review.status = "admin_review"
    db.commit()
    db.refresh(review)
    return review


def finalize_review(db: Session, actor: User, review_id: int, payload):
    tenant_id = _require_admin(actor)
    review = db.query(PerformanceReview).filter(
        PerformanceReview.id == review_id,
        PerformanceReview.tenant_id == tenant_id,
    ).first()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found.")
    if review.status != "admin_review":
        raise HTTPException(status_code=409, detail="Only Manager-reviewed appraisals can be finalized.")
    review.final_rating = payload.final_rating
    review.final_comments = payload.final_comments
    review.finalized_by_user_id = actor.id
    review.finalized_at = datetime.now(timezone.utc)
    review.status = "finalized"
    db.commit()
    db.refresh(review)
    return review


def acknowledge_review(db: Session, actor: User, review_id: int, payload):
    review = get_review(db, actor, review_id)
    if actor.role != EXECUTIVE_ROLE or review.employee_id != actor.id:
        raise HTTPException(status_code=403, detail="Only the employee can acknowledge their review.")
    if review.status != "finalized":
        raise HTTPException(status_code=409, detail="Only finalized reviews can be acknowledged.")
    review.acknowledged_at = datetime.now(timezone.utc)
    review.employee_acknowledgement_note = payload.employee_acknowledgement_note
    review.status = "acknowledged"
    db.commit()
    db.refresh(review)
    return review


def list_feedback(db: Session, actor: User, employee_id=None):
    tenant_id = _require_employee_role(actor)
    query = db.query(PerformanceFeedback).filter(PerformanceFeedback.tenant_id == tenant_id)
    if actor.role == EXECUTIVE_ROLE:
        query = query.filter(
            PerformanceFeedback.employee_id == actor.id,
            PerformanceFeedback.visibility == "employee",
        )
    elif actor.role == MANAGER_ROLE:
        team_ids = db.query(User.id).filter(
            User.tenant_id == tenant_id, User.manager_id == actor.id
        )
        query = query.filter(PerformanceFeedback.employee_id.in_(team_ids))
        query = query.filter(PerformanceFeedback.visibility == "employee")
        if employee_id:
            query = query.filter(PerformanceFeedback.employee_id == employee_id)
    elif employee_id:
        query = query.filter(PerformanceFeedback.employee_id == employee_id)
    return query.order_by(PerformanceFeedback.created_at.desc()).all()


def create_feedback(db: Session, actor: User, payload):
    tenant_id = _require_employee_role(actor)
    employee = _require_team_member(db, actor, payload.employee_id)
    if actor.role == EXECUTIVE_ROLE:
        raise HTTPException(status_code=403, detail="Employees cannot create formal performance feedback.")
    if payload.visibility == "private_admin" and actor.role != ADMIN_ROLE:
        raise HTTPException(status_code=403, detail="Only Admin can create private feedback.")
    feedback = PerformanceFeedback(
        tenant_id=tenant_id,
        author_id=actor.id,
        **payload.model_dump(),
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return feedback


# ---------------------------------------------------------------------------
# Bank account privacy boundary:
# - Executive can create/update/read only their own masked bank details.
# - Manager has no access to bank account records, including their team.
# - Tenant Admin can read full details and tenant-scoped bank records.
# ---------------------------------------------------------------------------

def get_my_bank_account(db: Session, actor: User):
    tenant_id = _require_tenant(actor)
    if actor.role != EXECUTIVE_ROLE:
        raise HTTPException(status_code=403, detail="This endpoint is for Executive self-service.")
    return db.query(EmployeeBankAccount).filter(
        EmployeeBankAccount.tenant_id == tenant_id,
        EmployeeBankAccount.employee_id == actor.id,
    ).first()


def save_my_bank_account(db: Session, actor: User, payload):
    tenant_id = _require_tenant(actor)
    if actor.role != EXECUTIVE_ROLE:
        raise HTTPException(status_code=403, detail="Only an Executive can edit their own bank details here.")
    existing = db.query(EmployeeBankAccount).filter(
        EmployeeBankAccount.tenant_id == tenant_id,
        EmployeeBankAccount.employee_id == actor.id,
    ).first()
    account_number = payload.account_number
    encrypted = encrypt_credentials({"account_number": account_number})
    values = {
        "account_holder_name": payload.account_holder_name.strip(),
        "bank_name": payload.bank_name.strip(),
        "account_number_encrypted": encrypted,
        "account_number_last4": account_number[-4:],
        "ifsc_code": payload.ifsc_code.strip().upper(),
        "account_type": payload.account_type,
        "updated_by_user_id": actor.id,
    }
    if existing:
        for key, value in values.items():
            setattr(existing, key, value)
        record = existing
    else:
        record = EmployeeBankAccount(
            tenant_id=tenant_id,
            employee_id=actor.id,
            created_by_user_id=actor.id,
            **values,
        )
        db.add(record)
    db.commit()
    db.refresh(record)
    return record


def list_bank_accounts_for_admin(db: Session, actor: User):
    tenant_id = _require_admin(actor)
    rows = db.query(EmployeeBankAccount).filter(
        EmployeeBankAccount.tenant_id == tenant_id
    ).order_by(EmployeeBankAccount.updated_at.desc()).all()
    result = []
    for row in rows:
        try:
            decrypted = decrypt_credentials(row.account_number_encrypted)
            account_number = decrypted.get("account_number")
        except (RuntimeError, ValueError, TypeError):
            raise HTTPException(status_code=500, detail="Unable to decrypt employee bank details. Verify the configured encryption key.")
        result.append({
            "id": row.id,
            "tenant_id": row.tenant_id,
            "employee_id": row.employee_id,
            "account_holder_name": row.account_holder_name,
            "bank_name": row.bank_name,
            "account_number_last4": row.account_number_last4,
            "account_number": account_number,
            "ifsc_code": row.ifsc_code,
            "account_type": row.account_type,
            "created_at": row.created_at,
            "updated_at": row.updated_at,
        })
    return result


def get_bank_account_for_admin(db: Session, actor: User, employee_id: int):
    tenant_id = _require_admin(actor)
    row = db.query(EmployeeBankAccount).filter(
        EmployeeBankAccount.tenant_id == tenant_id,
        EmployeeBankAccount.employee_id == employee_id,
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Employee bank details not found.")
    try:
        account_number = decrypt_credentials(row.account_number_encrypted).get("account_number")
    except (RuntimeError, ValueError, TypeError):
        raise HTTPException(status_code=500, detail="Unable to decrypt employee bank details. Verify the configured encryption key.")
    return {
        "id": row.id,
        "tenant_id": row.tenant_id,
        "employee_id": row.employee_id,
        "account_holder_name": row.account_holder_name,
        "bank_name": row.bank_name,
        "account_number_last4": row.account_number_last4,
        "account_number": account_number,
        "ifsc_code": row.ifsc_code,
        "account_type": row.account_type,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


__all__ = [
    "list_review_cycles", "create_review_cycle", "update_review_cycle",
    "launch_review_cycle", "close_review_cycle", "list_goals", "create_goal",
    "update_goal", "list_reviews", "get_review", "submit_self_assessment",
    "submit_manager_assessment", "finalize_review", "acknowledge_review",
    "list_feedback", "create_feedback", "get_my_bank_account",
    "save_my_bank_account", "list_bank_accounts_for_admin",
    "get_bank_account_for_admin",
]
