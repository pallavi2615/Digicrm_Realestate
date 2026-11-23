# # # app/schemas/fintech.py
# # # Pattern used: <X>Fields (all Optional) -> <X>Update (partial edits)
# # #                                        -> <X>Create (overrides required fields)
# # #                                        -> <X>Response (from DB; no input validators)

# # import re
# # from datetime import datetime
# # from typing import Any, Dict, List, Optional

# # from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# # from app.models.fintech import (  # single source of truth for enums
# #     LoanStage, DocStatus, DocType, CommissionStatus, EmploymentType,
# # )

# # # backward-compatible aliases
# # LoanStageEnum, DocStatusEnum, DocTypeEnum = LoanStage, DocStatus, DocType
# # CommissionStatusEnum, EmploymentTypeEnum = CommissionStatus, EmploymentType

# # API_PREFIX = "/api/v1/fintech"
# # PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


# # # ═════════════════════════ LENDER ═════════════════════════
# # class LenderFields(BaseModel):
# #     name: Optional[str] = Field(None, min_length=2, max_length=100)
# #     short_code: Optional[str] = Field(None, max_length=20)
# #     bank_type: Optional[str] = Field(None, max_length=50)
# #     logo_url: Optional[str] = Field(None, max_length=500)
# #     website: Optional[str] = Field(None, max_length=255)

# #     supported_products: Optional[List[str]] = None
# #     min_ticket_size: Optional[float] = Field(None, ge=0)
# #     max_ticket_size: Optional[float] = Field(None, ge=0)
# #     min_tenure_months: Optional[int] = Field(None, ge=1, le=360)
# #     max_tenure_months: Optional[int] = Field(None, ge=1, le=360)
# #     interest_rate_min: Optional[float] = Field(None, ge=0, le=50)
# #     interest_rate_max: Optional[float] = Field(None, ge=0, le=50)
# #     processing_fee_pct: Optional[float] = Field(None, ge=0, le=10)

# #     payout_percentage: Optional[float] = Field(None, gt=0, le=10)
# #     payout_slab: Optional[Dict[str, Any]] = None
# #     payout_cycle: Optional[str] = Field(None, max_length=20)

# #     expected_sanction_days: Optional[int] = Field(None, ge=1, le=180)
# #     expected_disbursement_days: Optional[int] = Field(None, ge=1, le=180)

# #     rm_name: Optional[str] = Field(None, max_length=100)
# #     rm_email: Optional[str] = Field(None, max_length=150)
# #     rm_phone: Optional[str] = Field(None, max_length=20)
# #     escalation_contact: Optional[str] = Field(None, max_length=100)
# #     escalation_phone: Optional[str] = Field(None, max_length=20)
# #     regional_office: Optional[str] = Field(None, max_length=255)

# #     mou_url: Optional[str] = Field(None, max_length=500)
# #     empanelment_letter_url: Optional[str] = Field(None, max_length=500)
# #     notes: Optional[str] = None

# #     @model_validator(mode="after")
# #     def _check_ranges(self):
# #         for lo, hi in (
# #             ("min_ticket_size", "max_ticket_size"),
# #             ("min_tenure_months", "max_tenure_months"),
# #             ("interest_rate_min", "interest_rate_max"),
# #         ):
# #             a, b = getattr(self, lo), getattr(self, hi)
# #             if a is not None and b is not None and b < a:
# #                 raise ValueError(f"{hi} must be >= {lo}")
# #         return self


# # class LenderUpdate(LenderFields):
# #     pass


# # class LenderCreate(LenderFields):
# #     name: str = Field(..., min_length=2, max_length=100)
# #     bank_type: str = Field("Bank", max_length=50)
# #     payout_percentage: float = Field(..., gt=0, le=10)
# #     payout_cycle: str = Field("monthly", max_length=20)


# # class LenderResponse(LenderFields):
# #     id: int
# #     tenant_id: int
# #     is_active: bool
# #     avg_actual_tat_days: Optional[int] = None
# #     created_at: Optional[datetime] = None
# #     updated_at: Optional[datetime] = None
# #     model_config = ConfigDict(from_attributes=True)


# # # ═════════════════════════ LOAN / APPLICANT ═════════════════════════
# # class LoanFields(BaseModel):
# #     lead_id: Optional[int] = None
# #     contact_id: Optional[int] = None
# #     lender_id: Optional[int] = None

# #     loan_type: Optional[str] = Field(None, max_length=50)
# #     loan_amount: Optional[float] = Field(None, gt=0)
# #     requested_amount: Optional[float] = Field(None, gt=0)
# #     tenure_months: Optional[int] = Field(None, ge=1, le=360)
# #     interest_rate: Optional[float] = Field(None, ge=0, le=50)
# #     purpose: Optional[str] = Field(None, max_length=255)
# #     down_payment: Optional[float] = Field(None, ge=0)

# #     applicant_name: Optional[str] = Field(None, min_length=2, max_length=200)
# #     applicant_phone: Optional[str] = Field(None, min_length=10, max_length=20)
# #     applicant_email: Optional[str] = Field(None, max_length=200)
# #     applicant_pan: Optional[str] = Field(None, max_length=20)
# #     applicant_aadhaar: Optional[str] = Field(None, max_length=20)
# #     applicant_dob: Optional[datetime] = None
# #     employment_type: Optional[EmploymentType] = None
# #     monthly_income: Optional[float] = Field(None, ge=0)
# #     company_name: Optional[str] = Field(None, max_length=200)
# #     designation: Optional[str] = Field(None, max_length=100)
# #     work_experience: Optional[int] = Field(None, ge=0, le=60)
# #     existing_emis: Optional[float] = Field(None, ge=0)
# #     cibil_score: Optional[int] = Field(None, ge=300, le=900)

# #     co_applicant_name: Optional[str] = Field(None, max_length=200)
# #     co_applicant_pan: Optional[str] = Field(None, max_length=20)
# #     co_applicant_income: Optional[float] = Field(None, ge=0)
# #     co_applicant_cibil: Optional[int] = Field(None, ge=300, le=900)
# #     co_applicant_relation: Optional[str] = Field(None, max_length=50)

