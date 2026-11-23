from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.status_label import StatusLabel

router = APIRouter(prefix="/status-labels", tags=["Status Labels"])

class StatusLabelUpdate(BaseModel):
    module: str
    status_key: str
    custom_name: str

# 1. Fetch all custom labels for a tenant
@router.get("")
def get_status_labels(
    module: str = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(StatusLabel).filter(StatusLabel.tenant_id == user.tenant_id)
    if module:
        query = query.filter(StatusLabel.module == module)
        
    labels = query.all()
    
    # Output format: {"lead": {"won": "Success"}, "ticket": {"pending": "Open"}}
    result = {}
    for label in labels:
        if label.module not in result:
            result[label.module] = {}
        result[label.module][label.status_key] = label.custom_name
        
    return result

# 2. Update or create a custom label
@router.post("")
def update_status_label(
    payload: StatusLabelUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not payload.custom_name.strip():
        raise HTTPException(400, "Custom name cannot be empty")
        
    existing = db.query(StatusLabel).filter(
        StatusLabel.tenant_id == user.tenant_id,
        StatusLabel.module == payload.module,
        StatusLabel.status_key == payload.status_key
    ).first()
    
    if existing:
        existing.custom_name = payload.custom_name.strip()
    else:
        new_label = StatusLabel(
            tenant_id=user.tenant_id,
            module=payload.module,
            status_key=payload.status_key,
            custom_name=payload.custom_name.strip()
        )
        db.add(new_label)
        
    db.commit()
    return {"message": "Status label updated successfully"}