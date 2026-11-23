# # app/routes/reports_module_routes.py
# # ═══════════════════════════════════════════════════════════════════
# # Module 15 Routes — Saved Reports, Scheduled, Quota
# # (Dashboard routes REMOVED)
# # ═══════════════════════════════════════════════════════════════════

# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from datetime import datetime, timezone, timedelta
# from typing import Optional, List

# from app.db.database import get_db
# from app.models.user import User
# from app.models.reports_module import SavedReport, ScheduledExport, ExportQuota
# from app.schemas.reports_module  import (
#     SavedReportCreate, SavedReportUpdate, SavedReportResponse,
#     ScheduledExportCreate, ScheduledExportUpdate, ScheduledExportResponse,
#     ExportQuotaResponse, ExportQuotaStatus,
# )
# from app.core.deps import get_current_user

# router = APIRouter(prefix="/reports-module", tags=["Reports Module"])
# EXPORT_DAILY_LIMIT = 100


# @router.get("/definitions")
# def get_report_definitions(db: Session = Depends(get_db)):
#     """
#     Frontend ko available report types ki list bhejta hai.
#     Abhi ke liye static list bhej rahe hain, aage chalke DB se laa sakte ho.
#     """
#     return [
#         {"key": "leads_report", "name": "Leads Report", "description": "Detailed report of all leads"},
#         {"key": "sales_report", "name": "Sales Report", "description": "Monthly sales performance"},
#         {"key": "pipeline_report", "name": "Pipeline Report", "description": "Deal pipeline analysis"}
#     ]


# # ═══════════════════════════════════════════════════════════════
# # SAVED REPORTS
# # ═══════════════════════════════════════════════════════════════
# @router.get("/saved", response_model=List[SavedReportResponse])
# def list_saved(
#     report_key: Optional[str] = Query(None),
#     include_shared: bool = Query(True),
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     q = db.query(SavedReport).filter(SavedReport.tenant_id == current_user.tenant_id)
#     if include_shared:
#         q = q.filter((SavedReport.owner_id == current_user.id) | (SavedReport.is_shared == True))
#     else:
#         q = q.filter(SavedReport.owner_id == current_user.id)
#     if report_key:
#         q = q.filter(SavedReport.report_key == report_key)
#     return q.order_by(desc(SavedReport.created_at)).all()


# @router.get("/saved/{id}", response_model=SavedReportResponse)
# def get_saved(
#     id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     r = db.query(SavedReport).filter(
#         SavedReport.id == id,
#         SavedReport.tenant_id == current_user.tenant_id,
#         (
#             (SavedReport.owner_id == current_user.id)
#             | (SavedReport.is_shared == True)
#         ),
#     ).first()
#     if not r:
#         raise HTTPException(404, "Saved report not found")
#     return r


# @router.post("/saved", response_model=SavedReportResponse, status_code=201)
# def create_saved(
#     payload: SavedReportCreate,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     r = SavedReport(
#         tenant_id=current_user.tenant_id,
#         owner_id=current_user.id,
#         **payload.model_dump(),
#     )
#     db.add(r)
#     db.commit()
#     db.refresh(r)
#     return r


# @router.put("/saved/{id}", response_model=SavedReportResponse)
# def update_saved(
#     id: int,
#     payload: SavedReportUpdate,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     r = db.query(SavedReport).filter(
#         SavedReport.id == id,
#         SavedReport.tenant_id == current_user.tenant_id,
#         SavedReport.owner_id == current_user.id,
#     ).first()
#     if not r:
#         raise HTTPException(404, "Not found or not owned")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(r, k, v)
#     db.commit()
#     db.refresh(r)
#     return r


# @router.delete("/saved/{id}")
# def delete_saved(
#     id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     r = db.query(SavedReport).filter(
#         SavedReport.id == id,
#         SavedReport.tenant_id == current_user.tenant_id,
#         SavedReport.owner_id == current_user.id,
#     ).first()
#     if not r:
#         raise HTTPException(404, "Not found or not owned")
#     db.delete(r)
#     db.commit()
#     return {"message": "Deleted", "id": id}