# #     property_address: Optional[str] = None
# #     property_value: Optional[float] = Field(None, ge=0)
# #     property_type: Optional[str] = Field(None, max_length=50)
# #     property_doc_available: Optional[bool] = None

# #     source: Optional[str] = Field(None, max_length=50)
# #     notes: Optional[str] = None
# #     tags: Optional[List[str]] = None


# # class _LoanInput(LoanFields):
# #     """Input-only validators (never applied to responses)."""

# #     @field_validator("applicant_pan", "co_applicant_pan")
# #     @classmethod
# #     def _pan(cls, v):
# #         if not v:
# #             return None
# #         v = v.strip().upper()
# #         if not PAN_RE.match(v):
# #             raise ValueError("Invalid PAN format (expected ABCDE1234F)")
# #         return v

# #     @field_validator("applicant_aadhaar")
# #     @classmethod
# #     def _aadhaar(cls, v):
# #         # Never store the full Aadhaar number – keep only last 4 digits.
# #         if not v:
# #             return None
# #         v = v.strip().upper()
# #         if re.fullmatch(r"X{8}\d{4}", v):
# #             return v
# #         digits = re.sub(r"\D", "", v)
# #         if len(digits) != 12:
# #             raise ValueError("Aadhaar must be 12 digits")
# #         return "XXXXXXXX" + digits[-4:]

# #     @field_validator("applicant_phone")
# #     @classmethod
# #     def _phone(cls, v):
# #         if v is None:
# #             return v
# #         d = re.sub(r"[\s\-()]", "", v)
# #         if not re.fullmatch(r"\+?\d{10,15}", d):
# #             raise ValueError("Invalid phone number")
# #         return d


# # class LoanUpdate(_LoanInput):
# #     pass


# # class LoanCreate(_LoanInput):
# #     loan_type: str = Field(..., min_length=2, max_length=50)
# #     loan_amount: float = Field(..., gt=0)
# #     tenure_months: int = Field(..., ge=1, le=360)
# #     interest_rate: float = Field(..., ge=0, le=50)
# #     applicant_name: str = Field(..., min_length=2, max_length=200)
# #     applicant_phone: str = Field(..., min_length=10, max_length=20)

# #     @model_validator(mode="after")
# #     def _default_requested(self):
# #         if self.requested_amount is None:
# #             self.requested_amount = self.loan_amount
# #         return self


# # class LoanResponse(LoanFields):
# #     id: int
# #     tenant_id: int
# #     application_number: str
# #     agent_id: Optional[int] = None

# #     approved_amount: Optional[float] = None
# #     approved_tenure_months: Optional[int] = None
# #     approved_interest_rate: Optional[float] = None
# #     disbursed_amount: Optional[float] = None
# #     emi_amount: Optional[float] = None
# #     processing_fee: Optional[float] = None

# #     stage: LoanStage
# #     stage_updated_at: Optional[datetime] = None
# #     submitted_at: Optional[datetime] = None
# #     sanctioned_at: Optional[datetime] = None
# #     disbursed_at: Optional[datetime] = None
# #     rejected_at: Optional[datetime] = None
# #     rejection_reason: Optional[str] = None

# #     bank_reference_number: Optional[str] = None
# #     bank_contact_person: Optional[str] = None
# #     sanction_letter_url: Optional[str] = None
# #     sanction_conditions: Optional[str] = None
# #     disbursement_bank_reference: Optional[str] = None
# #     disbursement_net_amount: Optional[float] = None

# #     created_at: Optional[datetime] = None
# #     updated_at: Optional[datetime] = None
# #     model_config = ConfigDict(from_attributes=True)

# #     @model_validator(mode="after")
# #     def _letter_url(self):
# #         if self.sanction_letter_url and self.sanction_letter_url.startswith("local:"):
# #             self.sanction_letter_url = f"{API_PREFIX}/loans/{self.id}/sanction-letter"
# #         return self


# # # ───────── workflow action payloads ─────────
# # class LoanSubmit(BaseModel):
# #     bank_reference_number: Optional[str] = Field(None, max_length=100)
# #     bank_contact_person: Optional[str] = Field(None, max_length=100)
# #     remarks: Optional[str] = None


# # class LoanTransition(BaseModel):
# #     remarks: Optional[str] = None
# #     bank_reference_number: Optional[str] = Field(None, max_length=100)


# # class LoanSanction(BaseModel):
# #     approved_amount: float = Field(..., gt=0)
# #     approved_tenure_months: Optional[int] = Field(None, ge=1, le=360)
# #     approved_interest_rate: Optional[float] = Field(None, ge=0, le=50)
# #     sanction_letter_url: Optional[str] = Field(None, max_length=500)
# #     sanction_conditions: Optional[str] = None
# #     bank_reference_number: Optional[str] = Field(None, max_length=100)
# #     remarks: Optional[str] = None


# # class LoanDisburse(BaseModel):
# #     disbursed_amount: float = Field(..., gt=0)
# #     disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
# #     disbursement_net_amount: Optional[float] = Field(None, ge=0)
# #     disbursed_at: Optional[datetime] = None
# #     remarks: Optional[str] = None


# # class LoanReject(BaseModel):
# #     reason: str = Field(..., min_length=3, max_length=2000)


# # class LoanStageUpdate(BaseModel):
# #     """Generic kanban-style move. Dispatches to the same guarded actions."""
# #     stage: LoanStage
# #     remarks: Optional[str] = None
# #     approved_amount: Optional[float] = Field(None, ge=0)
# #     disbursed_amount: Optional[float] = Field(None, ge=0)
# #     rejection_reason: Optional[str] = None
# #     bank_reference_number: Optional[str] = Field(None, max_length=100)
# #     sanction_letter_url: Optional[str] = Field(None, max_length=500)
# #     sanction_conditions: Optional[str] = None
# #     disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
# #     disbursement_net_amount: Optional[float] = Field(None, ge=0)


# # class BulkStageUpdate(BaseModel):
# #     loan_ids: List[int] = Field(..., min_length=1, max_length=100)
# #     stage: LoanStage
# #     remarks: Optional[str] = None
# #     rejection_reason: Optional[str] = None


