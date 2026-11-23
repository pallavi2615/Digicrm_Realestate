# # # app/models/fintech.py
# # # Changes vs old version:
# # #  + LoanStageHistory (audit trail of every stage change)
# # #  + LoanApplication: approved_tenure_months, approved_interest_rate, stage_updated_at, index
# # #  + CreditCheck: consent_given, consent_at, provider_reference
# # # Enum columns are unchanged (still stored by NAME) so existing data keeps working.

# # from sqlalchemy import (
# #     Column, Integer, String, JSON, Boolean, ForeignKey,
# #     DateTime, Float, Enum, Text, UniqueConstraint, Index
# # )
# # from sqlalchemy.sql import func
# # from sqlalchemy.orm import relationship
# # from app.db.database import Base
# # import enum


# # # ───────────────────────── ENUMS ─────────────────────────
# # class LoanStage(str, enum.Enum):
# #     DOCS_PENDING = "docs_pending"
# #     SUBMITTED_TO_BANK = "submitted_to_bank"
# #     UNDER_REVIEW = "under_review"
# #     SANCTIONED = "sanctioned"
# #     DISBURSED = "disbursed"
# #     REJECTED = "rejected"


# # class DocStatus(str, enum.Enum):
# #     PENDING = "pending"
# #     VERIFIED = "verified"
# #     REJECTED = "rejected"

# # class DocType(str, enum.Enum):
# #     # ═══════════════════════════════════════════════════════════
# #     # ⭐ PURANE VALUES (Backward compatibility - keep these!)
# #     # ═══════════════════════════════════════════════════════════
# #     PAN = "pan"
# #     AADHAAR = "aadhaar"
# #     VOTER_ID = "voter_id"
# #     DRIVING_LICENSE = "driving_license"
# #     PASSPORT = "passport"
# #     ITR = "itr"
# #     SALARY_SLIP = "salary_slip"
# #     BANK_STATEMENT = "bank_statement"
# #     PROPERTY_DOC = "property_doc"
# #     SALE_DEED = "sale_deed"
# #     NOC = "noc"
# #     PHOTOGRAPH = "photograph"
# #     SIGNATURE = "signature"
# #     OTHER = "other"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 1. IDENTITY VERIFICATION (UK)
# #     # ═══════════════════════════════════════════════════════════
# #     UK_DRIVING_LICENSE = "uk_driving_license"
# #     NATIONAL_ID = "national_id"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 2. PROOF OF ADDRESS
# #     # ═══════════════════════════════════════════════════════════
# #     UTILITY_BILL = "utility_bill"
# #     COUNCIL_TAX_BILL = "council_tax_bill"
# #     BANK_STATEMENT_ADDRESS = "bank_statement_address"
# #     TENANCY_AGREEMENT = "tenancy_agreement"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 3. PERSONAL INFORMATION
# #     # ═══════════════════════════════════════════════════════════
# #     DATE_OF_BIRTH_PROOF = "date_of_birth_proof"
# #     NATIONAL_INSURANCE = "national_insurance"
# #     ADDRESS_HISTORY = "address_history"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 4. EMPLOYMENT DETAILS
# #     # ═══════════════════════════════════════════════════════════
# #     EMPLOYMENT_CONTRACT = "employment_contract"
# #     EMPLOYER_DETAILS = "employer_details"
# #     EMPLOYMENT_CONFIRMATION = "employment_confirmation"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 5. INCOME PROOF
# #     # ═══════════════════════════════════════════════════════════
# #     P60 = "p60"
# #     PENSION_STATEMENT = "pension_statement"
# #     BONUS_STATEMENT = "bonus_statement"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 6. BANK STATEMENTS
# #     # ═══════════════════════════════════════════════════════════
# #     PERSONAL_BANK_STATEMENT = "personal_bank_statement"
# #     BUSINESS_BANK_STATEMENT = "business_bank_statement"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 7. SELF-EMPLOYED DOCUMENTS
# #     # ═══════════════════════════════════════════════════════════
# #     SA302 = "sa302"
# #     TAX_YEAR_OVERVIEW = "tax_year_overview"
# #     BUSINESS_ACCOUNTS = "business_accounts"
# #     UTR_DETAILS = "utr_details"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 8. CREDIT REPORT
# #     # ═══════════════════════════════════════════════════════════
# #     EXPERIAN_REPORT = "experian_report"
# #     EQUIFAX_REPORT = "equifax_report"
# #     TRANSUNION_REPORT = "transunion_report"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 9. EXISTING LIABILITIES
# #     # ═══════════════════════════════════════════════════════════
# #     EXISTING_LOAN_STATEMENT = "existing_loan_statement"
# #     CREDIT_CARD_STATEMENT = "credit_card_statement"
# #     MORTGAGE_STATEMENT = "mortgage_statement"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 10. RESIDENTIAL & IMMIGRATION STATUS
# #     # ═══════════════════════════════════════════════════════════
# #     VISA = "visa"
# #     E_VISA = "evisa"
# #     SHARE_CODE = "share_code"
# #     RESIDENCY_EVIDENCE = "residency_evidence"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 11. PROPERTY DOCUMENTS
# #     # ═══════════════════════════════════════════════════════════
# #     PROPERTY_DETAILS = "property_details"
# #     VALUATION_REPORT = "valuation_report"
# #     TITLE_REGISTER = "title_register"
# #     MORTGAGE_OFFER = "mortgage_offer"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 12. VEHICLE DOCUMENTS
# #     # ═══════════════════════════════════════════════════════════
# #     VEHICLE_REGISTRATION = "vehicle_registration"
# #     PURCHASE_INVOICE = "purchase_invoice"
# #     VEHICLE_INSURANCE = "vehicle_insurance"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 13. BUSINESS DOCUMENTS (KYB)
# #     # ═══════════════════════════════════════════════════════════
# #     CERTIFICATE_OF_INCORPORATION = "certificate_of_incorporation"
# #     COMPANIES_HOUSE_DETAILS = "companies_house_details"
# #     VAT_CERTIFICATE = "vat_certificate"
# #     COMPANY_ACCOUNTS = "company_accounts"
    