# # ═══════════════════════════════════════════════════════════════
# # SCHEDULED EXPORTS
# # ═══════════════════════════════════════════════════════════════
# @router.get("/scheduled", response_model=List[ScheduledExportResponse])
# def list_scheduled(
#     saved_report_id: Optional[int] = Query(None),
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     q = db.query(ScheduledExport).filter(
#         ScheduledExport.tenant_id == current_user.tenant_id,
#         ScheduledExport.owner_id == current_user.id,
#     )
#     if saved_report_id:
#         q = q.filter(ScheduledExport.saved_report_id == saved_report_id)
#     return q.order_by(desc(ScheduledExport.created_at)).all()


# @router.post("/scheduled", response_model=ScheduledExportResponse, status_code=201)
# def create_scheduled(
#     payload: ScheduledExportCreate,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     sr = db.query(SavedReport).filter(
#         SavedReport.id == payload.saved_report_id,
#         SavedReport.tenant_id == current_user.tenant_id,
#         (
#             (SavedReport.owner_id == current_user.id)
#             | (SavedReport.is_shared == True)
#         ),
#     ).first()
#     if not sr:
#         raise HTTPException(404, "Saved report not found")

#     s = ScheduledExport(
#         tenant_id=current_user.tenant_id,
#         owner_id=current_user.id,
#         **payload.model_dump(),
#     )
#     db.add(s)
#     db.commit()
#     db.refresh(s)
#     return s


# @router.put("/scheduled/{id}", response_model=ScheduledExportResponse)
# def update_scheduled(
#     id: int,
#     payload: ScheduledExportUpdate,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     s = db.query(ScheduledExport).filter(
#         ScheduledExport.id == id,
#         ScheduledExport.tenant_id == current_user.tenant_id,
#         ScheduledExport.owner_id == current_user.id,
#     ).first()
#     if not s:
#         raise HTTPException(404, "Not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(s, k, v)
#     db.commit()
#     db.refresh(s)
#     return s


# @router.delete("/scheduled/{id}")
# def delete_scheduled(
#     id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     s = db.query(ScheduledExport).filter(
#         ScheduledExport.id == id,
#         ScheduledExport.tenant_id == current_user.tenant_id,
#         ScheduledExport.owner_id == current_user.id,
#     ).first()
#     if not s:
#         raise HTTPException(404, "Not found")
#     db.delete(s)
#     db.commit()
#     return {"message": "Deleted", "id": id}


# @router.post("/scheduled/{id}/run-now")
# def run_scheduled_now(
#     id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     s = db.query(ScheduledExport).filter(
#         ScheduledExport.id == id,
#         ScheduledExport.tenant_id == current_user.tenant_id,
#         ScheduledExport.owner_id == current_user.id,
#     ).first()
#     if not s:
#         raise HTTPException(404, "Not found")

#     s.last_run_at = datetime.now(timezone.utc)
#     db.commit()
#     return {
#         "status": "queued",
#         "scheduled_export_id": s.id,
#         "recipients": s.recipients,
#         "format": s.format,
#     }

# # ═══════════════════════════════════════════════════════════════
# # EXPORT QUOTA
# # ═══════════════════════════════════════════════════════════════
# def _today_str():
#     return datetime.now(timezone.utc).strftime("%Y-%m-%d")


# @router.get("/quota/status", response_model=ExportQuotaStatus)
# def get_quota(
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     today = _today_str()
#     rec = db.query(ExportQuota).filter(
#         ExportQuota.user_id == current_user.id,
#         ExportQuota.date == today,
#     ).first()
#     used = rec.count if rec else 0
#     now = datetime.now(timezone.utc)
#     tomorrow = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)

#     return ExportQuotaStatus(
#         date=today,
#         used=used,
#         limit=EXPORT_DAILY_LIMIT,
#         remaining=max(0, EXPORT_DAILY_LIMIT - used),
#         reset_at=tomorrow.isoformat(),
#     )


# @router.post("/quota/increment")
# def increment_quota(
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     today = _today_str()
#     rec = db.query(ExportQuota).filter(
#         ExportQuota.user_id == current_user.id,
#         ExportQuota.date == today,
#     ).first()
#     if not rec:
#         rec = ExportQuota(
#             tenant_id=current_user.tenant_id,
#             user_id=current_user.id,
#             date=today,
#             count=1,
#         )
#         db.add(rec)
#     else:
#         if rec.count >= EXPORT_DAILY_LIMIT:
#             raise HTTPException(429, f"Daily export limit reached ({EXPORT_DAILY_LIMIT}/day)")
#         rec.count += 1
#     db.commit()
#     db.refresh(rec)
#     return {
#         "used": rec.count,
#         "limit": EXPORT_DAILY_LIMIT,
#         "remaining": max(0, EXPORT_DAILY_LIMIT - rec.count),
#     }







# app/routes/report_routes.py
# ═══════════════════════════════════════════════════════════════════
# Module 15 Routes — Saved Reports, Scheduled, Quota
# (Dashboard routes REMOVED)
# ═══════════════════════════════════════════════════════════════════

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from datetime import datetime, timezone, timedelta
from typing import Optional, List

from app.db.database import get_db
from app.models.user import User
from app.models.reports_module import SavedReport, ScheduledExport, ExportQuota
from app.schemas.reports_module import (
    SavedReportCreate, SavedReportUpdate, SavedReportResponse,
    ScheduledExportCreate, ScheduledExportUpdate, ScheduledExportResponse,
    ExportQuotaResponse, ExportQuotaStatus,
)
from app.core.deps import get_current_user

router = APIRouter(prefix="/reports-module", tags=["Reports Module"])
EXPORT_DAILY_LIMIT = 100


# ═══════════════════════════════════════════════════════════════
# SAVED REPORTS
# ═══════════════════════════════════════════════════════════════
@router.get("/saved", response_model=List[SavedReportResponse])
def list_saved(
    report_key: Optional[str] = Query(None),
    include_shared: bool = Query(True),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(SavedReport).filter(
        SavedReport.tenant_id == current_user.tenant_id
    )

    if include_shared:
        q = q.filter(
            (SavedReport.owner_id == current_user.id)
            | (SavedReport.is_shared == True)
        )
    else:
        q = q.filter(SavedReport.owner_id == current_user.id)

    if report_key:
        q = q.filter(SavedReport.report_key == report_key)

    return q.order_by(desc(SavedReport.created_at)).all()


@router.get("/saved/{id}", response_model=SavedReportResponse)
def get_saved(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = db.query(SavedReport).filter(
        SavedReport.id == id,
        SavedReport.tenant_id == current_user.tenant_id,
        (
            (SavedReport.owner_id == current_user.id)
            | (SavedReport.is_shared == True)
        ),
    ).first()

    if not r:
        raise HTTPException(404, "Saved report not found")

    return r


@router.post("/saved", response_model=SavedReportResponse, status_code=201)
def create_saved(
    payload: SavedReportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = SavedReport(
        tenant_id=current_user.tenant_id,
        owner_id=current_user.id,
        **payload.model_dump(),
    )

    db.add(r)
    db.commit()
    db.refresh(r)

    return r


@router.put("/saved/{id}", response_model=SavedReportResponse)
def update_saved(
    id: int,
    payload: SavedReportUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = db.query(SavedReport).filter(
        SavedReport.id == id,
        SavedReport.tenant_id == current_user.tenant_id,
        SavedReport.owner_id == current_user.id,
    ).first()

    if not r:
        raise HTTPException(404, "Not found or not owned")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(r, k, v)

    db.commit()
    db.refresh(r)

    return r


@router.delete("/saved/{id}")
def delete_saved(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    r = db.query(SavedReport).filter(
        SavedReport.id == id,
        SavedReport.tenant_id == current_user.tenant_id,
        SavedReport.owner_id == current_user.id,
    ).first()

    if not r:
        raise HTTPException(404, "Not found or not owned")

    db.delete(r)
    db.commit()

    return {"message": "Deleted", "id": id}


# ═══════════════════════════════════════════════════════════════
# SCHEDULED EXPORTS
# ═══════════════════════════════════════════════════════════════
@router.get("/scheduled", response_model=List[ScheduledExportResponse])
def list_scheduled(
    saved_report_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(ScheduledExport).filter(
        ScheduledExport.tenant_id == current_user.tenant_id,
        ScheduledExport.owner_id == current_user.id,
    )

    if saved_report_id:
        q = q.filter(ScheduledExport.saved_report_id == saved_report_id)

    return q.order_by(desc(ScheduledExport.created_at)).all()


@router.post("/scheduled", response_model=ScheduledExportResponse, status_code=201)
def create_scheduled(
    payload: ScheduledExportCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    sr = db.query(SavedReport).filter(
        SavedReport.id == payload.saved_report_id,
        SavedReport.tenant_id == current_user.tenant_id,
        (
            (SavedReport.owner_id == current_user.id)
            | (SavedReport.is_shared == True)
        ),
    ).first()

    if not sr:
        raise HTTPException(404, "Saved report not found")

    s = ScheduledExport(
        tenant_id=current_user.tenant_id,
        owner_id=current_user.id,
        **payload.model_dump(),
    )

    db.add(s)
    db.commit()
    db.refresh(s)

    return s


@router.put("/scheduled/{id}", response_model=ScheduledExportResponse)
def update_scheduled(
    id: int,
    payload: ScheduledExportUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    s = db.query(ScheduledExport).filter(
        ScheduledExport.id == id,
        ScheduledExport.tenant_id == current_user.tenant_id,
        ScheduledExport.owner_id == current_user.id,
    ).first()

    if not s:
        raise HTTPException(404, "Not found")

    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(s, k, v)

    db.commit()
    db.refresh(s)

    return s


@router.delete("/scheduled/{id}")
def delete_scheduled(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    s = db.query(ScheduledExport).filter(
        ScheduledExport.id == id,
        ScheduledExport.tenant_id == current_user.tenant_id,
        ScheduledExport.owner_id == current_user.id,
    ).first()

    if not s:
        raise HTTPException(404, "Not found")

    db.delete(s)
    db.commit()

    return {"message": "Deleted", "id": id}


# ═══════════════════════════════════════════════════════════════
# EXPORT QUOTA
# ═══════════════════════════════════════════════════════════════
def _today_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


@router.get("/quota/status", response_model=ExportQuotaStatus)
def get_quota(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    today = _today_str()

    rec = db.query(ExportQuota).filter(
        ExportQuota.user_id == current_user.id,
        ExportQuota.date == today,
    ).first()

    used = rec.count if rec else 0

    now = datetime.now(timezone.utc)
    tomorrow = (
        now.replace(hour=0, minute=0, second=0, microsecond=0)
        + timedelta(days=1)
    )

    return ExportQuotaStatus(
        date=today,
        used=used,
        limit=EXPORT_DAILY_LIMIT,
        remaining=max(0, EXPORT_DAILY_LIMIT - used),
        reset_at=tomorrow.isoformat(),
    )


@router.post("/quota/increment")
def increment_quota(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    today = _today_str()

    rec = db.query(ExportQuota).filter(
        ExportQuota.user_id == current_user.id,
        ExportQuota.date == today,
    ).first()

    if not rec:
        rec = ExportQuota(
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            date=today,
            count=1,
        )
        db.add(rec)
    else:
        if rec.count >= EXPORT_DAILY_LIMIT:
            raise HTTPException(
                429,
                f"Daily export limit reached ({EXPORT_DAILY_LIMIT}/day)",
            )

        rec.count += 1

    db.commit()
    db.refresh(rec)

    return {
        "used": rec.count,
        "limit": EXPORT_DAILY_LIMIT,
        "remaining": max(0, EXPORT_DAILY_LIMIT - rec.count),
    }
