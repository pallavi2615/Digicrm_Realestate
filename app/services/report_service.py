# # app/services/report_service.py
# # ═══════════════════════════════════════════════════════════════════
# # Generic report engine. Takes a ReportDef + filters and returns rows,
# # summary metrics and chart data; also builds CSV / XLSX / PDF files and
# # delivers scheduled exports by email.
# #
# # Takes tenant_id (not a User) so the scheduler can call it without a
# # request context.
# # ═══════════════════════════════════════════════════════════════════
# from __future__ import annotations

# import csv
# import io
# import os
# import smtplib
# from datetime import date, datetime, time, timedelta, timezone
# from decimal import Decimal
# # from enum import Enum
# from importlib import import_module
# from typing import Any, Optional
# from xml.sax.saxutils import escape
# from zoneinfo import ZoneInfo

# from sqlalchemy import String, asc, cast, desc, func, or_
# from sqlalchemy.orm import Session, joinedload

# from app.services.report_registry import REPORTS, Col, ReportDef
# MAX_PAGE_SIZE = 200
# EXPORT_HARD_CAP = 50_000
# REPORT_TZ = ZoneInfo(os.getenv("REPORT_TZ", "Asia/Kolkata"))


# class ReportError(ValueError):
#     """Bad report key / filter. Routes turn this into HTTP 400."""


# # ── helpers ────────────────────────────────────────────────────────
# def get_def(key: str) -> ReportDef:
#     d = REPORTS.get(key)
#     if not d:
#         raise ReportError(f"Unknown report '{key}'")
#     return d


# def _model(d: ReportDef):
#     mod, cls = d.model_path.split(":")
#     return getattr(import_module(mod), cls)


# def _add_months(d, n: int):
#     y, m = divmod(d.month - 1 + n, 12)
#     y += d.year
#     m += 1
#     day = d.day
#     while True:  # clamp 31 -> 30/28 etc.
#         try:
#             return d.replace(year=y, month=m, day=day)
#         except ValueError:
#             day -= 1


# def resolve_dates(preset: Optional[str], date_from: Optional[str] = None,
#                   date_to: Optional[str] = None, today: Optional[date] = None):
#     """Returns (start, end_exclusive) as naive datetimes, or (None, None)."""
#     today = today or datetime.now(REPORT_TZ).date()
#     p = preset or "all_time"
#     one = timedelta(days=1)
#     if p == "today":
#         s, e = today, today + one
#     elif p == "this_week":
#         s = today - timedelta(days=today.weekday()); e = s + timedelta(days=7)
#     elif p == "this_month":
#         s = today.replace(day=1); e = _add_months(s, 1)
#     elif p == "last_month":
#         e = today.replace(day=1); s = _add_months(e, -1)
#     elif p == "this_quarter":
#         s = date(today.year, 3 * ((today.month - 1) // 3) + 1, 1); e = _add_months(s, 3)
#     elif p == "this_year":
#         s = date(today.year, 1, 1); e = date(today.year + 1, 1, 1)
#     elif p == "custom":
#         try:
#             s = date.fromisoformat(date_from) if date_from else None
#             e = date.fromisoformat(date_to) + one if date_to else None
#         except ValueError:
#             raise ReportError("Dates must be YYYY-MM-DD")
#         if s and e and s >= e:
#             raise ReportError("'From' date must be before 'To' date")
#     elif p == "all_time":
#         return None, None
#     else:
#         raise ReportError(f"Unknown date preset '{p}'")
#     f = lambda x: datetime.combine(x, time.min) if x else None
#     return f(s), f(e)


# def _get(row: Any, path: str):
#     v = row
#     for part in path.split("."):
#         v = getattr(v, part, None)
#         if v is None:
#             return None
#     return v


# def _ser(v: Any):
#     if isinstance(v, Decimal):
#         return float(v)
#     if isinstance(v, (datetime, date)):
#         return v.isoformat()
#     if isinstance(v, Enum):
#         return v.value
#     return v


# def _pick_columns(d: ReportDef, requested: Optional[list[str]]) -> list[Col]:
#     by_key = {c.key: c for c in d.columns}
#     chosen = [by_key[k] for k in (requested or []) if k in by_key]
#     return chosen or [c for c in d.columns if c.default]


# def _filtered(db: Session, d: ReportDef, M, tenant_id: int, filters: dict):
#     tcol = getattr(M, d.tenant_attr, None)
#     if tcol is None:  # fail closed rather than leak across tenants
#         raise ReportError(f"{M.__name__} has no '{d.tenant_attr}' column")
#     q = db.query(M).filter(tcol == tenant_id)

#     start, end = resolve_dates(filters.get("date_preset"), filters.get("date_from"), filters.get("date_to"))
#     dcol = getattr(M, d.date_attr)
#     if start:
#         q = q.filter(dcol >= start)
#     if end:
#         q = q.filter(dcol < end)

#     owner = str(filters.get("owner") or "").strip()
#     if owner and d.owner_attr:
#         if not owner.isdigit():
#             raise ReportError("Owner filter expects a user ID")
#         q = q.filter(getattr(M, d.owner_attr) == int(owner))

