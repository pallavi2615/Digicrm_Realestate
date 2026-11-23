# # app/services/fintech_workflow.py
# # All business rules live here so routes stay thin.

# import hashlib
# import os
# import uuid
# from datetime import datetime, timezone
# from typing import Any, Dict, List, Optional, Tuple

# from fastapi import HTTPException
# from sqlalchemy.orm import Session

# from app.models.fintech import (
#     Commission, CommissionStatus, CreditCheck, DocStatus,
#     KYCDocument, LoanApplication, LoanStage, LoanStageHistory,
# )

# # TDS on commission. Rate has changed in recent budgets and depends on the
# # section that applies to your payouts -> keep it configurable & confirm with your CA.
# TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))


# def utc_now() -> datetime:
#     """Naive UTC (DB columns are DateTime without tz; mixing aware/naive raises TypeError)."""
#     return datetime.now(timezone.utc).replace(tzinfo=None)


# def new_application_number() -> str:
#     return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"


# # ═════════════════════════ EMI ═════════════════════════
# def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
#     if not principal or not months:
#         return None
#     r = (annual_rate or 0) / 12 / 100
#     if r == 0:
#         return round(principal / months, 2)
#     f = (1 + r) ** months
#     return round(principal * r * f / (f - 1), 2)


# # ═════════════════════════ STATE MACHINE ═════════════════════════
# S = LoanStage
# ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
#     S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
#     S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
#     S.DISBURSED:         set(),
#     S.REJECTED:          {S.DOCS_PENDING},       # reopen
# }


# def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
#     frm = frm or S.DOCS_PENDING
#     if to not in ALLOWED_TRANSITIONS.get(frm, set()):
#         allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
#         raise HTTPException(
#             409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
#         )


# def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
#                    user_id: Optional[int], remarks: Optional[str] = None) -> None:
#     db.add(LoanStageHistory(
#         tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
#         changed_by=user_id, remarks=remarks,
#     ))


# # ═════════════════════════ DOCUMENT CHECKLIST (dynamic) ═════════════════════════
# ID_PROOFS = [DocType.AADHAAR, DocType.VOTER_ID, DocType.PASSPORT, DocType.DRIVING_LICENSE]
# PROPERTY_KEYWORDS = ("home", "property", "lap", "mortgage", "plot", "construction")


# # def required_doc_groups(loan: LoanApplication) -> List[dict]:
# #     """Each group is satisfied if ANY of its accepted doc types is VERIFIED."""
# #     groups = [
# #         {"label": "PAN card", "types": [DocType.PAN]},
# #         {"label": "Identity / address proof", "types": ID_PROOFS},
# #         {"label": "Photograph", "types": [DocType.PHOTOGRAPH]},
# #     ]
# #     emp = loan.employment_type
# #     emp = getattr(emp, "value", emp)
# #     if emp == "salaried":
# #         groups += [{"label": "Salary slip", "types": [DocType.SALARY_SLIP]},
# #                    {"label": "Bank statement", "types": [DocType.BANK_STATEMENT]}]
# #     elif emp in ("self_employed", "business"):
# #         groups += [{"label": "Income tax return", "types": [DocType.ITR]},
# #                    {"label": "Bank statement", "types": [DocType.BANK_STATEMENT]}]
# #     else:
# #         groups.append({"label": "Bank statement", "types": [DocType.BANK_STATEMENT]})

# #     lt = (loan.loan_type or "").lower()
# #     if any(k in lt for k in PROPERTY_KEYWORDS):
# #         groups.append({"label": "Property documents", "types": [DocType.PROPERTY_DOC, DocType.SALE_DEED]})
# #     return groups


# # ═══════════════════════════════════════════════════════════
# # UK-SPECIFIC DOCUMENT CHECKLIST
# # ═══════════════════════════════════════════════════════════

# def required_doc_groups(loan: LoanApplication) -> List[dict]:
#     """
#     UK-specific required documents, based on:
#     - Loan type (Personal, Home, Business, Buy-to-Let)
#     - Employment type (Salaried, Self-Employed, Business)
#     - Loan stage (initial, review, sanction)
#     """
#     groups = []
    
#     # ═══════════════════════════════════════════════════════════
#     # ALWAYS REQUIRED (Identity + Address)
#     # ═══════════════════════════════════════════════════════════
#     groups += [
#         {
#             "label": "Identity Verification",
#             "category": "identity",
#             "types": [DocType.PASSPORT, DocType.UK_DRIVING_LICENSE, DocType.NATIONAL_ID],
#         },
#         {
#             "label": "Proof of Address",
#             "category": "address",
#             "types": [DocType.UTILITY_BILL, DocType.COUNCIL_TAX_BILL, 
#                       DocType.BANK_STATEMENT_ADDRESS, DocType.TENANCY_AGREEMENT],
#         },
#     ]
    
#     # ═══════════════════════════════════════════════════════════
#     # EMPLOYMENT + INCOME (based on employment type)
#     # ═══════════════════════════════════════════════════════════
#     emp = loan.employment_type
#     emp = getattr(emp, "value", emp)
    