# # # ═════════════════════════ KYC ═════════════════════════
# # class KYCUploadResponse(BaseModel):
# #     id: int
# #     tenant_id: int
# #     loan_id: int
# #     doc_type: DocType
# #     doc_label: Optional[str] = None
# #     file_name: str
# #     file_url: str                      # rewritten to the authenticated download URL
# #     file_size: Optional[int] = None
# #     file_type: Optional[str] = None
# #     status: DocStatus
# #     rejection_reason: Optional[str] = None
# #     verified_by: Optional[int] = None
# #     verified_at: Optional[datetime] = None
# #     is_encrypted: bool = False
# #     digital_signature: Optional[str] = None
# #     uploaded_by: Optional[int] = None
# #     created_at: datetime
# #     expiry_date: Optional[datetime] = None
# #     model_config = ConfigDict(from_attributes=True)

# #     @model_validator(mode="after")
# #     def _download_url(self):
# #         self.file_url = f"{API_PREFIX}/kyc/{self.id}/download"
# #         return self


# # class KYCListItem(KYCUploadResponse):
# #     applicant_name: Optional[str] = None
# #     application_number: Optional[str] = None


# # class KYCVerifyRequest(BaseModel):
# #     status: DocStatus
# #     rejection_reason: Optional[str] = None

# #     @model_validator(mode="after")
# #     def _need_reason(self):
# #         if self.status == DocStatus.REJECTED and not (self.rejection_reason or "").strip():
# #             raise ValueError("rejection_reason is required when status is 'rejected'")
# #         return self


# # # ═════════════════════════ COMMISSION ═════════════════════════
# # class CommissionResponse(BaseModel):
# #     id: int
# #     tenant_id: int
# #     loan_id: int
# #     agent_id: Optional[int] = None
# #     disbursed_amount: Optional[float] = None
# #     payout_percentage: Optional[float] = None
# #     expected_amount: Optional[float] = None
# #     tds_deducted: Optional[float] = None
# #     net_expected: Optional[float] = None
# #     received_amount: Optional[float] = 0
# #     received_date: Optional[datetime] = None
# #     bank_reference: Optional[str] = None
# #     invoice_number: Optional[str] = None
# #     invoice_url: Optional[str] = None
# #     status: CommissionStatus
# #     dispute_reason: Optional[str] = None
# #     dispute_date: Optional[datetime] = None
# #     resolution_notes: Optional[str] = None
# #     notes: Optional[str] = None
# #     created_at: Optional[datetime] = None
# #     updated_at: Optional[datetime] = None
# #     model_config = ConfigDict(from_attributes=True)


# # class CommissionMarkReceived(BaseModel):
# #     received_amount: float = Field(..., ge=0)    # TOTAL received so far (absolute, not incremental)
# #     received_date: Optional[datetime] = None
# #     bank_reference: Optional[str] = Field(None, max_length=100)
# #     invoice_number: Optional[str] = Field(None, max_length=100)
# #     invoice_url: Optional[str] = Field(None, max_length=500)


# # class CommissionDispute(BaseModel):
# #     reason: str = Field(..., min_length=5, max_length=1000)


# # class CommissionResolve(BaseModel):
# #     resolution_notes: str = Field(..., min_length=3, max_length=2000)


# # # ═════════════════════════ CREDIT CHECK ═════════════════════════
# # class CreditCheckCreate(BaseModel):
# #     lead_id: Optional[int] = None
# #     loan_id: Optional[int] = None
# #     bureau_name: str = Field("CIBIL", max_length=50)
# #     consent_given: bool = False
# #     # only needed when running on a lead (no loan yet)
# #     pan: Optional[str] = None
# #     applicant_name: Optional[str] = None
# #     applicant_dob: Optional[datetime] = None
# #     applicant_phone: Optional[str] = None

# #     @model_validator(mode="after")
# #     def _validate(self):
# #         if not self.loan_id and not self.lead_id:
# #             raise ValueError("Provide either lead_id or loan_id")
# #         if not self.consent_given:
# #             raise ValueError("Applicant consent is required to pull a credit report (consent_given=true)")
# #         if self.pan:
# #             self.pan = self.pan.strip().upper()
# #             if not PAN_RE.match(self.pan):
# #                 raise ValueError("Invalid PAN format")
# #         return self


# # class CreditCheckRefresh(BaseModel):
# #     consent_given: bool = False

# #     @model_validator(mode="after")
# #     def _consent(self):
# #         if not self.consent_given:
# #             raise ValueError("consent_given=true is required")
# #         return self


# # class CreditCheckResult(BaseModel):
# #     """Manual entry of a bureau result (when report is pulled outside the system)."""
# #     cibil_score: int = Field(..., ge=300, le=900)
# #     report_url: Optional[str] = Field(None, max_length=500)
# #     enquiries_last_6m: Optional[int] = Field(None, ge=0)
# #     active_loans: Optional[int] = Field(None, ge=0)
# #     overdue_amount: Optional[float] = Field(None, ge=0)
# #     notes: Optional[str] = None


# # class CreditCheckResponse(BaseModel):
# #     id: int
# #     tenant_id: int
# #     lead_id: Optional[int] = None
# #     loan_id: Optional[int] = None
# #     bureau_name: Optional[str] = None
# #     report_type: Optional[str] = None
# #     cibil_score: Optional[int] = None
# #     score_band: Optional[str] = None
# #     risk_category: Optional[str] = None
# #     enquiries_last_6m: Optional[int] = None
# #     active_loans: Optional[int] = None
# #     overdue_amount: Optional[float] = None
# #     report_url: Optional[str] = None
# #     provider_reference: Optional[str] = None
# #     consent_given: Optional[bool] = None
# #     consent_at: Optional[datetime] = None
# #     fetched_by: Optional[int] = None
# #     fetched_at: Optional[datetime] = None
# #     notes: Optional[str] = None
# #     model_config = ConfigDict(from_attributes=True)

# # app/schemas/fintech.py
# # Pattern used: <X>Fields (all Optional) -> <X>Update (partial edits)
# #                                        -> <X>Create (overrides required fields)
# #                                        -> <X>Response (from DB; no input validators)

# import re
# from datetime import datetime
# from typing import Any, Dict, List, Optional

