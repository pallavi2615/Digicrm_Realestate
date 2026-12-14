# app/api/v1/auth.py
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from app.db.database import get_db
from app.core.security import (
    hash_password, verify_password, create_access_token, create_refresh_token,
    generate_reset_token, get_reset_token_expiry, hash_refresh_token, get_refresh_token_expiry,
)
from app.core.deps import get_current_user
from app.core.config import settings
from app.core.permissions import FEATURE_MATRIX
from app.models.user import User
from app.models.tenant import Tenant
from app.models.industry import Industry, TenantIndustry
from app.schemas.auth import (
    SignupRequest, LoginRequest, TokenResponse, AuthResponse,
    ForgotPasswordRequest, ResetPasswordRequest, MessageResponse,
    TenantInfo, RefreshTokenRequest, ChangePasswordRequest,
)
from app.schemas.user import UserResponse
from app.utils.email import send_reset_password_email
from app.services.automation_service import create_default_automation_rules

router = APIRouter(prefix="/auth", tags=["Auth"])

def _save_refresh_token(user: User, refresh_token: str) -> None:
    user.refresh_token = hash_refresh_token(refresh_token)
    user.refresh_token_expires = get_refresh_token_expiry()

# ============================================================
# SIGNUP (Bootstrap only)
# ============================================================
@router.post("/signup", response_model=AuthResponse, status_code=201)
def signup(payload: SignupRequest, db: Session = Depends(get_db)):
    any_user_exists = db.query(User).first()
    if any_user_exists:
        raise HTTPException(403, "Public signup is closed. Contact workspace admin.")

    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(400, "Email already registered")

    tenant = Tenant(
        name="Platform Admin", subdomain="platform",
        settings={}, status="active", is_onboarded=True,
    )
    db.add(tenant)
    db.flush()
    create_default_automation_rules(db, tenant.id)

    user = User(
        full_name=payload.full_name, email=payload.email,
        password_hash=hash_password(payload.password), role="super_admin",
        status="active", tenant_id=tenant.id, email_verified=True,
        must_change_password=False,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    db.refresh(tenant)

    token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
    return AuthResponse(
        user=UserResponse.model_validate(user),
        tokens=TokenResponse(
            access_token=create_access_token(token_data),
            refresh_token=create_refresh_token(token_data),
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        ),
        tenant=TenantInfo(id=tenant.id, name=tenant.name),
    )

# ============================================================
# LOGIN
# ============================================================
@router.post("/signin")
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(401, "Invalid credentials")
    if user.status != "active":
        raise HTTPException(403, "Account inactive")

    user.last_login = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()

    if user.must_change_password:
        temp_token = create_access_token({
            "sub": str(user.id), "purpose": "password_change",
            "role": user.role, "tenant_id": user.tenant_id,
        })
        return {
            "requires_password_change": True,
            "temp_token": temp_token,
            "user": {
                "id": user.id, "email": user.email, "full_name": user.full_name,
                "is_onboarded": bool(tenant.is_onboarded) if tenant else True,
            },
            "message": "You must change your password before continuing",
        }

    token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)
    _save_refresh_token(user, refresh_token)
    db.commit()
    db.refresh(user)

    # Admins of tenants that have not completed CRM setup must enter the
    # onboarding wizard. Regular tenant users do not manage workspace setup.
    needs_onboarding = bool(
        tenant
        and user.role in ("admin", "super_admin")
        and not tenant.is_onboarded
    )

    webhook_url = None
    if tenant and tenant.webhook_id:
        webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}"

    return {
        "user": UserResponse.model_validate(user),
        "tokens": TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        ),
        "tenant": {
            "id": tenant.id,
            "name": tenant.name,
            "is_onboarded": tenant.is_onboarded,
            "enabled_modules": tenant.enabled_modules or [],
            "enabled_features": tenant.enabled_features or {},
            "currency": tenant.base_currency,
            "timezone": tenant.timezone,
            "language": tenant.language,
            "webhook_id": tenant.webhook_id,
            "webhook_url": webhook_url,
            "api_key": tenant.api_key,
        } if tenant else None,
        "requires_onboarding": needs_onboarding,
    }

