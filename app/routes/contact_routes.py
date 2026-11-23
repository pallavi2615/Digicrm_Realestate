# from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Request
# from sqlalchemy.orm import Session
# from sqlalchemy import desc, or_
# from typing import Optional, List
# from fastapi.responses import StreamingResponse
# import csv
# import io
# from datetime import datetime

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST        # ⭐
# from app.services.audit_service import AuditService                # ⭐
# from app.models.user import User
# from app.models.contact import Contact
# from app.schemas.contact import (
#     ContactCreate,
#     ContactUpdate,
#     ContactResponse,
#     ContactImportResult,
# )

# router = APIRouter(prefix="/contacts", tags=["Contacts"])

# SUPER_ADMIN_ROLE = "super_admin"


# def _apply_tenant_filter(query, user: User):
#     if user.role != SA_CONST:
#         query = query.filter(Contact.tenant_id == user.tenant_id)
#     return query


# def _get_contact_or_404(db: Session, contact_id: int, user: User) -> Contact:
#     contact = _apply_tenant_filter(
#         db.query(Contact), user
#     ).filter(Contact.id == contact_id).first()
#     if not contact:
#         raise HTTPException(404, "Contact not found")
#     return contact


# # ============ STATS ============
# @router.get("/stats")
# def contact_stats(
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Contact), user)
#     return {
#         "total": query.count(),
#         "active": query.filter(Contact.status == "active").count(),
#     }


# # ============ LIST ============
# @router.get("", response_model=List[ContactResponse])
# def list_contacts(
#     search: Optional[str] = None,
#     company_id: Optional[int] = None,
#     status: Optional[str] = None,
#     industry_group: Optional[str] = None, 
#     skip: int = Query(0, ge=0),
#     limit: int = Query(50, ge=1, le=500),
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Contact), user)
#     if company_id:
#         query = query.filter(Contact.company_id == company_id)
#     if status:
#         query = query.filter(Contact.status == status)
#     if industry_group:
#         query = query.filter(Contact.industry_group == industry_group)
#     if search:
#         pattern = f"%{search}%"
#         query = query.filter(
#             or_(
#                 Contact.first_name.ilike(pattern),
#                 Contact.last_name.ilike(pattern),
#                 Contact.email.ilike(pattern),
#                 Contact.phone.ilike(pattern),
#             )
#         )
#     return query.order_by(desc(Contact.created_at)).offset(skip).limit(limit).all()


# # ============ EXPORT ============
# @router.get("/export")
# def export_contacts(
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     contacts = _apply_tenant_filter(db.query(Contact), user).all()
#     output = io.StringIO()
#     writer = csv.writer(output)
#     writer.writerow(["id", "first_name", "last_name", "designation", "email", "phone", "company_id"])
#     for c in contacts:
#         writer.writerow([c.id, c.first_name or "", c.last_name or "", c.designation or "", c.email or "", c.phone or "", c.company_id or ""])
#     output.seek(0)
#     filename = f"contacts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
#     return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


# # ============ IMPORT ============
# @router.post("/import", response_model=ContactImportResult)
# async def import_contacts(
#     file: UploadFile = File(...),
#     user: User = Depends(require_feature_permission("contacts", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     content = await file.read()
#     reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
#     total_rows = imported = failed = 0
#     errors: List[str] = []
#     for row_num, row in enumerate(reader, start=2):
#         total_rows += 1
#         row = {k.strip().lower(): (v.strip() if v else None) for k, v in row.items()}
#         first_name = row.get("first_name") or row.get("firstname") or row.get("name")
#         if not first_name:
#             failed += 1
#             errors.append(f"Row {row_num}: Missing first_name")
#             continue
#         try:
#             db.add(Contact(
#                 tenant_id=user.tenant_id,
#                 first_name=first_name,
#                 last_name=row.get("last_name") or row.get("lastname"),
#                 designation=row.get("designation"),
#                 email=row.get("email"),
#                 phone=row.get("phone"),
#             ))
#             imported += 1
#         except Exception as e:
#             failed += 1
#             errors.append(f"Row {row_num}: {e}")
#     db.commit()
#     return ContactImportResult(total_rows=total_rows, imported=imported, failed=failed, errors=errors[:20])


# # ============ GET SINGLE ============
# @router.get("/{contact_id}", response_model=ContactResponse)
# def get_contact(
#     contact_id: int,
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     return _get_contact_or_404(db, contact_id, user)


