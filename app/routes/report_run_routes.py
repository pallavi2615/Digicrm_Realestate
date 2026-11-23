# # app/routes/reports_run_routes.py
# # ═══════════════════════════════════════════════════════════════════
# # Report generation endpoints (same /reports-module prefix as before).
# #   GET  /definitions            report categories + their columns
# #   POST /run                    generate a report (table + summary + charts)
# #   POST /export                 csv | xlsx | pdf download (consumes quota)
# #   GET  /favorites, POST /favorites/toggle
# #   POST /scheduled/{id}/run-now REAL delivery (replaces the old stub)
# #
# # In main.py: app.include_router(reports_run_router, prefix="/api/v1")
# # and DELETE the old run_scheduled_now from reports_module_routes.py.
# # ═══════════════════════════════════════════════════════════════════
# from typing import Any, Dict, List, Optional

# from fastapi import APIRouter, Depends, HTTPException, Response
# from pydantic import BaseModel, Field
# from sqlalchemy.orm import Session

# from app.core.deps import get_current_user
# from app.db.database import get_db
# from app.models.reports_module import ExportQuota, SavedReport, ScheduledExport
# from app.models.report_favorite import ReportFavorite  # see models_additions.py
# from app.models.user import User
# from app.routes.report_routes import EXPORT_DAILY_LIMIT, _today_str
# from app.services import report_service as svc

# router = APIRouter(prefix="/reports-module", tags=["Reports Module"])


# class RunRequest(BaseModel):
#     report_key: str
#     filters: Dict[str, Any] = Field(default_factory=dict)
#     columns: Optional[List[str]] = None
#     sort_by: Optional[str] = None
#     sort_dir: str = Field("desc", pattern="^(asc|desc)$")
#     page: int = Field(1, ge=1)
#     page_size: int = Field(25, ge=1, le=svc.MAX_PAGE_SIZE)


# class ExportRequest(RunRequest):
#     format: str = Field("csv", pattern="^(csv|xlsx|pdf)$")
#     max_records: int = Field(2000, ge=1, le=svc.EXPORT_HARD_CAP)


# class FavoriteToggle(BaseModel):
#     saved_report_id: Optional[int] = None
#     report_key: Optional[str] = None


# def _bad_request(e: Exception):
#     raise HTTPException(400, str(e))


# @router.get("/definitions")
# def definitions(current_user: User = Depends(get_current_user)):
#     return svc.describe()


# @router.post("/run")
# def run(payload: RunRequest, db: Session = Depends(get_db),
#         current_user: User = Depends(get_current_user)):
#     try:
#         return svc.run_report(db, current_user.tenant_id, payload.report_key, payload.filters,
#                               payload.columns, payload.sort_by, payload.sort_dir,
#                               payload.page, payload.page_size)
#     except svc.ReportError as e:
#         _bad_request(e)


# def _consume_quota(db: Session, user: User) -> None:
#     """Row-locked so two parallel exports can't both pass the limit.
#     Add a UNIQUE(user_id, date) constraint on export_quota too."""
#     rec = (db.query(ExportQuota)
#            .filter(ExportQuota.user_id == user.id, ExportQuota.date == _today_str())
#            .with_for_update().first())
#     if not rec:
#         rec = ExportQuota(tenant_id=user.tenant_id, user_id=user.id, date=_today_str(), count=0)
#         db.add(rec)
#     if rec.count >= EXPORT_DAILY_LIMIT:
#         db.rollback()
#         raise HTTPException(429, f"Daily export limit reached ({EXPORT_DAILY_LIMIT}/day)")
#     rec.count += 1
#     db.commit()


# @router.post("/export")
# def export(payload: ExportRequest, db: Session = Depends(get_db),
#            current_user: User = Depends(get_current_user)):
#     try:
#         data, mime, name = svc.export_file(
#             db, current_user.tenant_id, payload.report_key, payload.filters, payload.columns,
#             payload.sort_by, payload.sort_dir, payload.format, payload.max_records)
#     except svc.ReportError as e:
#         _bad_request(e)
#     _consume_quota(db, current_user)  # only count exports that actually succeeded
#     return Response(content=data, media_type=mime, headers={
#         "Content-Disposition": f'attachment; filename="{name}"',
#         "Access-Control-Expose-Headers": "Content-Disposition",
#     })