# ============================================================
# CHANGE PASSWORD, REFRESH, LOGOUT, FORGOT, RESET
# ============================================================
@router.post("/change-password", response_model=MessageResponse)
def change_password(payload: ChangePasswordRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == current_user.id).first()
    if not user: raise HTTPException(404, "User not found")
    user.password_hash = hash_password(payload.new_password)
    user.must_change_password = False
    user.last_password_change = datetime.now(timezone.utc).replace(tzinfo=None)
    user.refresh_token = None
    user.refresh_token_expires = None
    db.commit()
    return MessageResponse(message="Password updated. Please login again.")

@router.post("/refresh", response_model=TokenResponse)
def refresh_tokens(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
    token_hash = hash_refresh_token(payload.refresh_token)
    user = db.query(User).filter(User.refresh_token == token_hash).first()
    if not user: raise HTTPException(401, "Invalid refresh token")
    now = datetime.now(timezone.utc)
    expires = user.refresh_token_expires
    if not expires or now > (expires.replace(tzinfo=timezone.utc) if expires.tzinfo is None else expires):
        user.refresh_token = None
        user.refresh_token_expires = None
        db.commit()
        raise HTTPException(401, "Refresh token expired")
    if user.status != "active": raise HTTPException(403, "Account inactive")
    token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
    new_access = create_access_token(token_data)
    new_refresh = create_refresh_token(token_data)
    _save_refresh_token(user, new_refresh)
    db.commit()
    return TokenResponse(access_token=new_access, refresh_token=new_refresh, expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60)

@router.post("/logout", response_model=MessageResponse)
def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.refresh_token = None
    current_user.refresh_token_expires = None
    db.commit()
    return MessageResponse(message="Logged out successfully")

@router.post("/forgot-password", response_model=MessageResponse)
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email).first()
    generic_message = "We received a request to reset your account password. If an account exists, you will receive a reset link shortly."
    if not user: return MessageResponse(message=generic_message)
    token = generate_reset_token()
    user.reset_token = token
    user.reset_token_expires = get_reset_token_expiry()
    db.commit()
    email_sent = send_reset_password_email(user.email, token, user.full_name)
    if not email_sent: raise HTTPException(500, "Failed to send reset email. Try again later.")
    return MessageResponse(message=generic_message)

@router.post("/reset-password", response_model=MessageResponse)
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.reset_token == payload.token).first()
    if not user or not user.reset_token_expires: raise HTTPException(400, "Invalid or expired token")
    now = datetime.now(timezone.utc)
    expires = user.reset_token_expires
    if now > (expires.replace(tzinfo=timezone.utc) if expires.tzinfo is None else expires): raise HTTPException(400, "Token expired")
    user.password_hash = hash_password(payload.new_password)
    user.reset_token = None
    user.reset_token_expires = None
    user.last_password_change = now.replace(tzinfo=None)
    user.refresh_token = None
    user.refresh_token_expires = None
    db.commit()
    return MessageResponse(message="Password reset successful. Please login again.")

@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return UserResponse.model_validate(current_user)

@router.get("/my-permissions")
def get_my_permissions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user_role = current_user.role
    is_super_admin = user_role == "super_admin"
    tenant = None
    if current_user.tenant_id:
        tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
    enabled_modules = set(tenant.enabled_modules or []) if tenant else set()
    permissions = {mod: roles.get(user_role, []) for mod, roles in FEATURE_MATRIX.items()}
    if not is_super_admin:
        for mod_key in list(permissions.keys()):
            if mod_key not in enabled_modules and mod_key not in ["dashboard", "reports"]:
                permissions[mod_key] = []
    industries = []
    if is_super_admin:
        industries = [r[0] for r in db.query(Industry.key).filter(Industry.is_active == True).all()]
    elif current_user.tenant_id:
        rows = (db.query(Industry.key).join(TenantIndustry, TenantIndustry.industry_id == Industry.id).filter(TenantIndustry.tenant_id == current_user.tenant_id, TenantIndustry.status == "active").all())
        industries = [r[0] for r in rows]
        if not industries and tenant and tenant.industry:
            industries = [tenant.industry]
    nav = {"dashboard": True, "reports": True, "super_admin_section": is_super_admin, "tenants": is_super_admin, "industries_manage": is_super_admin, "industry_packs": is_super_admin, "template_builder": is_super_admin}
    for mod_key in FEATURE_MATRIX.keys():
        nav[mod_key] = True if (is_super_admin or mod_key in enabled_modules) else False
    requires_onboarding = False
    if tenant and user_role in ("super_admin", "admin"):
        requires_onboarding = not tenant.is_onboarded
    return {"role": user_role, "roles": [user_role], "is_super_admin": is_super_admin, "permissions": permissions, "industries": industries, "nav": nav, "requires_onboarding": requires_onboarding, "permissionsKeys": list(permissions.keys())}