# from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# from app.models.fintech import (  # single source of truth for enums
#     LoanStage, DocStatus, DocType, CommissionStatus, EmploymentType,
# )

# # backward-compatible aliases
# LoanStageEnum, DocStatusEnum, DocTypeEnum = LoanStage, DocStatus, DocType
# CommissionStatusEnum, EmploymentTypeEnum = CommissionStatus, EmploymentType

# API_PREFIX = "/api/v1/fintech"
# PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


# # ═════════════════════════ LENDER ═════════════════════════
# class LenderFields(BaseModel):
#     name: Optional[str] = Field(None, min_length=2, max_length=100)
#     short_code: Optional[str] = Field(None, max_length=20)
#     bank_type: Optional[str] = Field(None, max_length=50)
#     logo_url: Optional[str] = Field(None, max_length=500)
#     website: Optional[str] = Field(None, max_length=255)

#     supported_products: Optional[List[str]] = None
#     min_ticket_size: Optional[float] = Field(None, ge=0)
#     max_ticket_size: Optional[float] = Field(None, ge=0)
#     min_tenure_months: Optional[int] = Field(None, ge=1, le=360)
#     max_tenure_months: Optional[int] = Field(None, ge=1, le=360)
#     interest_rate_min: Optional[float] = Field(None, ge=0, le=50)
#     interest_rate_max: Optional[float] = Field(None, ge=0, le=50)
#     processing_fee_pct: Optional[float] = Field(None, ge=0, le=10)

#     payout_percentage: Optional[float] = Field(None, gt=0, le=10)
#     payout_slab: Optional[Dict[str, Any]] = None
#     payout_cycle: Optional[str] = Field(None, max_length=20)

#     expected_sanction_days: Optional[int] = Field(None, ge=1, le=180)
#     expected_disbursement_days: Optional[int] = Field(None, ge=1, le=180)

#     rm_name: Optional[str] = Field(None, max_length=100)
#     rm_email: Optional[str] = Field(None, max_length=150)
#     rm_phone: Optional[str] = Field(None, max_length=20)
#     escalation_contact: Optional[str] = Field(None, max_length=100)
#     escalation_phone: Optional[str] = Field(None, max_length=20)
#     regional_office: Optional[str] = Field(None, max_length=255)

#     mou_url: Optional[str] = Field(None, max_length=500)
#     empanelment_letter_url: Optional[str] = Field(None, max_length=500)
#     notes: Optional[str] = None

#     @model_validator(mode="after")
#     def _check_ranges(self):
#         for lo, hi in (
#             ("min_ticket_size", "max_ticket_size"),
#             ("min_tenure_months", "max_tenure_months"),
#             ("interest_rate_min", "interest_rate_max"),
#         ):
#             a, b = getattr(self, lo), getattr(self, hi)
#             if a is not None and b is not None and b < a:
#                 raise ValueError(f"{hi} must be >= {lo}")
#         return self


# class LenderUpdate(LenderFields):
#     pass


# class LenderCreate(LenderFields):
#     name: str = Field(..., min_length=2, max_length=100)
#     bank_type: str = Field("Bank", max_length=50)
#     payout_percentage: float = Field(..., gt=0, le=10)
#     payout_cycle: str = Field("monthly", max_length=20)


# class LenderResponse(LenderFields):
#     id: int
#     tenant_id: int
#     is_active: bool
#     avg_actual_tat_days: Optional[int] = None
#     created_at: Optional[datetime] = None
#     updated_at: Optional[datetime] = None
#     model_config = ConfigDict(from_attributes=True)


# # ═════════════════════════ LOAN / APPLICANT ═════════════════════════
# class LoanFields(BaseModel):
#     lead_id: Optional[int] = None
#     contact_id: Optional[int] = None
#     lender_id: Optional[int] = None

#     loan_type: Optional[str] = Field(None, max_length=50)
#     loan_amount: Optional[float] = Field(None, gt=0)
#     requested_amount: Optional[float] = Field(None, gt=0)
#     tenure_months: Optional[int] = Field(None, ge=1, le=360)
#     interest_rate: Optional[float] = Field(None, ge=0, le=50)
#     purpose: Optional[str] = Field(None, max_length=255)
#     down_payment: Optional[float] = Field(None, ge=0)

#     applicant_name: Optional[str] = Field(None, min_length=2, max_length=200)
#     # ⭐ VALIDATION REMOVED: applicant_phone — no length / regex check
#     applicant_phone: Optional[str] = None
#     applicant_email: Optional[str] = Field(None, max_length=200)
#     applicant_pan: Optional[str] = Field(None, max_length=20)
#     applicant_aadhaar: Optional[str] = Field(None, max_length=20)
#     applicant_dob: Optional[datetime] = None
#     employment_type: Optional[EmploymentType] = None
#     monthly_income: Optional[float] = Field(None, ge=0)
#     company_name: Optional[str] = Field(None, max_length=200)
#     designation: Optional[str] = Field(None, max_length=100)
#     work_experience: Optional[int] = Field(None, ge=0, le=60)
#     existing_emis: Optional[float] = Field(None, ge=0)
#     cibil_score: Optional[int] = Field(None, ge=300, le=900)

#     co_applicant_name: Optional[str] = Field(None, max_length=200)
#     co_applicant_pan: Optional[str] = Field(None, max_length=20)
#     co_applicant_income: Optional[float] = Field(None, ge=0)
#     co_applicant_cibil: Optional[int] = Field(None, ge=300, le=900)
#     co_applicant_relation: Optional[str] = Field(None, max_length=50)

#     property_address: Optional[str] = None
#     property_value: Optional[float] = Field(None, ge=0)
#     property_type: Optional[str] = Field(None, max_length=50)
#     property_doc_available: Optional[bool] = None

#     source: Optional[str] = Field(None, max_length=50)
#     notes: Optional[str] = None
#     tags: Optional[List[str]] = None


# class _LoanInput(LoanFields):
#     """Input-only validators (never applied to responses)."""

#     @field_validator("applicant_pan", "co_applicant_pan")
#     @classmethod
#     def _pan(cls, v):
#         if not v:
#             return None
#         v = v.strip().upper()
#         if not PAN_RE.match(v):
#             raise ValueError("Invalid PAN format (expected ABCDE1234F)")
#         return v

