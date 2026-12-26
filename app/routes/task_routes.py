# import os
# import uuid
# from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Request
# from sqlalchemy.orm import Session
# from sqlalchemy import desc, or_
# from typing import Optional, List
# from datetime import datetime, date

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST        # ⭐
# from app.services.audit_service import AuditService
from app.services.attendance_activity_session_service import record_crm_activity                # ⭐
# from app.models.user import User
# from app.models.task import Task, TaskAttachment
# from app.schemas.task import (
#     TaskCreate, TaskUpdate, TaskResponse, AttachmentResponse,
# )

# router = APIRouter(prefix="/tasks", tags=["Tasks"])

# SUPER_ADMIN_ROLE = "super_admin"

# # Upload settings
# UPLOAD_DIR = "uploads/tasks"
# os.makedirs(UPLOAD_DIR, exist_ok=True)

# ALLOWED_TYPES = [
#     "image/jpeg", "image/png", "image/gif", "image/webp",
#     "application/pdf",
#     "application/msword",
#     "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
#     "application/vnd.ms-excel",
#     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
#     "text/plain",
#     "text/csv",
# ]

# MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


# def _apply_tenant_filter(query, user: User):
#     if user.role != SA_CONST:
#         query = query.filter(Task.tenant_id == user.tenant_id)
#     return query


# def _get_task_or_404(db: Session, task_id: int, user: User) -> Task:
#     task = _apply_tenant_filter(db.query(Task), user).filter(Task.id == task_id).first()
#     if not task:
#         raise HTTPException(404, "Task not found")
#     return task


# def _enrich_task(db: Session, task: Task) -> dict:
#     """Return task with attachments."""
#     attachments = (
#         db.query(TaskAttachment)
#         .filter(TaskAttachment.task_id == task.id)
#         .all()
#     )
#     data = TaskResponse.model_validate(task).model_dump()
#     data["attachments"] = [AttachmentResponse.model_validate(a) for a in attachments]
#     return data


# # ============================================================
# # LIST
# # ============================================================

# @router.get("", response_model=List[TaskResponse])
# def list_tasks(
#     status: Optional[str] = None,
#     industry_group: Optional[str] = None,
#     priority: Optional[str] = None,
#     assigned_to: Optional[int] = None,
#     lead_id: Optional[int] = None,
#     due_today: Optional[bool] = False,
#     search: Optional[str] = None,
#     skip: int = Query(0, ge=0),
#     limit: int = Query(100, ge=1, le=500),
#     user: User = Depends(require_feature_permission("tasks", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Task), user)

#     if status:
#         query = query.filter(Task.status == status)
#     if industry_group:
#         query = query.filter(Task.industry_group == industry_group)
#     if priority:
#         query = query.filter(Task.priority == priority)
#     if assigned_to:
#         query = query.filter(Task.assigned_to == assigned_to)
#     if lead_id:
#         query = query.filter(Task.lead_id == lead_id)
#     if due_today:
#         query = query.filter(Task.due_date == date.today())
#     if search:
#         pattern = f"%{search}%"
#         query = query.filter(
#             or_(Task.title.ilike(pattern), Task.description.ilike(pattern))
#         )

#     tasks = (
#         query
#         .order_by(Task.due_date.asc().nullslast(), desc(Task.created_at))
#         .offset(skip).limit(limit).all()
#     )

#     return [_enrich_task(db, t) for t in tasks]


# # ============================================================
# # STATS
# # ============================================================

# @router.get("/stats")
# def task_stats(
#     user: User = Depends(require_feature_permission("tasks", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Task), user)
#     today = date.today()

#     return {
#         "total": query.count(),
#         "pending": query.filter(Task.status == "pending").count(),
#         "in_progress": query.filter(Task.status == "in_progress").count(),
#         "completed": query.filter(Task.status == "completed").count(),
#         "overdue": query.filter(
#             Task.status.in_(["pending", "in_progress"]),
#             Task.due_date < today,
#         ).count(),
#         "due_today": query.filter(
#             Task.status.in_(["pending", "in_progress"]),
#             Task.due_date == today,
#         ).count(),
#     }