# from fastapi import APIRouter, Depends, HTTPException
# from sqlalchemy.orm import Session
# from datetime import datetime, timezone

# from app.db.database import get_db
# from app.core.security import (
#     hash_password, verify_password, create_access_token, create_refresh_token,
#     generate_reset_token, get_reset_token_expiry, hash_refresh_token, get_refresh_token_expiry,
# )
# from app.core.deps import get_current_user
# from app.core.config import settings
# from app.core.permissions import FEATURE_MATRIX
# from app.models.user import User
# from app.models.tenant import Tenant
# from app.models.industry import Industry, TenantIndustry
# from app.schemas.auth import (
#     SignupRequest, LoginRequest, TokenResponse, AuthResponse,
#     ForgotPasswordRequest, ResetPasswordRequest, MessageResponse,
#     TenantInfo, RefreshTokenRequest, ChangePasswordRequest,
# )
# from app.schemas.user import UserResponse
# from app.utils.email import send_reset_password_email
# from app.services.automation_service import create_default_automation_rules

# router = APIRouter(prefix="/auth", tags=["Auth"])


# def _save_refresh_token(user: User, refresh_token: str) -> None:
#     user.refresh_token = hash_refresh_token(refresh_token)
#     user.refresh_token_expires = get_refresh_token_expiry()


# # ============================================================
# # SIGNUP (Bootstrap only)
# # ============================================================
# @router.post("/signup", response_model=AuthResponse, status_code=201)
# def signup(payload: SignupRequest, db: Session = Depends(get_db)):
#     any_user_exists = db.query(User).first()
#     if any_user_exists:
#         raise HTTPException(403, "Public signup is closed. Contact workspace admin.")

#     existing = db.query(User).filter(User.email == payload.email).first()
#     if existing:
#         raise HTTPException(400, "Email already registered")

#     tenant = Tenant(
#         name="Platform Admin", subdomain="platform",
#         settings={}, status="active", is_onboarded=True,  # platform tenant skips onboarding
#     )
#     db.add(tenant)
#     db.flush()
#     create_default_automation_rules(db, tenant.id)

#     user = User(
#         full_name=payload.full_name, email=payload.email,
#         password_hash=hash_password(payload.password), role="super_admin",
#         status="active", tenant_id=tenant.id, email_verified=True,
#         must_change_password=False,
#     )
#     db.add(user)
#     db.commit()
#     db.refresh(user)
#     db.refresh(tenant)

#     token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
#     return AuthResponse(
#         user=UserResponse.model_validate(user),
#         tokens=TokenResponse(
#             access_token=create_access_token(token_data),
#             refresh_token=create_refresh_token(token_data),
#             expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
#         ),
#         tenant=TenantInfo(id=tenant.id, name=tenant.name),
#     )


# # ============================================================
# # LOGIN (with Onboarding Check)
# # ============================================================
# @router.post("/signin")
# def login(payload: LoginRequest, db: Session = Depends(get_db)):
#     user = db.query(User).filter(User.email == payload.email).first()
#     if not user or not verify_password(payload.password, user.password_hash):
#         raise HTTPException(401, "Invalid credentials")
#     if user.status != "active":
#         raise HTTPException(403, "Account inactive")

#     user.last_login = datetime.now(timezone.utc)
#     db.commit()
#     db.refresh(user)

#     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()

#     # Forced password change (first login with the emailed temporary password)
#     if user.must_change_password:
#         temp_token = create_access_token({
#             "sub": str(user.id), "purpose": "password_change",
#             "role": user.role, "tenant_id": user.tenant_id,
#         })
#         return {
#             "requires_password_change": True,
#             "temp_token": temp_token,
#             "user": {
#                 "id": user.id, "email": user.email,
#                 "full_name": user.full_name,
#                 "is_onboarded": bool(tenant.is_onboarded) if tenant else True,
#             },
#             "message": "You must change your password before continuing",
#         }