#     status = str(filters.get("status") or "").strip()
#     if status and d.status_attr:
#         q = q.filter(func.lower(cast(getattr(M, d.status_attr), String)) == status.lower())

#     term = str(filters.get("search") or "").strip()
#     if term and d.search_attrs:
#         like = f"%{term}%"
#         q = q.filter(or_(*[getattr(M, a).ilike(like) for a in d.search_attrs]))
#     return q


# def _fetch_rows(d, M, fq, cols, sort_by, sort_dir, offset, limit):
#     sortable = {c.key: c.attr for c in d.columns if "." not in c.attr}
#     sort_attr = sortable.get(sort_by or "", d.default_sort)
#     order = desc if sort_dir != "asc" else asc
#     q = fq
#     for c in cols:  # eager-load related columns like account.name
#         if "." in c.attr:
#             q = q.options(joinedload(getattr(M, c.attr.split(".")[0])))
#     q = q.order_by(order(getattr(M, sort_attr)), order(M.id)).offset(offset).limit(limit)
#     return [{c.key: _ser(_get(r, c.attr)) for c in cols} for r in q.all()]


# # ── public: run ────────────────────────────────────────────────────
# def describe(key: Optional[str] = None):
#     def one(d: ReportDef):
#         return {
#             "key": d.key, "label": d.label,
#             "has_status": bool(d.status_attr), "has_owner": bool(d.owner_attr),
#             "default_filters": d.default_filters or {},
#             "columns": [{"key": c.key, "label": c.label, "type": c.type, "default": c.default,
#                          "sortable": "." not in c.attr} for c in d.columns],
#         }
#     return [one(d) for d in REPORTS.values()]


# def run_report(db: Session, tenant_id: int, key: str, filters: dict,
#                columns: Optional[list[str]] = None, sort_by: Optional[str] = None,
#                sort_dir: str = "desc", page: int = 1, page_size: int = 25) -> dict:
#     d = get_def(key)
#     M = _model(d)
#     page_size = max(1, min(page_size, MAX_PAGE_SIZE))
#     page = max(1, page)
#     cols = _pick_columns(d, columns)
#     fq = _filtered(db, d, M, tenant_id, filters or {})

#     total = fq.order_by(None).count()
#     rows = _fetch_rows(d, M, fq, cols, sort_by, sort_dir, (page - 1) * page_size, page_size)

#     metrics = [{"label": "Total records", "value": total, "format": "number"}]
#     if d.sum_attr:
#         s = float(fq.order_by(None).with_entities(func.coalesce(func.sum(getattr(M, d.sum_attr)), 0)).scalar() or 0)
#         metrics.append({"label": d.sum_label, "value": s, "format": "money"})
#         metrics.append({"label": "Average", "value": round(s / total, 2) if total else 0, "format": "money"})

#     by_status = []
#     if d.status_attr:
#         scol = getattr(M, d.status_attr)
#         for v, n in (fq.order_by(None).with_entities(scol, func.count()).group_by(scol)
#                      .order_by(func.count().desc()).limit(12).all()):
#             by_status.append({"label": str(_ser(v) or "Unspecified"), "value": n})

#     dcol = getattr(M, d.date_attr)
#     y, m = func.extract("year", dcol), func.extract("month", dcol)  # Postgres/MySQL; not SQLite
#     monthly = (fq.order_by(None).with_entities(y, m, func.count()).group_by(y, m)
#                .order_by(y.desc(), m.desc()).limit(12).all())
#     by_month = [{"label": f"{int(yy)}-{int(mm):02d}", "value": n} for yy, mm, n in reversed(monthly)]

#     return {
#         "columns": [{"key": c.key, "label": c.label, "type": c.type} for c in cols],
#         "rows": rows, "total": total, "page": page, "page_size": page_size,
#         "summary": metrics, "charts": {"by_status": by_status, "by_month": by_month},
#     }


# # ── public: exports ────────────────────────────────────────────────
# def _safe_csv(v):
#     # Stop spreadsheet formula injection (=cmd|..., +, -, @)
#     if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
#         return "'" + v
#     return "" if v is None else v


# def export_file(db: Session, tenant_id: int, key: str, filters: dict, columns: Optional[list[str]],
#                 sort_by: Optional[str], sort_dir: str, fmt: str, max_records: int = 2000):
#     """Returns (bytes, mime_type, filename)."""
#     d = get_def(key)
#     M = _model(d)
#     cols = _pick_columns(d, columns)
#     limit = max(1, min(max_records, EXPORT_HARD_CAP))
#     fq = _filtered(db, d, M, tenant_id, filters or {})
#     rows = _fetch_rows(d, M, fq, cols, sort_by, sort_dir, 0, limit)
#     stamp = datetime.now(REPORT_TZ).strftime("%Y%m%d-%H%M")
#     base = f"{d.key}-{stamp}"
#     headers = [c.label for c in cols]
#     table = [[r[c.key] for c in cols] for r in rows]