#     if emp == "salaried":
#         groups += [
#             {
#                 "label": "Employment Confirmation",
#                 "category": "employment",
#                 "types": [DocType.EMPLOYMENT_CONTRACT, DocType.EMPLOYMENT_CONFIRMATION, 
#                           DocType.EMPLOYER_DETAILS],
#             },
#             {
#                 "label": "Salary Slips (Last 3 months)",
#                 "category": "income",
#                 "types": [DocType.SALARY_SLIP],
#             },
#             {
#                 "label": "P60 (Last 2 years)",
#                 "category": "income",
#                 "types": [DocType.P60],
#             },
#             {
#                 "label": "Personal Bank Statements (Last 3-6 months)",
#                 "category": "bank",
#                 "types": [DocType.PERSONAL_BANK_STATEMENT],
#             },
#         ]
#     elif emp in ("self_employed", "business"):
#         groups += [
#             {
#                 "label": "SA302 / Tax Year Overview (Last 2 years)",
#                 "category": "self_employed",
#                 "types": [DocType.SA302, DocType.TAX_YEAR_OVERVIEW],
#             },
#             {
#                 "label": "Business Accounts",
#                 "category": "self_employed",
#                 "types": [DocType.BUSINESS_ACCOUNTS],
#             },
#             {
#                 "label": "UTR Details",
#                 "category": "self_employed",
#                 "types": [DocType.UTR_DETAILS],
#             },
#             {
#                 "label": "Business Bank Statements (Last 6 months)",
#                 "category": "bank",
#                 "types": [DocType.BUSINESS_BANK_STATEMENT],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # CREDIT REPORT (always for UK lending)
#     # ═══════════════════════════════════════════════════════════
#     groups.append({
#         "label": "Credit Report",
#         "category": "credit",
#         "types": [DocType.EXPERIAN_REPORT, DocType.EQUIFAX_REPORT, DocType.TRANSUNION_REPORT],
#     })
    
#     # ═══════════════════════════════════════════════════════════
#     # EXISTING LIABILITIES (if any)
#     # ═══════════════════════════════════════════════════════════
#     if loan.existing_emis and loan.existing_emis > 0:
#         groups.append({
#             "label": "Existing Liabilities",
#             "category": "liabilities",
#             "types": [DocType.EXISTING_LOAN_STATEMENT, DocType.CREDIT_CARD_STATEMENT, 
#                       DocType.MORTGAGE_STATEMENT],
#         })
    
#     # ═══════════════════════════════════════════════════════════
#     # RESIDENTIAL & IMMIGRATION STATUS (if non-UK national)
#     # ═══════════════════════════════════════════════════════════
#     # Check if applicant is on visa (custom_fields)
#     cf = loan.custom_fields or {}
#     if cf.get("is_non_uk_national") or cf.get("visa_required"):
#         groups.append({
#             "label": "Residential & Immigration Status",
#             "category": "immigration",
#             "types": [DocType.VISA, DocType.E_VISA, DocType.SHARE_CODE, 
#                       DocType.RESIDENCY_EVIDENCE],
#         })
    
#     # ═══════════════════════════════════════════════════════════
#     # PROPERTY DOCUMENTS (for Home Loan, LAP, Buy-to-Let)
#     # ═══════════════════════════════════════════════════════════
#     lt = (loan.loan_type or "").lower()
#     if any(k in lt for k in ("home", "property", "lap", "mortgage", "buy-to-let", "btl")):
#         groups += [
#             {
#                 "label": "Property Details",
#                 "category": "property",
#                 "types": [DocType.PROPERTY_DETAILS],
#             },
#             {
#                 "label": "Valuation Report",
#                 "category": "property",
#                 "types": [DocType.VALUATION_REPORT],
#             },
#             {
#                 "label": "Title Register",
#                 "category": "property",
#                 "types": [DocType.TITLE_REGISTER],
#             },
#             {
#                 "label": "Mortgage Offer",
#                 "category": "property",
#                 "types": [DocType.MORTGAGE_OFFER],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # VEHICLE DOCUMENTS (for Vehicle Loan, Hire Purchase)
#     # ═══════════════════════════════════════════════════════════
#     if any(k in lt for k in ("vehicle", "car", "auto", "hire")):
#         groups += [
#             {
#                 "label": "Vehicle Registration",
#                 "category": "vehicle",
#                 "types": [DocType.VEHICLE_REGISTRATION],
#             },
#             {
#                 "label": "Purchase Invoice",
#                 "category": "vehicle",
#                 "types": [DocType.PURCHASE_INVOICE],
#             },
#             {
#                 "label": "Vehicle Insurance",
#                 "category": "vehicle",
#                 "types": [DocType.VEHICLE_INSURANCE],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # BUSINESS DOCUMENTS (KYB - for Business Loan)
#     # ═══════════════════════════════════════════════════════════
#     if "business" in lt or emp == "business":
#         groups += [
#             {
#                 "label": "Certificate of Incorporation",
#                 "category": "kyb",
#                 "types": [DocType.CERTIFICATE_OF_INCORPORATION],
#             },
#             {
#                 "label": "Companies House Details",
#                 "category": "kyb",
#                 "types": [DocType.COMPANIES_HOUSE_DETAILS],
#             },
#             {
#                 "label": "VAT Certificate",
#                 "category": "kyb",
#                 "types": [DocType.VAT_CERTIFICATE],
#             },
#             {
#                 "label": "Company Accounts",
#                 "category": "kyb",
#                 "types": [DocType.COMPANY_ACCOUNTS],
#             },
#         ]
    
