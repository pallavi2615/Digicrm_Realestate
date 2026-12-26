"""Pydantic schemas for Performance & Appraisals and employee bank details."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


ReviewCycleStatus = Literal["draft", "active", "closed", "cancelled"]
PerformanceGoalStatus = Literal[
    "not_started", "in_progress", "at_risk", "completed", "cancelled"
]
PerformanceReviewStatus = Literal[
    "not_started",
    "self_assessment",
    "manager_review",
    "admin_review",
    "acknowledged",
    "finalized",
]
FeedbackType = Literal["manager", "peer", "recognition", "development"]
FeedbackVisibility = Literal["employee", "private_admin"]
BankAccountType = Literal["savings", "current"]


# ---------------------------------------------------------------------------
# Review cycles (Tenant Admin managed)
# ---------------------------------------------------------------------------

class PerformanceReviewCycleBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=160)
    description: Optional[str] = None
    period_start: date
    period_end: date
    self_assessment_deadline: Optional[date] = None
    manager_review_deadline: Optional[date] = None

    @model_validator(mode="after")
    def validate_period(self):
        if self.period_end < self.period_start:
            raise ValueError("Review period end cannot be before its start")
        if self.self_assessment_deadline and self.self_assessment_deadline < self.period_start:
            raise ValueError("Self-assessment deadline cannot be before the review period")
        if self.manager_review_deadline and self.manager_review_deadline < self.period_start:
            raise ValueError("Manager review deadline cannot be before the review period")
        return self


class PerformanceReviewCycleCreate(PerformanceReviewCycleBase):
    pass


class PerformanceReviewCycleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = None
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    self_assessment_deadline: Optional[date] = None
    manager_review_deadline: Optional[date] = None


class PerformanceReviewCycleResponse(PerformanceReviewCycleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    status: ReviewCycleStatus
    created_by_user_id: int
    launched_at: Optional[datetime] = None
    closed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Employee goals
# ---------------------------------------------------------------------------

class PerformanceGoalBase(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = Field(default=None, max_length=80)
    measurement_unit: Optional[str] = Field(default=None, max_length=50)
    target_value: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    achieved_value: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    weightage: Optional[Decimal] = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    start_date: date
    due_date: Optional[date] = None
    employee_notes: Optional[str] = None
    manager_notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_goal_dates(self):
        if self.due_date and self.due_date < self.start_date:
            raise ValueError("Goal due date cannot be before its start date")
        return self


class PerformanceGoalCreate(PerformanceGoalBase):
    employee_id: int = Field(..., gt=0)


class PerformanceGoalUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    category: Optional[str] = Field(default=None, max_length=80)
    measurement_unit: Optional[str] = Field(default=None, max_length=50)
    target_value: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    achieved_value: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    weightage: Optional[Decimal] = Field(default=None, ge=0, le=100, max_digits=5, decimal_places=2)
    start_date: Optional[date] = None
    due_date: Optional[date] = None
    status: Optional[PerformanceGoalStatus] = None
    employee_notes: Optional[str] = None
    manager_notes: Optional[str] = None


class PerformanceGoalResponse(PerformanceGoalBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    employee_id: int
    created_by_user_id: int
    status: PerformanceGoalStatus
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


# ---------------------------------------------------------------------------
# Appraisal reviews
# ---------------------------------------------------------------------------

class PerformanceReviewCreate(BaseModel):
    cycle_id: int = Field(..., gt=0)
    employee_id: int = Field(..., gt=0)
    reviewer_id: Optional[int] = Field(default=None, gt=0)


class EmployeeSelfAssessmentUpdate(BaseModel):
    self_assessment: Optional[str] = None
    employee_strengths: Optional[str] = None
    employee_improvement_areas: Optional[str] = None


class ManagerPerformanceAssessmentUpdate(BaseModel):
    manager_summary: Optional[str] = None
    manager_strengths: Optional[str] = None
    manager_improvement_areas: Optional[str] = None
    manager_rating: Optional[Decimal] = Field(
        default=None, ge=0, le=5, max_digits=4, decimal_places=2
    )


class AdminPerformanceFinalization(BaseModel):
    final_rating: Decimal = Field(..., ge=0, le=5, max_digits=4, decimal_places=2)
    final_comments: Optional[str] = None


class EmployeeReviewAcknowledgement(BaseModel):
    employee_acknowledgement_note: Optional[str] = None


class PerformanceReviewGoalCreate(BaseModel):
    goal_id: int = Field(..., gt=0)
    employee_comment: Optional[str] = None


class PerformanceReviewGoalDecision(BaseModel):
    rating: Optional[Decimal] = Field(default=None, ge=0, le=5, max_digits=4, decimal_places=2)
    reviewer_comment: Optional[str] = None


class PerformanceReviewGoalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    review_id: int
    goal_id: int
    rating: Optional[Decimal] = None
    reviewer_comment: Optional[str] = None
    employee_comment: Optional[str] = None
    created_at: datetime


class PerformanceReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    cycle_id: int
    employee_id: int
    reviewer_id: Optional[int] = None
    status: PerformanceReviewStatus

    self_assessment: Optional[str] = None
    employee_strengths: Optional[str] = None
    employee_improvement_areas: Optional[str] = None
    employee_submitted_at: Optional[datetime] = None

    manager_summary: Optional[str] = None
    manager_strengths: Optional[str] = None
    manager_improvement_areas: Optional[str] = None
    manager_rating: Optional[Decimal] = None
    manager_submitted_at: Optional[datetime] = None

    final_rating: Optional[Decimal] = None
    final_comments: Optional[str] = None
    finalized_by_user_id: Optional[int] = None
    finalized_at: Optional[datetime] = None

    acknowledged_at: Optional[datetime] = None
    employee_acknowledgement_note: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    goals: list[PerformanceReviewGoalResponse] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

class PerformanceFeedbackCreate(BaseModel):
    employee_id: int = Field(..., gt=0)
    review_id: Optional[int] = Field(default=None, gt=0)
    feedback_type: FeedbackType = "manager"
    visibility: FeedbackVisibility = "employee"
    rating: Optional[Decimal] = Field(default=None, ge=0, le=5, max_digits=4, decimal_places=2)
    message: str = Field(..., min_length=1)


class PerformanceFeedbackResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    employee_id: int
    author_id: int
    review_id: Optional[int] = None
    feedback_type: FeedbackType
    visibility: FeedbackVisibility
    rating: Optional[Decimal] = None
    message: str
    created_at: datetime


# ---------------------------------------------------------------------------
# Employee bank details. Confirmation is request-only and never persisted.
# ---------------------------------------------------------------------------

class EmployeeBankAccountCreate(BaseModel):
    account_holder_name: str = Field(..., min_length=2, max_length=200)
    bank_name: str = Field(..., min_length=2, max_length=160)
    account_number: str = Field(..., min_length=6, max_length=34, pattern=r"^[0-9]+$")
    confirm_account_number: str = Field(..., min_length=6, max_length=34, pattern=r"^[0-9]+$")
    ifsc_code: str = Field(..., min_length=11, max_length=11, pattern=r"^[A-Za-z]{4}0[A-Za-z0-9]{6}$")
    account_type: BankAccountType

    @model_validator(mode="after")
    def account_numbers_match(self):
        if self.account_number != self.confirm_account_number:
            raise ValueError("Account number and confirmation do not match")
        return self


class EmployeeBankAccountUpdate(EmployeeBankAccountCreate):
    pass


class EmployeeBankAccountResponse(BaseModel):
    """Safe response for employee self-service; never returns encrypted/full number."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    employee_id: int
    account_holder_name: str
    bank_name: str
    account_number_last4: str
    ifsc_code: str
    account_type: BankAccountType
    created_at: datetime
    updated_at: datetime