#     if fmt == "csv":
#         buf = io.StringIO()
#         w = csv.writer(buf)
#         w.writerow(headers)
#         for r in table:
#             w.writerow([_safe_csv(v) for v in r])
#         # utf-8-sig so Excel opens Hindi / non-ASCII text correctly
#         return buf.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", f"{base}.csv"

#     if fmt == "xlsx":
#         from openpyxl import Workbook
#         from openpyxl.styles import Font
#         wb = Workbook(); ws = wb.active; ws.title = d.label[:31]
#         ws.append(headers)
#         for cell in ws[1]:
#             cell.font = Font(bold=True)
#         for r in table:
#             ws.append([_safe_csv(v) for v in r])
#         for i, h in enumerate(headers, 1):
#             width = max([len(str(h))] + [len(str(r[i - 1] or "")) for r in table[:200]])
#             ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width + 2, 48)
#         ws.freeze_panes = "A2"
#         out = io.BytesIO(); wb.save(out)
#         return (out.getvalue(),
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", f"{base}.xlsx")

#     if fmt == "pdf":
#         return _pdf(d, headers, table, len(rows), filters or {}), "application/pdf", f"{base}.pdf"

#     raise ReportError("Format must be csv, xlsx or pdf")


# def _pdf(d: ReportDef, headers, table, count, filters) -> bytes:
#     from reportlab.lib import colors
#     from reportlab.lib.pagesizes import A4, landscape
#     from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
#     from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

#     out = io.BytesIO()
#     doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=24, rightMargin=24,
#                             topMargin=28, bottomMargin=28, title=d.label)
#     ss = getSampleStyleSheet()
#     cell = ParagraphStyle("c", parent=ss["BodyText"], fontSize=7, leading=9)
#     head = ParagraphStyle("h", parent=cell, textColor=colors.white, fontName="Helvetica-Bold")
#     applied = ", ".join(f"{k}: {v}" for k, v in filters.items() if v) or "none"
#     story = [
#         Paragraph(escape(d.label), ss["Title"]),
#         Paragraph(escape(f"Generated {datetime.now(REPORT_TZ):%d %b %Y %H:%M} · {count} records · Filters: {applied}"), ss["Normal"]),
#         Spacer(1, 10),
#     ]
#     data = [[Paragraph(escape(h), head) for h in headers]]
#     for r in table:
#         data.append([Paragraph(escape("" if v is None else str(v)), cell) for v in r])
#     width = (landscape(A4)[0] - 48) / max(1, len(headers))
#     t = Table(data, colWidths=[width] * len(headers), repeatRows=1)
#     t.setStyle(TableStyle([
#         ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1d4ed8")),
#         ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f1f5f9")]),
#         ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
#         ("VALIGN", (0, 0), (-1, -1), "TOP"),
#     ]))
#     story.append(t)
#     doc.build(story)
#     return out.getvalue()


# # ── delivery + scheduling ──────────────────────────────────────────
# def send_email(to: list[str], subject: str, body: str, attachment: tuple[str, str, bytes]):
#     host = os.getenv("SMTP_HOST")
#     if not host:
#         raise RuntimeError("SMTP_HOST is not configured")
#     name, mime, data = attachment
#     msg = EmailMessage()
#     msg["From"] = os.getenv("SMTP_FROM", os.getenv("SMTP_USER", "reports@localhost"))
#     msg["To"] = ", ".join(to)
#     msg["Subject"] = subject
#     msg.set_content(body)
#     maintype, subtype = mime.split(";")[0].split("/")
#     msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
#     with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", "587"))) as s:
#         s.starttls()
#         if os.getenv("SMTP_USER"):
#             s.login(os.getenv("SMTP_USER"), os.getenv("SMTP_PASSWORD", ""))
#         s.send_message(msg)


# def deliver_scheduled(db: Session, sched) -> None:
#     """Generate + email one ScheduledExport. Raises on failure."""
#     from app.models.reports_module import SavedReport
#     sr = db.query(SavedReport).filter(SavedReport.id == sched.saved_report_id,
#                                       SavedReport.tenant_id == sched.tenant_id).first()
#     if not sr:
#         raise ReportError("Saved report no longer exists")
#     data, mime, name = export_file(db, sched.tenant_id, sr.report_key, sr.filters or {}, sr.columns,
#                                    sr.sort_by, sr.sort_dir or "desc", sched.format, sched.max_records)
#     send_email(sched.recipients, f"Report: {sr.name}",
#                f"Attached is your {sched.frequency} export of '{sr.name}'.", (name, mime, data))
#     sched.last_run_at = datetime.now(timezone.utc)
#     db.commit()


# def _latest_slot(start: datetime, now: datetime, freq: str) -> Optional[datetime]:
#     if now < start:
#         return None
#     if freq in ("daily", "weekly"):
#         step = 1 if freq == "daily" else 7
#         k = (now - start).days // step
#         slot = start + timedelta(days=k * step)
#         return slot if slot <= now else slot - timedelta(days=step)
#     step = 1 if freq == "monthly" else 12
#     n = ((now.year - start.year) * 12 + now.month - start.month) // step * step
#     slot = _add_months(start, n)
#     return slot if slot <= now else _add_months(start, n - step)