#     # ═══════════════════════════════════════════════════════════
#     # LOAN APPLICATION DOCUMENTS (always)
#     # ═══════════════════════════════════════════════════════════
#     groups += [
#         {
#             "label": "Loan Application Form",
#             "category": "loan",
#             "types": [DocType.LOAN_APPLICATION_FORM],
#         },
#         {
#             "label": "Loan Purpose Statement",
#             "category": "loan",
#             "types": [DocType.LOAN_PURPOSE],
#         },
#     ]
    
#     return groups

# # def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
# #     docs = db.query(KYCDocument).filter(
# #         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
# #     ).all()
# #     out = []
# #     for g in required_doc_groups(loan):
# #         matched = [d for d in docs if d.doc_type in g["types"]]
# #         statuses = {d.status for d in matched}
# #         if DocStatus.VERIFIED in statuses:
# #             st = "verified"
# #         elif DocStatus.PENDING in statuses:
# #             st = "pending"
# #         elif DocStatus.REJECTED in statuses:
# #             st = "rejected"
# #         else:
# #             st = "missing"
# #         out.append({
# #             "label": g["label"],
# #             "accepted_types": [t.value for t in g["types"]],
# #             "status": st,
# #             "doc_ids": [d.id for d in matched],
# #         })
# #     return out

# def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
#     """
#     Returns list of required documents with their status.
#     Each group has: label, category, types, status, stage_required
#     """
#     docs = db.query(KYCDocument).filter(
#         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
#     ).all()
    
#     out = []
#     for g in required_doc_groups(loan):
#         matched = [d for d in docs if d.doc_type in g["types"]]
#         statuses = {d.status for d in matched}
        
#         if DocStatus.VERIFIED in statuses:
#             st = "verified"
#         elif DocStatus.PENDING in statuses:
#             st = "pending"
#         elif DocStatus.REJECTED in statuses:
#             st = "rejected"
#         else:
#             st = "missing"
        
#         # ⭐ Stage-wise requirement
#         stage_required_at = "docs_pending"  # Default
#         if g["category"] in ("identity", "address", "employment", "income", "bank"):
#             stage_required_at = "docs_pending"
#         elif g["category"] in ("credit", "liabilities"):
#             stage_required_at = "under_review"
#         elif g["category"] in ("property", "vehicle", "kyb"):
#             stage_required_at = "submitted_to_bank"
#         elif g["category"] == "loan":
#             stage_required_at = "docs_pending"
        
#         out.append({
#             "label": g["label"],
#             "category": g["category"],
#             "accepted_types": [t.value for t in g["types"]],
#             "status": st,
#             "doc_ids": [d.id for d in matched],
#             "stage_required_at": stage_required_at,  # ⭐ NEW
#             "is_blocking": st != "verified",  # ⭐ NEW
#         })
    
#     return out

# REQUIRED_FIELDS = [
#     "loan_type", "loan_amount", "tenure_months", "interest_rate",
#     "applicant_name", "applicant_phone", "applicant_pan", "employment_type", "lender_id",
# ]


# # def submission_readiness(db: Session, loan: LoanApplication) -> dict:
# #     blockers: List[dict] = []

# #     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
# #     if missing:
# #         blockers.append({"type": "missing_fields", "fields": missing,
# #                          "message": f"Complete applicant/loan details: {', '.join(missing)}"})

# #     checklist = document_checklist(db, loan)
# #     not_ok = [c["label"] for c in checklist if c["status"] != "verified"]
# #     if not_ok:
# #         blockers.append({"type": "documents", "items": not_ok,
# #                          "message": f"Documents not verified yet: {', '.join(not_ok)}"})

# #     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
# #         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
# #     ).first()
# #     if not has_score:
# #         blockers.append({"type": "credit_check", "message": "Run a credit bureau check first"})

# #     return {"ready": not blockers, "blockers": blockers, "checklist": checklist}

# def submission_readiness(db: Session, loan: LoanApplication) -> dict:
#     """
#     Check if loan is ready to be submitted.
#     Only checks documents required for 'submitted_to_bank' stage.
#     """
#     blockers = []
    
#     # 1. Check required fields
#     REQUIRED_FIELDS = [
#         "loan_type", "loan_amount", "tenure_months", "interest_rate",
#         "applicant_name", "applicant_phone", "employment_type", "lender_id",
#     ]
#     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
#     if missing:
#         blockers.append({
#             "type": "missing_fields",
#             "fields": missing,
#             "message": f"Complete applicant/loan details: {', '.join(missing)}"
#         })
    
#     # 2. Check documents for submission stage
#     checklist = document_checklist(db, loan)
#     # Only "docs_pending" and "submitted_to_bank" stage docs
#     stage_docs = [c for c in checklist if c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
#     not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
#     if not_ok:
#         blockers.append({
#             "type": "documents",
#             "items": not_ok,
#             "message": f"Documents not verified yet: {', '.join(not_ok)}"
#         })
    
#     # 3. Check credit score
#     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
#         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
#     ).first()
#     if not has_score:
#         blockers.append({
#             "type": "credit_check",
#             "message": "Run a credit bureau check first"
#         })
    
#     return {
#         "ready": not blockers,
#         "blockers": blockers,
#         "checklist": checklist,
#         "required_for_submission": [c["label"] for c in stage_docs],
#     }


# # ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
# def resolve_payout_pct(lender, amount: Optional[float]) -> float:
#     """Slab format: {"slabs":[{"min":0,"max":5000000,"pct":1.0},{"min":5000000,"max":null,"pct":1.25}]}"""
#     base = lender.payout_percentage or 0
#     slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
#     if not slabs or not amount:
#         return base
#     for s in slabs:
#         lo, hi = s.get("min") or 0, s.get("max")
#         if amount >= lo and (hi is None or amount < hi):
#             return float(s.get("pct", base))
#     return base


# def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
#     if not lender or not loan.disbursed_amount:
#         return None
#     pct = resolve_payout_pct(lender, loan.disbursed_amount)
#     expected = round(loan.disbursed_amount * pct / 100, 2)
#     tds = round(expected * TDS_PCT / 100, 2)
#     net = round(expected - tds, 2)

#     c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
#     if not c:
#         c = Commission(
#             tenant_id=loan.tenant_id, loan_id=loan.id,
#             agent_id=loan.agent_id or fallback_agent_id,
#             status=CommissionStatus.PENDING, received_amount=0,
#         )
#         db.add(c)
#     elif c.status != CommissionStatus.PENDING:
#         return c                      # money already moving -> never silently rewrite
#     c.disbursed_amount = loan.disbursed_amount
#     c.payout_percentage = pct
#     c.expected_amount = expected
#     c.tds_deducted = tds
#     c.net_expected = net
#     return c


# # ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
# WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}


# def _first(obj: Any, names: Tuple[str, ...]):
#     for n in names:
#         v = getattr(obj, n, None)
#         if v not in (None, ""):
#             return v
#     return None


# def lead_is_won(lead: Any) -> bool:
#     for attr in ("status", "stage"):
#         v = getattr(lead, attr, None)
#         if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
#             return True
#     return False


# def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
#     """Idempotent. Creates a DOCS_PENDING loan file pre-filled from the lead.
#     Does NOT commit – caller commits (so it can run inside the lead-update transaction)."""
#     existing = db.query(LoanApplication).filter(
#         LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
#     ).first()
#     if existing:
#         return existing

#     amount = _first(lead, ("deal_value", "value", "amount", "expected_value", "budget"))
#     owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id
#     loan = LoanApplication(
#         tenant_id=lead.tenant_id,
#         lead_id=lead.id,
#         contact_id=getattr(lead, "contact_id", None),
#         agent_id=owner,
#         application_number=new_application_number(),
#         applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
#         applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
#         applicant_email=_first(lead, ("email",)),
#         loan_amount=amount, requested_amount=amount,
#         source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
#     )
#     db.add(loan)
#     db.flush()
#     record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
#     return loan


# def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
#     """Call this from your lead stage-change route right after the status becomes 'won'."""
#     if lead_is_won(lead):
#         return create_draft_from_lead(db, lead, user_id)
#     return None


# # ═════════════════════════ CREDIT BUREAU ═════════════════════════
# class BureauError(Exception):
#     pass


# def score_band(score: int) -> Tuple[str, str]:
#     if score >= 750: return "Excellent", "Low Risk"
#     if score >= 700: return "Good", "Low-Medium Risk"
#     if score >= 650: return "Fair", "Medium Risk"
#     if score >= 550: return "Poor", "High Risk"
#     return "Very Poor", "Very High Risk"


# class MockBureauProvider:
#     """DEV ONLY – deterministic fake data derived from PAN. Not a real bureau pull."""
#     name = "mock"

#     def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
#               dob=None, phone: Optional[str] = None) -> dict:
#         h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
#         return {
#             "cibil_score": 550 + h % 351,
#             "enquiries_last_6m": h % 6,
#             "active_loans": (h // 7) % 5,
#             "overdue_amount": 0.0,
#             "report_url": None,
#             "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
#         }


# def get_bureau_provider():
#     """Plug a real provider here (bureau membership / licensed aggregator API) and select via env.
#     Implement a class with the same .fetch(...) signature returning the same dict keys."""
#     kind = os.getenv("BUREAU_PROVIDER", "mock").lower()
#     if kind == "mock":
#         return MockBureauProvider()
#     raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")







# # app/services/fintech_workflow.py
# # All business rules live here so routes stay thin.

# import hashlib
# import os
# import uuid
# from datetime import datetime, timezone
# from typing import Any, Dict, List, Optional, Tuple

# from fastapi import HTTPException
# from sqlalchemy.orm import Session

# from app.models.fintech import (
#     Commission, CommissionStatus, CreditCheck, DocStatus,
#     KYCDocument, LoanApplication, LoanStage, LoanStageHistory,
# )

# TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))

# def utc_now() -> datetime:
#     return datetime.now(timezone.utc).replace(tzinfo=None)

# def new_application_number() -> str:
#     return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"

# def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
#     if not principal or not months:
#         return None
#     r = (annual_rate or 0) / 12 / 100
#     if r == 0:
#         return round(principal / months, 2)
#     f = (1 + r) ** months
#     return round(principal * r * f / (f - 1), 2)

# S = LoanStage
# ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
#     S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
#     S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
#     S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
#     S.DISBURSED:         set(),
#     S.REJECTED:          {S.DOCS_PENDING},
# }

