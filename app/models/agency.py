from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Numeric, Text
from sqlalchemy.sql import func
from app.db.database import Base


class DealStageHistory(Base):
    __tablename__ = "deal_stage_history"
    __table_args__ = {"info": {"skip_create": True}}

    id          = Column(Integer, primary_key=True, index=True)
    tenant_id   = Column(Integer, ForeignKey("tenants.id"), index=True)
    deal_id     = Column(Integer, nullable=True)
    stage       = Column(String, index=True)
    entered_at  = Column(DateTime(timezone=True), server_default=func.now())
    exited_at   = Column(DateTime(timezone=True), nullable=True)


class Invoice(Base):
    __tablename__ = "invoices"

    id         = Column(Integer, primary_key=True, index=True)
    tenant_id  = Column(Integer, ForeignKey("tenants.id"), index=True)
    client_id  = Column(Integer, nullable=True)
    number     = Column(String, unique=True, index=True)
    amount     = Column(Numeric(12, 2), default=0)
    currency   = Column(String, default="USD")
    status     = Column(String, default="draft")
    issued_at  = Column(DateTime(timezone=True), server_default=func.now())
    due_at     = Column(DateTime(timezone=True), nullable=True)
    paid_at    = Column(DateTime(timezone=True), nullable=True)
    notes      = Column(Text, nullable=True)


class ClientPortalAccess(Base):
    __tablename__ = "client_portal_access"

    id              = Column(Integer, primary_key=True, index=True)
    tenant_id       = Column(Integer, ForeignKey("tenants.id"), index=True)
    deal_id         = Column(Integer, nullable=True)
    client_email    = Column(String, index=True, nullable=False)
    contract_type   = Column(String, nullable=True)
    title           = Column(String, nullable=True)
    notes           = Column(Text, nullable=True)
    link            = Column(String, nullable=True)
    file_path       = Column(String, nullable=True)
    kind            = Column(String, default="share")
    status          = Column(String, default="pending")
    created_by      = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at      = Column(DateTime(timezone=True), server_default=func.now(), index=True)