# def is_due(sched, now: Optional[datetime] = None) -> bool:
#     now = (now or datetime.now(REPORT_TZ)).astimezone(REPORT_TZ)
#     start_date = sched.start_date or sched.created_at.astimezone(REPORT_TZ).date().isoformat()
#     hh, mm = (sched.start_time or "08:00").split(":")
#     start = datetime.combine(date.fromisoformat(start_date), time(int(hh), int(mm)), tzinfo=REPORT_TZ)
#     slot = _latest_slot(start, now, sched.frequency)
#     if slot is None:
#         return False
#     return sched.last_run_at is None or sched.last_run_at.astimezone(REPORT_TZ) < slot


# def run_due_exports(db: Session) -> int:
#     """Call every minute from APScheduler / Celery beat / cron."""
#     from app.models.reports_module import ScheduledExport
#     sent = 0
#     for s in db.query(ScheduledExport).filter(ScheduledExport.is_active == True).all():  # noqa: E712
#         if is_due(s):
#             try:
#                 deliver_scheduled(db, s)
#                 sent += 1
#             except Exception as exc:  # keep going; log and move on
#                 db.rollback()
#                 print(f"[scheduled export {s.id}] failed: {exc}")
#     return sent




# app/services/report_service.py
# ================================================================
# Generic report engine. Takes a ReportDef + filters and returns rows,
# summary metrics and chart data; also builds CSV / XLSX / PDF files
# and delivers scheduled exports by email.
#
# Takes tenant_id (not a User) so the scheduler can call it without
# a request context.
# ================================================================

from __future__ import annotations

import csv
import io
import os

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from email.message import EmailMessage
from enum import Enum
from importlib import import_module
from typing import Any, Optional
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from sqlalchemy import String, asc, cast, desc, func, or_
from sqlalchemy.orm import Session, joinedload

from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.core.scoping import _team_user_ids
from app.models.user import User
from app.services.report_registry import REPORTS, Col, ReportDef
from app.services.tenant_email_service import get_tenant_smtp_config
from app.utils.email import send_tenant_email


MAX_PAGE_SIZE = 200
EXPORT_HARD_CAP = 50_000
REPORT_TZ = ZoneInfo(os.getenv("REPORT_TZ", "Asia/Kolkata"))


class ReportError(ValueError):
    """Bad report key / filter. Routes turn this into HTTP 400."""


# ================================================================
# HELPERS
# ================================================================

def get_def(key: str) -> ReportDef:
    d = REPORTS.get(key)

    if not d or key == "campaigns":
        raise ReportError(f"Unknown report '{key}'")

    return d


def _model(d: ReportDef):
    mod, cls = d.model_path.split(":")
    return getattr(import_module(mod), cls)


def _effective_filters(
    d: ReportDef,
    filters: Optional[dict] = None,
) -> dict:
    """
    Merge registry default filters with frontend filters.

    Registry defaults are applied automatically.

    Deals are always restricted to Won Leads.
    The frontend cannot override this restriction.
    """

    effective = dict(d.default_filters or {})
    effective.update(filters or {})

    # Business rule:
    # Deal reports must contain only Won Leads.
    if d.key == "deals":
        effective["status"] = "won"

    return effective


def _add_months(d, n: int):
    y, m = divmod(d.month - 1 + n, 12)
    y += d.year
    m += 1
    day = d.day

    while True:
        try:
            return d.replace(year=y, month=m, day=day)
        except ValueError:
            day -= 1