#     @field_validator("applicant_aadhaar")
#     @classmethod
#     def _aadhaar(cls, v):
#         # Never store the full Aadhaar number – keep only last 4 digits.
#         if not v:
#             return None
#         v = v.strip().upper()
#         if re.fullmatch(r"X{8}\d{4}", v):
#             return v
#         digits = re.sub(r"\D", "", v)
#         if len(digits) != 12:
#             raise ValueError("Aadhaar must be 12 digits")
#         return "XXXXXXXX" + digits[-4:]

#     # ⭐ VALIDATION REMOVED: _phone() validator completely deleted


# class LoanUpdate(_LoanInput):
#     pass


# class LoanCreate(_LoanInput):
#     loan_type: str = Field(..., min_length=2, max_length=50)
#     loan_amount: float = Field(..., gt=0)
#     tenure_months: int = Field(..., ge=1, le=360)
#     interest_rate: float = Field(..., ge=0, le=50)
#     applicant_name: str = Field(..., min_length=2, max_length=200)
#     # ⭐ VALIDATION REMOVED: applicant_phone — now plain required string
#     applicant_phone: str

#     @model_validator(mode="after")
#     def _default_requested(self):
#         if self.requested_amount is None:
#             self.requested_amount = self.loan_amount
#         return self


# class LoanResponse(LoanFields):
#     id: int
#     tenant_id: int
#     application_number: str
#     agent_id: Optional[int] = None

#     approved_amount: Optional[float] = None
#     approved_tenure_months: Optional[int] = None
#     approved_interest_rate: Optional[float] = None
#     disbursed_amount: Optional[float] = None
#     emi_amount: Optional[float] = None
#     processing_fee: Optional[float] = None

#     stage: LoanStage
#     stage_updated_at: Optional[datetime] = None
#     submitted_at: Optional[datetime] = None
#     sanctioned_at: Optional[datetime] = None
#     disbursed_at: Optional[datetime] = None
#     rejected_at: Optional[datetime] = None
#     rejection_reason: Optional[str] = None

#     bank_reference_number: Optional[str] = None
#     bank_contact_person: Optional[str] = None
#     sanction_letter_url: Optional[str] = None
#     sanction_conditions: Optional[str] = None
#     disbursement_bank_reference: Optional[str] = None
#     disbursement_net_amount: Optional[float] = None

#     created_at: Optional[datetime] = None
#     updated_at: Optional[datetime] = None
#     model_config = ConfigDict(from_attributes=True)

#     @model_validator(mode="after")
#     def _letter_url(self):
#         if self.sanction_letter_url and self.sanction_letter_url.startswith("local:"):
#             self.sanction_letter_url = f"{API_PREFIX}/loans/{self.id}/sanction-letter"
#         return self


# # ───────── workflow action payloads ─────────
# class LoanSubmit(BaseModel):
#     bank_reference_number: Optional[str] = Field(None, max_length=100)
#     bank_contact_person: Optional[str] = Field(None, max_length=100)
#     remarks: Optional[str] = None


# class LoanTransition(BaseModel):
#     remarks: Optional[str] = None
#     bank_reference_number: Optional[str] = Field(None, max_length=100)


# class LoanSanction(BaseModel):
#     approved_amount: float = Field(..., gt=0)
#     approved_tenure_months: Optional[int] = Field(None, ge=1, le=360)
#     approved_interest_rate: Optional[float] = Field(None, ge=0, le=50)
#     sanction_letter_url: Optional[str] = Field(None, max_length=500)
#     sanction_conditions: Optional[str] = None
#     bank_reference_number: Optional[str] = Field(None, max_length=100)
#     remarks: Optional[str] = None


# class LoanDisburse(BaseModel):
#     disbursed_amount: float = Field(..., gt=0)
#     disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
#     disbursement_net_amount: Optional[float] = Field(None, ge=0)
#     disbursed_at: Optional[datetime] = None
#     remarks: Optional[str] = None


# class LoanReject(BaseModel):
#     reason: str = Field(..., min_length=3, max_length=2000)


# class LoanStageUpdate(BaseModel):
#     """Generic kanban-style move. Dispatches to the same guarded actions."""
#     stage: LoanStage
#     remarks: Optional[str] = None
#     approved_amount: Optional[float] = Field(None, ge=0)
#     disbursed_amount: Optional[float] = Field(None, ge=0)
#     rejection_reason: Optional[str] = None
#     bank_reference_number: Optional[str] = Field(None, max_length=100)
#     sanction_letter_url: Optional[str] = Field(None, max_length=500)
#     sanction_conditions: Optional[str] = None
#     disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
#     disbursement_net_amount: Optional[float] = Field(None, ge=0)


# class BulkStageUpdate(BaseModel):
#     loan_ids: List[int] = Field(..., min_length=1, max_length=100)
#     stage: LoanStage
#     remarks: Optional[str] = None
#     rejection_reason: Optional[str] = None


# # ═════════════════════════ KYC ═════════════════════════
# class KYCUploadResponse(BaseModel):
#     id: int
#     tenant_id: int
#     loan_id: int
#     doc_type: DocType
#     doc_label: Optional[str] = None
#     file_name: str
#     file_url: str                      # rewritten to the authenticated download URL
#     file_size: Optional[int] = None
#     file_type: Optional[str] = None
#     status: DocStatus
#     rejection_reason: Optional[str] = None
#     verified_by: Optional[int] = None
#     verified_at: Optional[datetime] = None
#     is_encrypted: bool = False
#     digital_signature: Optional[str] = None
#     uploaded_by: Optional[int] = None
#     created_at: datetime
#     expiry_date: Optional[datetime] = None
#     model_config = ConfigDict(from_attributes=True)

#     @model_validator(mode="after")
#     def _download_url(self):
#         self.file_url = f"{API_PREFIX}/kyc/{self.id}/download"
#         return self


# class KYCListItem(KYCUploadResponse):
#     applicant_name: Optional[str] = None
#     application_number: Optional[str] = None


# class KYCVerifyRequest(BaseModel):
#     status: DocStatus
#     rejection_reason: Optional[str] = None

