# from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
# from sqlalchemy.orm import Session
# from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError
# from typing import Optional, List, Dict, Any
# from fastapi.responses import StreamingResponse
# import csv
# import io
# import json
# import logging
# import pandas as pd
# import math
# from io import StringIO
# from datetime import datetime, date, timezone
# from decimal import Decimal

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import (
#     SUPER_ADMIN_ROLE as SA_CONST,
#     ADMIN_ROLE,
#     MANAGER_ROLE,
#     EXECUTIVE_ROLE,
# )
# from app.core.scoping import scope_leads, ensure_can_view_lead
# from app.services.audit_service import AuditService
# from app.services.notification_service import NotificationService
# from app.services.lead_service import auto_assign_lead, bulk_auto_assign_leads
# from app.models.user import User
# from app.models.lead import Lead
# from app.models.company import Company
# from app.models.contact import Contact
# from app.models.fintech import LoanApplication
# from app.services.fintech_workflow import lead_is_won, create_draft_from_lead
# from app.models.lead_schedule import LeadSchedule, ScheduleStatus
# from app.schemas.lead import (
#     LeadCreate,
#     LeadUpdate,
#     LeadResponse,
#     LeadStatusUpdate,
#     LeadImportResult,
# )

# # ── Optional models (present in most projects) ──
# try:
#     from app.models.proposal import Proposal
# except ImportError:
#     Proposal = None

# try:
#     from app.models.Followup import FollowupTask
# except ImportError:
#     FollowupTask = None

# try:
#     from app.models.task import Task
# except ImportError:
#     Task = None


# logger = logging.getLogger(__name__)

# router = APIRouter(prefix="/leads", tags=["Leads"])


# # ════════════════════════════════════════════════════════════
# # HELPER — datetime timezone normalization
# # ════════════════════════════════════════════════════════════
# def _aware_utc(dt):
#     """
#     Convert any datetime to timezone-aware UTC.
#     Safe for None / strings / naive datetimes.
#     """
#     if dt is None:
#         return None
#     if isinstance(dt, str):
#         try:
#             dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
#         except (ValueError, TypeError):
#             return None
#     if isinstance(dt, datetime):
#         if dt.tzinfo is None:
#             return dt.replace(tzinfo=timezone.utc)
#         return dt.astimezone(timezone.utc)
#     return None


# def _status_str(val) -> str:
#     """Get string value from Enum or plain string."""
#     if val is None:
#         return ""
#     return val.value if hasattr(val, "value") else str(val)


# # ════════════════════════════════════════════════════════════
# # HELPER — Attach Assignee Details to Lead Response
# # ════════════════════════════════════════════════════════════
# def _attach_assignee_details(lead: Lead, db: Session) -> LeadResponse:
#     """Helper for single lead endpoints (get, create, update)"""
#     response = LeadResponse.model_validate(lead)
    
#     if lead.assigned_to:
#         assignee = db.query(User).filter(User.id == lead.assigned_to).first()
#         if assignee:
#             response.assigned_to_name = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
#             response.assigned_to_phone = getattr(assignee, "phone", None)
            
#     if lead.company_id:
#         company = db.query(Company).filter(Company.id == lead.company_id).first()
#         if company:
#             response.company_name = company.name

#     if lead.contact_id:
#         contact = db.query(Contact).filter(Contact.id == lead.contact_id).first()
#         if contact:
#             full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
#             response.contact_name = full_name or None

#     return response


# # ════════════════════════════════════════════════════════════
# # LIST (UPDATED: Pagination + Priority + Date Filters)
# # ════════════════════════════════════════════════════════════
# @router.get("")
# def list_leads(
#     status_filter: Optional[str] = Query(None, alias="status"),
#     source: Optional[str] = None,
#     priority: Optional[str] = None,                        # 👈 Added Priority
#     search: Optional[str] = None,
#     from_date: Optional[str] = Query(None),                # 👈 Added from_date
#     to_date: Optional[str] = Query(None),                  # 👈 Added to_date
#     page: int = Query(1, ge=1, description="Page number"),
#     size: int = Query(20, ge=1, le=100, description="Items per page"),
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     if status_filter:
#         query = query.filter(Lead.status == status_filter)
#     if source:
#         query = query.filter(Lead.source == source)
#     if priority:                                           # 👈 Priority Filter
#         query = query.filter(Lead.priority == priority)
#     if search:
#         query = query.filter(
#             (Lead.name.ilike(f"%{search}%")) |
#             (Lead.email.ilike(f"%{search}%")) |
#             (Lead.phone.ilike(f"%{search}%"))
#         )

#     # 👈 Date Filters Apply
#     if from_date:
#         try:
#             from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
#                 hour=0, minute=0, second=0, microsecond=0
#             )
#             query = query.filter(Lead.created_at >= from_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

#     if to_date:
#         try:
#             to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
#                 hour=23, minute=59, second=59, microsecond=999999
#             )
#             query = query.filter(Lead.created_at <= to_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

#     # 1. Total count calculate karo (filters lagne ke baad)
#     total_items = query.count()
    
#     # 2. Offset aur limit calculate karo
#     offset = (page - 1) * size
#     leads = query.order_by(desc(Lead.created_at)).offset(offset).limit(size).all()

#     # ⭐ FETCH ALL ASSIGNED USERS AT ONCE
#     assignee_ids = list(set([l.assigned_to for l in leads if l.assigned_to]))
#     users_map = {}
#     if assignee_ids:
#         users = db.query(User).filter(User.id.in_(assignee_ids)).all()
#         users_map = {u.id: u for u in users}

#     # ⭐ MAP THE DATA TO THE RESPONSE
#     response_list = []
#     for lead in leads:
#         lead_dict = lead.__dict__.copy()
        
#         if lead.assigned_to and lead.assigned_to in users_map:
#             assignee = users_map[lead.assigned_to]
#             lead_dict["assigned_to_name"] = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
#             lead_dict["assigned_to_phone"] = getattr(assignee, "phone", None)
            
#         response_list.append(LeadResponse(**lead_dict))

#     # 3. Calculate total pages
#     total_pages = math.ceil(total_items / size) if size > 0 else 0

#     return {
#         "items": response_list,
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
# # STATS
# # ════════════════════════════════════════════════════════════
# @router.get("/stats")
# def lead_stats(
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     return {
#         "total": query.count(),
#         "new": query.filter(Lead.status == "new").count(),
#         "attempt_to_call": query.filter(Lead.status == "attempt_to_call").count(), 
#         "call_again": query.filter(Lead.status == "call_again").count(), 
#         "contacted": query.filter(Lead.status == "contacted").count(),
#         "qualified": query.filter(Lead.status == "qualified").count(),
#         "proposal_sent": query.filter(Lead.status == "proposal_sent").count(), 
#         "negotiation": query.filter(Lead.status == "negotiation").count(),
#         "won": query.filter(Lead.status == "won").count(),
#         "lost": query.filter(Lead.status == "lost").count(),
#     }


# # ════════════════════════════════════════════════════════════
# # EXPORT — with date filter
# # ════════════════════════════════════════════════════════════
# @router.get("/export")
# def export_leads(
#     format: str = "csv",
#     status: Optional[str] = None,
#     source: Optional[str] = None,
#     priority: Optional[str] = None,
#     assigned_to: Optional[int] = None,
#     from_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD"),
#     to_date: Optional[str] = Query(None, description="End date YYYY-MM-DD"),
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     if format not in ("csv", "json"):
#         raise HTTPException(400, "format must be 'csv' or 'json'")

#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     if status:
#         query = query.filter(Lead.status == status)
#     if source:
#         query = query.filter(Lead.source == source)
#     if priority:
#         query = query.filter(Lead.priority == priority)
#     if assigned_to:
#         query = query.filter(Lead.assigned_to == assigned_to)

#     if from_date:
#         try:
#             from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
#                 hour=0, minute=0, second=0, microsecond=0
#             )
#             query = query.filter(Lead.created_at >= from_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

#     if to_date:
#         try:
#             to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
#                 hour=23, minute=59, second=59, microsecond=999999
#             )
#             query = query.filter(Lead.created_at <= to_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

#     if from_date and to_date and from_date > to_date:
#         raise HTTPException(400, "from_date cannot be after to_date")

#     leads = query.order_by(desc(Lead.created_at)).all()
#     timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

#     date_suffix = ""
#     if from_date and to_date:
#         date_suffix = f"_{from_date}_to_{to_date}"
#     elif from_date:
#         date_suffix = f"_from_{from_date}"
#     elif to_date:
#         date_suffix = f"_until_{to_date}"

#     if format == "csv":
#         output = io.StringIO()
#         writer = csv.writer(output)
#         writer.writerow([
#             "id", "name", "email", "phone", "company_name",
#             "status", "priority", "estimated_value", "source",
#             "message", "created_at",
#         ])
#         for lead in leads:
#             writer.writerow([
#                 lead.id, lead.name or "", lead.email or "",
#                 lead.phone or "", lead.company_name or "", lead.status or "",
#                 lead.priority or "",
#                 float(lead.estimated_value) if lead.estimated_value else 0,
#                 lead.source or "", lead.message or "",
#                 lead.created_at.isoformat() if lead.created_at else "",
#             ])
#         output.seek(0)
#         filename = f"leads_export{date_suffix}_{timestamp}.csv"
#         return StreamingResponse(
#             iter([output.getvalue()]),
#             media_type="text/csv",
#             headers={"Content-Disposition": f"attachment; filename={filename}"},
#         )

#     data = [
#         {
#             "id": lead.id, "name": lead.name, "email": lead.email,
#             "phone": lead.phone, "company_name": lead.company_name,
#             "status": lead.status, "priority": lead.priority,
#             "estimated_value": float(lead.estimated_value) if lead.estimated_value else 0,
#             "source": lead.source, "message": lead.message,
#             "custom_fields": lead.custom_fields,
#             "created_at": lead.created_at.isoformat() if lead.created_at else None,
#         }
#         for lead in leads
#     ]
#     filename = f"leads_export{date_suffix}_{timestamp}.json"
#     return StreamingResponse(
#         iter([json.dumps(data, indent=2)]),
#         media_type="application/json",
#         headers={"Content-Disposition": f"attachment; filename={filename}"},
#     )


# # ════════════════════════════════════════════════════════════
# # IMPORT (CSV) — AUTO-ASSIGN ENABLED
# # ════════════════════════════════════════════════════════════
# @router.post("/import", response_model=LeadImportResult)
# async def import_leads(
#     file: UploadFile = File(...),
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     tenant_id = current_user.tenant_id
#     if not tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     # content = (await file.read()).decode("utf-8-sig")
#     # reader = csv.DictReader(StringIO(content))
#     content = await file.read()
#     if file.filename.endswith(".csv"):
#         try:
#             decoded = content.decode("utf-8-sig")
#             reader = list(csv.DictReader(StringIO(decoded)))
#         except Exception as e:
#             raise HTTPException(400, f"Invalid CSV file: {str(e)}")
#     elif file.filename.endswith((".xls", ".xlsx")):
#         try:
#             df = pd.read_excel(io.BytesIO(content))
#             # NaN ko None me convert karo taaki JSON valid rahe
#             df = df.where(pd.notnull(df), None)
#             reader = df.to_dict(orient="records")
#         except Exception as e:
#             raise HTTPException(400, f"Invalid Excel file: {str(e)}")
#     else:
#         raise HTTPException(400, "Only CSV and Excel files are supported")
    
#     LEAD_COLUMNS = {
#         "name", "email", "phone", "company_name", "designation", "website",
#         "industry", "country", "city", "message", "contact_person",
#         "source", "status", "priority", "industry_group",
#         "estimated_value", "expected_close_date",
#         "company_id", "contact_id", "assigned_to",
#         "score", "custom_fields",
#     }

#     total_rows = imported = failed = 0
#     errors: List[str] = []
#     created_leads: List[Lead] = []

#     for idx, row in enumerate(reader, start=2):
#         total_rows += 1
#         try:
#             cleaned = {
#                 k: (v.strip() if isinstance(v, str) and v.strip() != "" else None)
#                 for k, v in row.items()
#             }
#             cleaned = {k: v for k, v in cleaned.items() if k in LEAD_COLUMNS}

#             if cleaned.get("custom_fields"):
#                 try:
#                     cleaned["custom_fields"] = json.loads(cleaned["custom_fields"])
#                 except (json.JSONDecodeError, TypeError):
#                     cleaned["custom_fields"] = {}

#             if cleaned.get("expected_close_date"):
#                 try:
#                     cleaned["expected_close_date"] = datetime.strptime(
#                         str(cleaned["expected_close_date"]), "%Y-%m-%d"
#                     ).date()
#                 except (ValueError, TypeError):
#                     cleaned["expected_close_date"] = None

#             if cleaned.get("estimated_value") is not None:
#                 try:
#                     cleaned["estimated_value"] = Decimal(str(cleaned["estimated_value"]))
#                 except (ValueError, TypeError):
#                     cleaned["estimated_value"] = Decimal("0")

#             for f in ("assigned_to", "company_id", "contact_id", "score"):
#                 if cleaned.get(f) is not None:
#                     try:
#                         cleaned[f] = int(cleaned[f])
#                     except (ValueError, TypeError):
#                         cleaned[f] = None

#             lead_in = LeadCreate(**cleaned)

#             if current_user.role == EXECUTIVE_ROLE:
#                 lead_in.assigned_to = current_user.id

#             manual_assigned_to = lead_in.assigned_to

#             nested = db.begin_nested()
#             try:
#                 lead_data = lead_in.model_dump(exclude_none=True)
#                 lead_data.pop("assigned_to", None)

#                 lead = Lead(
#                     **lead_data,
#                     tenant_id=tenant_id,
#                     status="new",
#                     score=0,
#                     assigned_to=manual_assigned_to,
#                 )
#                 db.add(lead)
#                 db.flush()
#                 nested.commit()
#                 imported += 1
#                 created_leads.append(lead)
#             except Exception:
#                 nested.rollback()
#                 raise

#         except Exception as e:
#             failed += 1
#             errors.append(f"Row {idx}: {str(e)}")
#             continue

#     unassigned = [l for l in created_leads if not l.assigned_to]
#     if unassigned:
#         assigned_count = bulk_auto_assign_leads(db, unassigned)
#         logger.info(f"Bulk auto-assigned {assigned_count} leads from import (tenant {tenant_id})")

#     try:
#         db.commit()
#     except Exception as e:
#         db.rollback()
#         return LeadImportResult(
#             total_rows=total_rows,
#             imported=0,
#             failed=total_rows,
#             errors=[f"Commit failed: {str(e)}"],
#         )

#     return LeadImportResult(
#         total_rows=total_rows,
#         imported=imported,
#         failed=failed,
#         errors=errors,
#     )


# # ════════════════════════════════════════════════════════════
# # CREATE (Manual) — AUTO-ASSIGN ENABLED (UPDATED)
# # ════════════════════════════════════════════════════════════
# @router.post("", response_model=LeadResponse, status_code=201)
# def create_lead(
#     payload: LeadCreate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     if user.role == EXECUTIVE_ROLE:
#         assigned_to = user.id
#     elif payload.assigned_to:
#         if user.role == MANAGER_ROLE:
#             target = db.query(User).filter(User.id == payload.assigned_to).first()
#             if not target:
#                 raise HTTPException(404, "Assignee not found")
#             if not (
#                 target.invited_by == user.id
#                 or getattr(target, "manager_id", None) == user.id
#                 or target.id == user.id
#             ):
#                 raise HTTPException(403, "You can only assign leads to your team")
#         assigned_to = payload.assigned_to
#     else:
#         assigned_to = None

#     lead = Lead(
#         tenant_id=user.tenant_id,
#         name=payload.name,
#         email=payload.email,
#         phone=payload.phone,
#         company_name=payload.company_name if hasattr(payload, 'company_name') else payload.company,
#         message=payload.message,
#         source=payload.source or "manual",
#         status="new",
#         priority=payload.priority or "medium",
#         estimated_value=payload.estimated_value or 0,
#         assigned_to=assigned_to,
#         custom_fields=payload.custom_fields or {},
#     )
#     db.add(lead)
#     db.flush()

#     if not lead.assigned_to:
#         auto_assign_lead(db, lead)
#         db.flush()

#     AuditService(db).log_created_obj(
#         entity_obj=lead, tenant_id=user.tenant_id, user=user, request=request,
#     )

#     if lead.assigned_to and lead.assigned_to != user.id:
#         try:
#             NotificationService(db).notify_lead_assigned(
#                 user_id=lead.assigned_to,
#                 tenant_id=user.tenant_id,
#                 lead_id=lead.id,
#                 lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#             )
#         except Exception as e:
#             logger.exception("Notification failed: %s", e)

#     db.commit()
#     db.refresh(lead)
    
#     # ⭐ RETURN WITH ASSIGNEE DETAILS
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # ⭐ 360° VIEW — MUST come BEFORE /{lead_id} route
# # ════════════════════════════════════════════════════════════
# @router.get("/{lead_id:int}/360")
# def get_lead_360(
#     lead_id: int,
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     """
#     Aggregated 360° view of a lead:
#     profile, company, contact, schedules, tasks, proposals, timeline, stats.
#     """
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     now = datetime.now(timezone.utc)
#     cf = lead.custom_fields or {}

#     # ── Basic info ──
#     profile = {
#         "id": lead.id,
#         "name": lead.name,
#         "email": lead.email,
#         "phone": lead.phone,
#         "designation": getattr(lead, "designation", None) or cf.get("designation"),
#         "company_name": getattr(lead, "company_name", None),
#         "industry": cf.get("industry") or getattr(lead, "industry", None),
#         "city": cf.get("city") or getattr(lead, "city", None),
#         "country": cf.get("country") or getattr(lead, "country", None),
#         "source": getattr(lead, "source", None),
#         "status": getattr(lead, "status", None),
#         "priority": getattr(lead, "priority", None),
#         "score": getattr(lead, "score", 0),
#         "estimated_value": float(getattr(lead, "estimated_value", 0) or 0),
#         "assigned_to": getattr(lead, "assigned_to", None),
#         "assigned_to_name": None,
#         "assigned_to_phone": None, # ⭐ Added to 360 view
#         "message": getattr(lead, "message", None),
#         "created_at": getattr(lead, "created_at", None),
#         "updated_at": getattr(lead, "updated_at", None),
#         "contact_id": getattr(lead, "contact_id", None),
#         "company_id": getattr(lead, "company_id", None),
#     }

#     if profile["assigned_to"]:
#         assignee = db.query(User).filter(User.id == profile["assigned_to"]).first()
#         if assignee:
#             profile["assigned_to_name"] = (
#                 getattr(assignee, "full_name", None) or assignee.email
#             )
#             profile["assigned_to_phone"] = getattr(assignee, "phone", None) # ⭐ Added

#     # ── Company info ──
#     company = None
#     if profile["company_id"]:
#         c = db.query(Company).filter(Company.id == profile["company_id"]).first()
#         if c:
#             company = {
#                 "id": c.id,
#                 "name": c.name,
#                 "industry": getattr(c, "industry", None),
#                 "location": getattr(c, "location", None),
#                 "website": getattr(c, "website", None),
#             }

#     # ── Contact info ──
#     contact = None
#     if profile["contact_id"]:
#         ct = db.query(Contact).filter(Contact.id == profile["contact_id"]).first()
#         if ct:
#             contact = {
#                 "id": ct.id,
#                 "first_name": getattr(ct, "first_name", None),
#                 "last_name": getattr(ct, "last_name", None),
#                 "email": getattr(ct, "email", None),
#                 "phone": getattr(ct, "phone", None),
#                 "designation": getattr(ct, "designation", None),
#             }

#     # ── Schedules ──
#     all_schedules_raw = (
#         db.query(LeadSchedule)
#         .filter(LeadSchedule.lead_id == lead.id)
#         .order_by(LeadSchedule.scheduled_at.desc())
#         .all()
#     )

#     all_schedules = []
#     for s in all_schedules_raw:
#         try:
#             all_schedules.append({
#                 "id": s.id,
#                 "activity_type": s.activity_type,
#                 "display_type": getattr(s, "display_type", None) or s.activity_type,
#                 "title": s.title,
#                 "notes": s.notes,
#                 "status": _status_str(s.status),
#                 "priority": _status_str(getattr(s, "priority", "medium")),
#                 "scheduled_at": s.scheduled_at,
#                 "duration_minutes": s.duration_minutes,
#                 "reminder_minutes_before": getattr(s, "reminder_minutes_before", 5),
#                 "attachment_url": getattr(s, "attachment_url", None),
#                 "attachment_name": getattr(s, "attachment_name", None),
#                 "completed_at": getattr(s, "completed_at", None),
#             })
#         except Exception as e:
#             logger.warning(f"Skipping schedule {getattr(s, 'id', '?')}: {e}")

#     upcoming_schedules = [
#         s for s in all_schedules
#         if _aware_utc(s["scheduled_at"]) is not None
#         and _aware_utc(s["scheduled_at"]) >= now
#         and s["status"] == "pending"
#     ][::-1]

#     past_schedules = [
#         s for s in all_schedules
#         if not (
#             _aware_utc(s["scheduled_at"]) is not None
#             and _aware_utc(s["scheduled_at"]) >= now
#             and s["status"] == "pending"
#         )
#     ]

#     # ── Follow-up tasks ──
#     tasks = []
#     if FollowupTask is not None:
#         try:
#             ftasks = (
#                 db.query(FollowupTask)
#                 .filter(FollowupTask.lead_id == lead.id)
#                 .order_by(desc(FollowupTask.created_at))
#                 .limit(20)
#                 .all()
#             )
#             tasks = [
#                 {
#                     "id": t.id,
#                     "title": getattr(t, "title", None) or getattr(t, "subject", None) or "Task",
#                     "status": _status_str(getattr(t, "status", None)),
#                     "due_at": getattr(t, "due_at", None) or getattr(t, "due_date", None),
#                     "created_at": getattr(t, "created_at", None),
#                 }
#                 for t in ftasks
#             ]
#         except Exception as e:
#             logger.warning(f"FollowupTask fetch failed: {e}")
#             tasks = []

#     # ── Proposals ──
#     proposals = []
#     if Proposal is not None:
#         try:
#             props = (
#                 db.query(Proposal)
#                 .filter(Proposal.lead_id == lead.id)
#                 .order_by(desc(Proposal.created_at))
#                 .limit(20)
#                 .all()
#             )
#             proposals = [
#                 {
#                     "id": p.id,
#                     "title": getattr(p, "title", None) or "Proposal",
#                     "status": _status_str(getattr(p, "status", None)),
#                     "amount": float(getattr(p, "amount", 0) or 0),
#                     "created_at": p.created_at,
#                 }
#                 for p in props
#             ]
#         except Exception as e:
#             logger.warning(f"Proposal fetch failed: {e}")
#             proposals = []

#     # ── Timeline ──
#     timeline = []

#     if profile["created_at"]:
#         timeline.append({
#             "type": "created",
#             "at": profile["created_at"],
#             "title": "Lead created",
#             "description": f"Source: {profile['source'] or 'manual'}",
#         })

#     if profile["updated_at"] and profile["created_at"]:
#         if _aware_utc(profile["updated_at"]) != _aware_utc(profile["created_at"]):
#             timeline.append({
#                 "type": "updated",
#                 "at": profile["updated_at"],
#                 "title": "Lead updated",
#                 "description": None,
#             })

#     for s in all_schedules:
#         timeline.append({
#             "type": "schedule",
#             "subtype": s["activity_type"],
#             "at": s["scheduled_at"],
#             "title": s["title"],
#             "description": s["notes"],
#             "status": s["status"],
#             "schedule_id": s["id"],
#         })
#         if s.get("completed_at"):
#             timeline.append({
#                 "type": "schedule_completed",
#                 "at": s["completed_at"],
#                 "title": f"Completed: {s['title']}",
#                 "description": None,
#             })

#     for t in tasks:
#         timeline.append({
#             "type": "task",
#             "at": t.get("created_at"),
#             "title": t.get("title") or "Follow-up task",
#             "description": f"Status: {t.get('status')}",
#         })

#     for p in proposals:
#         timeline.append({
#             "type": "proposal",
#             "at": p.get("created_at"),
#             "title": p.get("title") or "Proposal",
#             "description": f"Status: {p.get('status')} · ₹{p.get('amount', 0):,.0f}",
#         })

#     for t in timeline:
#         t["at"] = _aware_utc(t.get("at"))

#     timeline = sorted(
#         [t for t in timeline if t.get("at")],
#         key=lambda x: x["at"],
#         reverse=True,
#     )[:50]

#     # ── Stats ──
#     total_schedules = len(all_schedules)
#     completed = sum(1 for s in all_schedules if s["status"] == "completed")
#     pending = sum(1 for s in all_schedules if s["status"] == "pending")
#     overdue = sum(
#         1 for s in all_schedules
#         if s["status"] == "pending"
#         and _aware_utc(s["scheduled_at"]) is not None
#         and _aware_utc(s["scheduled_at"]) < now
#     )

#     next_schedule = None
#     if upcoming_schedules:
#         ns = upcoming_schedules[0]
#         next_schedule = {
#             "id": ns["id"],
#             "title": ns["title"],
#             "activity_type": ns["activity_type"],
#             "scheduled_at": ns["scheduled_at"],
#         }

#     stats = {
#         "total_schedules": total_schedules,
#         "completed_schedules": completed,
#         "pending_schedules": pending,
#         "overdue_schedules": overdue,
#         "total_proposals": len(proposals),
#         "total_tasks": len(tasks),
#         "estimated_value": profile["estimated_value"],
#         "next_schedule": next_schedule,
#     }

#     return {
#         "profile": profile,
#         "company": company,
#         "contact": contact,
#         "schedules": {
#             "upcoming": upcoming_schedules,
#             "past": past_schedules,
#         },
#         "tasks": tasks,
#         "proposals": proposals,
#         "timeline": timeline,
#         "stats": stats,
#     }


# # ════════════════════════════════════════════════════════════
# # GET SINGLE (UPDATED: Assignee Name & Phone)
# # ════════════════════════════════════════════════════════════
# @router.get("/{lead_id}", response_model=LeadResponse)
# def get_lead(
#     lead_id: int,
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     # ⭐ RETURN WITH ASSIGNEE DETAILS
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # UPDATE (UPDATED: Assignee Name & Phone)
# # ════════════════════════════════════════════════════════════
# @router.put("/{lead_id:int}", response_model=LeadResponse)
# def update_lead(
#     lead_id: int,
#     payload: LeadUpdate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     before = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
#     old_assigned_to = lead.assigned_to

#     update_data = payload.model_dump(exclude_unset=True)

#     if user.role == EXECUTIVE_ROLE and "assigned_to" in update_data:
#         if update_data["assigned_to"] not in (user.id, None):
#             raise HTTPException(403, "Executives can only keep leads assigned to themselves")

#     if user.role == MANAGER_ROLE and "assigned_to" in update_data:
#         new_assignee = update_data["assigned_to"]
#         if new_assignee is not None:
#             target = db.query(User).filter(User.id == new_assignee).first()
#             if not target:
#                 raise HTTPException(404, "Assignee not found")
#             if not (
#                 target.invited_by == user.id
#                 or getattr(target, "manager_id", None) == user.id
#                 or target.id == user.id
#             ):
#                 raise HTTPException(403, "You can only assign leads to your team")

#     for key, value in update_data.items():
#         setattr(lead, key, value)
#     db.flush()

#     after = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
#     svc = AuditService(db)
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])
#     if changes:
#         svc.log_updated_obj(
#             entity_obj=lead, tenant_id=lead.tenant_id, user=user,
#             changes=changes, request=request,
#         )