def resolve_dates(
    preset: Optional[str],
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    today: Optional[date] = None,
):
    """Returns (start, end_exclusive) as naive datetimes, or (None, None)."""

    today = today or datetime.now(REPORT_TZ).date()
    p = preset or "all_time"
    one = timedelta(days=1)

    if p == "today":
        s, e = today, today + one

    elif p == "this_week":
        s = today - timedelta(days=today.weekday())
        e = s + timedelta(days=7)

    elif p == "this_month":
        s = today.replace(day=1)
        e = _add_months(s, 1)

    elif p == "last_month":
        e = today.replace(day=1)
        s = _add_months(e, -1)

    elif p == "this_quarter":
        s = date(
            today.year,
            3 * ((today.month - 1) // 3) + 1,
            1,
        )
        e = _add_months(s, 3)

    elif p == "this_year":
        s = date(today.year, 1, 1)
        e = date(today.year + 1, 1, 1)

    elif p == "custom":
        try:
            s = date.fromisoformat(date_from) if date_from else None
            e = date.fromisoformat(date_to) + one if date_to else None

        except ValueError:
            raise ReportError("Dates must be YYYY-MM-DD")

        if s and e and s >= e:
            raise ReportError("'From' date must be before 'To' date")

    elif p == "all_time":
        return None, None

    else:
        raise ReportError(f"Unknown date preset '{p}'")

    f = lambda x: datetime.combine(x, time.min) if x else None

    return f(s), f(e)


def _get(row: Any, path: str):
    v = row

    for part in path.split("."):
        v = getattr(v, part, None)

        if v is None:
            return None

    return v


def _ser(v: Any):
    if isinstance(v, Decimal):
        return float(v)

    if isinstance(v, (datetime, date)):
        return v.isoformat()

    if isinstance(v, Enum):
        return v.value

    return v


def _pick_columns(
    d: ReportDef,
    requested: Optional[list[str]],
) -> list[Col]:

    by_key = {c.key: c for c in d.columns}

    chosen = [
        by_key[k]
        for k in (requested or [])
        if k in by_key
    ]

    return chosen or [
        c for c in d.columns if c.default
    ]


# ================================================================
# QUERY BUILDING AND FILTERING
# ================================================================

def _filtered(
    db: Session,
    d: ReportDef,
    M,
    user: User,
    filters: dict,
):
    # Tenant isolation: fail closed if the model has no tenant column.
    tcol = getattr(M, d.tenant_attr, None)

    if tcol is None:
        raise ReportError(
            f"{M.__name__} has no '{d.tenant_attr}' column"
        )

    # Super Admin can inspect all tenants, or select one tenant explicitly.
    # Every other role is hard-bound to their own tenant; a client-supplied
    # tenant_id filter can never widen their access.
    if user.role == SUPER_ADMIN_ROLE:
        q = db.query(M)
        selected_tenant = str(filters.get("tenant_id") or "").strip()
        if selected_tenant:
            if not selected_tenant.isdigit():
                raise ReportError("Tenant filter expects a tenant ID")
            q = q.filter(tcol == int(selected_tenant))
    else:
        if not user.tenant_id:
            raise ReportError("User has no tenant")
        q = db.query(M).filter(tcol == user.tenant_id)

    # Role-based row visibility. These are applied before every aggregate,
    # count, chart, page query, and export because all use this base query.
    if d.key == "invoices":
        if user.role not in (SUPER_ADMIN_ROLE, ADMIN_ROLE):
            raise ReportError("Only Admin and Super Admin can access invoice reports")

    elif d.key == "meetings":
        creator_col = getattr(M, "created_by", None)
        if creator_col is None:
            raise ReportError(f"{M.__name__} has no 'created_by' column")
        if user.role == EXECUTIVE_ROLE:
            q = q.filter(creator_col == user.id)
        elif user.role == MANAGER_ROLE:
            team_ids = _team_user_ids(db, user)
            q = q.filter(creator_col.in_(team_ids))
        elif user.role not in (SUPER_ADMIN_ROLE, ADMIN_ROLE):
            raise ReportError("You do not have permission to view meeting reports")

    elif user.role == EXECUTIVE_ROLE:
        # Match the CRM's record ownership rules for the relevant categories.
        owner_field = {
            "accounts_contacts": "owner_id",
            "deals": "assigned_to",
            "quotes": "created_by",
        }.get(d.key)
        if owner_field:
            owner_col = getattr(M, owner_field, None)
            if owner_col is None:
                raise ReportError(
                    f"{M.__name__} has no '{owner_field}' ownership column"
                )
            q = q.filter(owner_col == user.id)

    elif user.role == MANAGER_ROLE:
        owner_field = {
            "accounts_contacts": "owner_id",
            "deals": "assigned_to",
            "quotes": "created_by",
        }.get(d.key)
        if owner_field:
            owner_col = getattr(M, owner_field, None)
            if owner_col is None:
                raise ReportError(
                    f"{M.__name__} has no '{owner_field}' ownership column"
                )
            team_ids = _team_user_ids(db, user)
            q = q.filter(or_(owner_col.in_(team_ids), owner_col.is_(None)))

    elif user.role not in (SUPER_ADMIN_ROLE, ADMIN_ROLE):
        raise ReportError(f"Unknown role: {user.role}")

    # Date filter
    start, end = resolve_dates(
        filters.get("date_preset"),
        filters.get("date_from"),
        filters.get("date_to"),
    )

    dcol = getattr(M, d.date_attr, None)

    if dcol is None:
        raise ReportError(
            f"{M.__name__} has no '{d.date_attr}' date column"
        )

    if start:
        q = q.filter(dcol >= start)

    if end:
        q = q.filter(dcol < end)

    # Owner filter
    owner = str(filters.get("owner") or "").strip()

    if owner and d.owner_attr:
        if not owner.isdigit():
            raise ReportError("Owner filter expects a user ID")

        owner_col = getattr(M, d.owner_attr, None)

        if owner_col is None:
            raise ReportError(
                f"{M.__name__} has no '{d.owner_attr}' owner column"
            )

        q = q.filter(owner_col == int(owner))

    # Status filter
    status = str(filters.get("status") or "").strip()

    if status and d.status_attr:
        status_col = getattr(M, d.status_attr, None)

        if status_col is None:
            raise ReportError(
                f"{M.__name__} has no '{d.status_attr}' status column"
            )

        q = q.filter(
            func.lower(cast(status_col, String)) == status.lower()
        )

    # Free-text search
    term = str(filters.get("search") or "").strip()

    if term and d.search_attrs:
        search_columns = []

        for attr in d.search_attrs:
            column = getattr(M, attr, None)

            if column is None:
                raise ReportError(
                    f"{M.__name__} has no search column '{attr}'"
                )

            search_columns.append(column.ilike(f"%{term}%"))

        q = q.filter(or_(*search_columns))

    return q


# ================================================================
# ROW FETCHING
# ================================================================

def _fetch_rows(
    d,
    M,
    fq,
    cols,
    sort_by,
    sort_dir,
    offset,
    limit,
):
    # Only registered columns can be selected for sorting.
    sortable = {
        c.key: c.attr
        for c in d.columns
        if "." not in c.attr
    }

    sort_attr = sortable.get(
        sort_by or "",
        d.default_sort,
    )

    sort_column = getattr(M, sort_attr, None)

    if sort_column is None:
        raise ReportError(
            f"Invalid default sort column '{sort_attr}' "
            f"for model '{M.__name__}'"
        )

    order = asc if sort_dir == "asc" else desc

    q = fq

    # Eager-load related columns if defined in the registry.
    for c in cols:
        if "." in c.attr:
            relationship = c.attr.split(".")[0]

            if not hasattr(M, relationship):
                raise ReportError(
                    f"Invalid relationship '{relationship}' "
                    f"for model '{M.__name__}'"
                )

            q = q.options(
                joinedload(getattr(M, relationship))
            )

    id_column = getattr(M, "id", None)

    if id_column is not None:
        q = q.order_by(
            order(sort_column),
            order(id_column),
        )
    else:
        q = q.order_by(order(sort_column))

    q = q.offset(offset).limit(limit)

    return [
        {
            c.key: _ser(_get(r, c.attr))
            for c in cols
        }
        for r in q.all()
    ]


# ================================================================
# PUBLIC: REPORT DEFINITIONS
# ================================================================

def describe(key: Optional[str] = None):

    def one(d: ReportDef):
        return {
            "key": d.key,
            "label": d.label,
            "has_status": bool(d.status_attr),
            "has_owner": bool(d.owner_attr),
            "default_filters": d.default_filters or {},
            "columns": [
                {
                    "key": c.key,
                    "label": c.label,
                    "type": c.type,
                    "default": c.default,
                    "sortable": "." not in c.attr,
                }
                for c in d.columns
            ],
        }

    if key:
        return one(get_def(key))

    # Campaigns remain available in their own CRM module, but are temporarily
    # hidden from the Reports module. Do not remove them from report_registry.
    return [
        one(d)
        for d in REPORTS.values()
        if d.key != "campaigns"
    ]


# ================================================================
# PUBLIC: RUN REPORT
# ================================================================

def run_report(
    db: Session,
    user: User,
    key: str,
    filters: dict,
    columns: Optional[list[str]] = None,
    sort_by: Optional[str] = None,
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 25,
) -> dict:

    d = get_def(key)
    M = _model(d)

    page_size = max(
        1,
        min(page_size, MAX_PAGE_SIZE),
    )

    page = max(1, page)

    cols = _pick_columns(d, columns)

    # Apply registry defaults and mandatory business rules.
    effective_filters = _effective_filters(
        d,
        filters,
    )

    fq = _filtered(
        db,
        d,
        M,
        user,
        effective_filters,
    )

    total = fq.order_by(None).count()

    rows = _fetch_rows(
        d,
        M,
        fq,
        cols,
        sort_by,
        sort_dir,
        (page - 1) * page_size,
        page_size,
    )

    # Summary metrics
    metrics = [
        {
            "label": "Total records",
            "value": total,
            "format": "number",
        }
    ]

    if d.sum_attr:
        sum_column = getattr(M, d.sum_attr, None)

        if sum_column is None:
            raise ReportError(
                f"{M.__name__} has no summary column '{d.sum_attr}'"
            )

        s = float(
            fq.order_by(None)
            .with_entities(
                func.coalesce(func.sum(sum_column), 0)
            )
            .scalar()
            or 0
        )

        metrics.append({
            "label": d.sum_label,
            "value": s,
            "format": "money",
        })

        metrics.append({
            "label": "Average",
            "value": round(s / total, 2) if total else 0,
            "format": "money",
        })

    # Status chart
    by_status = []

    if d.status_attr:
        scol = getattr(M, d.status_attr, None)

        if scol is None:
            raise ReportError(
                f"{M.__name__} has no status column '{d.status_attr}'"
            )

        status_rows = (
            fq.order_by(None)
            .with_entities(scol, func.count())
            .group_by(scol)
            .order_by(func.count().desc())
            .limit(12)
            .all()
        )

        for value, count in status_rows:
            by_status.append({
                "label": str(_ser(value) or "Unspecified"),
                "value": count,
            })

    # Monthly chart
    dcol = getattr(M, d.date_attr)

    y = func.extract("year", dcol)
    m = func.extract("month", dcol)

    monthly = (
        fq.order_by(None)
        .with_entities(y, m, func.count())
        .group_by(y, m)
        .order_by(y.desc(), m.desc())
        .limit(12)
        .all()
    )

    by_month = [
        {
            "label": f"{int(yy)}-{int(mm):02d}",
            "value": count,
        }
        for yy, mm, count in reversed(monthly)
    ]

    return {
        "columns": [
            {
                "key": c.key,
                "label": c.label,
                "type": c.type,
            }
            for c in cols
        ],
        "rows": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
        "summary": metrics,
        "charts": {
            "by_status": by_status,
            "by_month": by_month,
        },
    }


# ================================================================
# PUBLIC: EXPORTS
# ================================================================

def _safe_csv(v):
    # Stop spreadsheet formula injection.
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@"):
        return "'" + v

    return "" if v is None else v


def export_file(
    db: Session,
    user: User,
    key: str,
    filters: dict,
    columns: Optional[list[str]],
    sort_by: Optional[str],
    sort_dir: str,
    fmt: str,
    max_records: int = 2000,
):
    """Returns (bytes, mime_type, filename)."""

    d = get_def(key)
    M = _model(d)

    cols = _pick_columns(d, columns)

    limit = max(
        1,
        min(max_records, EXPORT_HARD_CAP),
    )

    # Use exactly the same filter rules as report viewing.
    effective_filters = _effective_filters(
        d,
        filters,
    )

    fq = _filtered(
        db,
        d,
        M,
        user,
        effective_filters,
    )

    rows = _fetch_rows(
        d,
        M,
        fq,
        cols,
        sort_by,
        sort_dir,
        0,
        limit,
    )

    stamp = datetime.now(REPORT_TZ).strftime(
        "%Y%m%d-%H%M"
    )

    base = f"{d.key}-{stamp}"

    headers = [
        c.label
        for c in cols
    ]

    table = [
        [r[c.key] for c in cols]
        for r in rows
    ]

    # CSV
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)

        w.writerow(headers)

        for r in table:
            w.writerow([
                _safe_csv(v)
                for v in r
            ])

        return (
            buf.getvalue().encode("utf-8-sig"),
            "text/csv; charset=utf-8",
            f"{base}.csv",
        )

    # XLSX
    if fmt == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = d.label[:31]

        ws.append(headers)

        for cell in ws[1]:
            cell.font = Font(bold=True)

        for r in table:
            ws.append([
                _safe_csv(v)
                for v in r
            ])

        for i, h in enumerate(headers, 1):
            width = max(
                [len(str(h))]
                + [
                    len(str(r[i - 1] or ""))
                    for r in table[:200]
                ]
            )

            ws.column_dimensions[
                ws.cell(1, i).column_letter
            ].width = min(width + 2, 48)

        ws.freeze_panes = "A2"

        out = io.BytesIO()
        wb.save(out)

        return (
            out.getvalue(),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"{base}.xlsx",
        )

    # PDF
    if fmt == "pdf":
        return (
            _pdf(
                d,
                headers,
                table,
                len(rows),
                effective_filters,
            ),
            "application/pdf",
            f"{base}.pdf",
        )

    raise ReportError(
        "Format must be csv, xlsx or pdf"
    )


