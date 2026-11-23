from pydantic import BaseModel, Field
from typing import Optional, List

class B2CDocumentInput(BaseModel):
    doc_type: str = Field(..., description="PAN, AADHAAR, SALARY_SLIP etc")
    file_name: str
    file_url: str
    file_type: str

class B2CLoanCreate(BaseModel):
    b2c_customer_id: str
    b2c_application_id: str
    applicant_name: str
    applicant_phone: str
    applicant_email: Optional[str] = None
    applicant_pan: Optional[str] = None
    applicant_aadhaar: Optional[str] = None
    loan_type: str
    loan_amount: float = Field(..., gt=0)
    tenure_months: int = Field(..., gt=0)
    interest_rate: float = Field(..., ge=0)
    monthly_income: Optional[float] = None
    documents: Optional[List[B2CDocumentInput]] = None

class B2CLoanUpdate(BaseModel):
    applicant_phone: Optional[str] = None
    applicant_email: Optional[str] = None
    monthly_income: Optional[float] = None