# #     # ═══════════════════════════════════════════════════════════
# #     # 14. LOAN APPLICATION DOCUMENTS
# #     # ═══════════════════════════════════════════════════════════
# #     LOAN_APPLICATION_FORM = "loan_application_form"
# #     LOAN_PURPOSE = "loan_purpose"
# #     LOAN_OFFER = "loan_offer"
# #     REPAYMENT_DETAILS = "repayment_details"

# # class CommissionStatus(str, enum.Enum):
# #     PENDING = "pending"
# #     RECEIVED = "received"
# #     PARTIAL = "partial"
# #     DISPUTED = "disputed"


# # class EmploymentType(str, enum.Enum):
# #     SALARIED = "salaried"
# #     SELF_EMPLOYED = "self_employed"
# #     BUSINESS = "business"
# #     STUDENT = "student"
# #     RETIRED = "retired"


# # # ───────────────────────── 1. LENDER ─────────────────────────
# # class Lender(Base):
# #     __tablename__ = "lenders"
# #     __table_args__ = (
# #         UniqueConstraint("tenant_id", "short_code", name="uq_lender_tenant_shortcode"),
# #     )

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)

# #     name = Column(String(100), nullable=False)
# #     short_code = Column(String(20))
# #     bank_type = Column(String(50))            # Bank, NBFC, HFC, Co-op
# #     logo_url = Column(String(500))
# #     website = Column(String(255))

# #     supported_products = Column(JSON, default=list)
# #     min_ticket_size = Column(Float)
# #     max_ticket_size = Column(Float)
# #     min_tenure_months = Column(Integer)
# #     max_tenure_months = Column(Integer)
# #     interest_rate_min = Column(Float)
# #     interest_rate_max = Column(Float)
# #     processing_fee_pct = Column(Float)

# #     payout_percentage = Column(Float, default=1.0)
# #     # {"slabs": [{"min": 0, "max": 5000000, "pct": 1.0}, {"min": 5000000, "max": null, "pct": 1.25}]}
# #     payout_slab = Column(JSON, default=dict)
# #     payout_cycle = Column(String(20), default="monthly")

# #     expected_sanction_days = Column(Integer, default=7)
# #     expected_disbursement_days = Column(Integer, default=10)
# #     avg_actual_tat_days = Column(Integer)

# #     rm_name = Column(String(100))
# #     rm_email = Column(String(150))
# #     rm_phone = Column(String(20))
# #     escalation_contact = Column(String(100))
# #     escalation_phone = Column(String(20))
# #     regional_office = Column(String(255))

# #     mou_url = Column(String(500))
# #     empanelment_letter_url = Column(String(500))

# #     notes = Column(Text)
# #     is_active = Column(Boolean, default=True)
# #     created_at = Column(DateTime, server_default=func.now())
# #     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

# #     loans = relationship("LoanApplication", back_populates="lender")


# # # ───────────────────────── 2. LOAN APPLICATION ─────────────────────────
# # class LoanApplication(Base):
# #     __tablename__ = "loan_applications"
# #     __table_args__ = (Index("ix_loan_tenant_stage", "tenant_id", "stage"),)

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
# #     lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
# #     contact_id = Column(Integer, ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
# #     lender_id = Column(Integer, ForeignKey("lenders.id", ondelete="SET NULL"), nullable=True)
# #     agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

# #     application_number = Column(String(50), unique=True, index=True, nullable=False)

# #     # Loan details
# #     loan_type = Column(String(50))
# #     loan_amount = Column(Float)
# #     requested_amount = Column(Float)
# #     approved_amount = Column(Float, nullable=True)
# #     approved_tenure_months = Column(Integer, nullable=True)      # NEW
# #     approved_interest_rate = Column(Float, nullable=True)        # NEW
# #     disbursed_amount = Column(Float, nullable=True)
# #     tenure_months = Column(Integer)
# #     interest_rate = Column(Float)
# #     emi_amount = Column(Float)
# #     processing_fee = Column(Float)
# #     purpose = Column(String(255))
# #     down_payment = Column(Float)