def _pdf(
    d: ReportDef,
    headers,
    table,
    count,
    filters,
) -> bytes:

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import (
        ParagraphStyle,
        getSampleStyleSheet,
    )
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    out = io.BytesIO()

    doc = SimpleDocTemplate(
        out,
        pagesize=landscape(A4),
        leftMargin=24,
        rightMargin=24,
        topMargin=28,
        bottomMargin=28,
        title=d.label,
    )

    ss = getSampleStyleSheet()

    cell = ParagraphStyle(
        "c",
        parent=ss["BodyText"],
        fontSize=7,
        leading=9,
    )

    head = ParagraphStyle(
        "h",
        parent=cell,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    applied = ", ".join(
        f"{k}: {v}"
        for k, v in filters.items()
        if v
    ) or "none"

    story = [
        Paragraph(
            escape(d.label),
            ss["Title"],
        ),
        Paragraph(
            escape(
                f"Generated {datetime.now(REPORT_TZ):%d %b %Y %H:%M} "
                f"· {count} records · Filters: {applied}"
            ),
            ss["Normal"],
        ),
        Spacer(1, 10),
    ]

    data = [
        [
            Paragraph(escape(h), head)
            for h in headers
        ]
    ]

    for r in table:
        data.append([
            Paragraph(
                escape("" if v is None else str(v)),
                cell,
            )
            for v in r
        ])

    width = (
        landscape(A4)[0] - 48
    ) / max(1, len(headers))

    t = Table(
        data,
        colWidths=[width] * len(headers),
        repeatRows=1,
    )

    t.setStyle(
        TableStyle([
            (
                "BACKGROUND",
                (0, 0),
                (-1, 0),
                colors.HexColor("#1d4ed8"),
            ),
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [
                    colors.white,
                    colors.HexColor("#f1f5f9"),
                ],
            ),
            (
                "GRID",
                (0, 0),
                (-1, -1),
                0.25,
                colors.HexColor("#cbd5e1"),
            ),
            (
                "VALIGN",
                (0, 0),
                (-1, -1),
                "TOP",
            ),
        ])
    )

    story.append(t)

    doc.build(story)

    return out.getvalue()


