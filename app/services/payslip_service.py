"""Secure PDF payslip generation for finalized payroll records."""

from io import BytesIO
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    KeepTogether,
)

from app.core.constants import ADMIN_ROLE, EXECUTIVE_ROLE
from app.models.user import User
from app.models.tenant import Tenant
from app.models.payroll_record import PayrollRecord
from app.models.payroll_record_component import PayrollRecordComponent
from app.models.payroll_cycle import PayrollCycle


def _money(value, currency: str) -> str:
    try:
        amount = Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        amount = Decimal("0")
    return f"{currency} {amount:,.2f}"


def _date(value) -> str:
    return value.strftime("%d %b %Y") if value else "—"


def _paragraph(value, style):
    safe = str(value if value not in (None, "") else "—")
    safe = (
        safe.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return Paragraph(safe, style)


def build_finalized_payslip_pdf(db, actor: User, payroll_record_id: int):
    """Return (PDF BytesIO, filename) after strict tenant/role/status checks.

    Tenant Admin may download finalized records for their tenant.
    Executive may download only their own finalized records.
    Managers and all other roles are denied.
    """
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant account is required.")

    if actor.role not in (ADMIN_ROLE, EXECUTIVE_ROLE):
        raise HTTPException(status_code=403, detail="You do not have permission to download payslips.")

    query = db.query(PayrollRecord).filter(
        PayrollRecord.id == payroll_record_id,
        PayrollRecord.tenant_id == actor.tenant_id,
    )

    if actor.role == EXECUTIVE_ROLE:
        query = query.filter(PayrollRecord.user_id == actor.id)

    record = query.first()
    if not record:
        # Do not disclose whether another tenant's or employee's record exists.
        raise HTTPException(status_code=404, detail="Payslip not found.")

    if record.status != "finalized" or not record.finalized_at:
        raise HTTPException(status_code=409, detail="Payslips are available only after payroll is finalized.")

    employee = db.query(User).filter(
        User.id == record.user_id,
        User.tenant_id == actor.tenant_id,
    ).first()
    if not employee:
        raise HTTPException(status_code=404, detail="Employee record not found.")

    tenant = db.query(Tenant).filter(Tenant.id == actor.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Company details not found.")

    cycle = db.query(PayrollCycle).filter(
        PayrollCycle.id == record.payroll_cycle_id,
        PayrollCycle.tenant_id == actor.tenant_id,
    ).first()
    if not cycle:
        raise HTTPException(status_code=404, detail="Payroll period not found.")

    lines = db.query(PayrollRecordComponent).filter(
        PayrollRecordComponent.payroll_record_id == record.id,
        PayrollRecordComponent.tenant_id == actor.tenant_id,
    ).order_by(
        PayrollRecordComponent.component_type.asc(),
        PayrollRecordComponent.line_number.asc(),
        PayrollRecordComponent.id.asc(),
    ).all()

    currency = (record.currency or tenant.base_currency or "INR").upper()
    earnings = [line for line in lines if line.component_type == "earning"]
    deductions = [line for line in lines if line.component_type == "deduction"]

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=17 * mm,
        leftMargin=17 * mm,
        topMargin=15 * mm,
        bottomMargin=16 * mm,
        title=f"Payslip - {employee.full_name} - {cycle.cycle_name}",
        author=tenant.name,
    )

    base = getSampleStyleSheet()
    company_style = ParagraphStyle(
        "CompanyName",
        parent=base["Title"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=23,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#172554"),
        spaceAfter=3,
    )
    subtitle_style = ParagraphStyle(
        "PayslipSubtitle",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        leading=14,
        alignment=TA_CENTER,
        textColor=colors.HexColor("#475569"),
        spaceAfter=10,
    )
    section_style = ParagraphStyle(
        "SectionHeader",
        parent=base["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#1E293B"),
        spaceBefore=7,
        spaceAfter=5,
    )
    small_style = ParagraphStyle(
        "SmallText",
        parent=base["Normal"],
        fontSize=8,
        leading=10,
        textColor=colors.HexColor("#334155"),
    )
    right_style = ParagraphStyle(
        "RightSmall",
        parent=small_style,
        alignment=TA_RIGHT,
    )
    total_style = ParagraphStyle(
        "NetPay",
        parent=base["Normal"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        textColor=colors.HexColor("#0F172A"),
    )

    story = [
        _paragraph(tenant.name, company_style),
        _paragraph("PAYSLIP", subtitle_style),
    ]

    period_text = (
        f"{_date(cycle.period_start)} to {_date(cycle.period_end)}"
    )
    meta = [
        [_paragraph("<b>Payroll period</b>", small_style), _paragraph(period_text, small_style),
         _paragraph("<b>Payment date</b>", small_style), _paragraph(_date(cycle.payment_date), small_style)],
        [_paragraph("<b>Payslip ID</b>", small_style), _paragraph(f"PS-{record.id:06d}", small_style),
         _paragraph("<b>Finalized on</b>", small_style), _paragraph(_date(record.finalized_at.date() if record.finalized_at else None), small_style)],
    ]
    meta_table = Table(meta, colWidths=[28 * mm, 58 * mm, 28 * mm, 55 * mm])
    meta_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([meta_table, Spacer(1, 8)])

    story.append(_paragraph("EMPLOYEE DETAILS", section_style))
    employee_rows = [
        [_paragraph("<b>Employee name</b>", small_style), _paragraph(employee.full_name, small_style),
         _paragraph("<b>Employee ID</b>", small_style), _paragraph(str(employee.id), small_style)],
        [_paragraph("<b>Department</b>", small_style), _paragraph(employee.department, small_style),
         _paragraph("<b>Designation</b>", small_style), _paragraph(employee.designation, small_style)],
    ]
    employee_table = Table(employee_rows, colWidths=[28 * mm, 58 * mm, 28 * mm, 55 * mm])
    employee_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(employee_table)

    attendance_rows = [[
        _paragraph("<b>Working days</b>", small_style),
        _paragraph("<b>Paid days</b>", small_style),
        _paragraph("<b>LOP days</b>", small_style),
        _paragraph("<b>Overtime</b>", small_style),
    ], [
        _paragraph(str(record.working_days), small_style),
        _paragraph(str(record.paid_days), small_style),
        _paragraph(str(record.lop_days), small_style),
        _paragraph(f"{record.overtime_minutes or 0} min", small_style),
    ]]
    attendance_table = Table(attendance_rows, colWidths=[42.25 * mm] * 4)
    attendance_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([
        _paragraph("ATTENDANCE SUMMARY", section_style),
        attendance_table,
    ])

    def component_table(title, selected, empty_message):
        story.append(_paragraph(title, section_style))
        rows = [[
            _paragraph("<b>Component</b>", small_style),
            _paragraph("<b>Description</b>", small_style),
            _paragraph("<b>Amount</b>", right_style),
        ]]
        if selected:
            for item in selected:
                rows.append([
                    _paragraph(item.component_name, small_style),
                    _paragraph(item.description, small_style),
                    _paragraph(_money(item.amount, currency), right_style),
                ])
        else:
            rows.append([
                _paragraph(empty_message, small_style),
                "",
                _paragraph(_money(0, currency), right_style),
            ])
        table = Table(rows, colWidths=[57 * mm, 75 * mm, 52 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
            ("ALIGN", (2, 1), (2, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.append(table)

    component_table("EARNINGS", earnings, "No earning components")
    component_table("DEDUCTIONS", deductions, "No deduction components")

    totals = [
        [_paragraph("<b>Gross earnings</b>", small_style), _paragraph(_money(record.gross_earnings, currency), right_style)],
        [_paragraph("<b>Total deductions</b>", small_style), _paragraph(_money(record.total_deductions, currency), right_style)],
        [_paragraph("NET PAY", total_style), _paragraph(_money(record.net_pay, currency), total_style)],
    ]
    totals_table = Table(totals, colWidths=[132 * mm, 52 * mm])
    totals_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 1), colors.HexColor("#F8FAFC")),
        ("BACKGROUND", (0, 2), (-1, 2), colors.HexColor("#DBEAFE")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#94A3B8")),
        ("LINEABOVE", (0, 2), (-1, 2), 1, colors.HexColor("#64748B")),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story.extend([Spacer(1, 10), totals_table, Spacer(1, 12)])

    payment_note = (
        "Payment reference: Not recorded"
    )
    story.append(_paragraph(payment_note, small_style))
    story.append(Spacer(1, 5))
    story.append(_paragraph(
        "This is a system-generated payslip for the finalized payroll period. "
        "Please contact the Tenant Admin for any payroll clarification.",
        small_style,
    ))

    doc.build(story)
    buffer.seek(0)
    safe_name = "".join(
        ch for ch in employee.full_name if ch.isalnum() or ch in (" ", "-", "_")
    ).strip().replace(" ", "_") or f"employee_{employee.id}"
    filename = f"Payslip_{safe_name}_{cycle.period_year}_{cycle.period_month:02d}.pdf"
    return buffer, filename


def list_finalized_payslips(db, actor: User):
    """List finalized payslips visible to the authenticated employee or Admin.

    Executives receive only their own finalized payroll records. Tenant Admins
    receive finalized records for their tenant. Managers and other roles are
    explicitly denied.
    """
    if not actor.tenant_id:
        raise HTTPException(status_code=403, detail="A tenant account is required.")

    if actor.role not in (ADMIN_ROLE, EXECUTIVE_ROLE):
        raise HTTPException(status_code=403, detail="You do not have permission to view payslips.")

    query = (
        db.query(PayrollRecord, PayrollCycle, User)
        .join(
            PayrollCycle,
            (PayrollCycle.id == PayrollRecord.payroll_cycle_id)
            & (PayrollCycle.tenant_id == PayrollRecord.tenant_id),
        )
        .join(
            User,
            (User.id == PayrollRecord.user_id)
            & (User.tenant_id == PayrollRecord.tenant_id),
        )
        .filter(
            PayrollRecord.tenant_id == actor.tenant_id,
            PayrollRecord.status == "finalized",
            PayrollRecord.finalized_at.isnot(None),
            PayrollCycle.status == "finalized",
        )
    )

    if actor.role == EXECUTIVE_ROLE:
        query = query.filter(PayrollRecord.user_id == actor.id)

    rows = query.order_by(
        PayrollCycle.period_end.desc(),
        PayrollRecord.user_id.asc(),
    ).all()

    result = []
    for record, cycle, employee in rows:
        result.append({
            "id": record.id,
            "tenant_id": record.tenant_id,
            "payroll_cycle_id": record.payroll_cycle_id,
            "user_id": record.user_id,
            "employee_name": employee.full_name,
            "cycle_name": cycle.cycle_name,
            "period_start": cycle.period_start,
            "period_end": cycle.period_end,
            "payment_date": cycle.payment_date,
            "currency": record.currency,
            "working_days": record.working_days,
            "paid_days": record.paid_days,
            "lop_days": record.lop_days,
            "gross_earnings": record.gross_earnings,
            "total_deductions": record.total_deductions,
            "net_pay": record.net_pay,
            "status": record.status,
            "finalized_at": record.finalized_at,
        })
    return result


__all__ = ["build_finalized_payslip_pdf"]
