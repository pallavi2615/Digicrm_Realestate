from sqlalchemy import Column, Integer, Boolean, ForeignKey
from app.db.database import Base

class VerificationSetting(Base):
    __tablename__ = "verification_settings"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False)
    
    auto_verify_pan = Column(Boolean, default=False)
    auto_verify_aadhaar = Column(Boolean, default=False)
    auto_verify_gst = Column(Boolean, default=False)
    auto_verify_bank = Column(Boolean, default=False)
    auto_verify_cibil = Column(Boolean, default=False)