# # ============ CREATE ============
# @router.post("", response_model=ContactResponse, status_code=201)
# def create_contact(
#     payload: ContactCreate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("contacts", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     contact = Contact(
#         tenant_id=user.tenant_id,
#         first_name=payload.first_name,
#         last_name=payload.last_name,
#         designation=payload.designation,
#         email=payload.email,
#         phone=payload.phone,
#         company_id=payload.company_id,
#         notes=payload.notes,
#         linkedin_url=payload.linkedin_url,
#         avatar_url=payload.avatar_url,
#         owner_id=payload.owner_id,
#         tags=payload.tags or [],
#         status=payload.status or "active",
#     )
#     db.add(contact)
#     db.flush()                                                     # ⭐

#     AuditService(db).log_created_obj(                              # ⭐
#         entity_obj=contact,
#         tenant_id=user.tenant_id,
#         user=user,
#         request=request,
#     )

#     db.commit()
#     db.refresh(contact)
#     return contact


# # ============ UPDATE ============
# @router.put("/{contact_id}", response_model=ContactResponse)
# def update_contact(
#     contact_id: int,
#     payload: ContactUpdate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("contacts", "edit")),
#     db: Session = Depends(get_db),
# ):
#     contact = _get_contact_or_404(db, contact_id, user)

#     # Snapshot before
#     before = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}  # ⭐

#     for key, value in payload.model_dump(exclude_unset=True).items():
#         setattr(contact, key, value)
#     db.flush()                                                     # ⭐

#     # Snapshot after
#     after = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}   # ⭐

#     svc = AuditService(db)                                         # ⭐
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])  # ⭐
#     if changes:                                                    # ⭐
#         svc.log_updated_obj(                                       # ⭐
#             entity_obj=contact,
#             tenant_id=contact.tenant_id,
#             user=user,
#             changes=changes,
#             request=request,
#         )

#     db.commit()
#     db.refresh(contact)
#     return contact


# # ============ DELETE ============
# @router.delete("/{contact_id}", status_code=204)
# def delete_contact(
#     contact_id: int,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("contacts", "delete")),
#     db: Session = Depends(get_db),
# ):
#     contact = _get_contact_or_404(db, contact_id, user)

#     AuditService(db).log_deleted_obj(                              # ⭐
#         entity_obj=contact,
#         tenant_id=contact.tenant_id,
#         user=user,
#         request=request,
#     )

#     db.delete(contact)
#     db.commit()
#     return None



from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Request
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_
from typing import Optional, List
from fastapi.responses import StreamingResponse
import csv
import io
import math
from datetime import datetime

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import scope_query, ensure_can_view
from app.services.audit_service import AuditService
from app.models.user import User
from app.models.contact import Contact
from app.schemas.contact import (
    ContactCreate,
    ContactUpdate,
    ContactResponse,
    ContactImportResult,
)

router = APIRouter(prefix="/contacts", tags=["Contacts"])

SUPER_ADMIN_ROLE = "super_admin"
OWNER_FIELD = "owner_id"


def _scope(query, user, db):
    return scope_query(query, user, db, owner_field=OWNER_FIELD)


def _get_contact_or_404(db: Session, contact_id: int, user: User) -> Contact:
    contact = db.query(Contact).filter(Contact.id == contact_id).first()
    if not contact:
        raise HTTPException(404, "Contact not found")
    ensure_can_view(user, contact, db, owner_field=OWNER_FIELD)
    return contact


# ════════════════════════════════════════════════════════════
# STATS (UPDATED)
# ════════════════════════════════════════════════════════════
@router.get("/stats")
def contact_stats(
    user: User = Depends(require_feature_permission("contacts", "view")),
    db: Session = Depends(get_db),
):
    query = _scope(db.query(Contact), user, db)
    
    # Priority count safely nikalne ke liye
    all_contacts = query.all()
    priority_count = sum(
        1 for c in all_contacts 
        if c.tags and isinstance(c.tags, list) and "priority" in [str(t).lower() for t in c.tags]
    )

    return {
        "total": query.count(),
        "active": query.filter(Contact.status == "active").count(),
        "with_email": query.filter(Contact.email.isnot(None), Contact.email != "").count(),
        "with_company": query.filter(Contact.company_id.isnot(None)).count(),
        "priority": priority_count,
    }