# # ============================================================
# # TODAY
# # ============================================================

# @router.get("/today", response_model=List[TaskResponse])
# def tasks_today(
#     user: User = Depends(require_feature_permission("tasks", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = _apply_tenant_filter(db.query(Task), user)
#     tasks = query.filter(Task.due_date == date.today()).order_by(Task.priority).all()
#     return [_enrich_task(db, t) for t in tasks]


# # ============================================================
# # GET SINGLE
# # ============================================================

# @router.get("/{task_id}", response_model=TaskResponse)
# def get_task(
#     task_id: int,
#     user: User = Depends(require_feature_permission("tasks", "view")),
#     db: Session = Depends(get_db),
# ):
#     task = _get_task_or_404(db, task_id, user)
#     return _enrich_task(db, task)


# # ============================================================
# # CREATE
# # ============================================================

# @router.post("", response_model=TaskResponse, status_code=201)
# def create_task(
#     payload: TaskCreate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("tasks", "create")),
#     db: Session = Depends(get_db),
# ):
#     if user.role == SA_CONST:
#         tenant_id = payload.tenant_id
#         if not tenant_id:
#             raise HTTPException(
#                 400,
#                 "SuperAdmin must specify tenant_id when creating a task"
#             )
#     else:
#         if not user.tenant_id:
#             raise HTTPException(400, "User has no tenant")
#         tenant_id = user.tenant_id

#     task = Task(
#         tenant_id=tenant_id,
#         title=payload.title,
#         description=payload.description,
#         status=payload.status or "pending",
#         priority=payload.priority or "medium",
#         due_date=payload.due_date,
#         assigned_to=payload.assigned_to,
#         created_by=user.id,
#         lead_id=payload.lead_id,
#         contact_id=payload.contact_id,
#         company_id=payload.company_id,
#         deal_id=payload.deal_id,
#         tags=payload.tags or [],
#     )
#     db.add(task)
#     db.flush()                                                     # ⭐

#     AuditService(db).log_created_obj(                              # ⭐
#         entity_obj=task,
#         tenant_id=tenant_id,
#         user=user,
#         request=request,
#     )

#     db.commit()
#     db.refresh(task)
#     return task


# # ============================================================
# # UPDATE
# # ============================================================

# @router.put("/{task_id}", response_model=TaskResponse)
# def update_task(
#     task_id: int,
#     payload: TaskUpdate,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("tasks", "edit")),
#     db: Session = Depends(get_db),
# ):
#     task = _get_task_or_404(db, task_id, user)

#     # Snapshot before
#     before = {c.name: getattr(task, c.name) for c in task.__table__.columns}  # ⭐

#     update_data = payload.model_dump(exclude_unset=True)

#     if update_data.get("status") == "completed" and task.status != "completed":
#         task.completed_at = datetime.utcnow()

#     for key, value in update_data.items():
#         setattr(task, key, value)
#     db.flush()                                                     # ⭐

#     # Snapshot after
#     after = {c.name: getattr(task, c.name) for c in task.__table__.columns}   # ⭐

#     svc = AuditService(db)                                         # ⭐
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])  # ⭐
#     if changes:                                                    # ⭐
#         svc.log_updated_obj(                                       # ⭐
#             entity_obj=task,
#             tenant_id=task.tenant_id,
#             user=user,
#             changes=changes,
#             request=request,
#         )

#     db.commit()
#     db.refresh(task)
#     return task


# # ============================================================
# # DELETE
# # ============================================================

# @router.delete("/{task_id}", status_code=204)
# def delete_task(
#     task_id: int,
#     request: Request,                                              # ⭐
#     user: User = Depends(require_feature_permission("tasks", "delete")),
#     db: Session = Depends(get_db),
# ):
#     task = _get_task_or_404(db, task_id, user)

#     AuditService(db).log_deleted_obj(                              # ⭐
#         entity_obj=task,
#         tenant_id=task.tenant_id,
#         user=user,
#         request=request,
#     )

#     db.delete(task)
#     db.commit()
#     return None


# # ============================================================
# # ⭐ UPLOAD ATTACHMENT (Single)
# # ============================================================