#     new_assigned_to = lead.assigned_to
#     if new_assigned_to and new_assigned_to != old_assigned_to:
#         try:
#             NotificationService(db).notify_lead_assigned(
#                 user_id=new_assigned_to,
#                 tenant_id=lead.tenant_id,
#                 lead_id=lead.id,
#                 lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#             )
#         except Exception as e:
#             logger.exception("Notification failed: %s", e)

#     db.commit()
#     db.refresh(lead)
    
#     # ⭐ RETURN WITH ASSIGNEE DETAILS
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # PATCH STATUS — AUTO FOLLOW-UP ON CALL STATUSES (UPDATED)
# # ════════════════════════════════════════════════════════════
# @router.patch("/{lead_id:int}/status", response_model=LeadResponse)
# def update_lead_status(
#     lead_id: int,
#     payload: LeadStatusUpdate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     old_status = lead.status
#     new_status = payload.status

#     if old_status == new_status:
#         # ⭐ RETURN WITH ASSIGNEE DETAILS
#         return _attach_assignee_details(lead, db)

#     lead.status = new_status
#     db.flush()

#     AuditService(db).log_updated_obj(
#         entity_obj=lead, tenant_id=lead.tenant_id, user=user,
#         changes={"status": {"before": old_status, "after": new_status}},
#         request=request,
#     )

#     if new_status in ("attempt_to_call", "call_again"):
#         from datetime import timedelta
#         from app.models.lead_schedule import LeadSchedule, ScheduleStatus

#         schedule = LeadSchedule(
#             tenant_id=lead.tenant_id,
#             lead_id=lead.id,
#             user_id=lead.assigned_to or user.id,
#             activity_type="call",
#             activity_label="Follow-up Call",
#             title=f"Call Again: {lead.name or lead.email or f'Lead #{lead.id}'}",
#             notes=(
#                 f"Auto-created after status changed from '{old_status}' to '{new_status}'. "
#                 f"Please follow up with the lead."
#             ),
#             scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
#             duration_minutes=15,
#             reminder_minutes_before=10,
#             priority="high" if new_status == "call_again" else "medium",
#             status=ScheduleStatus.PENDING,
#         )
#         db.add(schedule)

#         if lead.assigned_to:
#             try:
#                 NotificationService(db).notify_lead_assigned(
#                     user_id=lead.assigned_to,
#                     tenant_id=lead.tenant_id,
#                     lead_id=lead.id,
#                     lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#                 )
#             except Exception as e:
#                 logger.exception("Notification failed: %s", e)

#     db.commit()
#     db.refresh(lead)
    
#     # ⭐ RETURN WITH ASSIGNEE DETAILS
#     return _attach_assignee_details(lead, db)

# # ════════════════════════════════════════════════════════════
# # DELETE
# # ════════════════════════════════════════════════════════════
# @router.delete("/{lead_id:int}", status_code=204)
# def delete_lead(
#     lead_id: int,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "delete")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     AuditService(db).log_deleted_obj(
#         entity_obj=lead, tenant_id=lead.tenant_id, user=user, request=request,
#     )

#     db.delete(lead)
#     db.commit()
#     return None