# ════════════════════════════════════════════════════════════
# LIST (UPDATED: Pagination + Priority Sorting)
# ════════════════════════════════════════════════════════════
@router.get("")
def list_contacts(
    search: Optional[str] = None,
    company_id: Optional[int] = None,
    status: Optional[str] = None,
    industry_group: Optional[str] = None,
    tile_filter: Optional[str] = Query(None, description="Contacts tile filter: email, company, or priority"),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Items per page"),
    user: User = Depends(require_feature_permission("contacts", "view")),
    db: Session = Depends(get_db),
):
    query = _scope(db.query(Contact), user, db)
    
    if company_id:
        query = query.filter(Contact.company_id == company_id)
    if status:
        query = query.filter(Contact.status == status)
    if industry_group:
        query = query.filter(Contact.industry_group == industry_group)
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(
                Contact.first_name.ilike(pattern),
                Contact.last_name.ilike(pattern),
                Contact.email.ilike(pattern),
                Contact.phone.ilike(pattern),
            )
        )

    # Apply tile filters before counting and pagination.
    if tile_filter == "email":
        query = query.filter(Contact.email.isnot(None), Contact.email != "")
    elif tile_filter == "company":
        query = query.filter(Contact.company_id.isnot(None))

    # Fetch filtered records; priority tags are JSON and are filtered safely in Python.
    all_contacts = query.order_by(desc(Contact.created_at)).all()

    def has_priority(c):
        if c.tags and isinstance(c.tags, list):
            return "priority" in [str(t).lower() for t in c.tags]
        return False

    if tile_filter == "priority":
        all_contacts = [c for c in all_contacts if has_priority(c)]

    total_items = len(all_contacts)

    # Preserve the existing priority-first ordering for all non-priority views.
    all_contacts.sort(key=lambda c: (0 if has_priority(c) else 1))

    # 4. Apply Pagination manually
    offset = (page - 1) * size
    paginated_contacts = all_contacts[offset : offset + size]

    # 5. Total pages
    total_pages = math.ceil(total_items / size) if size > 0 else 0

    return {
        "items": paginated_contacts,
        "meta": {
            "total_items": total_items,
            "total_pages": total_pages,
            "current_page": page,
            "page_size": size,
            "has_next": page < total_pages,
            "has_previous": page > 1
        }
    }

# ════════════════════════════════════════════════════════════
# EXPORT
# ════════════════════════════════════════════════════════════
@router.get("/export")
def export_contacts(
    user: User = Depends(require_feature_permission("contacts", "view")),
    db: Session = Depends(get_db),
):
    contacts = _scope(db.query(Contact), user, db).all()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "first_name", "last_name", "designation", "email", "phone", "company_id"])
    for c in contacts:
        writer.writerow([c.id, c.first_name or "", c.last_name or "", c.designation or "", c.email or "", c.phone or "", c.company_id or ""])
    output.seek(0)
    filename = f"contacts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


