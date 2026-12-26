"""Pydantic schemas for Payroll Inputs, salary structures and payroll processing."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


PayrollComponentType = Literal["earning", "deduction"]
PayrollCalculationType = Literal["fixed", "percentage", "formula"]
SalaryStructureStatus = Literal["draft", "active", "superseded", "cancelled"]
PayrollCycleStatus = Literal[
    "draft", "processing", "review", "approved", "finalized", "cancelled"
]
PayrollRecordStatus = Literal["draft", "review", "approved", "finalized", "on_hold"]
PayrollInputType = Literal["earning", "deduction", "reimbursement"]
PayrollInputStatus = Literal[
    "draft", "submitted", "approved", "rejected", "applied", "cancelled"
]
PayrollDecision = Literal["approved", "rejected"]


# ---------------------------------------------------------------------------
# Reusable payroll components
# ---------------------------------------------------------------------------

class PayrollComponentBase(BaseModel):
    component_code: str = Field(..., min_length=1, max_length=50)
    component_name: str = Field(..., min_length=1, max_length=150)
    component_type: PayrollComponentType
    calculation_type: PayrollCalculationType = "fixed"
    amount: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    percentage: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    calculation_base: Optional[str] = Field(default=None, max_length=100)
    formula_expression: Optional[str] = None
    is_taxable: bool = False
    is_statutory: bool = False
    is_active: bool = True
    display_order: int = 0
    description: Optional[str] = None


class PayrollComponentCreate(PayrollComponentBase):
    pass


class PayrollComponentUpdate(BaseModel):
    component_code: Optional[str] = Field(default=None, min_length=1, max_length=50)
    component_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    component_type: Optional[PayrollComponentType] = None
    calculation_type: Optional[PayrollCalculationType] = None
    amount: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    percentage: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    calculation_base: Optional[str] = Field(default=None, max_length=100)
    formula_expression: Optional[str] = None
    is_taxable: Optional[bool] = None
    is_statutory: Optional[bool] = None
    is_active: Optional[bool] = None
    display_order: Optional[int] = None
    description: Optional[str] = None


class PayrollComponentResponse(PayrollComponentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    created_by_user_id: Optional[int] = None
    updated_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Employee salary structures and allocations
# ---------------------------------------------------------------------------

class SalaryStructureComponentBase(BaseModel):
    payroll_component_id: int = Field(..., gt=0)
    calculation_type: Optional[PayrollCalculationType] = None
    amount: Optional[Decimal] = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    percentage: Optional[Decimal] = Field(
        default=None, ge=0, le=100, max_digits=7, decimal_places=4
    )
    calculation_base: Optional[str] = Field(default=None, max_length=100)
    formula_expression: Optional[str] = None
    display_order: int = 0


class SalaryStructureComponentCreate(SalaryStructureComponentBase):
    pass


class SalaryStructureComponentResponse(SalaryStructureComponentBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    salary_structure_id: int
    created_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


class EmployeeSalaryStructureBase(BaseModel):
    structure_name: str = Field(..., min_length=1, max_length=150)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    effective_from: date
    effective_to: Optional[date] = None
    annual_ctc: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    monthly_ctc: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    notes: Optional[str] = None


class EmployeeSalaryStructureCreate(EmployeeSalaryStructureBase):
    user_id: int = Field(..., gt=0)
    components: List[SalaryStructureComponentCreate] = Field(default_factory=list)


class EmployeeSalaryStructureUpdate(BaseModel):
    structure_name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    annual_ctc: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    monthly_ctc: Optional[Decimal] = Field(
        default=None, ge=0, max_digits=14, decimal_places=2
    )
    notes: Optional[str] = None
    components: Optional[List[SalaryStructureComponentCreate]] = None


class EmployeeSalaryStructureResponse(EmployeeSalaryStructureBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    user_id: int
    version_number: int
    status: SalaryStructureStatus
    created_by_user_id: Optional[int] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    components: List[SalaryStructureComponentResponse] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Monthly payroll cycles
# ---------------------------------------------------------------------------

class PayrollCycleBase(BaseModel):
    cycle_name: str = Field(..., min_length=1, max_length=120)
    period_year: int = Field(..., ge=2000, le=2200)
    period_month: int = Field(..., ge=1, le=12)
    period_start: date
    period_end: date
    payment_date: Optional[date] = None
    notes: Optional[str] = None


class PayrollCycleCreate(PayrollCycleBase):
    pass


class PayrollCycleUpdate(BaseModel):
    cycle_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    period_start: Optional[date] = None
    period_end: Optional[date] = None
    payment_date: Optional[date] = None
    notes: Optional[str] = None


class PayrollCycleResponse(PayrollCycleBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    status: PayrollCycleStatus
    employee_count: int
    created_by_user_id: Optional[int] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    finalized_by_user_id: Optional[int] = None
    finalized_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Payroll result and payslip component lines
# ---------------------------------------------------------------------------

class PayrollRecordComponentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    payroll_record_id: int
    payroll_component_id: Optional[int] = None
    component_code: str
    component_name: str
    component_type: PayrollComponentType
    calculation_type: Optional[str] = None
    calculation_base: Optional[str] = None
    rate: Optional[Decimal] = None
    quantity: Optional[Decimal] = None
    amount: Decimal
    line_number: int
    description: Optional[str] = None
    created_at: datetime


class PayrollRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    payroll_cycle_id: int
    user_id: int
    salary_structure_id: Optional[int] = None
    status: PayrollRecordStatus
    currency: str
    working_days: Decimal
    paid_days: Decimal
    lop_days: Decimal
    overtime_minutes: int
    gross_earnings: Decimal
    total_deductions: Decimal
    net_pay: Decimal
    component_snapshot: Dict[str, Any] = Field(default_factory=dict)
    source_snapshot: Dict[str, Any] = Field(default_factory=dict)
    employee_note: Optional[str] = None
    internal_note: Optional[str] = None
    calculated_at: Optional[datetime] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    finalized_by_user_id: Optional[int] = None
    finalized_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    components: List[PayrollRecordComponentResponse] = Field(default_factory=list)


class PayrollRecordNoteUpdate(BaseModel):
    employee_note: Optional[str] = None
    internal_note: Optional[str] = None


# ---------------------------------------------------------------------------
# Variable payroll inputs: incentives, commissions, bonuses, deductions
# ---------------------------------------------------------------------------

class PayrollInputBase(BaseModel):
    user_id: int = Field(..., gt=0)
    payroll_cycle_id: Optional[int] = Field(default=None, gt=0)
    payroll_component_id: Optional[int] = Field(default=None, gt=0)
    input_type: PayrollInputType
    input_code: Optional[str] = Field(default=None, max_length=50)
    title: str = Field(..., min_length=1, max_length=150)
    description: Optional[str] = None
    amount: Decimal = Field(..., gt=0, max_digits=14, decimal_places=2)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    effective_date: date
    source_module: Optional[str] = Field(default=None, max_length=80)
    source_record_id: Optional[str] = Field(default=None, max_length=100)


class PayrollInputCreate(PayrollInputBase):
    pass


class PayrollInputUpdate(BaseModel):
    payroll_cycle_id: Optional[int] = Field(default=None, gt=0)
    payroll_component_id: Optional[int] = Field(default=None, gt=0)
    input_type: Optional[PayrollInputType] = None
    input_code: Optional[str] = Field(default=None, max_length=50)
    title: Optional[str] = Field(default=None, min_length=1, max_length=150)
    description: Optional[str] = None
    amount: Optional[Decimal] = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    effective_date: Optional[date] = None
    source_module: Optional[str] = Field(default=None, max_length=80)
    source_record_id: Optional[str] = Field(default=None, max_length=100)


class PayrollInputResponse(PayrollInputBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    status: PayrollInputStatus
    submitted_by_user_id: Optional[int] = None
    submitted_at: Optional[datetime] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    rejected_by_user_id: Optional[int] = None
    rejected_at: Optional[datetime] = None
    decision_reason: Optional[str] = None
    applied_payroll_record_id: Optional[int] = None
    applied_at: Optional[datetime] = None
    created_by_user_id: Optional[int] = None
    created_at: datetime
    updated_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# Workflow requests and audit responses
# ---------------------------------------------------------------------------

class PayrollDecisionRequest(BaseModel):
    decision: PayrollDecision
    decision_reason: Optional[str] = Field(default=None, max_length=2000)


class PayrollCycleProcessRequest(BaseModel):
    confirm: bool = True


class PayrollFinalizeRequest(BaseModel):
    confirm: bool = True
    decision_reason: Optional[str] = Field(default=None, max_length=2000)


class PayrollAuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    actor_user_id: Optional[int] = None
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    old_values: Optional[Dict[str, Any]] = None
    new_values: Optional[Dict[str, Any]] = None
    details: Optional[str] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: datetime
