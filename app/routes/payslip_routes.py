"""Secure finalized payslip listing and PDF download routes."""

from urllib.parse import quote

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.services.payslip_service import (
    build_finalized_payslip_pdf,
    list_finalized_payslips,
)


router = APIRouter(
    prefix="/performance/payslips",
    tags=["Performance & Appraisals"],
)


@router.get("")
def get_finalized_payslips(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List finalized payslips visible to the current user.

    Tenant Admins see finalized payslips for their tenant.
    Executives see only their own finalized payslips.
    Managers and other roles are denied by the service layer.
    """
    return list_finalized_payslips(db=db, actor=user)


@router.get("/{payroll_record_id}/pdf")
def download_finalized_payslip(
    payroll_record_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Download a finalized payslip PDF."""
    pdf_buffer, filename = build_finalized_payslip_pdf(
        db=db,
        actor=user,
        payroll_record_id=payroll_record_id,
    )

    encoded_filename = quote(filename)
    return StreamingResponse(
        pdf_buffer,
        media_type="application/pdf",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{filename}"; '
                f"filename*=UTF-8''{encoded_filename}"
            ),
            "Cache-Control": "private, no-store",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
        },
    )


__all__ = ["router"]