#     @model_validator(mode="after")
#     def _need_reason(self):
#         if self.status == DocStatus.REJECTED and not (self.rejection_reason or "").strip():
#             raise ValueError("rejection_reason is required when status is 'rejected'")
#         return self


# # ═════════════════════════ COMMISSION ═════════════════════════
# class CommissionResponse(BaseModel):
#     id: int
#     tenant_id: int
#     loan_id: int
#     agent_id: Optional[int] = None
#     disbursed_amount: Optional[float] = None
#     payout_percentage: Optional[float] = None
#     expected_amount: Optional[float] = None
#     tds_deducted: Optional[float] = None
#     net_expected: Optional[float] = None
#     received_amount: Optional[float] = 0
#     received_date: Optional[datetime] = None
#     bank_reference: Optional[str] = None
#     invoice_number: Optional[str] = None
#     invoice_url: Optional[str] = None
#     status: CommissionStatus
#     dispute_reason: Optional[str] = None
#     dispute_date: Optional[datetime] = None
#     resolution_notes: Optional[str] = None
#     notes: Optional[str] = None
#     created_at: Optional[datetime] = None
#     updated_at: Optional[datetime] = None
#     model_config = ConfigDict(from_attributes=True)


# class CommissionMarkReceived(BaseModel):
#     received_amount: float = Field(..., ge=0)    # TOTAL received so far (absolute, not incremental)
#     received_date: Optional[datetime] = None
#     bank_reference: Optional[str] = Field(None, max_length=100)
#     invoice_number: Optional[str] = Field(None, max_length=100)
#     invoice_url: Optional[str] = Field(None, max_length=500)


# class CommissionDispute(BaseModel):
#     reason: str = Field(..., min_length=5, max_length=1000)


# class CommissionResolve(BaseModel):
#     resolution_notes: str = Field(..., min_length=3, max_length=2000)


# # ═════════════════════════ CREDIT CHECK ═════════════════════════
# class CreditCheckCreate(BaseModel):
#     lead_id: Optional[int] = None
#     loan_id: Optional[int] = None
#     bureau_name: str = Field("CIBIL", max_length=50)
#     consent_given: bool = False
#     # only needed when running on a lead (no loan yet)
#     pan: Optional[str] = None
#     applicant_name: Optional[str] = None
#     applicant_dob: Optional[datetime] = None
#     # ⭐ no validation on phone — it was never validated here anyway
#     applicant_phone: Optional[str] = None

#     @model_validator(mode="after")
#     def _validate(self):
#         if not self.loan_id and not self.lead_id:
#             raise ValueError("Provide either lead_id or loan_id")
#         if not self.consent_given:
#             raise ValueError("Applicant consent is required to pull a credit report (consent_given=true)")
#         if self.pan:
#             self.pan = self.pan.strip().upper()
#             if not PAN_RE.match(self.pan):
#                 raise ValueError("Invalid PAN format")
#         return self


# class CreditCheckRefresh(BaseModel):
#     consent_given: bool = False

#     @model_validator(mode="after")
#     def _consent(self):
#         if not self.consent_given:
#             raise ValueError("consent_given=true is required")
#         return self


# class CreditCheckResult(BaseModel):
#     """Manual entry of a bureau result (when report is pulled outside the system)."""
#     cibil_score: int = Field(..., ge=300, le=900)
#     report_url: Optional[str] = Field(None, max_length=500)
#     enquiries_last_6m: Optional[int] = Field(None, ge=0)
#     active_loans: Optional[int] = Field(None, ge=0)
#     overdue_amount: Optional[float] = Field(None, ge=0)
#     notes: Optional[str] = None


# class CreditCheckResponse(BaseModel):
#     id: int
#     tenant_id: int
#     lead_id: Optional[int] = None
#     loan_id: Optional[int] = None
#     bureau_name: Optional[str] = None
#     report_type: Optional[str] = None
#     cibil_score: Optional[int] = None
#     score_band: Optional[str] = None
#     risk_category: Optional[str] = None
#     enquiries_last_6m: Optional[int] = None
#     active_loans: Optional[int] = None
#     overdue_amount: Optional[float] = None
#     report_url: Optional[str] = None
#     provider_reference: Optional[str] = None
#     consent_given: Optional[bool] = None
#     consent_at: Optional[datetime] = None
#     fetched_by: Optional[int] = None
#     fetched_at: Optional[datetime] = None
#     notes: Optional[str] = None
#     model_config = ConfigDict(from_attributes=True)






# app/schemas/fintech.py
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.fintech import (
    LoanStage, DocStatus, CommissionStatus, EmploymentType,
)

LoanStageEnum, DocStatusEnum = LoanStage, DocStatus
CommissionStatusEnum, EmploymentTypeEnum = CommissionStatus, EmploymentType

API_PREFIX = "/api/v1/fintech"
PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")

class LenderFields(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=100)
    short_code: Optional[str] = Field(None, max_length=20)
    bank_type: Optional[str] = Field(None, max_length=50)
    logo_url: Optional[str] = Field(None, max_length=500)
    website: Optional[str] = Field(None, max_length=255)
    supported_products: Optional[List[str]] = None
    min_ticket_size: Optional[float] = Field(None, ge=0)
    max_ticket_size: Optional[float] = Field(None, ge=0)
    min_tenure_months: Optional[int] = Field(None, ge=1, le=360)
    max_tenure_months: Optional[int] = Field(None, ge=1, le=360)
    interest_rate_min: Optional[float] = Field(None, ge=0, le=50)
    interest_rate_max: Optional[float] = Field(None, ge=0, le=50)
    processing_fee_pct: Optional[float] = Field(None, ge=0, le=10)
    payout_percentage: Optional[float] = Field(None, gt=0, le=10)
    payout_slab: Optional[Dict[str, Any]] = None
    payout_cycle: Optional[str] = Field(None, max_length=20)
    expected_sanction_days: Optional[int] = Field(None, ge=1, le=180)
    expected_disbursement_days: Optional[int] = Field(None, ge=1, le=180)
    rm_name: Optional[str] = Field(None, max_length=100)
    rm_email: Optional[str] = Field(None, max_length=150)
    rm_phone: Optional[str] = Field(None, max_length=20)
    escalation_contact: Optional[str] = Field(None, max_length=100)
    escalation_phone: Optional[str] = Field(None, max_length=20)
    regional_office: Optional[str] = Field(None, max_length=255)
    mou_url: Optional[str] = Field(None, max_length=500)
    empanelment_letter_url: Optional[str] = Field(None, max_length=500)
    notes: Optional[str] = None

    @model_validator(mode="after")
    def _check_ranges(self):
        for lo, hi in (
            ("min_ticket_size", "max_ticket_size"),
            ("min_tenure_months", "max_tenure_months"),
            ("interest_rate_min", "interest_rate_max"),
        ):
            a, b = getattr(self, lo), getattr(self, hi)
            if a is not None and b is not None and b < a:
                raise ValueError(f"{hi} must be >= {lo}")
        return self