# def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
#     frm = frm or S.DOCS_PENDING
#     if to not in ALLOWED_TRANSITIONS.get(frm, set()):
#         allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
#         raise HTTPException(
#             409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
#         )

# def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
#                    user_id: Optional[int], remarks: Optional[str] = None) -> None:
#     db.add(LoanStageHistory(
#         tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
#         changed_by=user_id, remarks=remarks,
#     ))

# # ═════════════════════════ INDIAN DOCUMENT CHECKLIST ═════════════════════════
# def required_doc_groups(loan: LoanApplication) -> List[dict]:
#     """
#     Indian required documents, based on loan type and employment.
#     """
#     groups = []
    
#     # 1. ALWAYS REQUIRED (Identity + Address)
#     groups += [
#         {
#             "label": "Identity Proof (KYC)",
#             "category": "identity",
#             "types": ["aadhaar", "pan", "voter_id", "passport", "driving_license"],
#         },
#         {
#             "label": "Address Proof",
#             "category": "address",
#             "types": ["utility_bill", "rent_agreement", "bank_statement_address"],
#         },
#     ]
    
#     # 2. EMPLOYMENT + INCOME
#     emp = getattr(loan.employment_type, "value", loan.employment_type)
    
#     if emp == "salaried":
#         groups += [
#             {
#                 "label": "Employment Proof",
#                 "category": "employment",
#                 "types": ["salary_slip", "form_16"],
#             },
#             {
#                 "label": "Bank Statements",
#                 "category": "bank",
#                 "types": ["bank_statement"],
#             },
#         ]
#     elif emp in ("self_employed", "business"):
#         groups += [
#             {
#                 "label": "Income Proof",
#                 "category": "income",
#                 "types": ["itr", "gst_returns"],
#             },
#             {
#                 "label": "Bank Statements",
#                 "category": "bank",
#                 "types": ["bank_statement"],
#             },
#         ]
    
#     # 3. PROPERTY DOCUMENTS
#     lt = (loan.loan_type or "").lower()
#     if any(k in lt for k in ("home", "property", "lap", "mortgage")):
#         groups.append({
#             "label": "Property Documents",
#             "category": "property",
#             "types": ["property_papers", "sale_deed", "noc"],
#         })
    
#     # 4. OTHER
#     groups.append({
#         "label": "Photograph & Signature",
#         "category": "other",
#         "types": ["photograph", "signature"],
#     })
    
#     return groups

# def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
#     docs = db.query(KYCDocument).filter(
#         KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
#     ).all()
    
#     out = []
#     for g in required_doc_groups(loan):
#         matched = [d for d in docs if d.doc_type in g["types"]]
#         statuses = {d.status for d in matched}
        
#         if DocStatus.VERIFIED in statuses:
#             st = "verified"
#         elif DocStatus.PENDING in statuses:
#             st = "pending"
#         elif DocStatus.REJECTED in statuses:
#             st = "rejected"
#         else:
#             st = "missing"
        
#         stage_required_at = "docs_pending"
        
#         out.append({
#             "label": g["label"],
#             "category": g["category"],
#             "accepted_types": g["types"],
#             "status": st,
#             "doc_ids": [d.id for d in matched],
#             "stage_required_at": stage_required_at,
#             "is_blocking": st != "verified",
#         })
    
#     return out

# def submission_readiness(db: Session, loan: LoanApplication) -> dict:
#     blockers = []
#     REQUIRED_FIELDS = [
#         "loan_type", "loan_amount", "tenure_months", "interest_rate",
#         "applicant_name", "applicant_phone", "employment_type", "lender_id",
#     ]
#     missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
#     if missing:
#         blockers.append({
#             "type": "missing_fields",
#             "fields": missing,
#             "message": f"Complete applicant/loan details: {', '.join(missing)}"
#         })
    
#     checklist = document_checklist(db, loan)
#     stage_docs = [c for c in checklist if c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
#     not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
#     if not_ok:
#         blockers.append({
#             "type": "documents",
#             "items": not_ok,
#             "message": f"Documents not verified yet: {', '.join(not_ok)}"
#         })
    
#     has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
#         CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
#     ).first()
#     if not has_score:
#         blockers.append({
#             "type": "credit_check",
#             "message": "Run a credit bureau check first"
#         })
    
#     return {
#         "ready": not blockers,
#         "blockers": blockers,
#         "checklist": checklist,
#         "required_for_submission": [c["label"] for c in stage_docs],
#     }

# # ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
# def resolve_payout_pct(lender, amount: Optional[float]) -> float:
#     base = lender.payout_percentage or 0
#     slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
#     if not slabs or not amount:
#         return base
#     for s in slabs:
#         lo, hi = s.get("min") or 0, s.get("max")
#         if amount >= lo and (hi is None or amount < hi):
#             return float(s.get("pct", base))
#     return base

# def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
#     if not lender or not loan.disbursed_amount:
#         return None
#     pct = resolve_payout_pct(lender, loan.disbursed_amount)
#     expected = round(loan.disbursed_amount * pct / 100, 2)
#     tds = round(expected * TDS_PCT / 100, 2)
#     net = round(expected - tds, 2)