#     token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
#     access_token = create_access_token(token_data)
#     refresh_token = create_refresh_token(token_data)
#     _save_refresh_token(user, refresh_token)
#     db.commit()
#     db.refresh(user)

#     # ONBOARDING: only workspace admins whose tenant is not launched yet
#     needs_onboarding = False
#     if tenant and not tenant.is_onboarded:
#         if user.role in ("super_admin", "admin"):
#             needs_onboarding = False

#     webhook_url = None
#     if tenant and tenant.webhook_id:
#         webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}"

#     return {
#     "user": UserResponse.model_validate(user),
#     "tokens": TokenResponse(
#         access_token=access_token,
#         refresh_token=refresh_token,
#         expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
#     ),
#     "tenant": {
#         "id": tenant.id,
#         "name": tenant.name,
#         "is_onboarded": tenant.is_onboarded,
#         "enabled_modules": tenant.enabled_modules or [],
#         "enabled_features": tenant.enabled_features or {},
#         "currency": tenant.base_currency ,
#         "timezone": tenant.timezone,
#         "language": tenant.language,
#         "webhook_id": tenant.webhook_id,
#         "webhook_url": webhook_url,
#         "api_key": tenant.api_key,
#     } if tenant else None,
#     "requires_onboarding": needs_onboarding,
# }


# # ============================================================
# # CHANGE PASSWORD (Forced Change)
# # ============================================================
# @router.post("/change-password", response_model=MessageResponse)
# def change_password(
#     payload: ChangePasswordRequest,
#     current_user: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ):
#     user = db.query(User).filter(User.id == current_user.id).first()
#     if not user:
#         raise HTTPException(404, "User not found")

#     user.password_hash = hash_password(payload.new_password)
#     user.must_change_password = False
#     user.last_password_change = datetime.now(timezone.utc).replace(tzinfo=None)
#     user.refresh_token = None
#     user.refresh_token_expires = None
#     db.commit()

#     return MessageResponse(message="Password updated. Please login again.")


# # ============================================================
# # REFRESH TOKEN
# # ============================================================
# @router.post("/refresh", response_model=TokenResponse)
# def refresh_tokens(payload: RefreshTokenRequest, db: Session = Depends(get_db)):
#     token_hash = hash_refresh_token(payload.refresh_token)
#     user = db.query(User).filter(User.refresh_token == token_hash).first()
#     if not user:
#         raise HTTPException(401, "Invalid refresh token")

#     now = datetime.now(timezone.utc)
#     expires = user.refresh_token_expires
#     if not expires or now > (expires.replace(tzinfo=timezone.utc) if expires.tzinfo is None else expires):
#         user.refresh_token = None
#         user.refresh_token_expires = None
#         db.commit()
#         raise HTTPException(401, "Refresh token expired")

#     if user.status != "active":
#         raise HTTPException(403, "Account inactive")

#     token_data = {"sub": str(user.id), "role": user.role, "tenant_id": user.tenant_id}
#     new_access = create_access_token(token_data)
#     new_refresh = create_refresh_token(token_data)
#     _save_refresh_token(user, new_refresh)
#     db.commit()

#     return TokenResponse(
#         access_token=new_access, refresh_token=new_refresh,
#         expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
#     )


# # ============================================================
# # LOGOUT
# # ============================================================
# @router.post("/logout", response_model=MessageResponse)
# def logout(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
#     current_user.refresh_token = None
#     current_user.refresh_token_expires = None
#     db.commit()
#     return MessageResponse(message="Logged out successfully")


# # ============================================================
# # FORGOT PASSWORD
# # ============================================================
# @router.post("/forgot-password", response_model=MessageResponse)
# def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
#     user = db.query(User).filter(User.email == payload.email).first()
#     generic_message = (
#         "We received a request to reset your DigiCRM account password. "
#         "If an account with this email exists, you will receive a reset link shortly."
#     )
#     if not user:
#         return MessageResponse(message=generic_message)

#     token = generate_reset_token()
#     user.reset_token = token
#     user.reset_token_expires = get_reset_token_expiry()
#     db.commit()