# @router.post("/{task_id}/attachments", response_model=AttachmentResponse)
# async def upload_attachment(
#     task_id: int,
#     file: UploadFile = File(...),
#     user: User = Depends(require_feature_permission("tasks", "edit")),
#     db: Session = Depends(get_db),
# ):
#     task = _get_task_or_404(db, task_id, user)

#     if file.content_type not in ALLOWED_TYPES:
#         raise HTTPException(400, f"File type '{file.content_type}' not allowed")

#     content = await file.read()
#     if len(content) > MAX_FILE_SIZE:
#         raise HTTPException(400, "File size exceeds 10 MB")

#     ext = os.path.splitext(file.filename or "")[1]
#     unique_name = f"{uuid.uuid4().hex}{ext}"
#     file_path = os.path.join(UPLOAD_DIR, unique_name)

#     with open(file_path, "wb") as f:
#         f.write(content)

#     attachment = TaskAttachment(
#         task_id=task.id,
#         file_name=file.filename,
#         file_url=f"/uploads/tasks/{unique_name}",
#         file_size=len(content),
#         file_type=file.content_type,
#         uploaded_by=user.id,
#     )
#     db.add(attachment)
#     db.commit()
#     db.refresh(attachment)
#     return attachment


# # ============================================================
# # ⭐ UPLOAD MULTIPLE ATTACHMENTS
# # ============================================================

# @router.post("/{task_id}/attachments/bulk", response_model=List[AttachmentResponse])
# async def upload_multiple(
#     task_id: int,
#     files: List[UploadFile] = File(...),
#     user: User = Depends(require_feature_permission("tasks", "edit")),
#     db: Session = Depends(get_db),
# ):
#     task = _get_task_or_404(db, task_id, user)
#     results = []

#     for file in files:
#         if file.content_type not in ALLOWED_TYPES:
#             continue
#         content = await file.read()
#         if len(content) > MAX_FILE_SIZE:
#             continue

#         ext = os.path.splitext(file.filename or "")[1]
#         unique_name = f"{uuid.uuid4().hex}{ext}"
#         file_path = os.path.join(UPLOAD_DIR, unique_name)

#         with open(file_path, "wb") as f:
#             f.write(content)

#         attachment = TaskAttachment(
#             task_id=task.id,
#             file_name=file.filename,
#             file_url=f"/uploads/tasks/{unique_name}",
#             file_size=len(content),
#             file_type=file.content_type,
#             uploaded_by=user.id,
#         )
#         db.add(attachment)
#         results.append(attachment)

#     db.commit()
#     for r in results:
#         db.refresh(r)

#     return results


# # ============================================================
# # ⭐ DELETE ATTACHMENT
# # ============================================================

# @router.delete("/{task_id}/attachments/{attachment_id}", status_code=204)
# def delete_attachment(
#     task_id: int,
#     attachment_id: int,
#     user: User = Depends(require_feature_permission("tasks", "edit")),
#     db: Session = Depends(get_db),
# ):
#     _get_task_or_404(db, task_id, user)

#     attachment = (
#         db.query(TaskAttachment)
#         .filter(
#             TaskAttachment.id == attachment_id,
#             TaskAttachment.task_id == task_id,
#         )
#         .first()
#     )
#     if not attachment:
#         raise HTTPException(404, "Attachment not found")

#     file_path = os.path.join(UPLOAD_DIR, os.path.basename(attachment.file_url))
#     if os.path.exists(file_path):
#         os.remove(file_path)

#     db.delete(attachment)
#     db.commit()
#     return None

import os
import uuid
import math
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File, Request
from sqlalchemy.orm import Session
from sqlalchemy import desc, or_
from typing import Optional, List
from datetime import datetime, date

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
from app.models.task import Task, TaskAttachment
from app.schemas.task import (
    TaskCreate, TaskUpdate, TaskResponse, AttachmentResponse,
)

router = APIRouter(prefix="/tasks", tags=["Tasks"])

SUPER_ADMIN_ROLE = "super_admin"
OWNER_FIELD = "assigned_to"

