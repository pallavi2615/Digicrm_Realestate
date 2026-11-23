from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.tenant_setting import VerificationSetting

router = APIRouter(prefix="/settings/verification", tags=["Settings"])

class VerificationSettingsSchema(BaseModel):
    auto_verify_pan: bool
    auto_verify_aadhaar: bool
    auto_verify_gst: bool
    auto_verify_bank: bool
    auto_verify_cibil: bool

@router.get("", response_model=VerificationSettingsSchema)
def get_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    settings = db.query(VerificationSetting).filter_by(tenant_id=user.tenant_id).first()
    if not settings:
        # Default settings agar nahi bani hain (sab OFF)
        settings = VerificationSetting(tenant_id=user.tenant_id)
        db.add(settings)
        db.commit()
        db.refresh(settings)
    return settings

@router.put("", response_model=VerificationSettingsSchema)
def update_settings(
    payload: VerificationSettingsSchema,
    user: User = Depends(get_current_user), 
    db: Session = Depends(get_db)
):
    settings = db.query(VerificationSetting).filter_by(tenant_id=user.tenant_id).first()
    if not settings:
        settings = VerificationSetting(tenant_id=user.tenant_id)
        db.add(settings)
    
    settings.auto_verify_pan = payload.auto_verify_pan
    settings.auto_verify_aadhaar = payload.auto_verify_aadhaar
    settings.auto_verify_gst = payload.auto_verify_gst
    settings.auto_verify_bank = payload.auto_verify_bank
    settings.auto_verify_cibil = payload.auto_verify_cibil
    
    db.commit()
    db.refresh(settings)
    return settings