# #     # Applicant
# #     applicant_name = Column(String(200))
# #     applicant_dob = Column(DateTime, nullable=True)
# #     applicant_pan = Column(String(20))
# #     applicant_aadhaar = Column(String(20))       # stored MASKED only (XXXXXXXX1234)
# #     applicant_phone = Column(String(20), index=True)
# #     applicant_email = Column(String(200))
# #     employment_type = Column(Enum(EmploymentType), nullable=True)
# #     monthly_income = Column(Float)
# #     company_name = Column(String(200))
# #     designation = Column(String(100))
# #     work_experience = Column(Integer)
# #     existing_emis = Column(Float)
# #     cibil_score = Column(Integer)

# #     # Co-applicant
# #     co_applicant_name = Column(String(200))
# #     co_applicant_pan = Column(String(20))
# #     co_applicant_income = Column(Float)
# #     co_applicant_cibil = Column(Integer)
# #     co_applicant_relation = Column(String(50))

# #     # Property
# #     property_address = Column(Text)
# #     property_value = Column(Float)
# #     property_type = Column(String(50))
# #     property_doc_available = Column(Boolean, default=False)

# #     # Status
# #     stage = Column(Enum(LoanStage), default=LoanStage.DOCS_PENDING)
# #     stage_updated_at = Column(DateTime, nullable=True)           # NEW
# #     submitted_at = Column(DateTime, nullable=True)
# #     sanctioned_at = Column(DateTime, nullable=True)
# #     disbursed_at = Column(DateTime, nullable=True)
# #     rejected_at = Column(DateTime, nullable=True)
# #     rejection_reason = Column(Text)

# #     bank_reference_number = Column(String(100))
# #     bank_contact_person = Column(String(100))

# #     # Sanction ("local:<file>" = uploaded file, otherwise external URL)
# #     sanction_letter_url = Column(String(500))
# #     sanction_conditions = Column(Text)

# #     # Disbursement
# #     disbursement_bank_reference = Column(String(100))
# #     disbursement_net_amount = Column(Float)

# #     source = Column(String(50))
# #     notes = Column(Text)
# #     custom_fields = Column(JSON, default=dict)
# #     tags = Column(JSON, default=list)

# #     created_at = Column(DateTime, server_default=func.now())
# #     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

# #     lender = relationship("Lender", back_populates="loans")
# #     documents = relationship("KYCDocument", back_populates="loan", cascade="all, delete-orphan")
# #     commission = relationship("Commission", back_populates="loan", uselist=False, cascade="all, delete-orphan")
# #     stage_history = relationship(
# #         "LoanStageHistory", cascade="all, delete-orphan", order_by="LoanStageHistory.id"
# #     )


# # # ───────────────────────── 2b. STAGE HISTORY (NEW) ─────────────────────────
# # class LoanStageHistory(Base):
# #     __tablename__ = "loan_stage_history"

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
# #     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)
# #     from_stage = Column(String(30), nullable=True)
# #     to_stage = Column(String(30), nullable=False)
# #     changed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
# #     remarks = Column(Text)
# #     created_at = Column(DateTime, server_default=func.now())


# # # ───────────────────────── 3. KYC DOCUMENTS ─────────────────────────
# # class KYCDocument(Base):
# #     __tablename__ = "kyc_documents"

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
# #     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)

# #     doc_type = Column(Enum(DocType), default=DocType.OTHER)
# #     doc_label = Column(String(100))
# #     file_name = Column(String(255))
# #     file_url = Column(String(500))        # internal stored file name (served only via authenticated download)
# #     file_size = Column(Integer)
# #     file_type = Column(String(50))
# #     expiry_date = Column(DateTime, nullable=True)

# #     status = Column(Enum(DocStatus), default=DocStatus.PENDING)
# #     rejection_reason = Column(Text)
# #     verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
# #     verified_at = Column(DateTime, nullable=True)

# #     is_encrypted = Column(Boolean, default=False)
# #     digital_signature = Column(String(500))

# #     uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
# #     created_at = Column(DateTime, server_default=func.now())

# #     loan = relationship("LoanApplication", back_populates="documents")


# # # ───────────────────────── 4. COMMISSION ─────────────────────────
# # class Commission(Base):
# #     __tablename__ = "commissions"

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
# #     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), unique=True, nullable=False)
# #     agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

# #     disbursed_amount = Column(Float)
# #     payout_percentage = Column(Float)
# #     expected_amount = Column(Float)
# #     tds_deducted = Column(Float, default=0)
# #     net_expected = Column(Float)

# #     received_amount = Column(Float, default=0)
# #     received_date = Column(DateTime, nullable=True)
# #     bank_reference = Column(String(100))
# #     invoice_number = Column(String(100))
# #     invoice_url = Column(String(500))