UPLOAD_DIR = "uploads/tasks"
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_TYPES = [
    "image/jpeg", "image/png", "image/gif", "image/webp",
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain", "text/csv",
]

MAX_FILE_SIZE = 10 * 1024 * 1024


# ════════════════════════════════════════════════════════════
# HELPERS
# ════════════════════════════════════════════════════════════

def _scope(query, user, db):
    return scope_query(query, user, db, owner_field=OWNER_FIELD)


def _get_team_member_ids(db: Session, user: User) -> List[int]:
    """
    Resolve team member IDs for 'team' scope.

    IMPORTANT: khud ko EXCLUDE karo — kyunki "My Tasks" tab alag hai.

    - Manager    → Only team members
    - Admin      → Only team members
    - SuperAdmin → All tenant and their users
    - Executive  → empty
    """
    if user.role == SA_CONST:
        if user.tenant_id:
            rows = (
                db.query(User.id)
                .filter(
                    User.tenant_id == user.tenant_id,
                    User.id != user.id,
                )
                .all()
            )
        else:
            rows = db.query(User.id).filter(User.id != user.id).all()
        return [r[0] for r in rows]

    if user.role in (ADMIN_ROLE, MANAGER_ROLE):
        if not user.tenant_id:
            return []

        team = (
            db.query(User.id)
            .filter(
                User.tenant_id == user.tenant_id,
                User.id != user.id,
                or_(
                    User.invited_by == user.id,
                    getattr(User, "manager_id", None) == user.id,
                ),
            )
            .all()
        )
        return [r[0] for r in team]

    return []


def _get_task_or_404(db: Session, task_id: int, user: User) -> Task:
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "Task not found")
    ensure_can_view(user, task, db, owner_field=OWNER_FIELD)
    return task


def _enrich_task(db: Session, task: Task) -> dict:
    attachments = (
        db.query(TaskAttachment).filter(TaskAttachment.task_id == task.id).all()
    )
    data = TaskResponse.model_validate(task).model_dump()
    data["attachments"] = [AttachmentResponse.model_validate(a) for a in attachments]
    return data