class LenderUpdate(LenderFields):
    pass

class LenderCreate(LenderFields):
    name: str = Field(..., min_length=2, max_length=100)
    bank_type: str = Field("Bank", max_length=50)
    payout_percentage: float = Field(..., gt=0, le=10)
    payout_cycle: str = Field("monthly", max_length=20)

class LenderResponse(LenderFields):
    id: int
    tenant_id: int
    is_active: bool
    avg_actual_tat_days: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

class LoanFields(BaseModel):
    lead_id: Optional[int] = None
    contact_id: Optional[int] = None
    lender_id: Optional[int] = None
    loan_type: Optional[str] = Field(None, max_length=50)
    loan_amount: Optional[float] = Field(None, gt=0)
    requested_amount: Optional[float] = Field(None, gt=0)
    tenure_months: Optional[int] = Field(None, ge=1, le=360)
    interest_rate: Optional[float] = Field(None, ge=0, le=50)
    purpose: Optional[str] = Field(None, max_length=255)
    down_payment: Optional[float] = Field(None, ge=0)
    applicant_name: Optional[str] = Field(None, min_length=2, max_length=200)
    applicant_phone: Optional[str] = None
    applicant_email: Optional[str] = Field(None, max_length=200)
    applicant_pan: Optional[str] = Field(None, max_length=20)
    applicant_aadhaar: Optional[str] = Field(None, max_length=20)
    applicant_dob: Optional[datetime] = None
    employment_type: Optional[EmploymentType] = None
    monthly_income: Optional[float] = Field(None, ge=0)
    company_name: Optional[str] = Field(None, max_length=200)
    designation: Optional[str] = Field(None, max_length=100)
    work_experience: Optional[int] = Field(None, ge=0, le=60)
    existing_emis: Optional[float] = Field(None, ge=0)
    cibil_score: Optional[int] = Field(None, ge=300, le=900)
    co_applicant_name: Optional[str] = Field(None, max_length=200)
    co_applicant_pan: Optional[str] = Field(None, max_length=20)
    co_applicant_income: Optional[float] = Field(None, ge=0)
    co_applicant_cibil: Optional[int] = Field(None, ge=300, le=900)
    co_applicant_relation: Optional[str] = Field(None, max_length=50)
    property_address: Optional[str] = None
    property_value: Optional[float] = Field(None, ge=0)
    property_type: Optional[str] = Field(None, max_length=50)
    property_doc_available: Optional[bool] = None
    source: Optional[str] = Field(None, max_length=50)
    notes: Optional[str] = None
    tags: Optional[List[str]] = None

class _LoanInput(LoanFields):
    @field_validator("applicant_pan", "co_applicant_pan")
    @classmethod
    def _pan(cls, v):
        if not v:
            return None
        v = v.strip().upper()
        if not PAN_RE.match(v):
            raise ValueError("Invalid PAN format (expected ABCDE1234F)")
        return v

    @field_validator("applicant_aadhaar")
    @classmethod
    def _aadhaar(cls, v):
        if not v:
            return None
        v = v.strip().upper()
        if re.fullmatch(r"X{8}\d{4}", v):
            return v
        digits = re.sub(r"\D", "", v)
        if len(digits) != 12:
            raise ValueError("Aadhaar must be 12 digits")
        return "XXXXXXXX" + digits[-4:]

class LoanUpdate(_LoanInput):
    pass

class LoanCreate(_LoanInput):
    loan_type: str = Field(..., min_length=2, max_length=50)
    loan_amount: float = Field(..., gt=0)
    tenure_months: int = Field(..., ge=1, le=360)
    interest_rate: float = Field(..., ge=0, le=50)
    applicant_name: str = Field(..., min_length=2, max_length=200)
    applicant_phone: str

    @model_validator(mode="after")
    def _default_requested(self):
        if self.requested_amount is None:
            self.requested_amount = self.loan_amount
        return self

class LoanResponse(LoanFields):
    id: int
    tenant_id: int
    application_number: str
    agent_id: Optional[int] = None
    approved_amount: Optional[float] = None
    approved_tenure_months: Optional[int] = None
    approved_interest_rate: Optional[float] = None
    disbursed_amount: Optional[float] = None
    emi_amount: Optional[float] = None
    processing_fee: Optional[float] = None
    stage: LoanStage
    stage_updated_at: Optional[datetime] = None
    submitted_at: Optional[datetime] = None
    sanctioned_at: Optional[datetime] = None
    disbursed_at: Optional[datetime] = None
    rejected_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    bank_reference_number: Optional[str] = None
    bank_contact_person: Optional[str] = None
    sanction_letter_url: Optional[str] = None
    sanction_conditions: Optional[str] = None
    disbursement_bank_reference: Optional[str] = None
    disbursement_net_amount: Optional[float] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def _letter_url(self):
        if self.sanction_letter_url and self.sanction_letter_url.startswith("local:"):
            self.sanction_letter_url = f"{API_PREFIX}/loans/{self.id}/sanction-letter"
        return self

class LoanSubmit(BaseModel):
    bank_reference_number: Optional[str] = Field(None, max_length=100)
    bank_contact_person: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None

class LoanTransition(BaseModel):
    remarks: Optional[str] = None
    bank_reference_number: Optional[str] = Field(None, max_length=100)