# # ════════════════════════════════════════════════════════════
# # BULK RE-ASSIGN
# # ════════════════════════════════════════════════════════════
# @router.post("/reassign-all")
# def reassign_all_leads(
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     if user.role not in (SA_CONST, ADMIN_ROLE, MANAGER_ROLE):
#         raise HTTPException(403, "Only admins/managers can reassign")

#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     from app.services.lead_service import get_assignable_users

#     users = get_assignable_users(db, user.tenant_id)
#     if not users:
#         raise HTTPException(400, "No assignable users found")

#     leads = (
#         db.query(Lead)
#         .filter(
#             Lead.tenant_id == user.tenant_id,
#             Lead.status.in_(["new", "contacted", "qualified"]),
#         )
#         .order_by(Lead.created_at)
#         .all()
#     )

#     if not leads:
#         return {"total_leads": 0, "reassigned": 0, "users": len(users)}

#     for lead in leads:
#         lead.assigned_to = None
#     db.flush()

#     reassigned = bulk_auto_assign_leads(db, leads)

#     db.commit()

#     return {
#         "total_leads": len(leads),
#         "reassigned": reassigned,
#         "users": len(users),
#     }





from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
from sqlalchemy.orm import Session
from sqlalchemy import desc, func
from sqlalchemy.exc import IntegrityError
from typing import Optional, List, Dict, Any
from fastapi.responses import StreamingResponse
import csv
import io
import json
import logging
import pandas as pd
import math
from io import StringIO
from datetime import datetime, date, timezone
from decimal import Decimal

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_feature_permission
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import scope_leads, ensure_can_view_lead
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.lead_service import auto_assign_lead, bulk_auto_assign_leads
from app.models.user import User
from app.models.tenant import Tenant
from app.models.lead import Lead
from app.models.lead_activity import LeadActivity, LeadAssignmentHistory
from app.services.attendance_activity_session_service import record_crm_activity
from app.services.lead_tracking_service import (
    record_lead_created,
    record_lead_assignment_change,
    record_lead_activity,
)
from app.models.realestate import ReClient
from app.models.company import Company
from app.models.contact import Contact
from app.models.fintech import LoanApplication
from app.services.fintech_workflow import lead_is_won, create_draft_from_lead
from app.models.lead_schedule import LeadSchedule, ScheduleStatus
from app.schemas.lead import (
    LeadCreate,
    LeadUpdate,
    LeadResponse,
    LeadStatusUpdate,
    LeadImportResult,
)

# ── Optional models (present in most projects) ──
try:
    from app.models.proposal import Proposal
except ImportError:
    Proposal = None

# Agar FollowupTask aapke project mein hai, toh usko safely import karein
try:
    from app.models.Followup import FollowupTask
except ImportError:
    FollowupTask = None

try:
    from app.models.task import Task
except ImportError:
    Task = None
try:
    from app.models.ticket import Ticket  
except ImportError:
    Ticket = None

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/leads", tags=["Leads"])


def _ensure_tenant_email_available(
    db: Session, tenant_id: int, email: Optional[str], exclude_lead_id: Optional[int] = None
) -> None:
    """Reject duplicate email addresses within the same tenant only."""
    normalized_email = str(email).strip().lower() if email else None
    if not normalized_email:
        return

    query = db.query(Lead.id).filter(
        Lead.tenant_id == tenant_id,
        func.lower(Lead.email) == normalized_email,
    )
    if exclude_lead_id is not None:
        query = query.filter(Lead.id != exclude_lead_id)
    if query.first():
        raise HTTPException(409, "A lead with this email already exists in your company")


# ════════════════════════════════════════════════════════════
# HELPER — datetime timezone normalization
# ════════════════════════════════════════════════════════════
def _aware_utc(dt):
    """
    Convert any datetime to timezone-aware UTC.
    Safe for None / strings / naive datetimes.
    """
    if dt is None:
        return None
    if isinstance(dt, str):
        try:
            dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
        except (ValueError, TypeError):
            return None
    if isinstance(dt, datetime):
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    return None


def _status_str(val) -> str:
    """Get string value from Enum or plain string."""
    if val is None:
        return ""
    return val.value if hasattr(val, "value") else str(val)


# ════════════════════════════════════════════════════════════
# HELPER — Attach Assignee Details to Lead Response
# ════════════════════════════════════════════════════════════
def _attach_assignee_details(lead: Lead, db: Session) -> LeadResponse:
    """Helper for single lead endpoints (get, create, update)"""
    response = LeadResponse.model_validate(lead)
    
    if lead.assigned_to:
        assignee = db.query(User).filter(User.id == lead.assigned_to).first()
        if assignee:
            response.assigned_to_name = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
            response.assigned_to_phone = getattr(assignee, "phone", None)
            
    if lead.company_id:
        company = db.query(Company).filter(Company.id == lead.company_id).first()
        if company:
            response.company_name = company.name

    if lead.contact_id:
        contact = db.query(Contact).filter(Contact.id == lead.contact_id).first()
        if contact:
            full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
            response.contact_name = full_name or None

    return response


# ════════════════════════════════════════════════════════════
# ⭐ HELPER — Auto-create Loan when Lead becomes "Won"
# ════════════════════════════════════════════════════════════
def _trigger_loan_from_won_lead(db: Session, lead: Lead, user: User) -> Optional[LoanApplication]:
    """
    Jab lead 'won' ho jaye, toh automatically Loan Application create karo.
    Idempotent: agar already exists toh skip karo.
    """
    if not lead_is_won(lead):
        return None
    
    # Check if loan already exists
    existing = db.query(LoanApplication).filter(
        LoanApplication.lead_id == lead.id,
        LoanApplication.tenant_id == lead.tenant_id,
    ).first()
    
    if existing:
        return existing
    
    try:
        new_loan = create_draft_from_lead(db, lead, user.id)
        logger.info(f"✅ Auto-created Loan {new_loan.application_number} from Won Lead {lead.id}")
        
        # ⭐ Optional: Notification
        try:
            NotificationService(db).notify_lead_assigned(
                user_id=user.id,
                tenant_id=lead.tenant_id,
                lead_id=lead.id,
                lead_name=f"Loan {new_loan.application_number} created for {lead.name}",
            )
        except Exception:
            pass  # Notification fail ho toh loan creation rok na sake
        
        return new_loan
    except Exception as e:
        logger.exception(f"❌ Failed to create loan from won lead {lead.id}: {e}")
        return None