# ════════════════════════════════════════════════════════════
# LIST  (?scope=my | team) -> UPDATED WITH PAGINATION
# ════════════════════════════════════════════════════════════
@router.get("")
def list_tasks(
    status: Optional[str] = None,
    industry_group: Optional[str] = None,
    priority: Optional[str] = None,
    assigned_to: Optional[int] = None,
    lead_id: Optional[int] = None,
    due_today: Optional[bool] = False,
    search: Optional[str] = None,
    scope: Optional[str] = Query(None, pattern="^(my|team)$"),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Items per page"),
    user: User = Depends(require_feature_permission("tasks", "view")),
    db: Session = Depends(get_db),
):
    query = _scope(db.query(Task), user, db)

    if scope == "my":
        query = query.filter(Task.assigned_to == user.id)

    elif scope == "team":
        if user.role not in (SA_CONST, ADMIN_ROLE, MANAGER_ROLE):
            raise HTTPException(403, "Only managers and admins can view team tasks")
        team_ids = _get_team_member_ids(db, user)
        query = query.filter(Task.assigned_to.in_(team_ids))

    if status:
        query = query.filter(Task.status == status)
    if industry_group:
        query = query.filter(Task.industry_group == industry_group)
    if priority:
        query = query.filter(Task.priority == priority)
    if assigned_to:
        query = query.filter(Task.assigned_to == assigned_to)
    if lead_id:
        query = query.filter(Task.lead_id == lead_id)
    if due_today:
        query = query.filter(Task.due_date == date.today())
    if search:
        pattern = f"%{search}%"
        query = query.filter(
            or_(Task.title.ilike(pattern), Task.description.ilike(pattern))
        )

    # 1. Total count calculate karo
    total_items = query.count()

    # 2. Offset aur Limit calculate karo
    offset = (page - 1) * size
    tasks = (
        query
        .order_by(Task.due_date.asc().nullslast(), desc(Task.created_at))
        .offset(offset).limit(size).all()
    )

    # 3. Enrich karo
    enriched_tasks = [_enrich_task(db, t) for t in tasks]

    # 4. Total pages calculate karo
    total_pages = math.ceil(total_items / size) if size > 0 else 0

    return {
        "items": enriched_tasks,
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
# STATS  (?scope=my | team)
# ════════════════════════════════════════════════════════════
@router.get("/stats")
def task_stats(
    scope: Optional[str] = Query(None, pattern="^(my|team)$"),
    user: User = Depends(require_feature_permission("tasks", "view")),
    db: Session = Depends(get_db),
):
    query = _scope(db.query(Task), user, db)

    if scope == "my":
        query = query.filter(Task.assigned_to == user.id)
    elif scope == "team":
        if user.role not in (SA_CONST, ADMIN_ROLE, MANAGER_ROLE):
            raise HTTPException(403, "Only managers and admins can view team tasks")
        team_ids = _get_team_member_ids(db, user)
        query = query.filter(Task.assigned_to.in_(team_ids))

    today = date.today()

    return {
        "total": query.count(),
        "pending": query.filter(Task.status == "pending").count(),
        "in_progress": query.filter(Task.status == "in_progress").count(),
        "completed": query.filter(Task.status == "completed").count(),
        "overdue": query.filter(
            Task.status.in_(["pending", "in_progress"]),
            Task.due_date < today,
        ).count(),
        "due_today": query.filter(
            Task.status.in_(["pending", "in_progress"]),
            Task.due_date == today,
        ).count(),
    }


# ════════════════════════════════════════════════════════════
# TODAY
# ════════════════════════════════════════════════════════════
@router.get("/today", response_model=List[TaskResponse])
def tasks_today(
    user: User = Depends(require_feature_permission("tasks", "view")),
    db: Session = Depends(get_db),
):
    query = _scope(db.query(Task), user, db)
    tasks = query.filter(Task.due_date == date.today()).order_by(Task.priority).all()
    return [_enrich_task(db, t) for t in tasks]


# ════════════════════════════════════════════════════════════
# ⭐ TEAM MEMBERS — MUST BE BEFORE /{task_id}
# ════════════════════════════════════════════════════════════
@router.get("/team-members")
def get_team_members(
    user: User = Depends(require_feature_permission("tasks", "view")),
    db: Session = Depends(get_db),
):
    """
    Return list of users this user can assign tasks to.
    Used for assignee dropdown in task create/edit forms.

    - Executive   → [self]
    - Manager     → self + team members
    - Admin       → self + team members
    - SuperAdmin  → self + all tenant users
    """
    if user.role == SA_CONST:
        if user.tenant_id:
            users = (
                db.query(User)
                .filter(
                    User.tenant_id == user.tenant_id,
                    User.id != user.id,
                )
                .order_by(User.full_name)
                .all()
            )
        else:
            users = db.query(User).filter(User.id != user.id).order_by(User.full_name).all()

        result = [
            {
                "id": user.id,
                "name": user.full_name or user.email,
                "email": user.email,
                "role": user.role,
                "is_self": True,
            }
        ]
        result.extend([
            {
                "id": u.id,
                "name": u.full_name or u.email,
                "email": u.email,
                "role": u.role,
                "is_self": False,
            }
            for u in users
        ])
        return result

    if user.role in (ADMIN_ROLE, MANAGER_ROLE):
        if not user.tenant_id:
            return [
                {
                    "id": user.id,
                    "name": user.full_name or user.email,
                    "email": user.email,
                    "role": user.role,
                    "is_self": True,
                }
            ]

        team = (
            db.query(User)
            .filter(
                User.tenant_id == user.tenant_id,
                User.id != user.id,
                or_(
                    User.invited_by == user.id,
                    getattr(User, "manager_id", None) == user.id,
                ),
            )
            .order_by(User.full_name)
            .all()
        )

        result = [
            {
                "id": user.id,
                "name": (user.full_name or user.email) + " (You)",
                "email": user.email,
                "role": user.role,
                "is_self": True,
            }
        ]
        result.extend([
            {
                "id": u.id,
                "name": u.full_name or u.email,
                "email": u.email,
                "role": u.role,
                "is_self": False,
            }
            for u in team
        ])
        return result

    return [
        {
            "id": user.id,
            "name": (user.full_name or user.email) + " (You)",
            "email": user.email,
            "role": user.role,
            "is_self": True,
        }
    ]


# ════════════════════════════════════════════════════════════
# GET SINGLE — must be AFTER /team-members
# ════════════════════════════════════════════════════════════
@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: int,
    user: User = Depends(require_feature_permission("tasks", "view")),
    db: Session = Depends(get_db),
):
    task = _get_task_or_404(db, task_id, user)
    return _enrich_task(db, task)