#     email_sent = send_reset_password_email(user.email, token, user.full_name)
#     if not email_sent:
#         raise HTTPException(500, "Failed to send reset email. Try again later.")

#     return MessageResponse(message=generic_message)


# # ============================================================
# # RESET PASSWORD
# # ============================================================
# @router.post("/reset-password", response_model=MessageResponse)
# def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
#     user = db.query(User).filter(User.reset_token == payload.token).first()
#     if not user or not user.reset_token_expires:
#         raise HTTPException(400, "Invalid or expired token")

#     now = datetime.now(timezone.utc)
#     expires = user.reset_token_expires
#     if now > (expires.replace(tzinfo=timezone.utc) if expires.tzinfo is None else expires):
#         raise HTTPException(400, "Token expired")

#     user.password_hash = hash_password(payload.new_password)
#     user.reset_token = None
#     user.reset_token_expires = None
#     user.last_password_change = now.replace(tzinfo=None)
#     user.refresh_token = None
#     user.refresh_token_expires = None
#     db.commit()

#     return MessageResponse(message="Password reset successful. Please login again.")


# # ============================================================
# # ME
# # ============================================================
# @router.get("/me", response_model=UserResponse)
# def me(current_user: User = Depends(get_current_user)):
#     return UserResponse.model_validate(current_user)


# # ============================================================
# # MY PERMISSIONS
# # ============================================================
# # app/api/v1/auth.py me my-permissions function ko is se replace karo

# @router.get("/my-permissions")
# def get_my_permissions(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
#     user_role = current_user.role
#     is_super_admin = user_role == "super_admin"
    
#     tenant = None
#     if current_user.tenant_id:
#         tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()

#     # 1. Dynamic Enabled Modules
#     enabled_modules = set(tenant.enabled_modules or []) if tenant else set()
    
#     # 2. Dynamic Permissions (Base permissions from FEATURE_MATRIX)
#     permissions = {mod: roles.get(user_role, []) for mod, roles in FEATURE_MATRIX.items()}
    
#     # Agar super admin nahi hai, toh sirf enabled modules ki permissions do
#     if not is_super_admin:
#         for mod_key in list(permissions.keys()):
#             # Agar module enable nahi hai, toh permissions khali kar do (except core modules)
#             if mod_key not in enabled_modules and mod_key not in ["dashboard", "reports"]:
#                 permissions[mod_key] = []

#     # 3. Dynamic Industries
#     industries = []
#     if is_super_admin:
#         industries = [r[0] for r in db.query(Industry.key).filter(Industry.is_active == True).all()]
#     elif current_user.tenant_id:
#         rows = (
#             db.query(Industry.key)
#             .join(TenantIndustry, TenantIndustry.industry_id == Industry.id)
#             .filter(TenantIndustry.tenant_id == current_user.tenant_id, TenantIndustry.status == "active")
#             .all()
#         )
#         industries = [r[0] for r in rows]
        
#         # Fallback: Agar DB me link nahi hai par tenant.industry set hai
#         if not industries and tenant and tenant.industry:
#             industries = [tenant.industry]

#     # 4. Dynamic Navigation (Frontend Sidebar)
#     # Yahan hum FEATURE_MATRIX ke saare modules loop karenge
#     nav = {
#         "dashboard": True,
#         "reports": True,
#         "super_admin_section": is_super_admin,
#         "tenants": is_super_admin,
#         "industries_manage": is_super_admin,
#         "industry_packs": is_super_admin,
#         "template_builder": is_super_admin,
#     }

#     # Har module ke liye nav flag set karo (True agar enabled hai)
#     for mod_key in FEATURE_MATRIX.keys():
#         # Agar super_admin hai, ya module enabled hai
#         if is_super_admin or mod_key in enabled_modules:
#             nav[mod_key] = True
#         else:
#             nav[mod_key] = False

#     requires_onboarding = False
#     if tenant and user_role in ("super_admin", "admin"):
#         requires_onboarding = not tenant.is_onboarded

#     return {
#         "role": user_role, 
#         "roles": [user_role],   
#         "is_super_admin": is_super_admin,
#         "permissions": permissions, 
#         "industries": industries, 
#         "nav": nav,
#         "requires_onboarding": requires_onboarding,
#         "permissionsKeys": list(permissions.keys()),
#     }