# #     status = Column(Enum(CommissionStatus), default=CommissionStatus.PENDING)

# #     dispute_reason = Column(Text)
# #     dispute_date = Column(DateTime, nullable=True)
# #     resolution_notes = Column(Text)

# #     notes = Column(Text)
# #     created_at = Column(DateTime, server_default=func.now())
# #     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

# #     loan = relationship("LoanApplication", back_populates="commission")


# # # ───────────────────────── 5. CREDIT CHECK ─────────────────────────
# # class CreditCheck(Base):
# #     __tablename__ = "credit_checks"

# #     id = Column(Integer, primary_key=True, index=True)
# #     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
# #     lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
# #     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="SET NULL"), nullable=True)

# #     bureau_name = Column(String(50))       # CIBIL, Experian, Equifax, CRIF
# #     report_type = Column(String(50))
# #     cibil_score = Column(Integer)
# #     score_band = Column(String(50))
# #     risk_category = Column(String(50))

# #     enquiries_last_6m = Column(Integer)
# #     active_loans = Column(Integer)
# #     overdue_amount = Column(Float)

# #     report_url = Column(String(500))
# #     provider_reference = Column(String(100))               # NEW
# #     consent_given = Column(Boolean, default=False)         # NEW  (applicant consent for bureau pull)
# #     consent_at = Column(DateTime, nullable=True)           # NEW
# #     fetched_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
# #     fetched_at = Column(DateTime, server_default=func.now())
# #     notes = Column(Text)



# # app/models/fintech.py
# from sqlalchemy import (
#     Column, Integer, String, JSON, Boolean, ForeignKey,
#     DateTime, Float, Enum, Text, UniqueConstraint, Index
# )
# from sqlalchemy.sql import func
# from sqlalchemy.orm import relationship
# from app.db.database import Base
# import enum

# # ───────────────────────── ENUMS ─────────────────────────
# class LoanStage(str, enum.Enum):
#     DOCS_PENDING = "docs_pending"
#     SUBMITTED_TO_BANK = "submitted_to_bank"
#     UNDER_REVIEW = "under_review"
#     SANCTIONED = "sanctioned"
#     DISBURSED = "disbursed"
#     REJECTED = "rejected"


# class DocStatus(str, enum.Enum):
#     PENDING = "pending"
#     VERIFIED = "verified"
#     REJECTED = "rejected"


# class DocType(str, enum.Enum):
#     # ⭐ PURANE VALUES
#     PAN = "pan"
#     AADHAAR = "aadhaar"
#     VOTER_ID = "voter_id"
#     DRIVING_LICENSE = "driving_license"
#     PASSPORT = "passport"
#     ITR = "itr"
#     SALARY_SLIP = "salary_slip"
#     BANK_STATEMENT = "bank_statement"
#     PROPERTY_DOC = "property_doc"
#     SALE_DEED = "sale_deed"
#     NOC = "noc"
#     PHOTOGRAPH = "photograph"
#     SIGNATURE = "signature"
#     OTHER = "other"
    
#     # ⭐ UK VALUES
#     UK_DRIVING_LICENSE = "uk_driving_license"
#     NATIONAL_ID = "national_id"
#     UTILITY_BILL = "utility_bill"
#     COUNCIL_TAX_BILL = "council_tax_bill"
#     BANK_STATEMENT_ADDRESS = "bank_statement_address"
#     TENANCY_AGREEMENT = "tenancy_agreement"
#     DATE_OF_BIRTH_PROOF = "date_of_birth_proof"
#     NATIONAL_INSURANCE = "national_insurance"
#     ADDRESS_HISTORY = "address_history"
#     EMPLOYMENT_CONTRACT = "employment_contract"
#     EMPLOYER_DETAILS = "employer_details"
#     EMPLOYMENT_CONFIRMATION = "employment_confirmation"
#     P60 = "p60"
#     PENSION_STATEMENT = "pension_statement"
#     BONUS_STATEMENT = "bonus_statement"
#     PERSONAL_BANK_STATEMENT = "personal_bank_statement"
#     BUSINESS_BANK_STATEMENT = "business_bank_statement"
#     SA302 = "sa302"
#     TAX_YEAR_OVERVIEW = "tax_year_overview"
#     BUSINESS_ACCOUNTS = "business_accounts"
#     UTR_DETAILS = "utr_details"
#     EXPERIAN_REPORT = "experian_report"
#     EQUIFAX_REPORT = "equifax_report"
#     TRANSUNION_REPORT = "transunion_report"
#     EXISTING_LOAN_STATEMENT = "existing_loan_statement"
#     CREDIT_CARD_STATEMENT = "credit_card_statement"
#     MORTGAGE_STATEMENT = "mortgage_statement"
#     VISA = "visa"
#     E_VISA = "evisa"
#     SHARE_CODE = "share_code"
#     RESIDENCY_EVIDENCE = "residency_evidence"
#     PROPERTY_DETAILS = "property_details"
#     VALUATION_REPORT = "valuation_report"
#     TITLE_REGISTER = "title_register"
#     MORTGAGE_OFFER = "mortgage_offer"
#     VEHICLE_REGISTRATION = "vehicle_registration"
#     PURCHASE_INVOICE = "purchase_invoice"
#     VEHICLE_INSURANCE = "vehicle_insurance"
#     CERTIFICATE_OF_INCORPORATION = "certificate_of_incorporation"
#     COMPANIES_HOUSE_DETAILS = "companies_house_details"
#     VAT_CERTIFICATE = "vat_certificate"
#     COMPANY_ACCOUNTS = "company_accounts"
#     LOAN_APPLICATION_FORM = "loan_application_form"
#     LOAN_PURPOSE = "loan_purpose"
#     LOAN_OFFER = "loan_offer"
#     REPAYMENT_DETAILS = "repayment_details"