class EmployeeBankAccountAdminResponse(EmployeeBankAccountResponse):
    """Admin-only response; service must decrypt only after Admin authorization."""

    account_number: str


__all__ = [
    "ReviewCycleStatus",
    "PerformanceGoalStatus",
    "PerformanceReviewStatus",
    "FeedbackType",
    "FeedbackVisibility",
    "BankAccountType",
    "PerformanceReviewCycleBase",
    "PerformanceReviewCycleCreate",
    "PerformanceReviewCycleUpdate",
    "PerformanceReviewCycleResponse",
    "PerformanceGoalBase",
    "PerformanceGoalCreate",
    "PerformanceGoalUpdate",
    "PerformanceGoalResponse",
    "PerformanceReviewCreate",
    "EmployeeSelfAssessmentUpdate",
    "ManagerPerformanceAssessmentUpdate",
    "AdminPerformanceFinalization",
    "EmployeeReviewAcknowledgement",
    "PerformanceReviewGoalCreate",
    "PerformanceReviewGoalDecision",
    "PerformanceReviewGoalResponse",
    "PerformanceReviewResponse",
    "PerformanceFeedbackCreate",
    "PerformanceFeedbackResponse",
    "EmployeeBankAccountCreate",
    "EmployeeBankAccountUpdate",
    "EmployeeBankAccountResponse",
    "EmployeeBankAccountAdminResponse",
]