# # ── favorites (server-side, per user) ──────────────────────────────
# @router.get("/favorites")
# def list_favorites(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     rows = db.query(ReportFavorite).filter(ReportFavorite.user_id == current_user.id).all()
#     return [{"saved_report_id": r.saved_report_id, "report_key": r.report_key} for r in rows]


# @router.post("/favorites/toggle")
# def toggle_favorite(payload: FavoriteToggle, db: Session = Depends(get_db),
#                     current_user: User = Depends(get_current_user)):
#     if bool(payload.saved_report_id) == bool(payload.report_key):
#         raise HTTPException(400, "Provide exactly one of saved_report_id or report_key")
#     q = db.query(ReportFavorite).filter(ReportFavorite.user_id == current_user.id,
#                                         ReportFavorite.saved_report_id == payload.saved_report_id,
#                                         ReportFavorite.report_key == payload.report_key)
#     existing = q.first()
#     if existing:
#         db.delete(existing); db.commit()
#         return {"favorite": False}
#     if payload.saved_report_id:  # must be visible to this user
#         sr = db.query(SavedReport).filter(SavedReport.id == payload.saved_report_id,
#                                           SavedReport.tenant_id == current_user.tenant_id).first()
#         if not sr or not (sr.owner_id == current_user.id or sr.is_shared):
#             raise HTTPException(404, "Saved report not found")
#     elif payload.report_key not in {d["key"] for d in svc.describe()}:
#         raise HTTPException(400, "Unknown report key")
#     db.add(ReportFavorite(tenant_id=current_user.tenant_id, user_id=current_user.id,
#                           saved_report_id=payload.saved_report_id, report_key=payload.report_key))
#     db.commit()
#     return {"favorite": True}


# # ── scheduled: real run-now ────────────────────────────────────────
# @router.post("/scheduled/{id}/run-now")
# def run_scheduled_now(id: int, db: Session = Depends(get_db),
#                       current_user: User = Depends(get_current_user)):
#     s = db.query(ScheduledExport).filter(
#         ScheduledExport.id == id, ScheduledExport.tenant_id == current_user.tenant_id,
#         ScheduledExport.owner_id == current_user.id).first()
#     if not s:
#         raise HTTPException(404, "Not found")
#     try:
#         svc.deliver_scheduled(db, s)  # synchronous; move to a task queue if exports get large
#     except (svc.ReportError, RuntimeError) as e:
#         raise HTTPException(400, str(e))
#     except Exception:
#         raise HTTPException(502, "Export was generated but email delivery failed. Check SMTP settings.")
#     return {"status": "sent", "scheduled_export_id": s.id, "recipients": s.recipients, "format": s.format}






# app/routes/reports_run_routes.py
# ═══════════════════════════════════════════════════════════════════
# Report generation endpoints (same /reports-module prefix as before).
#   GET  /definitions            report categories + their columns
#   POST /run                    generate a report (table + summary + charts)
#   POST /export                 csv | xlsx | pdf download (consumes quota)
#   GET  /favorites, POST /favorites/toggle
#   POST /scheduled/{id}/run-now REAL delivery (replaces the old stub)
#
# In main.py: app.include_router(reports_run_router, prefix="/api/v1")
# and DELETE the old run_scheduled_now from reports_module_routes.py.
# ═══════════════════════════════════════════════════════════════════

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.reports_module import ExportQuota, SavedReport, ScheduledExport
from app.models.report_favorite import ReportFavorite
from app.models.user import User
from app.routes.report_routes import EXPORT_DAILY_LIMIT, _today_str
from app.services import report_service as svc

router = APIRouter(prefix="/reports-module", tags=["Reports Module"])


class RunRequest(BaseModel):
    report_key: str
    filters: Dict[str, Any] = Field(default_factory=dict)
    columns: Optional[List[str]] = None
    sort_by: Optional[str] = None
    sort_dir: str = Field("desc", pattern="^(asc|desc)$")
    page: int = Field(1, ge=1)
    page_size: int = Field(25, ge=1, le=svc.MAX_PAGE_SIZE)


class ExportRequest(RunRequest):
    format: str = Field("csv", pattern="^(csv|xlsx|pdf)$")
    max_records: int = Field(2000, ge=1, le=svc.EXPORT_HARD_CAP)


class FavoriteToggle(BaseModel):
    saved_report_id: Optional[int] = None
    report_key: Optional[str] = None


def _bad_request(e: Exception):
    raise HTTPException(400, str(e))