# class CommissionStatus(str, enum.Enum):
#     PENDING = "pending"
#     RECEIVED = "received"
#     PARTIAL = "partial"
#     DISPUTED = "disputed"


# class EmploymentType(str, enum.Enum):
#     SALARIED = "salaried"
#     SELF_EMPLOYED = "self_employed"
#     BUSINESS = "business"
#     STUDENT = "student"
#     RETIRED = "retired"


# # ───────────────────────── 1. LENDER ─────────────────────────
# class Lender(Base):
#     __tablename__ = "lenders"
#     __table_args__ = (
#         UniqueConstraint("tenant_id", "short_code", name="uq_lender_tenant_shortcode"),
#     )

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)

#     name = Column(String(100), nullable=False)
#     short_code = Column(String(20))
#     bank_type = Column(String(50))
#     logo_url = Column(String(500))
#     website = Column(String(255))

#     supported_products = Column(JSON, default=list)
#     min_ticket_size = Column(Float)
#     max_ticket_size = Column(Float)
#     min_tenure_months = Column(Integer)
#     max_tenure_months = Column(Integer)
#     interest_rate_min = Column(Float)
#     interest_rate_max = Column(Float)
#     processing_fee_pct = Column(Float)

#     payout_percentage = Column(Float, default=1.0)
#     payout_slab = Column(JSON, default=dict)
#     payout_cycle = Column(String(20), default="monthly")

#     expected_sanction_days = Column(Integer, default=7)
#     expected_disbursement_days = Column(Integer, default=10)
#     avg_actual_tat_days = Column(Integer)

#     rm_name = Column(String(100))
#     rm_email = Column(String(150))
#     rm_phone = Column(String(20))
#     escalation_contact = Column(String(100))
#     escalation_phone = Column(String(20))
#     regional_office = Column(String(255))

#     mou_url = Column(String(500))
#     empanelment_letter_url = Column(String(500))

#     notes = Column(Text)
#     is_active = Column(Boolean, default=True)
#     created_at = Column(DateTime, server_default=func.now())
#     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

#     loans = relationship("LoanApplication", back_populates="lender")


# # ───────────────────────── 2. LOAN APPLICATION ─────────────────────────
# class LoanApplication(Base):
#     __tablename__ = "loan_applications"
#     __table_args__ = (Index("ix_loan_tenant_stage", "tenant_id", "stage"),)

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
#     lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
#     contact_id = Column(Integer, ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
#     lender_id = Column(Integer, ForeignKey("lenders.id", ondelete="SET NULL"), nullable=True)
#     agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

#     application_number = Column(String(50), unique=True, index=True, nullable=False)

#     loan_type = Column(String(50))
#     loan_amount = Column(Float)
#     requested_amount = Column(Float)
#     approved_amount = Column(Float, nullable=True)
#     approved_tenure_months = Column(Integer, nullable=True)
#     approved_interest_rate = Column(Float, nullable=True)
#     disbursed_amount = Column(Float, nullable=True)
#     tenure_months = Column(Integer)
#     interest_rate = Column(Float)
#     emi_amount = Column(Float)
#     processing_fee = Column(Float)
#     purpose = Column(String(255))
#     down_payment = Column(Float)

#     applicant_name = Column(String(200))
#     applicant_dob = Column(DateTime, nullable=True)
#     applicant_pan = Column(String(20))
#     applicant_aadhaar = Column(String(20))
#     applicant_phone = Column(String(20), index=True)
#     applicant_email = Column(String(200))
#     employment_type = Column(Enum(EmploymentType, name="employmenttype", values_callable=lambda obj: [e.value for e in obj]), nullable=True)
#     monthly_income = Column(Float)
#     company_name = Column(String(200))
#     designation = Column(String(100))
#     work_experience = Column(Integer)
#     existing_emis = Column(Float)
#     cibil_score = Column(Integer)

#     co_applicant_name = Column(String(200))
#     co_applicant_pan = Column(String(20))
#     co_applicant_income = Column(Float)
#     co_applicant_cibil = Column(Integer)
#     co_applicant_relation = Column(String(50))