# ════════════════════════════════════════════════════════════
# CREATE
# ════════════════════════════════════════════════════════════
@router.post("", response_model=TaskResponse, status_code=201)
def create_task(
    payload: TaskCreate,
    request: Request,
    user: User = Depends(require_feature_permission("tasks", "create")),
    db: Session = Depends(get_db),
):
    if user.role == SA_CONST:
        tenant_id = payload.tenant_id
        if not tenant_id:
            raise HTTPException(400, "SuperAdmin must specify tenant_id")
    else:
        if not user.tenant_id:
            raise HTTPException(400, "User has no tenant")
        tenant_id = user.tenant_id

    assigned_to = payload.assigned_to

    if user.role == EXECUTIVE_ROLE:
        assigned_to = user.id
    elif user.role in (MANAGER_ROLE, ADMIN_ROLE):
        if payload.assigned_to:
            target = db.query(User).filter(User.id == payload.assigned_to).first()
            if not target or not (
                target.id == user.id
                or getattr(target, "manager_id", None) == user.id
                or getattr(target, "invited_by", None) == user.id
            ):
                raise HTTPException(403, "You can only assign to your team")
        else:
            assigned_to = user.id

    task = Task(
        tenant_id=tenant_id,
        title=payload.title,
        description=payload.description,
        status=payload.status or "pending",
        priority=payload.priority or "medium",
        due_date=payload.due_date,
        assigned_to=assigned_to,
        created_by=user.id,
        lead_id=payload.lead_id,
        contact_id=payload.contact_id,
        company_id=payload.company_id,
        deal_id=payload.deal_id,
        tags=payload.tags or [],
    )
    db.add(task)
    db.flush()

    AuditService(db).log_created_obj(
        entity_obj=task, tenant_id=tenant_id, user=user, request=request,
    )

    record_crm_activity(
        db,
        user=user,
        module_name="tasks",
        action_name="task_created",
        description=f"Created task: {task.title}.",
        event_reference=f"task:{task.id}:created",
        metadata={
            "task_id": task.id,
            "lead_id": task.lead_id,
            "assigned_to": task.assigned_to,
        },
    )

    db.commit()
    db.refresh(task)
    return task


# ════════════════════════════════════════════════════════════
# UPDATE
# ════════════════════════════════════════════════════════════
@router.put("/{task_id}", response_model=TaskResponse)
def update_task(
    task_id: int,
    payload: TaskUpdate,
    request: Request,
    user: User = Depends(require_feature_permission("tasks", "edit")),
    db: Session = Depends(get_db),
):
    task = _get_task_or_404(db, task_id, user)

    update_data = payload.model_dump(exclude_unset=True)

    if user.role == EXECUTIVE_ROLE and "assigned_to" in update_data:
        if update_data["assigned_to"] not in (user.id, None):
            raise HTTPException(403, "Executives cannot reassign tasks")

    if update_data.get("status") == "completed" and task.status != "completed":
        task.completed_at = datetime.utcnow()

    before = {c.name: getattr(task, c.name) for c in task.__table__.columns}
    for key, value in update_data.items():
        setattr(task, key, value)
    db.flush()
    after = {c.name: getattr(task, c.name) for c in task.__table__.columns}

    svc = AuditService(db)
    changes = svc.diff(before, after, ignore_fields=["updated_at"])
    if changes:
        svc.log_updated_obj(
            entity_obj=task, tenant_id=task.tenant_id, user=user,
            changes=changes, request=request,
        )
        record_crm_activity(
            db,
            user=user,
            module_name="tasks",
            action_name=(
                "task_completed"
                if update_data.get("status") == "completed"
                and before.get("status") != "completed"
                else "task_updated"
            ),
            description=(
                f"Completed task: {task.title}."
                if update_data.get("status") == "completed"
                and before.get("status") != "completed"
                else f"Updated task: {task.title}."
            ),
            metadata={
                "task_id": task.id,
                "changed_fields": sorted(changes.keys()),
                "old_status": before.get("status"),
                "new_status": task.status,
            },
        )

    db.commit()
    db.refresh(task)
    return task