# ================================================================
# DELIVERY + SCHEDULING
# ================================================================

def send_email(
    to: list[str],
    subject: str,
    body: str,
    attachment: tuple[str, str, bytes],
    smtp_config: dict,
) -> None:
    """Send a scheduled report using the explicitly supplied tenant SMTP."""
    recipients = [
        str(address).strip()
        for address in (to or [])
        if address and str(address).strip()
    ]
    if not recipients:
        raise ReportError("Scheduled report has no valid recipient email addresses")

    name, mime, data = attachment
    delivered = send_tenant_email(
        to_email=", ".join(recipients),
        subject=subject,
        html_body=f"<p>{escape(body)}</p>",
        text_body=body,
        smtp_config=smtp_config,
        attachment=(name, mime, data),
    )
    if not delivered:
        raise ReportError("Scheduled report email could not be delivered using tenant SMTP")


def deliver_scheduled(db: Session, sched) -> None:
    """Generate and email one ScheduledExport using its tenant's verified SMTP."""
    from app.models.reports_module import SavedReport

    tenant_id = getattr(sched, "tenant_id", None)
    if not tenant_id:
        raise ReportError("Scheduled export is not associated with a tenant")

    sr = (
        db.query(SavedReport)
        .filter(
            SavedReport.id == sched.saved_report_id,
            SavedReport.tenant_id == tenant_id,
        )
        .first()
    )
    if not sr:
        raise ReportError("Saved report no longer exists for this tenant")

    schedule_owner = db.query(User).filter(User.id == sched.owner_id).first()
    if not schedule_owner:
        raise ReportError("Scheduled report owner no longer exists")
    if schedule_owner.tenant_id != tenant_id:
        raise ReportError("Scheduled report owner does not belong to this tenant")

    # Only verified, enabled SMTP credentials belonging to this tenant are used.
    # There is deliberately no fallback to platform SMTP.
    try:
        smtp_config = get_tenant_smtp_config(db, tenant_id)
    except Exception as exc:
        raise ReportError(f"Tenant SMTP is unavailable: {exc}") from exc

    data, mime, name = export_file(
        db,
        schedule_owner,
        sr.report_key,
        sr.filters or {},
        sr.columns,
        sr.sort_by,
        sr.sort_dir or "desc",
        sched.format,
        sched.max_records,
    )

    send_email(
        sched.recipients,
        f"Report: {sr.name}",
        f"Attached is your {sched.frequency} export of '{sr.name}'.",
        (name, mime, data),
        smtp_config,
    )

    # Advance the schedule only after successful delivery.
    sched.last_run_at = datetime.now(timezone.utc)
    db.commit()