#     property_address = Column(Text)
#     property_value = Column(Float)
#     property_type = Column(String(50))
#     property_doc_available = Column(Boolean, default=False)

#     stage = Column(Enum(LoanStage,
#             name="loanstage",
#             values_callable=lambda obj: [e.value for e in obj]), default=LoanStage.DOCS_PENDING)
#     stage_updated_at = Column(DateTime, nullable=True)
#     submitted_at = Column(DateTime, nullable=True)
#     sanctioned_at = Column(DateTime, nullable=True)
#     disbursed_at = Column(DateTime, nullable=True)
#     rejected_at = Column(DateTime, nullable=True)
#     rejection_reason = Column(Text)

#     bank_reference_number = Column(String(100))
#     bank_contact_person = Column(String(100))

#     sanction_letter_url = Column(String(500))
#     sanction_conditions = Column(Text)

#     disbursement_bank_reference = Column(String(100))
#     disbursement_net_amount = Column(Float)

#     source = Column(String(50))
#     notes = Column(Text)
#     custom_fields = Column(JSON, default=dict)
#     tags = Column(JSON, default=list)

#     created_at = Column(DateTime, server_default=func.now())
#     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

#     lender = relationship("Lender", back_populates="loans")
#     documents = relationship("KYCDocument", back_populates="loan", cascade="all, delete-orphan")
#     commission = relationship("Commission", back_populates="loan", uselist=False, cascade="all, delete-orphan")
#     stage_history = relationship(
#         "LoanStageHistory", cascade="all, delete-orphan", order_by="LoanStageHistory.id"
#     )


# # ───────────────────────── 2b. STAGE HISTORY ─────────────────────────
# class LoanStageHistory(Base):
#     __tablename__ = "loan_stage_history"

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
#     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)
#     from_stage = Column(String(30), nullable=True)
#     to_stage = Column(String(30), nullable=False)
#     changed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
#     remarks = Column(Text)
#     created_at = Column(DateTime, server_default=func.now())


# # ───────────────────────── 3. KYC DOCUMENTS ─────────────────────────
# class KYCDocument(Base):
#     __tablename__ = "kyc_documents"

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
#     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)

#     doc_type = Column(Enum(DocType, name="doctype", values_callable=lambda obj: [e.value for e in obj]), 
#         default=DocType.OTHER)
#     doc_label = Column(String(100))
#     file_name = Column(String(255))
#     file_url = Column(String(500))
#     file_size = Column(Integer)
#     file_type = Column(String(50))
#     expiry_date = Column(DateTime, nullable=True)

#     status = Column(Enum(DocStatus, name="docstatus", values_callable=lambda obj: [e.value for e in obj]), default=DocStatus.PENDING)
#     rejection_reason = Column(Text)
#     verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
#     verified_at = Column(DateTime, nullable=True)

#     is_encrypted = Column(Boolean, default=False)
#     digital_signature = Column(String(500))

#     uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
#     created_at = Column(DateTime, server_default=func.now())

#     loan = relationship("LoanApplication", back_populates="documents")


# # ───────────────────────── 4. COMMISSION ─────────────────────────
# class Commission(Base):
#     __tablename__ = "commissions"

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
#     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), unique=True, nullable=False)
#     agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

#     disbursed_amount = Column(Float)
#     payout_percentage = Column(Float)
#     expected_amount = Column(Float)
#     tds_deducted = Column(Float, default=0)
#     net_expected = Column(Float)

#     received_amount = Column(Float, default=0)
#     received_date = Column(DateTime, nullable=True)
#     bank_reference = Column(String(100))
#     invoice_number = Column(String(100))
#     invoice_url = Column(String(500))

#     status = Column(Enum(CommissionStatus, name="commissionstatus", values_callable=lambda obj: [e.value for e in obj]), default=CommissionStatus.PENDING)

#     dispute_reason = Column(Text)
#     dispute_date = Column(DateTime, nullable=True)
#     resolution_notes = Column(Text)

#     notes = Column(Text)
#     created_at = Column(DateTime, server_default=func.now())
#     updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())

#     loan = relationship("LoanApplication", back_populates="commission")


# # ───────────────────────── 5. CREDIT CHECK ─────────────────────────
# class CreditCheck(Base):
#     __tablename__ = "credit_checks"

#     id = Column(Integer, primary_key=True, index=True)
#     tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
#     lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
#     loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="SET NULL"), nullable=True)

#     bureau_name = Column(String(50))
#     report_type = Column(String(50))
#     cibil_score = Column(Integer)
#     score_band = Column(String(50))
#     risk_category = Column(String(50))

#     enquiries_last_6m = Column(Integer)
#     active_loans = Column(Integer)
#     overdue_amount = Column(Float)

#     report_url = Column(String(500))
#     provider_reference = Column(String(100))
#     consent_given = Column(Boolean, default=False)
#     consent_at = Column(DateTime, nullable=True)
#     fetched_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
#     fetched_at = Column(DateTime, server_default=func.now())
#     notes = Column(Text)