#     c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
#     if not c:
#         c = Commission(
#             tenant_id=loan.tenant_id, loan_id=loan.id,
#             agent_id=loan.agent_id or fallback_agent_id,
#             status=CommissionStatus.PENDING, received_amount=0,
#         )
#         db.add(c)
#     elif c.status != CommissionStatus.PENDING:
#         return c
#     c.disbursed_amount = loan.disbursed_amount
#     c.payout_percentage = pct
#     c.expected_amount = expected
#     c.tds_deducted = tds
#     c.net_expected = net
#     return c

# # ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
# WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}

# def _first(obj: Any, names: Tuple[str, ...]):
#     for n in names:
#         v = getattr(obj, n, None)
#         if v not in (None, ""):
#             return v
#     return None

# def lead_is_won(lead: Any) -> bool:
#     for attr in ("status", "stage"):
#         v = getattr(lead, attr, None)
#         if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
#             return True
#     return False

# def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
#     existing = db.query(LoanApplication).filter(
#         LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
#     ).first()
#     if existing:
#         return existing

#     amount = _first(lead, ("deal_value", "value", "amount", "expected_value", "budget"))
#     owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id
#     loan = LoanApplication(
#         tenant_id=lead.tenant_id,
#         lead_id=lead.id,
#         contact_id=getattr(lead, "contact_id", None),
#         agent_id=owner,
#         application_number=new_application_number(),
#         applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
#         applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
#         applicant_email=_first(lead, ("email",)),
#         loan_amount=amount, requested_amount=amount,
#         source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
#     )
#     db.add(loan)
#     db.flush()
#     record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
#     return loan

# def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
#     if lead_is_won(lead):
#         return create_draft_from_lead(db, lead, user_id)
#     return None

# # ═════════════════════════ CREDIT BUREAU ═════════════════════════
# class BureauError(Exception):
#     pass

# def score_band(score: int) -> Tuple[str, str]:
#     if score >= 750: return "Excellent", "Low Risk"
#     if score >= 700: return "Good", "Low-Medium Risk"
#     if score >= 650: return "Fair", "Medium Risk"
#     if score >= 550: return "Poor", "High Risk"
#     return "Very Poor", "Very High Risk"

# class MockBureauProvider:
#     name = "mock"
#     def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
#               dob=None, phone: Optional[str] = None) -> dict:
#         h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
#         return {
#             "cibil_score": 550 + h % 351,
#             "enquiries_last_6m": h % 6,
#             "active_loans": (h // 7) % 5,
#             "overdue_amount": 0.0,
#             "report_url": None,
#             "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
#         }

# def get_bureau_provider():
#     kind = os.getenv("BUREAU_PROVIDER", "mock").lower()
#     if kind == "mock":
#         return MockBureauProvider()
#     raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")





# app/services/fintech_workflow.py
# All business rules live here so routes stay thin.

import hashlib
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.fintech import (
    Commission, CommissionStatus, CreditCheck, DocStatus,
    KYCDocument, LoanApplication, LoanStage, LoanStageHistory,
)
from app.models.tenant import Tenant # ⭐ Tenant import kiya

TDS_PCT = float(os.getenv("COMMISSION_TDS_PCT", "2"))

def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)

def new_application_number() -> str:
    return f"LA{datetime.now().strftime('%y%m%d')}{uuid.uuid4().hex[:6].upper()}"

def calc_emi(principal: Optional[float], annual_rate: Optional[float], months: Optional[int]) -> Optional[float]:
    if not principal or not months:
        return None
    r = (annual_rate or 0) / 12 / 100
    if r == 0:
        return round(principal / months, 2)
    f = (1 + r) ** months
    return round(principal * r * f / (f - 1), 2)