# ════════════════════════════════════════════════════════════
# IMPORT
# ════════════════════════════════════════════════════════════
@router.post("/import", response_model=ContactImportResult)
async def import_contacts(
    file: UploadFile = File(...),
    user: User = Depends(require_feature_permission("contacts", "create")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")
    content = await file.read()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    total_rows = imported = failed = 0
    errors: List[str] = []
    for row_num, row in enumerate(reader, start=2):
        total_rows += 1
        row = {k.strip().lower(): (v.strip() if v else None) for k, v in row.items()}
        first_name = row.get("first_name") or row.get("firstname") or row.get("name")
        if not first_name:
            failed += 1
            errors.append(f"Row {row_num}: Missing first_name")
            continue
        try:
            db.add(Contact(
                tenant_id=user.tenant_id,
                first_name=first_name,
                last_name=row.get("last_name") or row.get("lastname"),
                designation=row.get("designation"),
                email=row.get("email"),
                phone=row.get("phone"),
                owner_id=user.id if user.role == EXECUTIVE_ROLE else None,
            ))
            imported += 1
        except Exception as e:
            failed += 1
            errors.append(f"Row {row_num}: {e}")
    db.commit()
    return ContactImportResult(total_rows=total_rows, imported=imported, failed=failed, errors=errors[:20])


# ════════════════════════════════════════════════════════════
# GET SINGLE
# ════════════════════════════════════════════════════════════
@router.get("/{contact_id}", response_model=ContactResponse)
def get_contact(
    contact_id: int,
    user: User = Depends(require_feature_permission("contacts", "view")),
    db: Session = Depends(get_db),
):
    return _get_contact_or_404(db, contact_id, user)


# ════════════════════════════════════════════════════════════
# CREATE
# ════════════════════════════════════════════════════════════
@router.post("", response_model=ContactResponse, status_code=201)
def create_contact(
    payload: ContactCreate,
    request: Request,
    user: User = Depends(require_feature_permission("contacts", "create")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    owner_id = payload.owner_id
    if user.role == EXECUTIVE_ROLE:
        owner_id = user.id
    elif user.role == MANAGER_ROLE:
        if payload.owner_id:
            target = db.query(User).filter(User.id == payload.owner_id).first()
            if not target or not (
                target.id == user.id
                or getattr(target, "manager_id", None) == user.id
                or getattr(target, "invited_by", None) == user.id
            ):
                raise HTTPException(403, "You can only assign to your team")
        else:
            owner_id = user.id

    contact = Contact(
        tenant_id=user.tenant_id,
        first_name=payload.first_name,
        last_name=payload.last_name,
        designation=payload.designation,
        email=payload.email,
        phone=payload.phone,
        company_id=payload.company_id,
        notes=payload.notes,
        linkedin_url=payload.linkedin_url,
        avatar_url=payload.avatar_url,
        owner_id=owner_id,
        tags=payload.tags or [],
        status=payload.status or "active",
    )
    db.add(contact)
    db.flush()

    AuditService(db).log_created_obj(
        entity_obj=contact, tenant_id=user.tenant_id, user=user, request=request,
    )

    db.commit()
    db.refresh(contact)
    return contact


# ════════════════════════════════════════════════════════════
# UPDATE
# ════════════════════════════════════════════════════════════
@router.put("/{contact_id}", response_model=ContactResponse)
def update_contact(
    contact_id: int,
    payload: ContactUpdate,
    request: Request,
    user: User = Depends(require_feature_permission("contacts", "edit")),
    db: Session = Depends(get_db),
):
    contact = _get_contact_or_404(db, contact_id, user)

    update_data = payload.model_dump(exclude_unset=True)
    if user.role == EXECUTIVE_ROLE and "owner_id" in update_data:
        if update_data["owner_id"] not in (user.id, None):
            raise HTTPException(403, "Executives cannot reassign")

    before = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}
    for key, value in update_data.items():
        setattr(contact, key, value)
    db.flush()
    after = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}

    svc = AuditService(db)
    changes = svc.diff(before, after, ignore_fields=["updated_at"])
    if changes:
        svc.log_updated_obj(
            entity_obj=contact, tenant_id=contact.tenant_id, user=user,
            changes=changes, request=request,
        )

    db.commit()
    db.refresh(contact)
    return contact


# ════════════════════════════════════════════════════════════
# DELETE
# ════════════════════════════════════════════════════════════
@router.delete("/{contact_id}", status_code=204)
def delete_contact(
    contact_id: int,
    request: Request,
    user: User = Depends(require_feature_permission("contacts", "delete")),
    db: Session = Depends(get_db),
):
    contact = _get_contact_or_404(db, contact_id, user)

    AuditService(db).log_deleted_obj(
        entity_obj=contact, tenant_id=contact.tenant_id, user=user, request=request,
    )

    db.delete(contact)
    db.commit()
    return None



# from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Request
# from sqlalchemy.orm import Session
# from sqlalchemy import desc, or_
# from typing import Optional, List
# from fastapi.responses import StreamingResponse
# import csv
# import io
# import math
# from datetime import datetime

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import (
#     SUPER_ADMIN_ROLE as SA_CONST,
#     ADMIN_ROLE,
#     MANAGER_ROLE,
#     EXECUTIVE_ROLE,
# )
# from app.core.scoping import scope_query, ensure_can_view
# from app.services.audit_service import AuditService
# from app.models.user import User
# from app.models.contact import Contact
# from app.schemas.contact import (
#     ContactCreate,
#     ContactUpdate,
#     ContactResponse,
#     ContactImportResult,
# )

# router = APIRouter(prefix="/contacts", tags=["Contacts"])

# SUPER_ADMIN_ROLE = "super_admin"
# OWNER_FIELD = "owner_id"


# def _scope(query, user, db):
#     return scope_query(query, user, db, owner_field=OWNER_FIELD)


# def _get_contact_or_404(db: Session, contact_id: int, user: User) -> Contact:
#     contact = db.query(Contact).filter(Contact.id == contact_id).first()
#     if not contact:
#         raise HTTPException(404, "Contact not found")
#     ensure_can_view(user, contact, db, owner_field=OWNER_FIELD)
#     return contact


# # ════════════════════════════════════════════════════════════
# # STATS (UPDATED)
# # ════════════════════════════════════════════════════════════
# @router.get("/stats")
# def contact_stats(
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _scope(db.query(Contact), user, db)
    
#     # Priority count safely nikalne ke liye
#     all_contacts = query.all()
#     priority_count = sum(
#         1 for c in all_contacts 
#         if c.tags and isinstance(c.tags, list) and "priority" in [str(t).lower() for t in c.tags]
#     )

#     return {
#         "total": query.count(),
#         "active": query.filter(Contact.status == "active").count(),
#         "with_email": query.filter(Contact.email.isnot(None), Contact.email != "").count(),
#         "with_company": query.filter(Contact.company_id.isnot(None)).count(),
#         "priority": priority_count,
#     }


# # ════════════════════════════════════════════════════════════
# # LIST (UPDATED: Pagination + Priority Sorting)
# # ════════════════════════════════════════════════════════════
# @router.get("")
# def list_contacts(
#     search: Optional[str] = None,
#     company_id: Optional[int] = None,
#     status: Optional[str] = None,
#     industry_group: Optional[str] = None,
#     page: int = Query(1, ge=1, description="Page number"),
#     size: int = Query(20, ge=1, le=100, description="Items per page"),
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _scope(db.query(Contact), user, db)
    
#     if company_id:
#         query = query.filter(Contact.company_id == company_id)
#     if status:
#         query = query.filter(Contact.status == status)
#     if industry_group:
#         query = query.filter(Contact.industry_group == industry_group)
#     if search:
#         pattern = f"%{search}%"
#         query = query.filter(
#             or_(
#                 Contact.first_name.ilike(pattern),
#                 Contact.last_name.ilike(pattern),
#                 Contact.email.ilike(pattern),
#                 Contact.phone.ilike(pattern),
#             )
#         )

#     # 1. Total count
#     total_items = query.count()
    
#     # 2. Saara filtered data fetch karo (sorting ke liye)
#     all_contacts = query.order_by(desc(Contact.created_at)).all()

#     # 3. Python sorting to push "priority" tags to the top
#     def has_priority(c):
#         if c.tags and isinstance(c.tags, list):
#             return "priority" in [str(t).lower() for t in c.tags]
#         return False

#     # Priority waale upar, baaki neeche
#     all_contacts.sort(key=lambda c: (0 if has_priority(c) else 1))

#     # 4. Apply Pagination manually
#     offset = (page - 1) * size
#     paginated_contacts = all_contacts[offset : offset + size]

#     # 5. Total pages
#     total_pages = math.ceil(total_items / size) if size > 0 else 0

#     return {
#         "items": paginated_contacts,
#         "meta": {
#             "total_items": total_items,
#             "total_pages": total_pages,
#             "current_page": page,
#             "page_size": size,
#             "has_next": page < total_pages,
#             "has_previous": page > 1
#         }
#     }

# # ════════════════════════════════════════════════════════════
# # EXPORT
# # ════════════════════════════════════════════════════════════
# @router.get("/export")
# def export_contacts(
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     contacts = _scope(db.query(Contact), user, db).all()
#     output = io.StringIO()
#     writer = csv.writer(output)
#     writer.writerow(["id", "first_name", "last_name", "designation", "email", "phone", "company_id"])
#     for c in contacts:
#         writer.writerow([c.id, c.first_name or "", c.last_name or "", c.designation or "", c.email or "", c.phone or "", c.company_id or ""])
#     output.seek(0)
#     filename = f"contacts_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
#     return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


# # ════════════════════════════════════════════════════════════
# # IMPORT
# # ════════════════════════════════════════════════════════════
# @router.post("/import", response_model=ContactImportResult)
# async def import_contacts(
#     file: UploadFile = File(...),
#     user: User = Depends(require_feature_permission("contacts", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     content = await file.read()
#     reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
#     total_rows = imported = failed = 0
#     errors: List[str] = []
#     for row_num, row in enumerate(reader, start=2):
#         total_rows += 1
#         row = {k.strip().lower(): (v.strip() if v else None) for k, v in row.items()}
#         first_name = row.get("first_name") or row.get("firstname") or row.get("name")
#         if not first_name:
#             failed += 1
#             errors.append(f"Row {row_num}: Missing first_name")
#             continue
#         try:
#             db.add(Contact(
#                 tenant_id=user.tenant_id,
#                 first_name=first_name,
#                 last_name=row.get("last_name") or row.get("lastname"),
#                 designation=row.get("designation"),
#                 email=row.get("email"),
#                 phone=row.get("phone"),
#                 owner_id=user.id if user.role == EXECUTIVE_ROLE else None,
#             ))
#             imported += 1
#         except Exception as e:
#             failed += 1
#             errors.append(f"Row {row_num}: {e}")
#     db.commit()
#     return ContactImportResult(total_rows=total_rows, imported=imported, failed=failed, errors=errors[:20])


# # ════════════════════════════════════════════════════════════
# # GET SINGLE
# # ════════════════════════════════════════════════════════════
# @router.get("/{contact_id}", response_model=ContactResponse)
# def get_contact(
#     contact_id: int,
#     user: User = Depends(require_feature_permission("contacts", "view")),
#     db: Session = Depends(get_db),
# ):
#     return _get_contact_or_404(db, contact_id, user)


# # ════════════════════════════════════════════════════════════
# # CREATE
# # ════════════════════════════════════════════════════════════
# @router.post("", response_model=ContactResponse, status_code=201)
# def create_contact(
#     payload: ContactCreate,
#     request: Request,
#     user: User = Depends(require_feature_permission("contacts", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     owner_id = payload.owner_id
#     if user.role == EXECUTIVE_ROLE:
#         owner_id = user.id
#     elif user.role == MANAGER_ROLE:
#         if payload.owner_id:
#             target = db.query(User).filter(User.id == payload.owner_id).first()
#             if not target or not (
#                 target.id == user.id
#                 or getattr(target, "manager_id", None) == user.id
#                 or getattr(target, "invited_by", None) == user.id
#             ):
#                 raise HTTPException(403, "You can only assign to your team")
#         else:
#             owner_id = user.id

#     contact = Contact(
#         tenant_id=user.tenant_id,
#         first_name=payload.first_name,
#         last_name=payload.last_name,
#         designation=payload.designation,
#         email=payload.email,
#         phone=payload.phone,
#         company_id=payload.company_id,
#         notes=payload.notes,
#         linkedin_url=payload.linkedin_url,
#         avatar_url=payload.avatar_url,
#         owner_id=owner_id,
#         tags=payload.tags or [],
#         status=payload.status or "active",
#     )
#     db.add(contact)
#     db.flush()

#     AuditService(db).log_created_obj(
#         entity_obj=contact, tenant_id=user.tenant_id, user=user, request=request,
#     )

#     db.commit()
#     db.refresh(contact)
#     return contact


# # ════════════════════════════════════════════════════════════
# # UPDATE
# # ════════════════════════════════════════════════════════════
# @router.put("/{contact_id}", response_model=ContactResponse)
# def update_contact(
#     contact_id: int,
#     payload: ContactUpdate,
#     request: Request,
#     user: User = Depends(require_feature_permission("contacts", "edit")),
#     db: Session = Depends(get_db),
# ):
#     contact = _get_contact_or_404(db, contact_id, user)

#     update_data = payload.model_dump(exclude_unset=True)
#     if user.role == EXECUTIVE_ROLE and "owner_id" in update_data:
#         if update_data["owner_id"] not in (user.id, None):
#             raise HTTPException(403, "Executives cannot reassign")

#     before = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}
#     for key, value in update_data.items():
#         setattr(contact, key, value)
#     db.flush()
#     after = {c.name: getattr(contact, c.name) for c in contact.__table__.columns}

#     svc = AuditService(db)
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])
#     if changes:
#         svc.log_updated_obj(
#             entity_obj=contact, tenant_id=contact.tenant_id, user=user,
#             changes=changes, request=request,
#         )

#     db.commit()
#     db.refresh(contact)
#     return contact


# # ════════════════════════════════════════════════════════════
# # DELETE
# # ════════════════════════════════════════════════════════════
# @router.delete("/{contact_id}", status_code=204)
# def delete_contact(
#     contact_id: int,
#     request: Request,
#     user: User = Depends(require_feature_permission("contacts", "delete")),
#     db: Session = Depends(get_db),
# ):
#     contact = _get_contact_or_404(db, contact_id, user)

#     AuditService(db).log_deleted_obj(
#         entity_obj=contact, tenant_id=contact.tenant_id, user=user, request=request,
#     )

#     db.delete(contact)
#     db.commit()
#     return None