class LoanSanction(BaseModel):
    approved_amount: float = Field(..., gt=0)
    approved_tenure_months: Optional[int] = Field(None, ge=1, le=360)
    approved_interest_rate: Optional[float] = Field(None, ge=0, le=50)
    sanction_letter_url: Optional[str] = Field(None, max_length=500)
    sanction_conditions: Optional[str] = None
    bank_reference_number: Optional[str] = Field(None, max_length=100)
    remarks: Optional[str] = None

class LoanDisburse(BaseModel):
    disbursed_amount: float = Field(..., gt=0)
    disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
    disbursement_net_amount: Optional[float] = Field(None, ge=0)
    disbursed_at: Optional[datetime] = None
    remarks: Optional[str] = None

class LoanReject(BaseModel):
    reason: str = Field(..., min_length=3, max_length=2000)

class LoanStageUpdate(BaseModel):
    stage: LoanStage
    remarks: Optional[str] = None
    approved_amount: Optional[float] = Field(None, ge=0)
    disbursed_amount: Optional[float] = Field(None, ge=0)
    rejection_reason: Optional[str] = None
    bank_reference_number: Optional[str] = Field(None, max_length=100)
    sanction_letter_url: Optional[str] = Field(None, max_length=500)
    sanction_conditions: Optional[str] = None
    disbursement_bank_reference: Optional[str] = Field(None, max_length=100)
    disbursement_net_amount: Optional[float] = Field(None, ge=0)

class BulkStageUpdate(BaseModel):
    loan_ids: List[int] = Field(..., min_length=1, max_length=100)
    stage: LoanStage
    remarks: Optional[str] = None
    rejection_reason: Optional[str] = None

# ═════════════════════════ KYC ═════════════════════════
class KYCUploadResponse(BaseModel):
    id: int
    tenant_id: int
    loan_id: int
    doc_type: str  # ⭐ Changed from DocType to str
    doc_label: Optional[str] = None
    file_name: str
    file_url: str
    file_size: Optional[int] = None
    file_type: Optional[str] = None
    status: DocStatus
    rejection_reason: Optional[str] = None
    verified_by: Optional[int] = None
    verified_at: Optional[datetime] = None
    is_encrypted: bool = False
    digital_signature: Optional[str] = None
    uploaded_by: Optional[int] = None
    created_at: datetime
    expiry_date: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="after")
    def _download_url(self):
        self.file_url = f"{API_PREFIX}/kyc/{self.id}/download"
        return self

class KYCListItem(KYCUploadResponse):
    applicant_name: Optional[str] = None
    application_number: Optional[str] = None

class KYCVerifyRequest(BaseModel):
    status: DocStatus
    rejection_reason: Optional[str] = None

    @model_validator(mode="after")
    def _need_reason(self):
        if self.status == DocStatus.REJECTED and not (self.rejection_reason or "").strip():
            raise ValueError("rejection_reason is required when status is 'rejected'")
        return self

class CommissionResponse(BaseModel):
    id: int
    tenant_id: int
    loan_id: int
    agent_id: Optional[int] = None
    disbursed_amount: Optional[float] = None
    payout_percentage: Optional[float] = None
    expected_amount: Optional[float] = None
    tds_deducted: Optional[float] = None
    net_expected: Optional[float] = None
    received_amount: Optional[float] = 0
    received_date: Optional[datetime] = None
    bank_reference: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_url: Optional[str] = None
    status: CommissionStatus
    dispute_reason: Optional[str] = None
    dispute_date: Optional[datetime] = None
    resolution_notes: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    model_config = ConfigDict(from_attributes=True)

class CommissionMarkReceived(BaseModel):
    received_amount: float = Field(..., ge=0)
    received_date: Optional[datetime] = None
    bank_reference: Optional[str] = Field(None, max_length=100)
    invoice_number: Optional[str] = Field(None, max_length=100)
    invoice_url: Optional[str] = Field(None, max_length=500)

class CommissionDispute(BaseModel):
    reason: str = Field(..., min_length=5, max_length=1000)

class CommissionResolve(BaseModel):
    resolution_notes: str = Field(..., min_length=3, max_length=2000)

class CreditCheckCreate(BaseModel):
    lead_id: Optional[int] = None
    loan_id: Optional[int] = None
    bureau_name: str = Field("CIBIL", max_length=50)
    consent_given: bool = False
    pan: Optional[str] = None
    applicant_name: Optional[str] = None
    applicant_dob: Optional[datetime] = None
    applicant_phone: Optional[str] = None

    @model_validator(mode="after")
    def _validate(self):
        if not self.loan_id and not self.lead_id:
            raise ValueError("Provide either lead_id or loan_id")
        if not self.consent_given:
            raise ValueError("Applicant consent is required to pull a credit report (consent_given=true)")
        if self.pan:
            self.pan = self.pan.strip().upper()
            if not PAN_RE.match(self.pan):
                raise ValueError("Invalid PAN format")
        return self

class CreditCheckRefresh(BaseModel):
    consent_given: bool = False

    @model_validator(mode="after")
    def _consent(self):
        if not self.consent_given:
            raise ValueError("consent_given=true is required")
        return self

class CreditCheckResult(BaseModel):
    cibil_score: int = Field(..., ge=300, le=900)
    report_url: Optional[str] = Field(None, max_length=500)
    enquiries_last_6m: Optional[int] = Field(None, ge=0)
    active_loans: Optional[int] = Field(None, ge=0)
    overdue_amount: Optional[float] = Field(None, ge=0)
    notes: Optional[str] = None

class CreditCheckResponse(BaseModel):
    id: int
    tenant_id: int
    lead_id: Optional[int] = None
    loan_id: Optional[int] = None
    bureau_name: Optional[str] = None
    report_type: Optional[str] = None
    cibil_score: Optional[int] = None
    score_band: Optional[str] = None
    risk_category: Optional[str] = None
    enquiries_last_6m: Optional[int] = None
    active_loans: Optional[int] = None
    overdue_amount: Optional[float] = None
    report_url: Optional[str] = None
    provider_reference: Optional[str] = None
    consent_given: Optional[bool] = None
    consent_at: Optional[datetime] = None
    fetched_by: Optional[int] = None
    fetched_at: Optional[datetime] = None
    notes: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)