@router.get("/definitions")
def definitions(current_user: User = Depends(get_current_user)):
    return svc.describe()


@router.post("/run")
def run(
    payload: RunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        return svc.run_report(
            db,
            current_user,  # Pass the complete User object
            payload.report_key,
            payload.filters,
            payload.columns,
            payload.sort_by,
            payload.sort_dir,
            payload.page,
            payload.page_size,
        )
    except svc.ReportError as e:
        _bad_request(e)


def _consume_quota(db: Session, user: User) -> None:
    """Row-locked so two parallel exports can't both pass the limit.
    Add a UNIQUE(user_id, date) constraint on export_quota too."""
    rec = (
        db.query(ExportQuota)
        .filter(
            ExportQuota.user_id == user.id,
            ExportQuota.date == _today_str(),
        )
        .with_for_update()
        .first()
    )

    if not rec:
        rec = ExportQuota(
            tenant_id=user.tenant_id,
            user_id=user.id,
            date=_today_str(),
            count=0,
        )
        db.add(rec)

    if rec.count >= EXPORT_DAILY_LIMIT:
        db.rollback()
        raise HTTPException(
            429,
            f"Daily export limit reached ({EXPORT_DAILY_LIMIT}/day)",
        )

    rec.count += 1
    db.commit()


@router.post("/export")
def export(
    payload: ExportRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        data, mime, name = svc.export_file(
            db,
            current_user,  # Pass the complete User object
            payload.report_key,
            payload.filters,
            payload.columns,
            payload.sort_by,
            payload.sort_dir,
            payload.format,
            payload.max_records,
        )
    except svc.ReportError as e:
        _bad_request(e)

    _consume_quota(db, current_user)  # only count exports that actually succeeded

    return Response(
        content=data,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="{name}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


# ── favorites (server-side, per user) ──────────────────────────────

@router.get("/favorites")
def list_favorites(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    rows = (
        db.query(ReportFavorite)
        .filter(ReportFavorite.user_id == current_user.id)
        .all()
    )

    return [
        {
            "saved_report_id": r.saved_report_id,
            "report_key": r.report_key,
        }
        for r in rows
    ]


@router.post("/favorites/toggle")
def toggle_favorite(
    payload: FavoriteToggle,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if bool(payload.saved_report_id) == bool(payload.report_key):
        raise HTTPException(
            400,
            "Provide exactly one of saved_report_id or report_key",
        )

    q = db.query(ReportFavorite).filter(
        ReportFavorite.user_id == current_user.id,
        ReportFavorite.saved_report_id == payload.saved_report_id,
        ReportFavorite.report_key == payload.report_key,
    )

    existing = q.first()

    if existing:
        db.delete(existing)
        db.commit()
        return {"favorite": False}

    if payload.saved_report_id:  # must be visible to this user
        sr = (
            db.query(SavedReport)
            .filter(
                SavedReport.id == payload.saved_report_id,
                SavedReport.tenant_id == current_user.tenant_id,
            )
            .first()
        )

        if not sr or not (
            sr.owner_id == current_user.id or sr.is_shared
        ):
            raise HTTPException(404, "Saved report not found")

    elif payload.report_key not in {
        d["key"] for d in svc.describe()
    }:
        raise HTTPException(400, "Unknown report key")

    db.add(
        ReportFavorite(
            tenant_id=current_user.tenant_id,
            user_id=current_user.id,
            saved_report_id=payload.saved_report_id,
            report_key=payload.report_key,
        )
    )

    db.commit()
    return {"favorite": True}


# ── scheduled: real run-now ────────────────────────────────────────

@router.post("/scheduled/{id}/run-now")
def run_scheduled_now(
    id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    s = (
        db.query(ScheduledExport)
        .filter(
            ScheduledExport.id == id,
            ScheduledExport.tenant_id == current_user.tenant_id,
            ScheduledExport.owner_id == current_user.id,
        )
        .first()
    )

    if not s:
        raise HTTPException(404, "Not found")

    try:
        svc.deliver_scheduled(db, s)  # synchronous; move to a task queue if exports get large

    except (svc.ReportError, RuntimeError) as e:
        raise HTTPException(400, str(e))

    except Exception:
        raise HTTPException(
            502,
            "Export was generated but email delivery failed. Check SMTP settings.",
        )

    return {
        "status": "sent",
        "scheduled_export_id": s.id,
        "recipients": s.recipients,
        "format": s.format,
    }
