from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Optional, List
from datetime import datetime

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_role
from app.core.constants import (
    SUPER_ADMIN_ROLE as SA_CONST,
    ADMIN_ROLE,
    MANAGER_ROLE,
)
from app.models.user import User
from app.models.wallet import WalletTransaction
from app.models.system_setting import SystemSettings
from app.schemas.wallet import (
    WalletOut, WalletTransactionOut, AllocateRequest,
    TopupRequest, SpendRequest, WalletSummary, PlatformBalanceOut,
)
from app.services import wallet_service
from app.services.bharat_verify_client import bharat_verify_client 

router = APIRouter(prefix="/wallet", tags=["Wallet"])


@router.get("/me", response_model=WalletOut)
def my_wallet(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wallet = wallet_service._get_or_create_wallet(db, user)
    db.commit()
    db.refresh(wallet)
    return wallet


@router.get("/me/summary", response_model=WalletSummary)
def my_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    summary = wallet_service.get_wallet_summary(db, user)
    db.commit()
    return summary


@router.get("/me/transactions", response_model=List[WalletTransactionOut])
def my_transactions(
    limit: int = Query(100, ge=1, le=500),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(WalletTransaction)
        .filter(WalletTransaction.to_user_id == user.id)
        .order_by(desc(WalletTransaction.created_at))
        .limit(limit).all()
    )


@router.get("/team", response_model=List[WalletSummary])
def team_wallets(
    user: User = Depends(require_role(SA_CONST, ADMIN_ROLE, MANAGER_ROLE)),
    db: Session = Depends(get_db),
):
    query = db.query(User).filter(User.status == "active")

    if user.role == SA_CONST:
        # SuperAdmin → shows all tenant admins
        query = query.filter(User.role == ADMIN_ROLE)
    elif user.role == ADMIN_ROLE:
        query = query.filter(User.tenant_id == user.tenant_id, User.id != user.id)
    else:
        query = query.filter(User.tenant_id == user.tenant_id, User.manager_id == user.id)

    reports = query.all()
    return [wallet_service.get_wallet_summary(db, r) for r in reports]


@router.get("/transactions", response_model=List[WalletTransactionOut])
def tenant_transactions(
    to_user_id: Optional[int] = Query(None),
    transaction_type: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    user: User = Depends(require_role(SA_CONST, ADMIN_ROLE, MANAGER_ROLE)),
    db: Session = Depends(get_db),
):
    q = db.query(WalletTransaction)
    if user.role != SA_CONST:
        q = q.filter(WalletTransaction.tenant_id == user.tenant_id)
    if user.role == MANAGER_ROLE:
        report_ids = [r.id for r in db.query(User).filter(User.manager_id == user.id).all()]
        q = q.filter(WalletTransaction.to_user_id.in_(report_ids + [user.id]))
    if to_user_id:
        q = q.filter(WalletTransaction.to_user_id == to_user_id)
    if transaction_type:
        q = q.filter(WalletTransaction.transaction_type == transaction_type)
    return q.order_by(desc(WalletTransaction.created_at)).limit(limit).all()


@router.post("/allocate", response_model=WalletTransactionOut, status_code=201)
def allocate_wallet(
    payload: AllocateRequest,
    user: User = Depends(require_role(SA_CONST, ADMIN_ROLE, MANAGER_ROLE)),
    db: Session = Depends(get_db),
):
    txn = wallet_service.allocate(
        db, actor=user, to_user_id=payload.to_user_id,
        amount=payload.amount, notes=payload.notes,
    )
    db.commit()
    db.refresh(txn)
    return txn


@router.post("/topup", response_model=WalletTransactionOut, status_code=201)
def topup_wallet(
    payload: TopupRequest,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    """SuperAdmin can add real money to their own wallet."""
    txn = wallet_service.allocate(
        db, actor=user, to_user_id=payload.to_user_id,
        amount=payload.amount, notes=payload.notes or "SuperAdmin topup",
    )
    db.commit()
    db.refresh(txn)
    return txn


@router.post("/spend", response_model=WalletTransactionOut, status_code=201)
def spend_wallet(
    payload: SpendRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    txn = wallet_service.spend(
        db, user=user, amount=payload.amount,
        reference_type=payload.reference_type,
        reference_id=payload.reference_id,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(txn)
    return txn



# ════════════════════════════════════════════════════════════
# PLATFORM BALANCE (BharatEVerify sync — Dynamic JWT)
# ════════════════════════════════════════════════════════════
@router.get("/platform-balance", response_model=PlatformBalanceOut)
def platform_balance(
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    settings_row = db.query(SystemSettings).first()
    if not settings_row:
        settings_row = SystemSettings(id=1, bharat_verify_balance=0)
        db.add(settings_row)
        db.commit()
        db.refresh(settings_row)

    try:
        # ⭐ API call karo aur result check karo
        result = bharat_verify_client.get_wallet_balance()
        
        # Agar API successful hai (yaani timeout/403 nahi aaya), toh DB update karo
        if result.get("success"):
            settings_row.bharat_verify_balance = result["balance"]
            settings_row.bharat_verify_last_synced_at = datetime.utcnow()
            db.commit()
            db.refresh(settings_row)
        else:
            import logging
            logging.getLogger(__name__).warning(f"Sync failed: {result.get('message')}")

    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"BharatEVerify sync error: {e}")

    return PlatformBalanceOut(
        balance=float(settings_row.bharat_verify_balance or 0),
        last_synced_at=settings_row.bharat_verify_last_synced_at,
    )