# ════════════════════════════════════════════════════════════
# DELETE
# ════════════════════════════════════════════════════════════
@router.delete("/{task_id}", status_code=204)
def delete_task(
    task_id: int,
    request: Request,
    user: User = Depends(require_feature_permission("tasks", "delete")),
    db: Session = Depends(get_db),
):
    task = _get_task_or_404(db, task_id, user)

    AuditService(db).log_deleted_obj(
        entity_obj=task, tenant_id=task.tenant_id, user=user, request=request,
    )

    db.delete(task)
    db.commit()
    return None


# ════════════════════════════════════════════════════════════
# ATTACHMENTS
# ════════════════════════════════════════════════════════════
@router.post("/{task_id}/attachments", response_model=AttachmentResponse)
async def upload_attachment(
    task_id: int,
    file: UploadFile = File(...),
    user: User = Depends(require_feature_permission("tasks", "edit")),
    db: Session = Depends(get_db),
):
    task = _get_task_or_404(db, task_id, user)

    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(400, f"File type '{file.content_type}' not allowed")

    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(400, "File size exceeds 10 MB")

    ext = os.path.splitext(file.filename or "")[1]
    unique_name = f"{uuid.uuid4().hex}{ext}"
    file_path = os.path.join(UPLOAD_DIR, unique_name)

    with open(file_path, "wb") as f:
        f.write(content)

    attachment = TaskAttachment(
        task_id=task.id,
        file_name=file.filename,
        file_url=f"/uploads/tasks/{unique_name}",
        file_size=len(content),
        file_type=file.content_type,
        uploaded_by=user.id,
    )
    db.add(attachment)
    db.commit()
    db.refresh(attachment)
    return attachment


@router.post("/{task_id}/attachments/bulk", response_model=List[AttachmentResponse])
async def upload_multiple(
    task_id: int,
    files: List[UploadFile] = File(...),
    user: User = Depends(require_feature_permission("tasks", "edit")),
    db: Session = Depends(get_db),
):
    task = _get_task_or_404(db, task_id, user)
    results = []

    for file in files:
        if file.content_type not in ALLOWED_TYPES:
            continue
        content = await file.read()
        if len(content) > MAX_FILE_SIZE:
            continue

        ext = os.path.splitext(file.filename or "")[1]
        unique_name = f"{uuid.uuid4().hex}{ext}"
        file_path = os.path.join(UPLOAD_DIR, unique_name)

        with open(file_path, "wb") as f:
            f.write(content)

        attachment = TaskAttachment(
            task_id=task.id,
            file_name=file.filename,
            file_url=f"/uploads/tasks/{unique_name}",
            file_size=len(content),
            file_type=file.content_type,
            uploaded_by=user.id,
        )
        db.add(attachment)
        results.append(attachment)

    db.commit()
    for r in results:
        db.refresh(r)
    return results


@router.delete("/{task_id}/attachments/{attachment_id}", status_code=204)
def delete_attachment(
    task_id: int,
    attachment_id: int,
    user: User = Depends(require_feature_permission("tasks", "edit")),
    db: Session = Depends(get_db),
):
    _get_task_or_404(db, task_id, user)

    attachment = (
        db.query(TaskAttachment)
        .filter(
            TaskAttachment.id == attachment_id,
            TaskAttachment.task_id == task_id,
        )
        .first()
    )
    if not attachment:
        raise HTTPException(404, "Attachment not found")

    file_path = os.path.join(UPLOAD_DIR, os.path.basename(attachment.file_url))
    if os.path.exists(file_path):
        os.remove(file_path)

    db.delete(attachment)
    db.commit()
    return None