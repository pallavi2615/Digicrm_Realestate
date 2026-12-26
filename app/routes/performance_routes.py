"""Performance & Appraisals and employee bank-account API routes."""

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.schemas.performance import (
    PerformanceReviewCycleCreate,
    PerformanceReviewCycleUpdate,
    PerformanceReviewCycleResponse,
    PerformanceGoalCreate,
    PerformanceGoalUpdate,
    PerformanceGoalResponse,
    EmployeeSelfAssessmentUpdate,
    ManagerPerformanceAssessmentUpdate,
    AdminPerformanceFinalization,
    EmployeeReviewAcknowledgement,
    PerformanceReviewResponse,
    PerformanceFeedbackCreate,
    PerformanceFeedbackResponse,
    EmployeeBankAccountCreate,
    EmployeeBankAccountResponse,
    EmployeeBankAccountAdminResponse,
)
from app.services import performance_service as service


router = APIRouter(
    prefix="/performance",
    tags=["Performance & Appraisals"],
)


# ---------------------------------------------------------------------------
# Review cycles
# ---------------------------------------------------------------------------

@router.get("/cycles", response_model=list[PerformanceReviewCycleResponse])
def get_review_cycles(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.list_review_cycles(db, user)


@router.post("/cycles", response_model=PerformanceReviewCycleResponse, status_code=201)
def post_review_cycle(
    payload: PerformanceReviewCycleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.create_review_cycle(db, user, payload)
    except Exception:
        db.rollback()
        raise


@router.patch("/cycles/{cycle_id}", response_model=PerformanceReviewCycleResponse)
def patch_review_cycle(
    cycle_id: int,
    payload: PerformanceReviewCycleUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.update_review_cycle(db, user, cycle_id, payload)
    except Exception:
        db.rollback()
        raise


@router.post("/cycles/{cycle_id}/launch", response_model=PerformanceReviewCycleResponse)
def post_launch_review_cycle(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.launch_review_cycle(db, user, cycle_id)
    except Exception:
        db.rollback()
        raise


@router.post("/cycles/{cycle_id}/close", response_model=PerformanceReviewCycleResponse)
def post_close_review_cycle(
    cycle_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.close_review_cycle(db, user, cycle_id)
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Goals
# ---------------------------------------------------------------------------

@router.get("/goals", response_model=list[PerformanceGoalResponse])
def get_goals(
    employee_id: Optional[int] = Query(default=None, ge=1),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.list_goals(db, user, employee_id=employee_id, status=status)


@router.post("/goals", response_model=PerformanceGoalResponse, status_code=201)
def post_goal(
    payload: PerformanceGoalCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.create_goal(db, user, payload)
    except Exception:
        db.rollback()
        raise


@router.patch("/goals/{goal_id}", response_model=PerformanceGoalResponse)
def patch_goal(
    goal_id: int,
    payload: PerformanceGoalUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.update_goal(db, user, goal_id, payload)
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Reviews and appraisals
# ---------------------------------------------------------------------------

@router.get("/reviews", response_model=list[PerformanceReviewResponse])
def get_reviews(
    cycle_id: Optional[int] = Query(default=None, ge=1),
    employee_id: Optional[int] = Query(default=None, ge=1),
    status: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.list_reviews(
        db, user, cycle_id=cycle_id, employee_id=employee_id, status=status
    )


@router.get("/reviews/{review_id}", response_model=PerformanceReviewResponse)
def get_one_review(
    review_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.get_review(db, user, review_id)


@router.patch("/reviews/{review_id}/self-assessment", response_model=PerformanceReviewResponse)
def patch_self_assessment(
    review_id: int,
    payload: EmployeeSelfAssessmentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.submit_self_assessment(db, user, review_id, payload)
    except Exception:
        db.rollback()
        raise


@router.patch("/reviews/{review_id}/manager-assessment", response_model=PerformanceReviewResponse)
def patch_manager_assessment(
    review_id: int,
    payload: ManagerPerformanceAssessmentUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.submit_manager_assessment(db, user, review_id, payload)
    except Exception:
        db.rollback()
        raise


@router.post("/reviews/{review_id}/finalize", response_model=PerformanceReviewResponse)
def post_finalize_review(
    review_id: int,
    payload: AdminPerformanceFinalization,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.finalize_review(db, user, review_id, payload)
    except Exception:
        db.rollback()
        raise


@router.post("/reviews/{review_id}/acknowledge", response_model=PerformanceReviewResponse)
def post_acknowledge_review(
    review_id: int,
    payload: EmployeeReviewAcknowledgement,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.acknowledge_review(db, user, review_id, payload)
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

@router.get("/feedback", response_model=list[PerformanceFeedbackResponse])
def get_feedback(
    employee_id: Optional[int] = Query(default=None, ge=1),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.list_feedback(db, user, employee_id=employee_id)


@router.post("/feedback", response_model=PerformanceFeedbackResponse, status_code=201)
def post_feedback(
    payload: PerformanceFeedbackCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.create_feedback(db, user, payload)
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Employee bank account self-service
# ---------------------------------------------------------------------------

@router.get("/my-bank-account", response_model=Optional[EmployeeBankAccountResponse])
def get_my_bank_account(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.get_my_bank_account(db, user)


@router.put("/my-bank-account", response_model=EmployeeBankAccountResponse)
def put_my_bank_account(
    payload: EmployeeBankAccountCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        return service.save_my_bank_account(db, user, payload)
    except Exception:
        db.rollback()
        raise


# ---------------------------------------------------------------------------
# Tenant Admin-only bank account access. Managers receive 403 from service.
# ---------------------------------------------------------------------------

@router.get("/admin/bank-accounts", response_model=list[EmployeeBankAccountAdminResponse])
def get_all_employee_bank_accounts(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.list_bank_accounts_for_admin(db, user)


@router.get(
    "/admin/bank-accounts/{employee_id}",
    response_model=EmployeeBankAccountAdminResponse,
)
def get_employee_bank_account(
    employee_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return service.get_bank_account_for_admin(db, user, employee_id)


__all__ = ["router"]