def _latest_slot(
    start: datetime,
    now: datetime,
    freq: str,
) -> Optional[datetime]:

    if now < start:
        return None

    if freq in ("daily", "weekly"):
        step = 1 if freq == "daily" else 7

        k = (now - start).days // step

        slot = start + timedelta(days=k * step)

        return (
            slot
            if slot <= now
            else slot - timedelta(days=step)
        )

    step = 1 if freq == "monthly" else 12

    n = (
        (
            (now.year - start.year) * 12
            + now.month - start.month
        )
        // step
        * step
    )

    slot = _add_months(start, n)

    return (
        slot
        if slot <= now
        else _add_months(start, n - step)
    )


def is_due(
    sched,
    now: Optional[datetime] = None,
) -> bool:

    now = (
        now or datetime.now(REPORT_TZ)
    ).astimezone(REPORT_TZ)

    start_date = (
        sched.start_date
        or sched.created_at.astimezone(REPORT_TZ).date().isoformat()
    )

    hh, mm = (
        sched.start_time or "08:00"
    ).split(":")

    start = datetime.combine(
        date.fromisoformat(start_date),
        time(int(hh), int(mm)),
        tzinfo=REPORT_TZ,
    )

    slot = _latest_slot(
        start,
        now,
        sched.frequency,
    )

    if slot is None:
        return False

    return (
        sched.last_run_at is None
        or sched.last_run_at.astimezone(REPORT_TZ) < slot
    )


def run_due_exports(db: Session) -> int:
    """Call every minute from APScheduler / Celery beat / cron."""

    from app.models.reports_module import ScheduledExport

    sent = 0

    for s in (
        db.query(ScheduledExport)
        .filter(ScheduledExport.is_active == True)
        .all()
    ):  # noqa: E712

        if is_due(s):
            try:
                deliver_scheduled(db, s)
                sent += 1

            except Exception as exc:
                # Keep going; log and move on.
                db.rollback()

                print(
                    f"[scheduled export {s.id}] failed: {exc}"
                )

    return sent
