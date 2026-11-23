from sqlalchemy import Column, Integer, String, ForeignKey, UniqueConstraint
from app.db.database import Base

class StatusLabel(Base):
    __tablename__ = "status_labels"
    
    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    
    # Kis module ka status hai (e.g., "lead", "ticket", "task")
    module = Column(String, nullable=False) 
    
    # Database mein jo status save hota hai (e.g., "won", "new", "pending")
    status_key = Column(String, nullable=False) 
    
    # Jo naam user ne set kiya hai (e.g., "Success", "Win", "To Do")
    custom_name = Column(String, nullable=False) 
    
    # Ek tenant, ek module, aur ek status ka sirf ek hi custom naam ho sakta hai
    __table_args__ = (
        UniqueConstraint('tenant_id', 'module', 'status_key', name='_tenant_module_status_uc'),
    )