# ════════════════════════════════════════════════════════════
# LIST (UPDATED: Pagination + Priority + Date Filters)
# ════════════════════════════════════════════════════════════
@router.get("")
def list_leads(
    status_filter: Optional[str] = Query(None, alias="status"),
    source: Optional[str] = None,
    priority: Optional[str] = None,
    search: Optional[str] = None,
    from_date: Optional[str] = Query(None),
    to_date: Optional[str] = Query(None),
    page: int = Query(1, ge=1, description="Page number"),
    size: int = Query(20, ge=1, le=100, description="Items per page"),
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    query = db.query(Lead)
    query = scope_leads(query, user, db)

    if status_filter:
        query = query.filter(Lead.status == status_filter)
    if source:
        query = query.filter(Lead.source == source)
    if priority:
        query = query.filter(Lead.priority == priority)
    if search:
        query = query.filter(
            (Lead.name.ilike(f"%{search}%")) |
            (Lead.email.ilike(f"%{search}%")) |
            (Lead.phone.ilike(f"%{search}%"))
        )

    if from_date:
        try:
            from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            query = query.filter(Lead.created_at >= from_dt)
        except ValueError:
            raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

    if to_date:
        try:
            to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
            query = query.filter(Lead.created_at <= to_dt)
        except ValueError:
            raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

    total_items = query.count()
    offset = (page - 1) * size
    leads = query.order_by(desc(Lead.created_at)).offset(offset).limit(size).all()

    # ⭐ FETCH ALL ASSIGNED USERS AT ONCE
    assignee_ids = list(set([l.assigned_to for l in leads if l.assigned_to]))
    users_map = {}
    if assignee_ids:
        users = db.query(User).filter(User.id.in_(assignee_ids)).all()
        users_map = {u.id: u for u in users}

    response_list = []
    for lead in leads:
        lead_dict = lead.__dict__.copy()
        
        if lead.assigned_to and lead.assigned_to in users_map:
            assignee = users_map[lead.assigned_to]
            lead_dict["assigned_to_name"] = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
            lead_dict["assigned_to_phone"] = getattr(assignee, "phone", None)
            
        response_list.append(LeadResponse(**lead_dict))

    total_pages = math.ceil(total_items / size) if size > 0 else 0

    return {
        "items": response_list,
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
# STATS
# ════════════════════════════════════════════════════════════
@router.get("/stats")
def lead_stats(
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    query = db.query(Lead)
    query = scope_leads(query, user, db)

    return {
        "total": query.count(),
        "new": query.filter(Lead.status == "new").count(),
        "attempt_to_call": query.filter(Lead.status == "attempt_to_call").count(), 
        "call_again": query.filter(Lead.status == "call_again").count(), 
        "contacted": query.filter(Lead.status == "contacted").count(),
        "qualified": query.filter(Lead.status == "qualified").count(),
        "proposal_sent": query.filter(Lead.status == "proposal_sent").count(), 
        "negotiation": query.filter(Lead.status == "negotiation").count(),
        "won": query.filter(Lead.status == "won").count(),
        "lost": query.filter(Lead.status == "lost").count(),
    }


# ════════════════════════════════════════════════════════════
# EXPORT — with date filter
# ════════════════════════════════════════════════════════════
@router.get("/export")
def export_leads(
    format: str = "csv",
    status: Optional[str] = None,
    source: Optional[str] = None,
    priority: Optional[str] = None,
    assigned_to: Optional[int] = None,
    from_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD"),
    to_date: Optional[str] = Query(None, description="End date YYYY-MM-DD"),
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    if format not in ("csv", "json"):
        raise HTTPException(400, "format must be 'csv' or 'json'")

    query = db.query(Lead)
    query = scope_leads(query, user, db)

    if status:
        query = query.filter(Lead.status == status)
    if source:
        query = query.filter(Lead.source == source)
    if priority:
        query = query.filter(Lead.priority == priority)
    if assigned_to:
        query = query.filter(Lead.assigned_to == assigned_to)

    if from_date:
        try:
            from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            query = query.filter(Lead.created_at >= from_dt)
        except ValueError:
            raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

    if to_date:
        try:
            to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
                hour=23, minute=59, second=59, microsecond=999999
            )
            query = query.filter(Lead.created_at <= to_dt)
        except ValueError:
            raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

    if from_date and to_date and from_date > to_date:
        raise HTTPException(400, "from_date cannot be after to_date")

    leads = query.order_by(desc(Lead.created_at)).all()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    date_suffix = ""
    if from_date and to_date:
        date_suffix = f"_{from_date}_to_{to_date}"
    elif from_date:
        date_suffix = f"_from_{from_date}"
    elif to_date:
        date_suffix = f"_until_{to_date}"

    if format == "csv":
        output = io.StringIO()
        writer = csv.writer(output)
        export_columns = [
            "id", "name", "email", "phone", "company_name", "designation",
            "website", "industry", "country", "city", "message",
            "contact_person", "source", "status", "priority", "industry_group",
            "estimated_value", "expected_close_date", "company_id", "contact_id",
            "assigned_to", "score", "custom_fields", "created_at", "updated_at",
        ]
        writer.writerow(export_columns)
        for lead in leads:
            writer.writerow([
                lead.id,
                lead.name or "",
                lead.email or "",
                lead.phone or "",
                lead.company_name or "",
                lead.designation or "",
                lead.website or "",
                lead.industry or "",
                lead.country or "",
                lead.city or "",
                lead.message or "",
                lead.contact_person or "",
                lead.source or "",
                lead.status or "",
                lead.priority or "",
                lead.industry_group or "",
                float(lead.estimated_value) if lead.estimated_value is not None else 0,
                lead.expected_close_date.isoformat() if lead.expected_close_date else "",
                lead.company_id or "",
                lead.contact_id or "",
                lead.assigned_to or "",
                lead.score if lead.score is not None else 0,
                json.dumps(lead.custom_fields or {}, ensure_ascii=False),
                lead.created_at.isoformat() if lead.created_at else "",
                lead.updated_at.isoformat() if lead.updated_at else "",
            ])
        output.seek(0)
        filename = f"leads_export{date_suffix}_{timestamp}.csv"
        return StreamingResponse(
            iter([output.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    data = [
        {
            "id": lead.id,
            "name": lead.name,
            "email": lead.email,
            "phone": lead.phone,
            "company_name": lead.company_name,
            "designation": lead.designation,
            "website": lead.website,
            "industry": lead.industry,
            "country": lead.country,
            "city": lead.city,
            "message": lead.message,
            "contact_person": lead.contact_person,
            "source": lead.source,
            "status": lead.status,
            "priority": lead.priority,
            "industry_group": lead.industry_group,
            "estimated_value": float(lead.estimated_value) if lead.estimated_value is not None else 0,
            "expected_close_date": lead.expected_close_date.isoformat() if lead.expected_close_date else None,
            "company_id": lead.company_id,
            "contact_id": lead.contact_id,
            "assigned_to": lead.assigned_to,
            "score": lead.score if lead.score is not None else 0,
            "custom_fields": lead.custom_fields or {},
            "created_at": lead.created_at.isoformat() if lead.created_at else None,
            "updated_at": lead.updated_at.isoformat() if lead.updated_at else None,
        }
        for lead in leads
    ]
    filename = f"leads_export{date_suffix}_{timestamp}.json"
    return StreamingResponse(
        iter([json.dumps(data, indent=2)]),
        media_type="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ════════════════════════════════════════════════════════════
# IMPORT — CSV / JSON / EXCEL WITH TENANT-SAFE VALIDATION
# ════════════════════════════════════════════════════════════
IMPORT_MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
IMPORT_COLUMNS = {
    "name", "email", "phone", "company", "company_name", "designation",
    "website", "industry", "country", "city", "message", "contact_person",
    "source", "status", "priority", "industry_group", "estimated_value",
    "expected_close_date", "company_id", "contact_id", "assigned_to",
    "score", "custom_fields",
}


def _normalize_import_value(value):
    """Normalize CSV/Excel values without turning valid zero/False into None."""
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value if value else None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _parse_import_date(value):
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if hasattr(value, "to_pydatetime"):
        value = value.to_pydatetime()
        if isinstance(value, datetime):
            return value.date()
    raw = str(value).strip()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError as exc:
        raise ValueError("expected_close_date must use YYYY-MM-DD") from exc


def _parse_import_integer(value, field_name):
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number != number.to_integral_value():
            raise ValueError
        return int(number)
    except Exception as exc:
        raise ValueError(f"{field_name} must be a whole number") from exc


def _parse_import_decimal(value):
    if value is None or value == "":
        return Decimal("0")
    try:
        number = Decimal(str(value).replace(",", "").strip())
        if not number.is_finite():
            raise ValueError
        return number
    except Exception as exc:
        raise ValueError("estimated_value must be a valid number") from exc


def _load_lead_import_rows(filename: str, content: bytes):
    extension = (filename or "").lower().rsplit(".", 1)[-1]

    if extension == "csv":
        try:
            decoded = content.decode("utf-8-sig")
            reader = csv.DictReader(StringIO(decoded))
            if not reader.fieldnames:
                raise HTTPException(400, "CSV file must contain a header row")
            rows = []
            for raw_row in reader:
                if not raw_row or not any(_normalize_import_value(v) is not None for v in raw_row.values()):
                    continue
                normalized = {}
                for key, value in raw_row.items():
                    if key is None:
                        continue
                    normalized[str(key).strip().lower()] = _normalize_import_value(value)
                rows.append(normalized)
            return rows
        except UnicodeDecodeError as exc:
            raise HTTPException(400, "CSV file must be UTF-8 encoded") from exc
        except csv.Error as exc:
            raise HTTPException(400, f"Invalid CSV file: {exc}") from exc

    if extension == "json":
        try:
            payload = json.loads(content.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HTTPException(400, "Invalid JSON file. Upload a valid JSON export or a JSON array of leads.") from exc
        if isinstance(payload, dict):
            payload = payload.get("leads")
        if not isinstance(payload, list):
            raise HTTPException(400, "JSON import must be an array of lead objects or an object containing a 'leads' array")
        if any(not isinstance(row, dict) for row in payload):
            raise HTTPException(400, "Every item in the JSON import must be an object")
        return [
            {str(key).strip().lower(): _normalize_import_value(value) for key, value in row.items()}
            for row in payload
        ]

    if extension in ("xls", "xlsx"):
        try:
            dataframe = pd.read_excel(io.BytesIO(content))
            dataframe = dataframe.where(pd.notnull(dataframe), None)
            rows = dataframe.to_dict(orient="records")
            return [
                {str(key).strip().lower(): _normalize_import_value(value) for key, value in row.items()}
                for row in rows
            ]
        except Exception as exc:
            raise HTTPException(400, f"Invalid Excel file: {exc}") from exc

    raise HTTPException(400, "Unsupported file type. Upload CSV, JSON, XLS or XLSX")


@router.get("/import/sample")
def download_lead_import_sample(
    user: User = Depends(require_feature_permission("leads", "create")),
):
    """Download a CSV template containing the supported import columns."""
    output = io.StringIO()
    writer = csv.writer(output)
    columns = [
        "name", "email", "phone", "company_name", "designation", "website",
        "industry", "country", "city", "message", "contact_person", "source",
        "status", "priority", "industry_group", "estimated_value",
        "expected_close_date", "company_id", "contact_id", "assigned_to",
        "score", "custom_fields",
    ]
    writer.writerow(columns)
    writer.writerow([
        "Alex Morgan", "alex.morgan@example.com", "9876543210",
        "Example Technologies", "Operations Manager", "https://example.com",
        "Technology", "India", "Noida", "Interested in a product demo",
        "Alex Morgan", "website", "new", "medium", "Technology", "50000.00",
        "2026-12-31", "", "", "", "75", "{}",
    ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=leads_import_sample.csv"},
    )


@router.post("/import", response_model=LeadImportResult)
async def import_leads(
    file: UploadFile = File(...),
    current_user: User = Depends(require_feature_permission("leads", "create")),
    db: Session = Depends(get_db),
):
    tenant_id = current_user.tenant_id
    if not tenant_id:
        raise HTTPException(400, "User has no tenant")

    content = await file.read(IMPORT_MAX_FILE_SIZE + 1)
    if not content:
        raise HTTPException(400, "The uploaded file is empty")
    if len(content) > IMPORT_MAX_FILE_SIZE:
        raise HTTPException(413, "Import file is too large. Maximum allowed size is 10 MB")

    reader = _load_lead_import_rows(file.filename or "", content)
    if not reader:
        raise HTTPException(400, "The uploaded file contains no lead rows")

    total_rows = len(reader)
    imported = 0
    failed = 0
    errors: List[str] = []
    created_leads: List[Lead] = []
    seen_emails = set()

    for idx, row in enumerate(reader, start=2):
        try:
            cleaned = {
                str(key).strip().lower(): _normalize_import_value(value)
                for key, value in row.items()
                if key is not None
            }
            cleaned = {key: value for key, value in cleaned.items() if key in IMPORT_COLUMNS}

            # Accept the frontend's `company` field while storing the model's company_name.
            if cleaned.get("company_name") is None and cleaned.get("company") is not None:
                cleaned["company_name"] = cleaned["company"]
            cleaned.pop("company", None)

            # These fields are returned for display only and are not writable lead columns.
            email_value = cleaned.get("email")

            if cleaned.get("custom_fields") is not None:
                custom_fields = cleaned["custom_fields"]
                if isinstance(custom_fields, str):
                    try:
                        custom_fields = json.loads(custom_fields)
                    except json.JSONDecodeError as exc:
                        raise ValueError("custom_fields must contain valid JSON") from exc
                if not isinstance(custom_fields, dict):
                    raise ValueError("custom_fields must be a JSON object")
                cleaned["custom_fields"] = custom_fields

            cleaned["expected_close_date"] = _parse_import_date(cleaned.get("expected_close_date"))
            cleaned["estimated_value"] = _parse_import_decimal(cleaned.get("estimated_value"))
            for field_name in ("assigned_to", "company_id", "contact_id", "score"):
                cleaned[field_name] = _parse_import_integer(cleaned.get(field_name), field_name)

            status_value = cleaned.get("status")
            if status_value is None:
                status_value = "new"
            status_value = str(status_value).strip()
            if not status_value or len(status_value) > 50:
                raise ValueError("status must contain between 1 and 50 characters")

            lead_in = LeadCreate(**{
                key: value for key, value in cleaned.items()
                if key in {
                    "name", "email", "phone", "company_name", "designation", "website",
                    "industry", "country", "city", "message", "source", "priority",
                    "estimated_value", "expected_close_date", "assigned_to", "company_id",
                    "contact_id", "industry_group", "custom_fields",
                }
            })

            email_key = str(lead_in.email).strip().lower() if lead_in.email else None
            if email_key and email_key in seen_emails:
                raise ValueError("duplicate email in this import file")
            if email_key:
                existing_email = db.query(Lead.id).filter(
                    Lead.tenant_id == tenant_id,
                    func.lower(Lead.email) == email_key,
                ).first()
                if existing_email:
                    raise ValueError("a lead with this email already exists in your company")

            assigned_to = lead_in.assigned_to
            if current_user.role == EXECUTIVE_ROLE:
                assigned_to = current_user.id
            elif assigned_to is not None:
                target = db.query(User).filter(
                    User.id == assigned_to,
                    User.tenant_id == tenant_id,
                ).first()
                if not target:
                    raise ValueError("assigned_to must reference a user in your tenant")
                if current_user.role == MANAGER_ROLE and not (
                    target.invited_by == current_user.id
                    or getattr(target, "manager_id", None) == current_user.id
                    or target.id == current_user.id
                ):
                    raise ValueError("You can only assign leads to your team")

            if lead_in.company_id is not None and not db.query(Company.id).filter(
                Company.id == lead_in.company_id,
                Company.tenant_id == tenant_id,
            ).first():
                raise ValueError("company_id must reference a company in your tenant")

            if lead_in.contact_id is not None and not db.query(Contact.id).filter(
                Contact.id == lead_in.contact_id,
                Contact.tenant_id == tenant_id,
            ).first():
                raise ValueError("contact_id must reference a contact in your tenant")

            lead = Lead(
                tenant_id=tenant_id,
                name=lead_in.name,
                email=str(lead_in.email) if lead_in.email else None,
                phone=lead_in.phone,
                company_name=lead_in.company_name,
                designation=lead_in.designation,
                website=lead_in.website,
                industry=lead_in.industry,
                country=lead_in.country,
                city=lead_in.city,
                message=lead_in.message,
                contact_person=cleaned.get("contact_person"),
                source=lead_in.source or "manual",
                status=status_value,
                priority=lead_in.priority or "medium",
                industry_group=lead_in.industry_group,
                estimated_value=lead_in.estimated_value or Decimal("0"),
                expected_close_date=lead_in.expected_close_date,
                company_id=lead_in.company_id,
                contact_id=lead_in.contact_id,
                assigned_to=assigned_to,
                score=cleaned.get("score") if cleaned.get("score") is not None else 0,
                custom_fields=lead_in.custom_fields or {},
            )

            nested = db.begin_nested()
            try:
                db.add(lead)
                db.flush()
                nested.commit()
            except IntegrityError as exc:
                nested.rollback()
                raise ValueError("could not save this lead; check duplicate email and linked record IDs") from exc
            except Exception:
                nested.rollback()
                raise

            imported += 1
            created_leads.append(lead)
            if email_key:
                seen_emails.add(email_key)

        except Exception as exc:
            failed += 1
            message = str(exc).strip() or "invalid row"
            errors.append(f"Row {idx}: {message}")

    # Preserve the existing tenant auto-assignment behavior for unassigned imported leads.
    unassigned = [lead for lead in created_leads if not lead.assigned_to]
    if unassigned:
        try:
            assigned_count = bulk_auto_assign_leads(db, unassigned)
            logger.info(
                "Bulk auto-assigned %s imported leads for tenant %s",
                assigned_count,
                tenant_id,
            )
        except Exception:
            logger.exception("Bulk auto-assignment failed for imported leads (tenant %s)", tenant_id)

    # Record one CRM event for the completed import batch.
    if imported > 0:
        record_crm_activity(
            db,
            user=current_user,
            module_name="leads",
            action_name="leads_imported",
            description=f"Imported {imported} lead(s) from a file.",
            metadata={
                "imported_count": imported,
                "failed_count": failed,
                "total_rows": total_rows,
                "file_type": (file.filename or "").rsplit(".", 1)[-1].lower(),
            },
        )

    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Lead import commit failed for tenant %s", tenant_id)
        return LeadImportResult(
            total_rows=total_rows,
            imported=0,
            failed=total_rows,
            errors=["Import could not be committed. No imported rows were saved."],
        )

    return LeadImportResult(
        total_rows=total_rows,
        imported=imported,
        failed=failed,
        errors=errors,
    )



def _sync_real_estate_profile_from_shared_lead(
    db: Session, lead: Lead, user: User, *, create_if_missing: bool = True
) -> Optional[ReClient]:
    """Keep the legacy Real Estate profile synchronized with the shared Lead.

    Real Estate-specific answers remain in Lead.custom_fields.real_estate.
    ReClient mirrors the fields used by existing property, deal, visit, and
    follow-up workflows; the ReClient row itself is never replaced.
    """
    custom_fields = dict(lead.custom_fields or {})
    real_estate_data = custom_fields.get("real_estate")
    industry_group = str(getattr(lead, "industry_group", "") or "").strip().lower()
    if not isinstance(real_estate_data, dict):
        if industry_group not in {"real_estate", "real estate", "realestate"}:
            return None
        real_estate_data = {}
    else:
        lead.industry_group = "real_estate"

    # A ReClient requires full_name. The shared CRM permits phone/email-only
    # leads, so defer profile creation until a name is available.
    full_name = (lead.name or "").strip()
    profile = (
        db.query(ReClient)
        .filter(
            ReClient.lead_id == lead.id,
            ReClient.tenant_id == lead.tenant_id,
        )
        .first()
    )

    # Attach an unlinked legacy profile only when the tenant-scoped email
    # matches exactly and the profile is not already linked elsewhere.
    email = (lead.email or "").strip().lower()
    if profile is None and email:
        profile = (
            db.query(ReClient)
            .filter(
                ReClient.tenant_id == lead.tenant_id,
                func.lower(func.trim(ReClient.email)) == email,
                ReClient.lead_id.is_(None),
            )
            .first()
        )

    if profile is None and (not create_if_missing or not full_name):
        return None

    def _value(key: str):
        value = real_estate_data.get(key)
        return None if value == "" else value

    def _decimal(key: str):
        value = _value(key)
        if value is None:
            return None
        try:
            return Decimal(str(value))
        except (ValueError, TypeError, ArithmeticError):
            return None

    def _integer(key: str):
        value = _value(key)
        if value is None:
            return None
        try:
            # The UI supports a "5+" BHK option; retain the original answer
            # in custom_fields and mirror its numeric portion for legacy queries.
            return int(str(value).rstrip("+"))
        except (ValueError, TypeError):
            return None

    loan_value = _value("loan_required")
    if isinstance(loan_value, str):
        normalized_loan = loan_value.strip().lower()
        loan_required = True if normalized_loan == "yes" else False if normalized_loan == "no" else None
    else:
        loan_required = loan_value if isinstance(loan_value, bool) else None

    mirror_fields = {
        "intent": _value("intent"),
        "segment": _value("segment"),
        "preferred_city": _value("preferred_city"),
        "preferred_location": _value("preferred_location"),
        "bhk": _integer("bhk"),
        "budget_min": _decimal("budget_min"),
        "budget_max": _decimal("budget_max"),
        "size_min": _decimal("size_min"),
        "possession_pref": _value("possession_pref"),
        "purpose": _value("purpose"),
        "timeline_days": _integer("timeline_days"),
        "loan_required": loan_required,
        "down_payment": _decimal("down_payment"),
        "requirement": _value("requirement"),
    }

    if profile is None:
        profile = ReClient(
            tenant_id=lead.tenant_id,
            owner_id=user.id,
            full_name=full_name,
            source=lead.source or "real_estate",
            status="New",
            temperature="Cold",
        )
        db.add(profile)

    if full_name:
        profile.full_name = full_name
    profile.email = email or None
    profile.phone = lead.phone or profile.phone
    profile.source = lead.source or profile.source or "real_estate"
    profile.agent_id = lead.assigned_to or profile.agent_id
    profile.lead_id = lead.id

    source_field_by_target = {
        "intent": "intent",
        "segment": "segment",
        "preferred_city": "preferred_city",
        "preferred_location": "preferred_location",
        "bhk": "bhk",
        "budget_min": "budget_min",
        "budget_max": "budget_max",
        "size_min": "size_min",
        "possession_pref": "possession_pref",
        "purpose": "purpose",
        "timeline_days": "timeline_days",
        "loan_required": "loan_required",
        "down_payment": "down_payment",
        "requirement": "requirement",
    }
    for field, value in mirror_fields.items():
        source_field = source_field_by_target[field]
        if source_field in real_estate_data:
            setattr(profile, field, value)

    # Preserve industry-only fields that do not have dedicated ReClient
    # columns (for example occupant_type and pets), plus any existing data.
    profile_custom_fields = dict(profile.custom_fields or {})
    profile_custom_fields.update(real_estate_data)
    profile.custom_fields = profile_custom_fields

    timeline = mirror_fields["timeline_days"] or 0
    budget_max = mirror_fields["budget_max"]
    if timeline and timeline <= 30 and budget_max:
        profile.temperature = "Hot"
    elif timeline and timeline <= 90:
        profile.temperature = "Warm"
    elif not profile.temperature:
        profile.temperature = "Cold"

    db.flush()
    return profile

# ════════════════════════════════════════════════════════════
# CREATE (Manual) — AUTO-ASSIGN ENABLED (UPDATED)
# ════════════════════════════════════════════════════════════
@router.post("", response_model=LeadResponse, status_code=201)
def create_lead(
    payload: LeadCreate,
    request: Request,
    user: User = Depends(require_feature_permission("leads", "create")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    _ensure_tenant_email_available(db, user.tenant_id, payload.email)

    if user.role == EXECUTIVE_ROLE:
        assigned_to = user.id
    elif payload.assigned_to:
        if user.role == MANAGER_ROLE:
            target = db.query(User).filter(User.id == payload.assigned_to).first()
            if not target:
                raise HTTPException(404, "Assignee not found")
            if not (
                target.invited_by == user.id
                or getattr(target, "manager_id", None) == user.id
                or target.id == user.id
            ):
                raise HTTPException(403, "You can only assign leads to your team")
        assigned_to = payload.assigned_to
    else:
        assigned_to = None

    lead = Lead(
        tenant_id=user.tenant_id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        company_name=payload.company_name if hasattr(payload, 'company_name') else payload.company,
        message=payload.message,
        source=payload.source or "manual",
        status="new",
        priority=payload.priority or "medium",
        estimated_value=payload.estimated_value or 0,
        assigned_to=assigned_to,
        industry_group=payload.industry_group,
        custom_fields=payload.custom_fields or {},
    )
    db.add(lead)
    db.flush()

    if not lead.assigned_to:
        auto_assign_lead(db, lead)
        db.flush()

    # Persist the lead's creation and initial assignment in the tracker.
    record_lead_created(
        db,
        lead=lead,
        actor_user_id=user.id,
        assigned_by_user_id=user.id,
    )

    record_crm_activity(
        db,
        user=user,
        module_name="leads",
        action_name="lead_created",
        description=f"Created lead #{lead.id}.",
        event_reference=f"lead:{lead.id}:created",
        metadata={"lead_id": lead.id, "source": lead.source},
    )

    _sync_real_estate_profile_from_shared_lead(db, lead, user)

    AuditService(db).log_created_obj(
        entity_obj=lead, tenant_id=user.tenant_id, user=user, request=request,
    )

    if lead.assigned_to and lead.assigned_to != user.id:
        try:
            NotificationService(db).notify_lead_assigned(
                user_id=lead.assigned_to,
                tenant_id=user.tenant_id,
                lead_id=lead.id,
                lead_name=lead.name or lead.email or f"Lead #{lead.id}",
            )
        except Exception as e:
            logger.exception("Notification failed: %s", e)

    db.commit()
    db.refresh(lead)
    
    return _attach_assignee_details(lead, db)


# ════════════════════════════════════════════════════════════
# ⭐ 360° VIEW — MUST come BEFORE /{lead_id} route
# ════════════════════════════════════════════════════════════
@router.get("/{lead_id:int}/360")
def get_lead_360(
    lead_id: int,
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    """
    Aggregated 360° view of a lead:
    profile, company, contact, schedules, tasks, proposals, timeline, stats.
    """
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    ensure_can_view_lead(user, lead, db)

    now = datetime.now(timezone.utc)
    cf = lead.custom_fields or {}

    profile = {
        "id": lead.id,
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "designation": getattr(lead, "designation", None) or cf.get("designation"),
        "company_name": getattr(lead, "company_name", None),
        "industry": cf.get("industry") or getattr(lead, "industry", None),
        "city": cf.get("city") or getattr(lead, "city", None),
        "country": cf.get("country") or getattr(lead, "country", None),
        "source": getattr(lead, "source", None),
        "status": getattr(lead, "status", None),
        "priority": getattr(lead, "priority", None),
        "score": getattr(lead, "score", 0),
        "estimated_value": float(getattr(lead, "estimated_value", 0) or 0),
        "assigned_to": getattr(lead, "assigned_to", None),
        "assigned_to_name": None,
        "assigned_to_phone": None,
        "message": getattr(lead, "message", None),
        "created_at": getattr(lead, "created_at", None),
        "updated_at": getattr(lead, "updated_at", None),
        "contact_id": getattr(lead, "contact_id", None),
        "company_id": getattr(lead, "company_id", None),
    }

    if profile["assigned_to"]:
        assignee = db.query(User).filter(User.id == profile["assigned_to"]).first()
        if assignee:
            profile["assigned_to_name"] = (
                getattr(assignee, "full_name", None) or assignee.email
            )
            profile["assigned_to_phone"] = getattr(assignee, "phone", None)

    company = None
    if profile["company_id"]:
        c = db.query(Company).filter(Company.id == profile["company_id"]).first()
        if c:
            company = {
                "id": c.id,
                "name": c.name,
                "industry": getattr(c, "industry", None),
                "location": getattr(c, "location", None),
                "website": getattr(c, "website", None),
            }

    contact = None
    if profile["contact_id"]:
        ct = db.query(Contact).filter(Contact.id == profile["contact_id"]).first()
        if ct:
            contact = {
                "id": ct.id,
                "first_name": getattr(ct, "first_name", None),
                "last_name": getattr(ct, "last_name", None),
                "email": getattr(ct, "email", None),
                "phone": getattr(ct, "phone", None),
                "designation": getattr(ct, "designation", None),
            }

    all_schedules_raw = (
        db.query(LeadSchedule)
        .filter(LeadSchedule.lead_id == lead.id)
        .order_by(LeadSchedule.scheduled_at.desc())
        .all()
    )

    all_schedules = []
    for s in all_schedules_raw:
        try:
            all_schedules.append({
                "id": s.id,
                "activity_type": s.activity_type,
                "display_type": getattr(s, "display_type", None) or s.activity_type,
                "title": s.title,
                "notes": s.notes,
                "status": _status_str(s.status),
                "priority": _status_str(getattr(s, "priority", "medium")),
                "scheduled_at": s.scheduled_at,
                "duration_minutes": s.duration_minutes,
                "reminder_minutes_before": getattr(s, "reminder_minutes_before", 5),
                "attachment_url": getattr(s, "attachment_url", None),
                "attachment_name": getattr(s, "attachment_name", None),
                "completed_at": getattr(s, "completed_at", None),
            })
        except Exception as e:
            logger.warning(f"Skipping schedule {getattr(s, 'id', '?')}: {e}")

    upcoming_schedules = [
        s for s in all_schedules
        if _aware_utc(s["scheduled_at"]) is not None
        and _aware_utc(s["scheduled_at"]) >= now
        and s["status"] == "pending"
    ][::-1]

    past_schedules = [
        s for s in all_schedules
        if not (
            _aware_utc(s["scheduled_at"]) is not None
            and _aware_utc(s["scheduled_at"]) >= now
            and s["status"] == "pending"
        )
    ]

    tasks = []
    if FollowupTask is not None:
        try:
            ftasks = (
                db.query(FollowupTask)
                .filter(FollowupTask.lead_id == lead.id)
                .order_by(desc(FollowupTask.created_at))
                .limit(20)
                .all()
            )
            tasks = [
                {
                    "id": t.id,
                    "title": getattr(t, "title", None) or getattr(t, "subject", None) or "Task",
                    "status": _status_str(getattr(t, "status", None)),
                    "due_at": getattr(t, "due_at", None) or getattr(t, "due_date", None),
                    "created_at": getattr(t, "created_at", None),
                }
                for t in ftasks
            ]
        except Exception as e:
            logger.warning(f"FollowupTask fetch failed: {e}")
            tasks = []

    proposals = []
    if Proposal is not None:
        try:
            props = (
                db.query(Proposal)
                .filter(Proposal.lead_id == lead.id)
                .order_by(desc(Proposal.created_at))
                .limit(20)
                .all()
            )
            proposals = [
                {
                    "id": p.id,
                    "title": getattr(p, "title", None) or "Proposal",
                    "status": _status_str(getattr(p, "status", None)),
                    "amount": float(getattr(p, "amount", 0) or 0),
                    "created_at": p.created_at,
                }
                for p in props
            ]
        except Exception as e:
            logger.warning(f"Proposal fetch failed: {e}")
            proposals = []

    timeline = []

    if profile["created_at"]:
        timeline.append({
            "type": "created",
            "at": profile["created_at"],
            "title": "Lead created",
            "description": f"Source: {profile['source'] or 'manual'}",
        })

    if profile["updated_at"] and profile["created_at"]:
        if _aware_utc(profile["updated_at"]) != _aware_utc(profile["created_at"]):
            timeline.append({
                "type": "updated",
                "at": profile["updated_at"],
                "title": "Lead updated",
                "description": None,
            })

    for s in all_schedules:
        timeline.append({
            "type": "schedule",
            "subtype": s["activity_type"],
            "at": s["scheduled_at"],
            "title": s["title"],
            "description": s["notes"],
            "status": s["status"],
            "schedule_id": s["id"],
        })
        if s.get("completed_at"):
            timeline.append({
                "type": "schedule_completed",
                "at": s["completed_at"],
                "title": f"Completed: {s['title']}",
                "description": None,
            })

    for t in tasks:
        timeline.append({
            "type": "task",
            "at": t.get("created_at"),
            "title": t.get("title") or "Follow-up task",
            "description": f"Status: {t.get('status')}",
        })

    for p in proposals:
        timeline.append({
            "type": "proposal",
            "at": p.get("created_at"),
            "title": p.get("title") or "Proposal",
            "description": f"Status: {p.get('status')} · ₹{p.get('amount', 0):,.0f}",
        })

    for t in timeline:
        t["at"] = _aware_utc(t.get("at"))

    timeline = sorted(
        [t for t in timeline if t.get("at")],
        key=lambda x: x["at"],
        reverse=True,
    )[:50]

    total_schedules = len(all_schedules)
    completed = sum(1 for s in all_schedules if s["status"] == "completed")
    pending = sum(1 for s in all_schedules if s["status"] == "pending")
    overdue = sum(
        1 for s in all_schedules
        if s["status"] == "pending"
        and _aware_utc(s["scheduled_at"]) is not None
        and _aware_utc(s["scheduled_at"]) < now
    )

    next_schedule = None
    if upcoming_schedules:
        ns = upcoming_schedules[0]
        next_schedule = {
            "id": ns["id"],
            "title": ns["title"],
            "activity_type": ns["activity_type"],
            "scheduled_at": ns["scheduled_at"],
        }

    stats = {
        "total_schedules": total_schedules,
        "completed_schedules": completed,
        "pending_schedules": pending,
        "overdue_schedules": overdue,
        "total_proposals": len(proposals),
        "total_tasks": len(tasks),
        "estimated_value": profile["estimated_value"],
        "next_schedule": next_schedule,
    }

    return {
        "profile": profile,
        "company": company,
        "contact": contact,
        "schedules": {
            "upcoming": upcoming_schedules,
            "past": past_schedules,
        },
        "tasks": tasks,
        "proposals": proposals,
        "timeline": timeline,
        "stats": stats,
    }


# ════════════════════════════════════════════════════════════
# LEAD TRACKER — PERSISTENT ACTIVITY + ASSIGNMENT HISTORY
# Must be registered before the generic /{lead_id} route.
# ════════════════════════════════════════════════════════════
@router.get("/{lead_id:int}/tracker")
def get_lead_tracker(
    lead_id: int,
    limit: int = Query(200, ge=1, le=500),
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    """Return the persistent activity timeline and assignment-specific timers."""
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    ensure_can_view_lead(user, lead, db)

    assignments = (
        db.query(LeadAssignmentHistory)
        .filter(
            LeadAssignmentHistory.tenant_id == lead.tenant_id,
            LeadAssignmentHistory.lead_id == lead.id,
        )
        .order_by(
            LeadAssignmentHistory.started_at.asc(),
            LeadAssignmentHistory.id.asc(),
        )
        .all()
    )

    activities = (
        db.query(LeadActivity)
        .filter(
            LeadActivity.tenant_id == lead.tenant_id,
            LeadActivity.lead_id == lead.id,
        )
        .order_by(LeadActivity.occurred_at.desc(), LeadActivity.id.desc())
        .limit(limit + 1)
        .all()
    )
    has_more_activities = len(activities) > limit
    activities = activities[:limit]

    referenced_user_ids = set()
    for assignment in assignments:
        referenced_user_ids.update(
            value for value in (
                assignment.assigned_to_user_id,
                assignment.assigned_by_user_id,
                assignment.previous_assigned_to_user_id,
            ) if value is not None
        )
    for activity in activities:
        if activity.actor_user_id is not None:
            referenced_user_ids.add(activity.actor_user_id)

    users_by_id = {}
    if referenced_user_ids:
        found_users = db.query(User).filter(
            User.id.in_(referenced_user_ids)
        ).all()
        users_by_id = {item.id: item for item in found_users}

    def user_label(user_id):
        found = users_by_id.get(user_id) if user_id is not None else None
        if not found:
            return None
        return (
            getattr(found, "full_name", None)
            or getattr(found, "email", None)
            or f"User #{user_id}"
        )

    assignment_history = []
    now = datetime.now(timezone.utc)
    for assignment in assignments:
        first_response_duration = assignment.first_response_duration_seconds
        if first_response_duration is None and assignment.first_response_at:
            started = _aware_utc(assignment.started_at)
            responded = _aware_utc(assignment.first_response_at)
            if started and responded:
                first_response_duration = max(
                    0, int((responded - started).total_seconds())
                )

        current_elapsed = None
        if assignment.first_response_at is None and assignment.ended_at is None:
            started = _aware_utc(assignment.started_at)
            if started:
                current_elapsed = max(0, int((now - started).total_seconds()))

        assignment_history.append({
            "id": assignment.id,
            "assignment_type": assignment.assignment_type,
            "assigned_to_user_id": assignment.assigned_to_user_id,
            "assigned_to_name": user_label(assignment.assigned_to_user_id),
            "assigned_by_user_id": assignment.assigned_by_user_id,
            "assigned_by_name": user_label(assignment.assigned_by_user_id),
            "previous_assigned_to_user_id": assignment.previous_assigned_to_user_id,
            "previous_assigned_to_name": user_label(
                assignment.previous_assigned_to_user_id
            ),
            "started_at": assignment.started_at,
            "ended_at": assignment.ended_at,
            "first_response_at": assignment.first_response_at,
            "first_response_duration_seconds": first_response_duration,
            "current_response_elapsed_seconds": current_elapsed,
            "response_sla_seconds": assignment.response_sla_seconds,
            "response_due_at": assignment.response_due_at,
            "response_sla_breached_at": assignment.response_sla_breached_at,
            "first_response_event_id": assignment.first_response_event_id,
            "first_response_communication_id": assignment.first_response_communication_id,
            "response_status": (
                "responded" if assignment.first_response_at
                else "awaiting_response" if assignment.ended_at is None
                else "reassigned_without_response"
            ),
        })

    timeline = [{
        "id": activity.id,
        "event_type": activity.event_type,
        "title": activity.title,
        "description": activity.description,
        "actor_user_id": activity.actor_user_id,
        "actor_name": user_label(activity.actor_user_id),
        "assignment_history_id": activity.assignment_history_id,
        "source_type": activity.source_type,
        "source_id": activity.source_id,
        "details": activity.details,
        "occurred_at": activity.occurred_at,
        "created_at": activity.created_at,
    } for activity in activities]

    # For leads created before the tracker was introduced, expose the known
    # lead creation timestamp without inventing historical assignment events.
    has_creation_event = db.query(LeadActivity.id).filter(
        LeadActivity.tenant_id == lead.tenant_id,
        LeadActivity.lead_id == lead.id,
        LeadActivity.event_type == "created",
    ).first() is not None
    if not has_creation_event and lead.created_at:
        timeline.append({
            "id": None,
            "event_type": "created",
            "title": "Lead created",
            "description": "Creation timestamp from the lead record; historical tracker events were not enabled at that time.",
            "actor_user_id": None,
            "actor_name": None,
            "assignment_history_id": None,
            "source_type": "lead",
            "source_id": lead.id,
            "details": {"source": lead.source, "historical_fallback": True},
            "occurred_at": lead.created_at,
            "created_at": lead.created_at,
        })

    timeline.sort(
        key=lambda item: (
            _aware_utc(item["occurred_at"])
            or datetime.min.replace(tzinfo=timezone.utc),
            item["id"] or 0,
        )
    )

    return {
        "lead_id": lead.id,
        "lead_name": lead.name,
        "created_at": lead.created_at,
        "current_assigned_to": lead.assigned_to,
        "current_assigned_to_name": user_label(lead.assigned_to),
        "assignment_history": assignment_history,
        "timeline": timeline,
        "meta": {
            "activity_count": len(activities),
            "assignment_count": len(assignments),
            "limit": limit,
            "has_more_activities": has_more_activities,
        },
    }


# ════════════════════════════════════════════════════════════
# LEAD STATUS LABELS — TENANT-SPECIFIC CUSTOM NAMES
# ════════════════════════════════════════════════════════════

DEFAULT_LEAD_STATUS_LABELS = {
    "new": "New",
    "attempt_to_call": "Attempt to Call",
    "call_again": "Call Again",
    "contacted": "Contacted",
    "qualified": "Qualified",
    "proposal_sent": "Proposal Sent",
    "won": "Won",
    "lost": "Lost",
}


@router.get("/status-labels")
def get_lead_status_labels(
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(status_code=400, detail="Tenant not found for this user")

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    settings = dict(tenant.settings or {})
    saved_labels = settings.get("lead_status_labels") or {}

    labels = {
        key: saved_labels.get(key, default)
        for key, default in DEFAULT_LEAD_STATUS_LABELS.items()
    }

    return {"labels": labels}


@router.put("/status-labels")
def update_lead_status_label(
    payload: Dict[str, Any],
    user: User = Depends(require_feature_permission("leads", "edit")),
    db: Session = Depends(get_db),
):
    if not user.tenant_id:
        raise HTTPException(status_code=400, detail="Tenant not found for this user")

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()

    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    status_key = str(payload.get("status", "")).strip()
    new_label = str(payload.get("label", "")).strip()

    if status_key not in DEFAULT_LEAD_STATUS_LABELS:
        raise HTTPException(status_code=400, detail="Invalid lead status")

    if not new_label:
        raise HTTPException(status_code=400, detail="Status name cannot be empty")

    if len(new_label) > 40:
        raise HTTPException(status_code=400, detail="Status name cannot exceed 40 characters")

    settings = dict(tenant.settings or {})
    labels = dict(settings.get("lead_status_labels") or {})

    labels[status_key] = new_label
    settings["lead_status_labels"] = labels

    tenant.settings = settings

    db.commit()
    db.refresh(tenant)

    return {"labels": {
        key: labels.get(key, default)
        for key, default in DEFAULT_LEAD_STATUS_LABELS.items()
    }}


# ════════════════════════════════════════════════════════════
# GET SINGLE (UPDATED: Assignee Name & Phone)
# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════
# GET SINGLE (UPDATED: Assignee Name & Phone)
# ════════════════════════════════════════════════════════════
@router.get("/{lead_id:int}", response_model=LeadResponse)
def get_lead(
    lead_id: int,
    user: User = Depends(require_feature_permission("leads", "view")),
    db: Session = Depends(get_db),
):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    ensure_can_view_lead(user, lead, db)

    return _attach_assignee_details(lead, db)


# ════════════════════════════════════════════════════════════
# UPDATE (UPDATED: Auto-create Loan if Won)
# ════════════════════════════════════════════════════════════
@router.put("/{lead_id:int}", response_model=LeadResponse)
def update_lead(
    lead_id: int,
    payload: LeadUpdate,
    request: Request,
    user: User = Depends(require_feature_permission("leads", "edit")),
    db: Session = Depends(get_db),
):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    ensure_can_view_lead(user, lead, db)

    before = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
    old_assigned_to = lead.assigned_to
    old_status = lead.status

    update_data = payload.model_dump(exclude_unset=True)

    if "email" in update_data:
        _ensure_tenant_email_available(
            db, lead.tenant_id, update_data.get("email"), exclude_lead_id=lead.id
        )

    if user.role == EXECUTIVE_ROLE and "assigned_to" in update_data:
        if update_data["assigned_to"] not in (user.id, None):
            raise HTTPException(403, "Executives can only keep leads assigned to themselves")

    if user.role == MANAGER_ROLE and "assigned_to" in update_data:
        new_assignee = update_data["assigned_to"]
        if new_assignee is not None:
            target = db.query(User).filter(User.id == new_assignee).first()
            if not target:
                raise HTTPException(404, "Assignee not found")
            if not (
                target.invited_by == user.id
                or getattr(target, "manager_id", None) == user.id
                or target.id == user.id
            ):
                raise HTTPException(403, "You can only assign leads to your team")

    for key, value in update_data.items():
        setattr(lead, key, value)
    db.flush()

    # Keep each assignment's response timer independent and immutable.
    if lead.assigned_to != old_assigned_to:
        record_lead_assignment_change(
            db,
            lead=lead,
            previous_assigned_to_user_id=old_assigned_to,
            new_assigned_to_user_id=lead.assigned_to,
            actor_user_id=user.id,
        )

    if lead.status != old_status:
        record_lead_activity(
            db,
            lead=lead,
            event_type="status_changed",
            title="Lead status changed",
            actor_user_id=user.id,
            description=f"Lead status changed from {old_status or 'unknown'} to {lead.status or 'unknown'}.",
            details={"old_status": old_status, "new_status": lead.status},
        )

    _sync_real_estate_profile_from_shared_lead(db, lead, user)

    after = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
    svc = AuditService(db)
    changes = svc.diff(before, after, ignore_fields=["updated_at"])
    if changes:
        svc.log_updated_obj(
            entity_obj=lead, tenant_id=lead.tenant_id, user=user,
            changes=changes, request=request,
        )
        record_crm_activity(
            db,
            user=user,
            module_name="leads",
            action_name="lead_updated",
            description=f"Updated lead #{lead.id}.",
            metadata={"lead_id": lead.id, "changed_fields": sorted(changes.keys())},
        )

    new_assigned_to = lead.assigned_to
    if new_assigned_to and new_assigned_to != old_assigned_to:
        try:
            NotificationService(db).notify_lead_assigned(
                user_id=new_assigned_to,
                tenant_id=lead.tenant_id,
                lead_id=lead.id,
                lead_name=lead.name or lead.email or f"Lead #{lead.id}",
            )
        except Exception as e:
            logger.exception("Notification failed: %s", e)

    # ⭐ AUTO-CREATE LOAN IF LEAD IS WON
    _trigger_loan_from_won_lead(db, lead, user)

    db.commit()
    db.refresh(lead)
    
    return _attach_assignee_details(lead, db)


# ════════════════════════════════════════════════════════════
# PATCH STATUS — AUTO FOLLOW-UP + AUTO-CREATE LOAN
# ════════════════════════════════════════════════════════════
@router.patch("/{lead_id:int}/status", response_model=LeadResponse)
def update_lead_status(
    lead_id: int,
    payload: LeadStatusUpdate,
    request: Request,
    user: User = Depends(require_feature_permission("leads", "edit")),
    db: Session = Depends(get_db),
):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    ensure_can_view_lead(user, lead, db)

    old_status = lead.status
    new_status = payload.status

    if old_status == new_status:
        return _attach_assignee_details(lead, db)

    lead.status = new_status
    db.flush()

    AuditService(db).log_updated_obj(
        entity_obj=lead, tenant_id=lead.tenant_id, user=user,
        changes={"status": {"before": old_status, "after": new_status}},
        request=request,
    )

    record_crm_activity(
        db,
        user=user,
        module_name="leads",
        action_name="lead_status_changed",
        description=f"Changed lead #{lead.id} status from {old_status or 'unknown'} to {new_status}.",
        metadata={"lead_id": lead.id, "old_status": old_status, "new_status": new_status},
    )

    if new_status in ("attempt_to_call", "call_again"):
        from datetime import timedelta
        from app.models.lead_schedule import LeadSchedule, ScheduleStatus

        schedule = LeadSchedule(
            tenant_id=lead.tenant_id,
            lead_id=lead.id,
            user_id=lead.assigned_to or user.id,
            activity_type="call",
            activity_label="Follow-up Call",
            title=f"Call Again: {lead.name or lead.email or f'Lead #{lead.id}'}",
            notes=(
                f"Auto-created after status changed from '{old_status}' to '{new_status}'. "
                f"Please follow up with the lead."
            ),
            scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
            duration_minutes=15,
            reminder_minutes_before=10,
            priority="high" if new_status == "call_again" else "medium",
            status=ScheduleStatus.PENDING,
        )
        db.add(schedule)

        if lead.assigned_to:
            try:
                NotificationService(db).notify_lead_assigned(
                    user_id=lead.assigned_to,
                    tenant_id=lead.tenant_id,
                    lead_id=lead.id,
                    lead_name=lead.name or lead.email or f"Lead #{lead.id}",
                )
            except Exception as e:
                logger.exception("Notification failed: %s", e)

    # ⭐ AUTO-CREATE LOAN IF LEAD IS WON
    _trigger_loan_from_won_lead(db, lead, user)

    db.commit()
    db.refresh(lead)
    
    return _attach_assignee_details(lead, db)


# ════════════════════════════════════════════════════════════
# DELETE
# ════════════════════════════════════════════════════════════
@router.delete("/{lead_id:int}", status_code=204)
def delete_lead(
    lead_id: int,
    request: Request,
    user: User = Depends(require_feature_permission("leads", "delete")),
    db: Session = Depends(get_db),
):
    lead = db.query(Lead).filter(Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(404, "Lead not found")
    
    # Permission check
    ensure_can_view_lead(user, lead, db)

    try:
        # ⭐ 1. Delete Lead Schedules (Meetings/Calls)
        db.query(LeadSchedule).filter(LeadSchedule.lead_id == lead_id).delete(synchronize_session=False)

        # ⭐ 2. Delete Followup Tasks (Agar exist karte hain)
        if FollowupTask is not None:
            db.query(FollowupTask).filter(FollowupTask.lead_id == lead_id).delete(synchronize_session=False)

        # ⭐ 3. Delete Tickets (Agar linked hain)
        if Ticket is not None:
            # Agar Ticket model mein lead_id column hai
            if hasattr(Ticket, 'lead_id'):
                db.query(Ticket).filter(Ticket.lead_id == lead_id).delete(synchronize_session=False)

        # ⭐ 4. Delete Loan Applications (Agar linked hain)
        if LoanApplication is not None:
            db.query(LoanApplication).filter(LoanApplication.lead_id == lead_id).delete(synchronize_session=False)

        # Record deletion while the lead still exists, in the same transaction.
        record_crm_activity(
            db,
            user=user,
            module_name="leads",
            action_name="lead_deleted",
            description=f"Deleted lead #{lead.id}.",
            event_reference=f"lead:{lead.id}:deleted",
            metadata={
                "lead_id": lead.id,
                "lead_name": lead.name,
                "lead_status": lead.status,
            },
        )

        # ⭐ 5. Audit Log save karein
        AuditService(db).log_deleted_obj(
            entity_obj=lead, tenant_id=lead.tenant_id, user=user, request=request,
        )

        # ⭐ 6. Finally, Delete the Lead
        db.delete(lead)
        db.commit()

    except Exception as e:
        # Agar koi bhi step fail ho, toh saara data safe rahe (rollback)
        db.rollback()
        raise HTTPException(500, f"Failed to delete lead: {str(e)}")

    return None


# ════════════════════════════════════════════════════════════
# BULK RE-ASSIGN
# ════════════════════════════════════════════════════════════
@router.post("/reassign-all")
def reassign_all_leads(
    user: User = Depends(require_feature_permission("leads", "edit")),
    db: Session = Depends(get_db),
):
    if user.role not in (SA_CONST, ADMIN_ROLE, MANAGER_ROLE):
        raise HTTPException(403, "Only admins/managers can reassign")

    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")

    from app.services.lead_service import get_assignable_users

    users = get_assignable_users(db, user.tenant_id)
    if not users:
        raise HTTPException(400, "No assignable users found")

    leads = (
        db.query(Lead)
        .filter(
            Lead.tenant_id == user.tenant_id,
            Lead.status.in_(["new", "contacted", "qualified"]),
        )
        .order_by(Lead.created_at)
        .all()
    )

    if not leads:
        return {"total_leads": 0, "reassigned": 0, "users": len(users)}

    for lead in leads:
        lead.assigned_to = None
    db.flush()

    reassigned = bulk_auto_assign_leads(db, leads)

    db.commit()

    return {
        "total_leads": len(leads),
        "reassigned": reassigned,
        "users": len(users),
    }




# from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, File
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from typing import Optional, List, Dict, Any
# from fastapi.responses import StreamingResponse
# import csv
# import io
# import json
# import logging
# import pandas as pd
# import math
# from io import StringIO
# from datetime import datetime, timezone
# from decimal import Decimal
# from app.models.status_label import StatusLabel

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_feature_permission
# from app.core.constants import (
#     SUPER_ADMIN_ROLE as SA_CONST,
#     ADMIN_ROLE,
#     MANAGER_ROLE,
#     EXECUTIVE_ROLE,
# )
# from app.core.scoping import scope_leads, ensure_can_view_lead
# from app.services.audit_service import AuditService
# from app.services.notification_service import NotificationService
# from app.services.lead_service import auto_assign_lead, bulk_auto_assign_leads
# from app.models.user import User
# from app.models.lead import Lead
# from app.models.company import Company
# from app.models.contact import Contact
# from app.models.fintech import LoanApplication
# from app.services.fintech_workflow import lead_is_won, create_draft_from_lead
# from app.models.lead_schedule import LeadSchedule, ScheduleStatus
# from app.schemas.lead import (
#     LeadCreate,
#     LeadUpdate,
#     LeadResponse,
#     LeadStatusUpdate,
#     LeadImportResult,
# )

# # ── Optional models (present in most projects) ──
# try:
#     from app.models.proposal import Proposal
# except ImportError:
#     Proposal = None

# try:
#     from app.models.Followup import FollowupTask
# except ImportError:
#     FollowupTask = None

# try:
#     from app.models.task import Task
# except ImportError:
#     Task = None


# logger = logging.getLogger(__name__)

# router = APIRouter(prefix="/leads", tags=["Leads"])


# # ════════════════════════════════════════════════════════════
# # HELPER — datetime timezone normalization
# # ════════════════════════════════════════════════════════════
# def _aware_utc(dt):
#     """
#     Convert any datetime to timezone-aware UTC.
#     Safe for None / strings / naive datetimes.
#     """
#     if dt is None:
#         return None
#     if isinstance(dt, str):
#         try:
#             dt = datetime.fromisoformat(dt.replace("Z", "+00:00"))
#         except (ValueError, TypeError):
#             return None
#     if isinstance(dt, datetime):
#         if dt.tzinfo is None:
#             return dt.replace(tzinfo=timezone.utc)
#         return dt.astimezone(timezone.utc)
#     return None


# def _status_str(val) -> str:
#     """Get string value from Enum or plain string."""
#     if val is None:
#         return ""
#     return val.value if hasattr(val, "value") else str(val)


# # ════════════════════════════════════════════════════════════
# # HELPER — Attach Assignee Details to Lead Response
# # ════════════════════════════════════════════════════════════
# def _attach_assignee_details(lead: Lead, db: Session) -> LeadResponse:
#     """Helper for single lead endpoints (get, create, update)"""
#     response = LeadResponse.model_validate(lead)
    
#     if lead.assigned_to:
#         assignee = db.query(User).filter(User.id == lead.assigned_to).first()
#         if assignee:
#             response.assigned_to_name = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
#             response.assigned_to_phone = getattr(assignee, "phone", None)
            
#     if lead.company_id:
#         company = db.query(Company).filter(Company.id == lead.company_id).first()
#         if company:
#             response.company_name = company.name

#     if lead.contact_id:
#         contact = db.query(Contact).filter(Contact.id == lead.contact_id).first()
#         if contact:
#             full_name = f"{contact.first_name or ''} {contact.last_name or ''}".strip()
#             response.contact_name = full_name or None

#     return response


# # ════════════════════════════════════════════════════════════
# # ⭐ HELPER — Auto-create Loan when Lead becomes "Won"
# # ════════════════════════════════════════════════════════════
# def _trigger_loan_from_won_lead(db: Session, lead: Lead, user: User) -> Optional[LoanApplication]:
#     """
#     Jab lead 'won' ho jaye, toh automatically Loan Application create karo.
#     Idempotent: agar already exists toh skip karo.
#     """
#     if not lead_is_won(lead):
#         return None
    
#     # Check if loan already exists
#     existing = db.query(LoanApplication).filter(
#         LoanApplication.lead_id == lead.id,
#         LoanApplication.tenant_id == lead.tenant_id,
#     ).first()
    
#     if existing:
#         return existing
    
#     try:
#         new_loan = create_draft_from_lead(db, lead, user.id)
#         logger.info(f"✅ Auto-created Loan {new_loan.application_number} from Won Lead {lead.id}")
        
#         # ⭐ Optional: Notification
#         try:
#             NotificationService(db).notify_lead_assigned(
#                 user_id=user.id,
#                 tenant_id=lead.tenant_id,
#                 lead_id=lead.id,
#                 lead_name=f"Loan {new_loan.application_number} created for {lead.name}",
#             )
#         except Exception:
#             pass  # Notification fail ho toh loan creation rok na sake
        
#         return new_loan
#     except Exception as e:
#         logger.exception(f"❌ Failed to create loan from won lead {lead.id}: {e}")
#         return None


# # ════════════════════════════════════════════════════════════
# # LIST (UPDATED: Pagination + Priority + Date Filters)
# # ════════════════════════════════════════════════════════════
# @router.get("")
# def list_leads(
#     status_filter: Optional[str] = Query(None, alias="status"),
#     source: Optional[str] = None,
#     priority: Optional[str] = None,
#     search: Optional[str] = None,
#     from_date: Optional[str] = Query(None),
#     to_date: Optional[str] = Query(None),
#     page: int = Query(1, ge=1, description="Page number"),
#     size: int = Query(20, ge=1, le=100, description="Items per page"),
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     if status_filter:
#         query = query.filter(Lead.status == status_filter)
#     if source:
#         query = query.filter(Lead.source == source)
#     if priority:
#         query = query.filter(Lead.priority == priority)
#     if search:
#         query = query.filter(
#             (Lead.name.ilike(f"%{search}%")) |
#             (Lead.email.ilike(f"%{search}%")) |
#             (Lead.phone.ilike(f"%{search}%"))
#         )

#     if from_date:
#         try:
#             from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
#                 hour=0, minute=0, second=0, microsecond=0
#             )
#             query = query.filter(Lead.created_at >= from_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

#     if to_date:
#         try:
#             to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
#                 hour=23, minute=59, second=59, microsecond=999999
#             )
#             query = query.filter(Lead.created_at <= to_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

#     total_items = query.count()
#     offset = (page - 1) * size
#     leads = query.order_by(desc(Lead.created_at)).offset(offset).limit(size).all()

#     # ⭐ FETCH ALL ASSIGNED USERS AT ONCE
#     assignee_ids = list(set([l.assigned_to for l in leads if l.assigned_to]))
#     users_map = {}
#     if assignee_ids:
#         users = db.query(User).filter(User.id.in_(assignee_ids)).all()
#         users_map = {u.id: u for u in users}

#     response_list = []
#     for lead in leads:
#         lead_dict = lead.__dict__.copy()
        
#         if lead.assigned_to and lead.assigned_to in users_map:
#             assignee = users_map[lead.assigned_to]
#             lead_dict["assigned_to_name"] = getattr(assignee, "full_name", None) or getattr(assignee, "email", "Unknown")
#             lead_dict["assigned_to_phone"] = getattr(assignee, "phone", None)
            
#         response_list.append(LeadResponse(**lead_dict))

#     total_pages = math.ceil(total_items / size) if size > 0 else 0

#     return {
#         "items": response_list,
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
# # STATS
# # ════════════════════════════════════════════════════════════
# @router.get("/stats")
# def lead_stats(
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     return {
#         "total": query.count(),
#         "new": query.filter(Lead.status == "new").count(),
#         "attempt_to_call": query.filter(Lead.status == "attempt_to_call").count(), 
#         "call_again": query.filter(Lead.status == "call_again").count(), 
#         "contacted": query.filter(Lead.status == "contacted").count(),
#         "qualified": query.filter(Lead.status == "qualified").count(),
#         "proposal_sent": query.filter(Lead.status == "proposal_sent").count(), 
#         "negotiation": query.filter(Lead.status == "negotiation").count(),
#         "won": query.filter(Lead.status == "won").count(),
#         "lost": query.filter(Lead.status == "lost").count(),
#     }


# # ════════════════════════════════════════════════════════════
# # EXPORT — with date filter
# # ════════════════════════════════════════════════════════════
# @router.get("/export")
# def export_leads(
#     format: str = "csv",
#     status: Optional[str] = None,
#     source: Optional[str] = None,
#     priority: Optional[str] = None,
#     assigned_to: Optional[int] = None,
#     from_date: Optional[str] = Query(None, description="Start date YYYY-MM-DD"),
#     to_date: Optional[str] = Query(None, description="End date YYYY-MM-DD"),
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     if format not in ("csv", "json"):
#         raise HTTPException(400, "format must be 'csv' or 'json'")

#     query = db.query(Lead)
#     query = scope_leads(query, user, db)

#     if status:
#         query = query.filter(Lead.status == status)
#     if source:
#         query = query.filter(Lead.source == source)
#     if priority:
#         query = query.filter(Lead.priority == priority)
#     if assigned_to:
#         query = query.filter(Lead.assigned_to == assigned_to)

#     if from_date:
#         try:
#             from_dt = datetime.strptime(from_date, "%Y-%m-%d").replace(
#                 hour=0, minute=0, second=0, microsecond=0
#             )
#             query = query.filter(Lead.created_at >= from_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid from_date. Use YYYY-MM-DD")

#     if to_date:
#         try:
#             to_dt = datetime.strptime(to_date, "%Y-%m-%d").replace(
#                 hour=23, minute=59, second=59, microsecond=999999
#             )
#             query = query.filter(Lead.created_at <= to_dt)
#         except ValueError:
#             raise HTTPException(400, "Invalid to_date. Use YYYY-MM-DD")

#     if from_date and to_date and from_date > to_date:
#         raise HTTPException(400, "from_date cannot be after to_date")

#     leads = query.order_by(desc(Lead.created_at)).all()
#     timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

#     date_suffix = ""
#     if from_date and to_date:
#         date_suffix = f"_{from_date}_to_{to_date}"
#     elif from_date:
#         date_suffix = f"_from_{from_date}"
#     elif to_date:
#         date_suffix = f"_until_{to_date}"

#     if format == "csv":
#         output = io.StringIO()
#         writer = csv.writer(output)
#         writer.writerow([
#             "id", "name", "email", "phone", "company_name",
#             "status", "priority", "estimated_value", "source",
#             "message", "created_at",
#         ])
#         for lead in leads:
#             writer.writerow([
#                 lead.id, lead.name or "", lead.email or "",
#                 lead.phone or "", lead.company_name or "", lead.status or "",
#                 lead.priority or "",
#                 float(lead.estimated_value) if lead.estimated_value else 0,
#                 lead.source or "", lead.message or "",
#                 lead.created_at.isoformat() if lead.created_at else "",
#             ])
#         output.seek(0)
#         filename = f"leads_export{date_suffix}_{timestamp}.csv"
#         return StreamingResponse(
#             iter([output.getvalue()]),
#             media_type="text/csv",
#             headers={"Content-Disposition": f"attachment; filename={filename}"},
#         )

#     data = [
#         {
#             "id": lead.id, "name": lead.name, "email": lead.email,
#             "phone": lead.phone, "company_name": lead.company_name,
#             "status": lead.status, "priority": lead.priority,
#             "estimated_value": float(lead.estimated_value) if lead.estimated_value else 0,
#             "source": lead.source, "message": lead.message,
#             "custom_fields": lead.custom_fields,
#             "created_at": lead.created_at.isoformat() if lead.created_at else None,
#         }
#         for lead in leads
#     ]
#     filename = f"leads_export{date_suffix}_{timestamp}.json"
#     return StreamingResponse(
#         iter([json.dumps(data, indent=2)]),
#         media_type="application/json",
#         headers={"Content-Disposition": f"attachment; filename={filename}"},
#     )


# # ════════════════════════════════════════════════════════════
# # IMPORT (CSV) — AUTO-ASSIGN ENABLED
# # ════════════════════════════════════════════════════════════
# @router.post("/import", response_model=LeadImportResult)
# async def import_leads(
#     file: UploadFile = File(...),
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     tenant_id = current_user.tenant_id
#     if not tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     content = await file.read()
#     if file.filename.endswith(".csv"):
#         try:
#             decoded = content.decode("utf-8-sig")
#             reader = list(csv.DictReader(StringIO(decoded)))
#         except Exception as e:
#             raise HTTPException(400, f"Invalid CSV file: {str(e)}")
#     elif file.filename.endswith((".xls", ".xlsx")):
#         try:
#             df = pd.read_excel(io.BytesIO(content))
#             df = df.where(pd.notnull(df), None)
#             reader = df.to_dict(orient="records")
#         except Exception as e:
#             raise HTTPException(400, f"Invalid Excel file: {str(e)}")
#     else:
#         raise HTTPException(400, "Only CSV and Excel files are supported")
    
#     LEAD_COLUMNS = {
#         "name", "email", "phone", "company_name", "designation", "website",
#         "industry", "country", "city", "message", "contact_person",
#         "source", "status", "priority", "industry_group",
#         "estimated_value", "expected_close_date",
#         "company_id", "contact_id", "assigned_to",
#         "score", "custom_fields",
#     }

#     total_rows = imported = failed = 0
#     errors: List[str] = []
#     created_leads: List[Lead] = []

#     for idx, row in enumerate(reader, start=2):
#         total_rows += 1
#         try:
#             cleaned = {
#                 k: (v.strip() if isinstance(v, str) and v.strip() != "" else None)
#                 for k, v in row.items()
#             }
#             cleaned = {k: v for k, v in cleaned.items() if k in LEAD_COLUMNS}

#             if cleaned.get("custom_fields"):
#                 try:
#                     cleaned["custom_fields"] = json.loads(cleaned["custom_fields"])
#                 except (json.JSONDecodeError, TypeError):
#                     cleaned["custom_fields"] = {}

#             if cleaned.get("expected_close_date"):
#                 try:
#                     cleaned["expected_close_date"] = datetime.strptime(
#                         str(cleaned["expected_close_date"]), "%Y-%m-%d"
#                     ).date()
#                 except (ValueError, TypeError):
#                     cleaned["expected_close_date"] = None

#             if cleaned.get("estimated_value") is not None:
#                 try:
#                     cleaned["estimated_value"] = Decimal(str(cleaned["estimated_value"]))
#                 except (ValueError, TypeError):
#                     cleaned["estimated_value"] = Decimal("0")

#             for f in ("assigned_to", "company_id", "contact_id", "score"):
#                 if cleaned.get(f) is not None:
#                     try:
#                         cleaned[f] = int(cleaned[f])
#                     except (ValueError, TypeError):
#                         cleaned[f] = None

#             lead_in = LeadCreate(**cleaned)

#             if current_user.role == EXECUTIVE_ROLE:
#                 lead_in.assigned_to = current_user.id

#             manual_assigned_to = lead_in.assigned_to

#             nested = db.begin_nested()
#             try:
#                 lead_data = lead_in.model_dump(exclude_none=True)
#                 lead_data.pop("assigned_to", None)

#                 lead = Lead(
#                     **lead_data,
#                     tenant_id=tenant_id,
#                     status="new",
#                     score=0,
#                     assigned_to=manual_assigned_to,
#                 )
#                 db.add(lead)
#                 db.flush()
#                 nested.commit()
#                 imported += 1
#                 created_leads.append(lead)
#             except Exception:
#                 nested.rollback()
#                 raise

#         except Exception as e:
#             failed += 1
#             errors.append(f"Row {idx}: {str(e)}")
#             continue

#     unassigned = [l for l in created_leads if not l.assigned_to]
#     if unassigned:
#         assigned_count = bulk_auto_assign_leads(db, unassigned)
#         logger.info(f"Bulk auto-assigned {assigned_count} leads from import (tenant {tenant_id})")

#     try:
#         db.commit()
#     except Exception as e:
#         db.rollback()
#         return LeadImportResult(
#             total_rows=total_rows,
#             imported=0,
#             failed=total_rows,
#             errors=[f"Commit failed: {str(e)}"],
#         )

#     return LeadImportResult(
#         total_rows=total_rows,
#         imported=imported,
#         failed=failed,
#         errors=errors,
#     )


# # ════════════════════════════════════════════════════════════
# # CREATE (Manual) — AUTO-ASSIGN ENABLED (UPDATED)
# # ════════════════════════════════════════════════════════════
# @router.post("", response_model=LeadResponse, status_code=201)
# def create_lead(
#     payload: LeadCreate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "create")),
#     db: Session = Depends(get_db),
# ):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     if user.role == EXECUTIVE_ROLE:
#         assigned_to = user.id
#     elif payload.assigned_to:
#         if user.role == MANAGER_ROLE:
#             target = db.query(User).filter(User.id == payload.assigned_to).first()
#             if not target:
#                 raise HTTPException(404, "Assignee not found")
#             if not (
#                 target.invited_by == user.id
#                 or getattr(target, "manager_id", None) == user.id
#                 or target.id == user.id
#             ):
#                 raise HTTPException(403, "You can only assign leads to your team")
#         assigned_to = payload.assigned_to
#     else:
#         assigned_to = None

#     lead = Lead(
#         tenant_id=user.tenant_id,
#         name=payload.name,
#         email=payload.email,
#         phone=payload.phone,
#         company_name=payload.company_name if hasattr(payload, 'company_name') else payload.company,
#         message=payload.message,
#         source=payload.source or "manual",
#         status="new",
#         priority=payload.priority or "medium",
#         estimated_value=payload.estimated_value or 0,
#         assigned_to=assigned_to,
#         custom_fields=payload.custom_fields or {},
#     )
#     db.add(lead)
#     db.flush()

#     if not lead.assigned_to:
#         auto_assign_lead(db, lead)
#         db.flush()

#     AuditService(db).log_created_obj(
#         entity_obj=lead, tenant_id=user.tenant_id, user=user, request=request,
#     )

#     if lead.assigned_to and lead.assigned_to != user.id:
#         try:
#             NotificationService(db).notify_lead_assigned(
#                 user_id=lead.assigned_to,
#                 tenant_id=user.tenant_id,
#                 lead_id=lead.id,
#                 lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#             )
#         except Exception as e:
#             logger.exception("Notification failed: %s", e)

#     db.commit()
#     db.refresh(lead)
    
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # ⭐ 360° VIEW — MUST come BEFORE /{lead_id} route
# # ════════════════════════════════════════════════════════════
# @router.get("/{lead_id}/360")
# def get_lead_360(
#     lead_id: int,
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     """
#     Aggregated 360° view of a lead:
#     profile, company, contact, schedules, tasks, proposals, timeline, stats.
#     """
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     now = datetime.now(timezone.utc)
#     cf = lead.custom_fields or {}

#     profile = {
#         "id": lead.id,
#         "name": lead.name,
#         "email": lead.email,
#         "phone": lead.phone,
#         "designation": getattr(lead, "designation", None) or cf.get("designation"),
#         "company_name": getattr(lead, "company_name", None),
#         "industry": cf.get("industry") or getattr(lead, "industry", None),
#         "city": cf.get("city") or getattr(lead, "city", None),
#         "country": cf.get("country") or getattr(lead, "country", None),
#         "source": getattr(lead, "source", None),
#         "status": getattr(lead, "status", None),
#         "priority": getattr(lead, "priority", None),
#         "score": getattr(lead, "score", 0),
#         "estimated_value": float(getattr(lead, "estimated_value", 0) or 0),
#         "assigned_to": getattr(lead, "assigned_to", None),
#         "assigned_to_name": None,
#         "assigned_to_phone": None,
#         "message": getattr(lead, "message", None),
#         "created_at": getattr(lead, "created_at", None),
#         "updated_at": getattr(lead, "updated_at", None),
#         "contact_id": getattr(lead, "contact_id", None),
#         "company_id": getattr(lead, "company_id", None),
#     }

#     if profile["assigned_to"]:
#         assignee = db.query(User).filter(User.id == profile["assigned_to"]).first()
#         if assignee:
#             profile["assigned_to_name"] = (
#                 getattr(assignee, "full_name", None) or assignee.email
#             )
#             profile["assigned_to_phone"] = getattr(assignee, "phone", None)

#     company = None
#     if profile["company_id"]:
#         c = db.query(Company).filter(Company.id == profile["company_id"]).first()
#         if c:
#             company = {
#                 "id": c.id,
#                 "name": c.name,
#                 "industry": getattr(c, "industry", None),
#                 "location": getattr(c, "location", None),
#                 "website": getattr(c, "website", None),
#             }

#     contact = None
#     if profile["contact_id"]:
#         ct = db.query(Contact).filter(Contact.id == profile["contact_id"]).first()
#         if ct:
#             contact = {
#                 "id": ct.id,
#                 "first_name": getattr(ct, "first_name", None),
#                 "last_name": getattr(ct, "last_name", None),
#                 "email": getattr(ct, "email", None),
#                 "phone": getattr(ct, "phone", None),
#                 "designation": getattr(ct, "designation", None),
#             }

#     all_schedules_raw = (
#         db.query(LeadSchedule)
#         .filter(LeadSchedule.lead_id == lead.id)
#         .order_by(LeadSchedule.scheduled_at.desc())
#         .all()
#     )

#     all_schedules = []
#     for s in all_schedules_raw:
#         try:
#             all_schedules.append({
#                 "id": s.id,
#                 "activity_type": s.activity_type,
#                 "display_type": getattr(s, "display_type", None) or s.activity_type,
#                 "title": s.title,
#                 "notes": s.notes,
#                 "status": _status_str(s.status),
#                 "priority": _status_str(getattr(s, "priority", "medium")),
#                 "scheduled_at": s.scheduled_at,
#                 "duration_minutes": s.duration_minutes,
#                 "reminder_minutes_before": getattr(s, "reminder_minutes_before", 5),
#                 "attachment_url": getattr(s, "attachment_url", None),
#                 "attachment_name": getattr(s, "attachment_name", None),
#                 "completed_at": getattr(s, "completed_at", None),
#             })
#         except Exception as e:
#             logger.warning(f"Skipping schedule {getattr(s, 'id', '?')}: {e}")

#     upcoming_schedules = [
#         s for s in all_schedules
#         if _aware_utc(s["scheduled_at"]) is not None
#         and _aware_utc(s["scheduled_at"]) >= now
#         and s["status"] == "pending"
#     ][::-1]

#     past_schedules = [
#         s for s in all_schedules
#         if not (
#             _aware_utc(s["scheduled_at"]) is not None
#             and _aware_utc(s["scheduled_at"]) >= now
#             and s["status"] == "pending"
#         )
#     ]

#     tasks = []
#     if FollowupTask is not None:
#         try:
#             ftasks = (
#                 db.query(FollowupTask)
#                 .filter(FollowupTask.lead_id == lead.id)
#                 .order_by(desc(FollowupTask.created_at))
#                 .limit(20)
#                 .all()
#             )
#             tasks = [
#                 {
#                     "id": t.id,
#                     "title": getattr(t, "title", None) or getattr(t, "subject", None) or "Task",
#                     "status": _status_str(getattr(t, "status", None)),
#                     "due_at": getattr(t, "due_at", None) or getattr(t, "due_date", None),
#                     "created_at": getattr(t, "created_at", None),
#                 }
#                 for t in ftasks
#             ]
#         except Exception as e:
#             logger.warning(f"FollowupTask fetch failed: {e}")
#             tasks = []

#     proposals = []
#     if Proposal is not None:
#         try:
#             props = (
#                 db.query(Proposal)
#                 .filter(Proposal.lead_id == lead.id)
#                 .order_by(desc(Proposal.created_at))
#                 .limit(20)
#                 .all()
#             )
#             proposals = [
#                 {
#                     "id": p.id,
#                     "title": getattr(p, "title", None) or "Proposal",
#                     "status": _status_str(getattr(p, "status", None)),
#                     "amount": float(getattr(p, "amount", 0) or 0),
#                     "created_at": p.created_at,
#                 }
#                 for p in props
#             ]
#         except Exception as e:
#             logger.warning(f"Proposal fetch failed: {e}")
#             proposals = []

#     timeline = []

#     if profile["created_at"]:
#         timeline.append({
#             "type": "created",
#             "at": profile["created_at"],
#             "title": "Lead created",
#             "description": f"Source: {profile['source'] or 'manual'}",
#         })

#     if profile["updated_at"] and profile["created_at"]:
#         if _aware_utc(profile["updated_at"]) != _aware_utc(profile["created_at"]):
#             timeline.append({
#                 "type": "updated",
#                 "at": profile["updated_at"],
#                 "title": "Lead updated",
#                 "description": None,
#             })

#     for s in all_schedules:
#         timeline.append({
#             "type": "schedule",
#             "subtype": s["activity_type"],
#             "at": s["scheduled_at"],
#             "title": s["title"],
#             "description": s["notes"],
#             "status": s["status"],
#             "schedule_id": s["id"],
#         })
#         if s.get("completed_at"):
#             timeline.append({
#                 "type": "schedule_completed",
#                 "at": s["completed_at"],
#                 "title": f"Completed: {s['title']}",
#                 "description": None,
#             })

#     for t in tasks:
#         timeline.append({
#             "type": "task",
#             "at": t.get("created_at"),
#             "title": t.get("title") or "Follow-up task",
#             "description": f"Status: {t.get('status')}",
#         })

#     for p in proposals:
#         timeline.append({
#             "type": "proposal",
#             "at": p.get("created_at"),
#             "title": p.get("title") or "Proposal",
#             "description": f"Status: {p.get('status')} · ₹{p.get('amount', 0):,.0f}",
#         })

#     for t in timeline:
#         t["at"] = _aware_utc(t.get("at"))

#     timeline = sorted(
#         [t for t in timeline if t.get("at")],
#         key=lambda x: x["at"],
#         reverse=True,
#     )[:50]

#     total_schedules = len(all_schedules)
#     completed = sum(1 for s in all_schedules if s["status"] == "completed")
#     pending = sum(1 for s in all_schedules if s["status"] == "pending")
#     overdue = sum(
#         1 for s in all_schedules
#         if s["status"] == "pending"
#         and _aware_utc(s["scheduled_at"]) is not None
#         and _aware_utc(s["scheduled_at"]) < now
#     )

#     next_schedule = None
#     if upcoming_schedules:
#         ns = upcoming_schedules[0]
#         next_schedule = {
#             "id": ns["id"],
#             "title": ns["title"],
#             "activity_type": ns["activity_type"],
#             "scheduled_at": ns["scheduled_at"],
#         }

#     stats = {
#         "total_schedules": total_schedules,
#         "completed_schedules": completed,
#         "pending_schedules": pending,
#         "overdue_schedules": overdue,
#         "total_proposals": len(proposals),
#         "total_tasks": len(tasks),
#         "estimated_value": profile["estimated_value"],
#         "next_schedule": next_schedule,
#     }

#     return {
#         "profile": profile,
#         "company": company,
#         "contact": contact,
#         "schedules": {
#             "upcoming": upcoming_schedules,
#             "past": past_schedules,
#         },
#         "tasks": tasks,
#         "proposals": proposals,
#         "timeline": timeline,
#         "stats": stats,
#     }


# # ════════════════════════════════════════════════════════════
# # GET SINGLE (UPDATED: Assignee Name & Phone)
# # ════════════════════════════════════════════════════════════
# @router.get("/{lead_id}", response_model=LeadResponse)
# def get_lead(
#     lead_id: int,
#     user: User = Depends(require_feature_permission("leads", "view")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # UPDATE (UPDATED: Auto-create Loan if Won)
# # ════════════════════════════════════════════════════════════
# @router.put("/{lead_id}", response_model=LeadResponse)
# def update_lead(
#     lead_id: int,
#     payload: LeadUpdate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     before = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
#     old_assigned_to = lead.assigned_to

#     update_data = payload.model_dump(exclude_unset=True)

#     if user.role == EXECUTIVE_ROLE and "assigned_to" in update_data:
#         if update_data["assigned_to"] not in (user.id, None):
#             raise HTTPException(403, "Executives can only keep leads assigned to themselves")

#     if user.role == MANAGER_ROLE and "assigned_to" in update_data:
#         new_assignee = update_data["assigned_to"]
#         if new_assignee is not None:
#             target = db.query(User).filter(User.id == new_assignee).first()
#             if not target:
#                 raise HTTPException(404, "Assignee not found")
#             if not (
#                 target.invited_by == user.id
#                 or getattr(target, "manager_id", None) == user.id
#                 or target.id == user.id
#             ):
#                 raise HTTPException(403, "You can only assign leads to your team")

#     for key, value in update_data.items():
#         setattr(lead, key, value)
#     db.flush()

#     after = {c.name: getattr(lead, c.name) for c in lead.__table__.columns}
#     svc = AuditService(db)
#     changes = svc.diff(before, after, ignore_fields=["updated_at"])
#     if changes:
#         svc.log_updated_obj(
#             entity_obj=lead, tenant_id=lead.tenant_id, user=user,
#             changes=changes, request=request,
#         )

#     new_assigned_to = lead.assigned_to
#     if new_assigned_to and new_assigned_to != old_assigned_to:
#         try:
#             NotificationService(db).notify_lead_assigned(
#                 user_id=new_assigned_to,
#                 tenant_id=lead.tenant_id,
#                 lead_id=lead.id,
#                 lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#             )
#         except Exception as e:
#             logger.exception("Notification failed: %s", e)

#     # ⭐ AUTO-CREATE LOAN IF LEAD IS WON
#     _trigger_loan_from_won_lead(db, lead, user)

#     db.commit()
#     db.refresh(lead)
    
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # PATCH STATUS — AUTO FOLLOW-UP + AUTO-CREATE LOAN
# # ════════════════════════════════════════════════════════════
# @router.patch("/{lead_id}/status", response_model=LeadResponse)
# def update_lead_status(
#     lead_id: int,
#     payload: LeadStatusUpdate,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     old_status = lead.status
#     new_status = payload.status

#     if old_status == new_status:
#         return _attach_assignee_details(lead, db)

#     lead.status = new_status
#     db.flush()

#     AuditService(db).log_updated_obj(
#         entity_obj=lead, tenant_id=lead.tenant_id, user=user,
#         changes={"status": {"before": old_status, "after": new_status}},
#         request=request,
#     )

#     if new_status in ("attempt_to_call", "call_again"):
#         from datetime import timedelta
#         from app.models.lead_schedule import LeadSchedule, ScheduleStatus

#         schedule = LeadSchedule(
#             tenant_id=lead.tenant_id,
#             lead_id=lead.id,
#             user_id=lead.assigned_to or user.id,
#             activity_type="call",
#             activity_label="Follow-up Call",
#             title=f"Call Again: {lead.name or lead.email or f'Lead #{lead.id}'}",
#             notes=(
#                 f"Auto-created after status changed from '{old_status}' to '{new_status}'. "
#                 f"Please follow up with the lead."
#             ),
#             scheduled_at=datetime.now(timezone.utc) + timedelta(days=1),
#             duration_minutes=15,
#             reminder_minutes_before=10,
#             priority="high" if new_status == "call_again" else "medium",
#             status=ScheduleStatus.PENDING,
#         )
#         db.add(schedule)

#         if lead.assigned_to:
#             try:
#                 NotificationService(db).notify_lead_assigned(
#                     user_id=lead.assigned_to,
#                     tenant_id=lead.tenant_id,
#                     lead_id=lead.id,
#                     lead_name=lead.name or lead.email or f"Lead #{lead.id}",
#                 )
#             except Exception as e:
#                 logger.exception("Notification failed: %s", e)

#     # ⭐ AUTO-CREATE LOAN IF LEAD IS WON
#     _trigger_loan_from_won_lead(db, lead, user)

#     db.commit()
#     db.refresh(lead)
    
#     return _attach_assignee_details(lead, db)


# # ════════════════════════════════════════════════════════════
# # DELETE
# # ════════════════════════════════════════════════════════════
# @router.delete("/{lead_id}", status_code=204)
# def delete_lead(
#     lead_id: int,
#     request: Request,
#     user: User = Depends(require_feature_permission("leads", "delete")),
#     db: Session = Depends(get_db),
# ):
#     lead = db.query(Lead).filter(Lead.id == lead_id).first()
#     if not lead:
#         raise HTTPException(404, "Lead not found")
#     ensure_can_view_lead(user, lead, db)

#     AuditService(db).log_deleted_obj(
#         entity_obj=lead, tenant_id=lead.tenant_id, user=user, request=request,
#     )

#     db.delete(lead)
#     db.commit()
#     return None


# # ════════════════════════════════════════════════════════════
# # BULK RE-ASSIGN
# # ════════════════════════════════════════════════════════════
# @router.post("/reassign-all")
# def reassign_all_leads(
#     user: User = Depends(require_feature_permission("leads", "edit")),
#     db: Session = Depends(get_db),
# ):
#     if user.role not in (SA_CONST, ADMIN_ROLE, MANAGER_ROLE):
#         raise HTTPException(403, "Only admins/managers can reassign")

#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")

#     from app.services.lead_service import get_assignable_users

#     users = get_assignable_users(db, user.tenant_id)
#     if not users:
#         raise HTTPException(400, "No assignable users found")

#     leads = (
#         db.query(Lead)
#         .filter(
#             Lead.tenant_id == user.tenant_id,
#             Lead.status.in_(["new", "contacted", "qualified"]),
#         )
#         .order_by(Lead.created_at)
#         .all()
#     )

#     if not leads:
#         return {"total_leads": 0, "reassigned": 0, "users": len(users)}

#     for lead in leads:
#         lead.assigned_to = None
#     db.flush()

#     reassigned = bulk_auto_assign_leads(db, leads)

#     db.commit()

#     return {
#         "total_leads": len(leads),
#         "reassigned": reassigned,
#         "users": len(users),
#     }