# app/models/fintech.py
from sqlalchemy import (
    Column, Integer, String, JSON, Boolean, ForeignKey,
    DateTime, Float, Enum, Text, UniqueConstraint, Index
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from app.db.database import Base
import enum

# ───────────────────────── ENUMS ─────────────────────────
class LoanStage(str, enum.Enum):
    DOCS_PENDING = "docs_pending"
    SUBMITTED_TO_BANK = "submitted_to_bank"
    UNDER_REVIEW = "under_review"
    SANCTIONED = "sanctioned"
    DISBURSED = "disbursed"
    REJECTED = "rejected"

class DocStatus(str, enum.Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"

class CommissionStatus(str, enum.Enum):
    PENDING = "pending"
    RECEIVED = "received"
    PARTIAL = "partial"
    DISPUTED = "disputed"

class EmploymentType(str, enum.Enum):
    SALARIED = "salaried"
    SELF_EMPLOYED = "self_employed"
    BUSINESS = "business"
    STUDENT = "student"
    RETIRED = "retired"


# ───────────────────────── 1. LENDER ─────────────────────────
class Lender(Base):
    __tablename__ = "lenders"
    __table_args__ = (UniqueConstraint("tenant_id", "short_code", name="uq_lender_tenant_shortcode"),)

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    name = Column(String(100), nullable=False)
    short_code = Column(String(20))
    bank_type = Column(String(50))
    logo_url = Column(String(500))
    website = Column(String(255))
    supported_products = Column(JSON, default=list)
    min_ticket_size = Column(Float)
    max_ticket_size = Column(Float)
    min_tenure_months = Column(Integer)
    max_tenure_months = Column(Integer)
    interest_rate_min = Column(Float)
    interest_rate_max = Column(Float)
    processing_fee_pct = Column(Float)
    payout_percentage = Column(Float, default=1.0)
    payout_slab = Column(JSON, default=dict)
    payout_cycle = Column(String(20), default="monthly")
    expected_sanction_days = Column(Integer, default=7)
    expected_disbursement_days = Column(Integer, default=10)
    avg_actual_tat_days = Column(Integer)
    rm_name = Column(String(100))
    rm_email = Column(String(150))
    rm_phone = Column(String(20))
    escalation_contact = Column(String(100))
    escalation_phone = Column(String(20))
    regional_office = Column(String(255))
    mou_url = Column(String(500))
    empanelment_letter_url = Column(String(500))
    notes = Column(Text)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    loans = relationship("LoanApplication", back_populates="lender")


# ───────────────────────── 2. LOAN APPLICATION ─────────────────────────
class LoanApplication(Base):
    __tablename__ = "loan_applications"
    __table_args__ = (Index("ix_loan_tenant_stage", "tenant_id", "stage"),)

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True, index=True)
    contact_id = Column(Integer, ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    lender_id = Column(Integer, ForeignKey("lenders.id", ondelete="SET NULL"), nullable=True)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    application_number = Column(String(50), unique=True, index=True, nullable=False)
    loan_type = Column(String(50))
    loan_amount = Column(Float)
    requested_amount = Column(Float)
    approved_amount = Column(Float, nullable=True)
    approved_tenure_months = Column(Integer, nullable=True)
    approved_interest_rate = Column(Float, nullable=True)
    disbursed_amount = Column(Float, nullable=True)
    tenure_months = Column(Integer)
    interest_rate = Column(Float)
    emi_amount = Column(Float)
    processing_fee = Column(Float)
    purpose = Column(String(255))
    down_payment = Column(Float)
    applicant_name = Column(String(200))
    applicant_dob = Column(DateTime, nullable=True)
    applicant_pan = Column(String(20))
    applicant_aadhaar = Column(String(20))
    applicant_phone = Column(String(20), index=True)
    applicant_email = Column(String(200))
    employment_type = Column(Enum(EmploymentType, name="employmenttype", values_callable=lambda obj: [e.value for e in obj]), nullable=True)
    monthly_income = Column(Float)
    company_name = Column(String(200))
    designation = Column(String(100))
    work_experience = Column(Integer)
    existing_emis = Column(Float)
    cibil_score = Column(Integer)
    co_applicant_name = Column(String(200))
    co_applicant_pan = Column(String(20))
    co_applicant_income = Column(Float)
    co_applicant_cibil = Column(Integer)
    co_applicant_relation = Column(String(50))
    property_address = Column(Text)
    property_value = Column(Float)
    property_type = Column(String(50))
    property_doc_available = Column(Boolean, default=False)
    stage = Column(Enum(LoanStage, name="loanstage", values_callable=lambda obj: [e.value for e in obj]), default=LoanStage.DOCS_PENDING)
    stage_updated_at = Column(DateTime, nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    sanctioned_at = Column(DateTime, nullable=True)
    disbursed_at = Column(DateTime, nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejection_reason = Column(Text)
    bank_reference_number = Column(String(100))
    bank_contact_person = Column(String(100))
    sanction_letter_url = Column(String(500))
    sanction_conditions = Column(Text)
    disbursement_bank_reference = Column(String(100))
    disbursement_net_amount = Column(Float)
    source = Column(String(50))
    notes = Column(Text)
    custom_fields = Column(JSON, default=dict)
    tags = Column(JSON, default=list)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    
    lender = relationship("Lender", back_populates="loans")
    documents = relationship("KYCDocument", back_populates="loan", cascade="all, delete-orphan")
    commission = relationship("Commission", back_populates="loan", uselist=False, cascade="all, delete-orphan")
    stage_history = relationship("LoanStageHistory", cascade="all, delete-orphan", order_by="LoanStageHistory.id")


    # ⭐ NEW FIELDS (B2C Integration ke liye)
    source_app = Column(String(50), default="crm") 
    # Isme "crm" ya "b2c_app" save hoga taaki pata chale loan kahan se aaya

    b2c_customer_id = Column(String(100), nullable=True, index=True) 
    # B2C app me customer ki ID (jaise "CUST_101")

    b2c_application_id = Column(String(100), nullable=True, unique=True, index=True) 
    # B2C app me application ki ID (jaise "B2C_APP_501"). 
    # unique=True lagaya hai taaki ek hi B2C application do baar CRM me na aaye.

    bank_status_code = Column(String(50), nullable=True)
    # Bank ka last status code (Optional, future use ke liye)

    last_bank_sync_at = Column(DateTime, nullable=True)
    # Jab last baar bank se status update aaya tha


# ───────────────────────── 2b. STAGE HISTORY ─────────────────────────
class LoanStageHistory(Base):
    __tablename__ = "loan_stage_history"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)
    from_stage = Column(String(30), nullable=True)
    to_stage = Column(String(30), nullable=False)
    changed_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    remarks = Column(Text)
    created_at = Column(DateTime, server_default=func.now())


# ───────────────────────── 3. KYC DOCUMENTS ─────────────────────────
class KYCDocument(Base):
    __tablename__ = "kyc_documents"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), index=True, nullable=False)
    
    # ⭐ DYNAMIC: Enum hatakar String kiya gaya hai
    doc_type = Column(String(100), nullable=False) 
    doc_label = Column(String(100)) 
    
    file_name = Column(String(255))
    file_url = Column(String(500))
    file_size = Column(Integer)
    file_type = Column(String(50))
    expiry_date = Column(DateTime, nullable=True)
    status = Column(Enum(DocStatus, name="docstatus", values_callable=lambda obj: [e.value for e in obj]), default=DocStatus.PENDING)
    rejection_reason = Column(Text)
    verified_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at = Column(DateTime, nullable=True)
    is_encrypted = Column(Boolean, default=False)
    digital_signature = Column(String(500))
    uploaded_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"))
    created_at = Column(DateTime, server_default=func.now())
    loan = relationship("LoanApplication", back_populates="documents")


# ───────────────────────── 4. COMMISSION ─────────────────────────
class Commission(Base):
    __tablename__ = "commissions"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="CASCADE"), unique=True, nullable=False)
    agent_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    disbursed_amount = Column(Float)
    payout_percentage = Column(Float)
    expected_amount = Column(Float)
    tds_deducted = Column(Float, default=0)
    net_expected = Column(Float)
    received_amount = Column(Float, default=0)
    received_date = Column(DateTime, nullable=True)
    bank_reference = Column(String(100))
    invoice_number = Column(String(100))
    invoice_url = Column(String(500))
    status = Column(Enum(CommissionStatus, name="commissionstatus", values_callable=lambda obj: [e.value for e in obj]), default=CommissionStatus.PENDING)
    dispute_reason = Column(Text)
    dispute_date = Column(DateTime, nullable=True)
    resolution_notes = Column(Text)
    notes = Column(Text)
    created_at = Column(DateTime, server_default=func.now())
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now())
    loan = relationship("LoanApplication", back_populates="commission")


# ───────────────────────── 5. CREDIT CHECK ─────────────────────────
class CreditCheck(Base):
    __tablename__ = "credit_checks"
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), index=True, nullable=False)
    lead_id = Column(Integer, ForeignKey("leads.id", ondelete="SET NULL"), nullable=True)
    loan_id = Column(Integer, ForeignKey("loan_applications.id", ondelete="SET NULL"), nullable=True)
    bureau_name = Column(String(50))
    report_type = Column(String(50))
    cibil_score = Column(Integer)
    score_band = Column(String(50))
    risk_category = Column(String(50))
    enquiries_last_6m = Column(Integer)
    active_loans = Column(Integer)
    overdue_amount = Column(Float)
    report_url = Column(String(500))
    provider_reference = Column(String(100))
    consent_given = Column(Boolean, default=False)
    consent_at = Column(DateTime, nullable=True)
    fetched_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    fetched_at = Column(DateTime, server_default=func.now())
    notes = Column(Text)