S = LoanStage
ALLOWED_TRANSITIONS: Dict[LoanStage, set] = {
    S.DOCS_PENDING:      {S.SUBMITTED_TO_BANK, S.REJECTED},
    S.SUBMITTED_TO_BANK: {S.UNDER_REVIEW, S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
    S.UNDER_REVIEW:      {S.SANCTIONED, S.REJECTED, S.DOCS_PENDING},
    S.SANCTIONED:        {S.DISBURSED, S.REJECTED},
    S.DISBURSED:         set(),
    S.REJECTED:          {S.DOCS_PENDING},
}

def assert_transition(frm: Optional[LoanStage], to: LoanStage) -> None:
    frm = frm or S.DOCS_PENDING
    if to not in ALLOWED_TRANSITIONS.get(frm, set()):
        allowed = sorted(s.value for s in ALLOWED_TRANSITIONS.get(frm, set()))
        raise HTTPException(
            409, f"Cannot move loan from '{frm.value}' to '{to.value}'. Allowed next stages: {allowed}"
        )

def record_history(db: Session, loan: LoanApplication, frm: Optional[str], to: str,
                   user_id: Optional[int], remarks: Optional[str] = None) -> None:
    db.add(LoanStageHistory(
        tenant_id=loan.tenant_id, loan_id=loan.id, from_stage=frm, to_stage=to,
        changed_by=user_id, remarks=remarks,
    ))

# ═════════════════════════ DYNAMIC DOCUMENT CHECKLIST (India vs UK) ═════════════════════════
def required_doc_groups(db: Session, loan: LoanApplication) -> List[dict]:
    """
    Tenant ki country (launch_config se) ke hisaab se required documents return karein.
    """
    # 1. Tenant ki details nikaalein
    tenant = db.query(Tenant).filter(Tenant.id == loan.tenant_id).first()
    
    # 2. Default country UK maan lein, agar launch_config mein mile toh wahi use karein
    tenant_country = "UK" 
    if tenant and tenant.launch_config:
        step1 = tenant.launch_config.get("step1", {})
        tenant_country = step1.get("country", "UK").upper()

    groups = []
    
    # ⭐ Agar Country UK hai
    if tenant_country == "UK":
        groups = [
            {
                "label": "Identity Verification (KYC)",
                "category": "identity",
                "types": ["passport", "uk_driving_license", "national_id"],
            },
            {
                "label": "Proof of Address",
                "category": "address",
                "types": ["utility_bill", "council_tax_bill", "bank_statement_address", "tenancy_agreement"],
            },
            {
                "label": "Personal Information",
                "category": "personal",
                "types": ["date_of_birth_proof", "national_insurance", "address_history"],
            },
            {
                "label": "Employment Details",
                "category": "employment",
                "types": ["employment_contract", "employer_details", "employment_confirmation"],
            },
            {
                "label": "Income Proof",
                "category": "income",
                "types": ["salary_slip", "p60", "pension_statement", "bonus_statement"],
            },
            {
                "label": "Bank Statements",
                "category": "bank",
                "types": ["personal_bank_statement", "business_bank_statement"],
            },
            {
                "label": "Self-Employed Documents",
                "category": "self_employed",
                "types": ["sa302", "tax_year_overview", "business_accounts", "utr_details"],
            },
            {
                "label": "Credit Report",
                "category": "credit",
                "types": ["experian_report", "equifax_report", "transunion_report"],
            },
            {
                "label": "Existing Liabilities",
                "category": "liabilities",
                "types": ["existing_loan_statement", "credit_card_statement", "mortgage_statement"],
            },
            {
                "label": "Residential & Immigration Status",
                "category": "immigration",
                "types": ["visa", "evisa", "share_code", "residency_evidence"],
            },
            {
                "label": "Property Documents",
                "category": "property",
                "types": ["property_details", "valuation_report", "title_register", "mortgage_offer"],
            },
            {
                "label": "Vehicle Documents",
                "category": "vehicle",
                "types": ["vehicle_registration", "purchase_invoice", "vehicle_insurance"],
            },
            {
                "label": "Business Documents (KYB)",
                "category": "kyb",
                "types": ["certificate_of_incorporation", "companies_house_details", "vat_certificate", "company_accounts"],
            },
            {
                "label": "Loan Application Documents",
                "category": "loan",
                "types": ["loan_application_form", "loan_purpose", "loan_offer", "repayment_details"],
            },
        ]
        
    # ⭐ Agar Country India hai (ya koi aur)
    else:
        groups = [
            {
                "label": "Identity Proof (KYC)",
                "category": "identity",
                "types": ["aadhaar", "pan", "voter_id", "passport", "driving_license"],
            },
            {
                "label": "Address Proof",
                "category": "address",
                "types": ["utility_bill", "rent_agreement", "bank_statement_address"],
            },
            {
                "label": "Income & Employment Proof",
                "category": "income",
                "types": ["salary_slip", "form_16", "itr", "bank_statement", "gst_returns"],
            },
            {
                "label": "Property Documents",
                "category": "property",
                "types": ["property_papers", "sale_deed", "noc"],
            },
            {
                "label": "Other / Custom",
                "category": "other",
                "types": ["photograph", "signature", "other"],
            },
        ]
    
    return groups

def document_checklist(db: Session, loan: LoanApplication) -> List[dict]:
    docs = db.query(KYCDocument).filter(
        KYCDocument.loan_id == loan.id, KYCDocument.tenant_id == loan.tenant_id
    ).all()
    
    out = []
    # ⭐ Yahan db pass karna zaroori hai
    for g in required_doc_groups(db, loan):
        matched = [d for d in docs if d.doc_type in g["types"]]
        statuses = {d.status for d in matched}
        
        if DocStatus.VERIFIED in statuses:
            st = "verified"
        elif DocStatus.PENDING in statuses:
            st = "pending"
        elif DocStatus.REJECTED in statuses:
            st = "rejected"
        else:
            st = "missing"
        
        out.append({
            "label": g["label"],
            "category": g["category"],
            "accepted_types": g["types"],
            "status": st,
            "doc_ids": [d.id for d in matched],
            "stage_required_at": "docs_pending",
            "is_blocking": st != "verified",
        })
    
    return out

def submission_readiness(db: Session, loan: LoanApplication) -> dict:
    blockers = []
    REQUIRED_FIELDS = [
        "loan_type", "loan_amount", "tenure_months", "interest_rate",
        "applicant_name", "applicant_phone", "employment_type", "lender_id",
    ]
    missing = [f for f in REQUIRED_FIELDS if getattr(loan, f) in (None, "")]
    if missing:
        blockers.append({
            "type": "missing_fields",
            "fields": missing,
            "message": f"Complete applicant/loan details: {', '.join(missing)}"
        })
    
    checklist = document_checklist(db, loan)
    stage_docs = [c for c in checklist if c["stage_required_at"] in ("docs_pending", "submitted_to_bank")]
    not_ok = [c["label"] for c in stage_docs if c["status"] != "verified"]
    if not_ok:
        blockers.append({
            "type": "documents",
            "items": not_ok,
            "message": f"Documents not verified yet: {', '.join(not_ok)}"
        })
    
    has_score = loan.cibil_score or db.query(CreditCheck.id).filter(
        CreditCheck.loan_id == loan.id, CreditCheck.cibil_score.isnot(None)
    ).first()
    if not has_score:
        blockers.append({
            "type": "credit_check",
            "message": "Run a credit bureau check first"
        })
    
    return {
        "ready": not blockers,
        "blockers": blockers,
        "checklist": checklist,
        "required_for_submission": [c["label"] for c in stage_docs],
    }

# ═════════════════════════ PAYOUT / COMMISSION ═════════════════════════
def resolve_payout_pct(lender, amount: Optional[float]) -> float:
    base = lender.payout_percentage or 0
    slabs = (lender.payout_slab or {}).get("slabs") if isinstance(lender.payout_slab, dict) else None
    if not slabs or not amount:
        return base
    for s in slabs:
        lo, hi = s.get("min") or 0, s.get("max")
        if amount >= lo and (hi is None or amount < hi):
            return float(s.get("pct", base))
    return base

def upsert_commission(db: Session, loan: LoanApplication, lender, fallback_agent_id: int) -> Optional[Commission]:
    if not lender or not loan.disbursed_amount:
        return None
    pct = resolve_payout_pct(lender, loan.disbursed_amount)
    expected = round(loan.disbursed_amount * pct / 100, 2)
    tds = round(expected * TDS_PCT / 100, 2)
    net = round(expected - tds, 2)

    c = db.query(Commission).filter(Commission.loan_id == loan.id).first()
    if not c:
        c = Commission(
            tenant_id=loan.tenant_id, loan_id=loan.id,
            agent_id=loan.agent_id or fallback_agent_id,
            status=CommissionStatus.PENDING, received_amount=0,
        )
        db.add(c)
    elif c.status != CommissionStatus.PENDING:
        return c
    c.disbursed_amount = loan.disbursed_amount
    c.payout_percentage = pct
    c.expected_amount = expected
    c.tds_deducted = tds
    c.net_expected = net
    return c

# ═════════════════════════ LEAD  →  APPLICANT ═════════════════════════
WON_VALUES = {"won", "closed_won", "closed won", "converted", "deal_won"}

def _first(obj: Any, names: Tuple[str, ...]):
    for n in names:
        v = getattr(obj, n, None)
        if v not in (None, ""):
            return v
    return None

def lead_is_won(lead: Any) -> bool:
    for attr in ("status", "stage"):
        v = getattr(lead, attr, None)
        if v is not None and str(getattr(v, "value", v)).strip().lower() in WON_VALUES:
            return True
    return False

def create_draft_from_lead(db: Session, lead: Any, user_id: int) -> LoanApplication:
    existing = db.query(LoanApplication).filter(
        LoanApplication.tenant_id == lead.tenant_id, LoanApplication.lead_id == lead.id
    ).first()
    if existing:
        return existing

    amount = _first(lead, ("deal_value", "value", "amount", "expected_value", "budget"))
    owner = _first(lead, ("assigned_to", "owner_id", "agent_id")) or user_id
    loan = LoanApplication(
        tenant_id=lead.tenant_id,
        lead_id=lead.id,
        contact_id=getattr(lead, "contact_id", None),
        agent_id=owner,
        application_number=new_application_number(),
        applicant_name=_first(lead, ("name", "full_name", "contact_name", "title")),
        applicant_phone=_first(lead, ("phone", "mobile", "phone_number", "mobile_number")),
        applicant_email=_first(lead, ("email",)),
        loan_amount=amount, requested_amount=amount,
        source="lead", stage=LoanStage.DOCS_PENDING, stage_updated_at=utc_now(),
    )
    db.add(loan)
    db.flush()
    record_history(db, loan, None, LoanStage.DOCS_PENDING.value, user_id, "Created from won lead")
    return loan

def on_lead_won(db: Session, lead: Any, user_id: int) -> Optional[LoanApplication]:
    if lead_is_won(lead):
        return create_draft_from_lead(db, lead, user_id)
    return None

# ═════════════════════════ CREDIT BUREAU ═════════════════════════
class BureauError(Exception):
    pass

def score_band(score: int) -> Tuple[str, str]:
    if score >= 750: return "Excellent", "Low Risk"
    if score >= 700: return "Good", "Low-Medium Risk"
    if score >= 650: return "Fair", "Medium Risk"
    if score >= 550: return "Poor", "High Risk"
    return "Very Poor", "Very High Risk"

class MockBureauProvider:
    name = "mock"
    def fetch(self, *, bureau: str, pan: str, name: Optional[str] = None,
              dob=None, phone: Optional[str] = None) -> dict:
        h = int(hashlib.sha256((pan or name or "").upper().encode()).hexdigest(), 16)
        return {
            "cibil_score": 550 + h % 351,
            "enquiries_last_6m": h % 6,
            "active_loans": (h // 7) % 5,
            "overdue_amount": 0.0,
            "report_url": None,
            "reference": f"MOCK-{uuid.uuid4().hex[:10].upper()}",
        }

def get_bureau_provider():
    kind = os.getenv("BUREAU_PROVIDER", "mock").lower()
    if kind == "mock":
        return MockBureauProvider()
    raise NotImplementedError(f"Bureau provider '{kind}' is not implemented yet")