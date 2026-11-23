from fastapi import APIRouter, Depends, HTTPException, Header, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List

from app.db.database import get_db
from app.models.fintech import LoanApplication, KYCDocument, LoanStage, DocStatus
from app.schemas.b2c_integration import B2CLoanCreate, B2CLoanUpdate
from app.services.fintech_workflow import new_application_number, calc_emi, utc_now
from app.services.webhook_dispatcher import notify_b2c_app
from app.core.config import settings

router = APIRouter(prefix="/api/v1/integrations/b2c", tags=["B2C Integration"])

# ⭐ Security Dependency
def verify_b2c_api_key(x_api_key: str = Header(...)):
    if x_api_key != settings.B2C_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid B2C API Key")

router.dependencies.append(Depends(verify_b2c_api_key))

TENANT_ID = 7 # B2C app ka fixed tenant ID (apne hisaab se change karo)

# ─── 1. CREATE (Loan Apply) ───
@router.post("/apply")
def create_b2c_loan(payload: B2CLoanCreate, db: Session = Depends(get_db)):
    # Duplicate Check
    existing = db.query(LoanApplication).filter(
        LoanApplication.b2c_application_id == payload.b2c_application_id
    ).first()
    if existing:
        return {"status": "exists", "crm_loan_id": existing.id, "message": "Application already exists"}

    # Create Loan
    loan = LoanApplication(
        tenant_id=TENANT_ID,
        application_number=new_application_number(),
        source_app="b2c_app",
        b2c_customer_id=payload.b2c_customer_id,
        b2c_application_id=payload.b2c_application_id,
        applicant_name=payload.applicant_name,
        applicant_phone=payload.applicant_phone,
        applicant_email=payload.applicant_email,
        applicant_pan=payload.applicant_pan,
        applicant_aadhaar=payload.applicant_aadhaar,
        loan_type=payload.loan_type,
        loan_amount=payload.loan_amount,
        tenure_months=payload.tenure_months,
        interest_rate=payload.interest_rate,
        monthly_income=payload.monthly_income,
        emi_amount=calc_emi(payload.loan_amount, payload.interest_rate, payload.tenure_months),
        stage=LoanStage.DOCS_PENDING,
        stage_updated_at=utc_now(),
    )
    db.add(loan)
    db.commit()
    db.refresh(loan)

    # Save Documents
    if payload.documents:
        for doc in payload.documents:
            db.add(KYCDocument(
                tenant_id=TENANT_ID, loan_id=loan.id, doc_type=doc.doc_type,
                file_name=doc.file_name, file_url=doc.file_url, file_type=doc.file_type,
                status=DocStatus.PENDING
            ))
        db.commit()

    return {"status": "success", "crm_loan_id": loan.id, "crm_app_number": loan.application_number}

# ─── 2. READ (Get Status) ───
@router.get("/status/{b2c_application_id}")
def get_b2c_status(b2c_application_id: str, db: Session = Depends(get_db)):
    loan = db.query(LoanApplication).filter(
        LoanApplication.b2c_application_id == b2c_application_id
    ).first()
    if not loan:
        raise HTTPException(404, "Application not found")

    return {
        "crm_loan_id": loan.id,
        "crm_app_number": loan.application_number,
        "status": loan.stage.value,
        "approved_amount": loan.approved_amount,
        "rejection_reason": loan.rejection_reason,
        "updated_at": loan.stage_updated_at
    }

# ─── 3. READ ALL (List) ───
@router.get("/list")
def list_b2c_loans(skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    loans = db.query(LoanApplication).filter(
        LoanApplication.source_app == "b2c_app"
    ).offset(skip).limit(limit).all()
    
    return [{
        "crm_loan_id": l.id,
        "b2c_app_id": l.b2c_application_id,
        "applicant": l.applicant_name,
        "loan_type": l.loan_type,
        "stage": l.stage.value,
        "amount": l.loan_amount
    } for l in loans]

# ─── 4. UPDATE (Edit Details) ───
@router.patch("/{b2c_application_id}")
def update_b2c_loan(b2c_application_id: str, payload: B2CLoanUpdate, db: Session = Depends(get_db)):
    loan = db.query(LoanApplication).filter(
        LoanApplication.b2c_application_id == b2c_application_id
    ).first()
    if not loan:
        raise HTTPException(404, "Application not found")

    # Update only provided fields
    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(loan, key, value)
    
    db.commit()
    db.refresh(loan)
    return {"status": "success", "message": "Application updated"}

# ─── 5. DELETE / CANCEL ───
@router.delete("/{b2c_application_id}")
def delete_b2c_loan(b2c_application_id: str, db: Session = Depends(get_db)):
    loan = db.query(LoanApplication).filter(
        LoanApplication.b2c_application_id == b2c_application_id
    ).first()
    if not loan:
        raise HTTPException(404, "Application not found")

    if loan.stage in [LoanStage.DISBURSED, LoanStage.SANCTIONED]:
        raise HTTPException(400, "Cannot cancel a sanctioned/disbursed loan")

    # Soft Delete: Stage ko REJECTED karo
    loan.stage = LoanStage.REJECTED
    loan.rejection_reason = "Cancelled by customer via B2C App"
    loan.rejected_at = utc_now()
    db.commit()
    
    return {"status": "success", "message": "Application cancelled"}


# ─── 6. POST Webhook (Bank Status Inbound) ───
# Note: Ise alag file me rakhna better hai, par yahan reference ke liye hai.
# Bank isko call karega jab status change hoga.
@router.post("/bank-webhook")
def bank_webhook(
    payload: dict, # { "crm_application_number": "LA...", "status": "SANCTIONED", "approved_amount": 500000 }
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    loan = db.query(LoanApplication).filter(
        LoanApplication.application_number == payload.get("crm_application_number")
    ).first()
    if not loan:
        raise HTTPException(404, "Loan not found")

    status = payload.get("status")
    if status == "SANCTIONED":
        loan.stage = LoanStage.SANCTIONED
        loan.approved_amount = payload.get("approved_amount")
        loan.sanctioned_at = utc_now()
    elif status == "REJECTED":
        loan.stage = LoanStage.REJECTED
        loan.rejection_reason = payload.get("rejection_reason")
        loan.rejected_at = utc_now()
    
    loan.stage_updated_at = utc_now()
    db.commit()

    # CRM se B2C ko notify karo (Background me)
    background_tasks.add_task(notify_b2c_app, loan)

    return {"status": "success", "message": "Status updated & B2C notified"}