# """
# Tenant settings & metadata.

# Endpoints:
#     GET    /tenant/me                        — read own tenant (any user)
#     PUT    /tenant/me                        — update name/subdomain (Admin+)
#     PUT    /tenant/branding                  — merge branding JSON (Admin+)
#     PUT    /tenant/settings                  — merge settings JSON (Admin+)
#     POST   /tenant/regenerate-webhook        — new webhook_id (Admin+)
#     GET    /tenant/settings/auto-followup    — read auto-followup (Admin+)
#     PUT    /tenant/settings/auto-followup    — update auto-followup (Admin+)
#     GET    /tenant/all                       — list all tenants (SuperAdmin)
# """

# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from typing import Optional, List
# import secrets

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.config import settings
# from app.core.permissions import require_role
# from app.core.constants import (
#     SUPER_ADMIN_ROLE as SA_CONST,
#     ADMIN_ROLE,
# )
# from app.models.user import User
# from app.models.tenant import Tenant
# from app.schemas.tenant import (
#     AutoFollowupSettingsUpdate,
#     AutoFollowupSettingsResponse,
#     TenantResponse,
#     TenantUpdate,
#     TenantBrandingUpdate,
#     TenantSettingsUpdate,
#     TenantListItem,
# )
# from app.schemas.tenant import TenantCreateWithAdmin, TenantCreateResponse
# from app.services.tenant_service import create_tenant_with_admin, TEMPLATE_TO_INDUSTRIES
# from app.models.industry import Industry, TenantIndustry
# from app.utils.password import generate_temp_password
# from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
# from app.core.security import hash_password
# from app.utils.email import send_tenant_welcome_with_credentials
# from app.models.tenant_document import TenantDocument, DocumentStatus, DocumentType

# router = APIRouter(prefix="/tenant", tags=["Tenant"])



# # ============================================================
# # HELPERS
# # ============================================================

# def _get_own_tenant(db: Session, user: User) -> Tenant:
#     """Get the current user's tenant. 404 if none."""
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     return tenant


# # ============================================================
# # GET MY TENANT
# # ============================================================

# # 

# @router.get("/me", response_model=TenantResponse)
# def get_my_tenant(
#     user: User = Depends(get_current_user),
#     db: Session = Depends(get_db),
# ):
#     """Retrieve current user's tenant information.
    
#     - SuperAdmin and Admin: see webhook_id, webhook_url, api_key
#     - Manager and Executive: webhook fields are hidden (null)
#     """
#     # SuperAdmin has no tenant
#     if not user.tenant_id:
#         return TenantResponse(
#             id=0,
#             name="Platform Admin",
#             subdomain=None,
#             webhook_id=None,
#             webhook_url=None,
#             api_key=None,
#             branding={},
#             settings={},
#             status="superadmin",
#         )

#     tenant = _get_own_tenant(db, user)

#     # ⭐ Only SuperAdmin and Admin can see webhook credentials
#     can_see_secret = user.role in ("super_admin", "admin")

#     webhook_url = None
#     if tenant.webhook_id and can_see_secret:
#         webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}"

#     return TenantResponse(
#         id=tenant.id,
#         name=tenant.name,
#         subdomain=tenant.subdomain,
#         webhook_id=tenant.webhook_id if can_see_secret else None,
#         webhook_url=webhook_url,
#         api_key=tenant.api_key if can_see_secret else None,
#         branding=tenant.branding or {},
#         settings=tenant.settings or {},
#         status=tenant.status,
#         created_at=tenant.created_at,
#     )


# # ⭐ 1. Superadmin ke liye "Get Draft" endpoint
# @router.get("/{tenant_id}/draft")
# def get_tenant_draft_superadmin(
#     tenant_id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(require_role(SA_CONST)),
# ):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     return {"config": tenant.launch_config or {}, "is_onboarded": tenant.is_onboarded}

# # ⭐ 2. Superadmin ke liye "Save Step" endpoint
# @router.put("/{tenant_id}/step-{step_no}")
# def save_tenant_step_superadmin(
#     tenant_id: int,
#     step_no: int,
#     payload: dict, # Yahan aap apna Pydantic schema use kar sakte hain
#     db: Session = Depends(get_db),
#     current_user: User = Depends(require_role(SA_CONST)),
# ):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
        
#     config = dict(tenant.launch_config or {})
#     config[f"step{step_no}"] = payload
#     tenant.launch_config = config
    
#     from sqlalchemy.orm.attributes import flag_modified
#     flag_modified(tenant, "launch_config")
#     db.commit()
#     return {"message": f"Step {step_no} saved", "config": config}

# # ⭐ 3. Superadmin ke liye "Final Launch" endpoint
# @router.post("/{tenant_id}/final-launch")
# def final_launch_superadmin(
#     tenant_id: int,
#     db: Session = Depends(get_db),
#     current_user: User = Depends(require_role(SA_CONST)),
# ):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
        
#     config = tenant.launch_config or {}
#     if not config.get("step1") or not config.get("step2") or not config.get("step3"):
#         raise HTTPException(400, "Incomplete form")

#     step1 = config.get("step1", {})
#     step2 = config.get("step2", {})
#     step3 = config.get("step3", {})
#     step5 = config.get("step5", {})

#     tenant.base_currency = step1.get("currency") # ⭐ Currency Tenant se
#     tenant.timezone = step1.get("timezone")
#     tenant.language = step1.get("language")
#     tenant.industry = step2.get("industry")
#     tenant.business_type = step2.get("business_type")

#     selected_keys = set(step3.get("modules", []))
#     all_modules = db.query(ModuleMaster).all()
    
#     for m in all_modules:
#         if m.parent_key in selected_keys:
#             selected_keys.add(m.key)
            
#     tenant.enabled_modules = list(selected_keys)

#     enabled_features = {}
#     for m_key in selected_keys:
#         module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
#         if module and module.category != "group":
#             feats = db.query(FeatureMaster).filter(FeatureMaster.module_id == module.id).all()
#             enabled_features[m_key] = [f.key for f in feats]
#     tenant.enabled_features = enabled_features

#     custom_stages = step5.get("pipeline_stages", [])
#     if not tenant.settings:
#         tenant.settings = {}
#     tenant.settings["pipeline_stages"] = custom_stages
#     flag_modified(tenant, "settings")

#     tenant.is_onboarded = True
#     db.commit()

#     return {"status": "success", "message": "Workspace launched successfully", "redirect_url": "/dashboard"}

# # ============================================================
# # UPDATE MY TENANT (name, subdomain)
# # ============================================================

# @router.put("/me", response_model=TenantResponse)
# def update_my_tenant(
#     payload: TenantUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Update tenant name or subdomain. Admin+ only."""
#     tenant = _get_own_tenant(db, user)

#     update_data = payload.model_dump(exclude_unset=True)

#     # Check subdomain uniqueness if changing
#     if "subdomain" in update_data and update_data["subdomain"]:
#         existing = (
#             db.query(Tenant)
#             .filter(
#                 Tenant.subdomain == update_data["subdomain"],
#                 Tenant.id != tenant.id,
#             )
#             .first()
#         )
#         if existing:
#             raise HTTPException(400, "Subdomain already taken")

#     for key, value in update_data.items():
#         setattr(tenant, key, value)

#     db.commit()
#     db.refresh(tenant)

#     webhook_url = None
#     if tenant.webhook_id:
#         webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}"

#     return TenantResponse(
#         id=tenant.id,
#         name=tenant.name,
#         subdomain=tenant.subdomain,
#         webhook_id=tenant.webhook_id,
#         webhook_url=webhook_url,
#         api_key=tenant.api_key,
#         branding=tenant.branding or {},
#         settings=tenant.settings or {},
#         status=tenant.status,
#         created_at=tenant.created_at,
#     )


# # ============================================================
# # UPDATE BRANDING (merge JSON)
# # ============================================================

# @router.put("/branding")
# def update_tenant_branding(
#     payload: TenantBrandingUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Merge branding keys into tenant.branding. Admin+ only."""
#     tenant = _get_own_tenant(db, user)

#     current = dict(tenant.branding or {})
#     updates = payload.model_dump(exclude_unset=True)
#     current.update(updates)
#     tenant.branding = current

#     db.commit()
#     db.refresh(tenant)

#     return {"success": True, "branding": tenant.branding}


# # ============================================================
# # UPDATE SETTINGS (merge JSON)
# # ============================================================

# @router.put("/settings")
# def update_tenant_settings(
#     payload: TenantSettingsUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Merge settings keys into tenant.settings. Admin+ only."""
#     tenant = _get_own_tenant(db, user)

#     current = dict(tenant.settings or {})
#     updates = payload.model_dump(exclude_unset=True)
#     current.update(updates)
#     tenant.settings = current

#     db.commit()
#     db.refresh(tenant)

#     return {"success": True, "settings": tenant.settings}


# # ============================================================
# # REGENERATE WEBHOOK
# # ============================================================

# @router.post("/regenerate-webhook")
# def regenerate_webhook(
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Generate a new webhook_id for the tenant. Admin+ only."""
#     tenant = _get_own_tenant(db, user)

#     tenant.webhook_id = f"wh_{secrets.token_urlsafe(16)}"
#     db.commit()
#     db.refresh(tenant)

#     return {
#         "webhook_id": tenant.webhook_id,
#         "webhook_url": f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}",
#     }


# # ============================================================
# # AUTO-FOLLOWUP SETTINGS
# # ============================================================

# @router.get(
#     "/settings/auto-followup",
#     response_model=AutoFollowupSettingsResponse,
# )
# def get_auto_followup_settings(
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Get auto-followup settings for current tenant."""
#     tenant = _get_own_tenant(db, user)

#     return AutoFollowupSettingsResponse(
#         auto_followup_enabled=bool(tenant.auto_followup_enabled),
#         default_followup_sequence_id=tenant.default_followup_sequence_id,
#         default_assignee_id=tenant.default_assignee_id,
#     )


# @router.put(
#     "/settings/auto-followup",
#     response_model=AutoFollowupSettingsResponse,
# )
# def update_auto_followup_settings(
#     payload: AutoFollowupSettingsUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     """Update auto-followup settings."""
#     tenant = _get_own_tenant(db, user)

#     update_data = payload.model_dump(exclude_unset=True)

#     if "auto_followup_enabled" in update_data:
#         tenant.auto_followup_enabled = bool(update_data["auto_followup_enabled"])
#     if "default_followup_sequence_id" in update_data:
#         tenant.default_followup_sequence_id = update_data["default_followup_sequence_id"]
#     if "default_assignee_id" in update_data:
#         tenant.default_assignee_id = update_data["default_assignee_id"]

#     db.commit()
#     db.refresh(tenant)

#     return AutoFollowupSettingsResponse(
#         auto_followup_enabled=bool(tenant.auto_followup_enabled),
#         default_followup_sequence_id=tenant.default_followup_sequence_id,
#         default_assignee_id=tenant.default_assignee_id,
#     )


# # ============================================================
# # LIST ALL TENANTS (SuperAdmin only)
# # ============================================================

# @router.get("/all", response_model=List[TenantListItem])
# def list_all_tenants(
#     search: Optional[str] = None,
#     status: Optional[str] = None,
#     skip: int = Query(0, ge=0),
#     limit: int = Query(100, ge=1, le=500),
#     user: User = Depends(require_role(SA_CONST)),
#     db: Session = Depends(get_db),
# ):
#     """List all tenants on the platform. SuperAdmin only."""
#     query = db.query(Tenant)

#     if search:
#         pattern = f"%{search}%"
#         query = query.filter(
#             (Tenant.name.ilike(pattern)) |
#             (Tenant.subdomain.ilike(pattern))
#         )
#     if status:
#         query = query.filter(Tenant.status == status)

#     tenants = (
#         query
#         .order_by(desc(Tenant.created_at))
#         .offset(skip)
#         .limit(limit)
#         .all()
#     )

#     return [TenantListItem.model_validate(t) for t in tenants]

# # ============================================================
# # CREATE TENANT WITH ADMIN (SuperAdmin)
# # ============================================================

# @router.post("/with-admin", response_model=TenantCreateResponse, status_code=201)
# def create_tenant_with_admin_user(
#     payload: TenantCreateWithAdmin,
#     admin: User = Depends(require_role(SA_CONST)),
#     db: Session = Depends(get_db),
# ):
#     """
#     SuperAdmin creates tenant + admin user + auto-assigns industries + sends welcome email.
    
#     ⭐ Documents are OPTIONAL.
#     - If draft_id provided → all docs must be verified + GST/CIN required
#     - If draft_id NOT provided → skip document validation entirely
#     """
#     # ⭐ Check slug uniqueness
#     if db.query(Tenant).filter(Tenant.subdomain == payload.slug).first():
#         raise HTTPException(400, f"Slug '{payload.slug}' already taken")

#     # ⭐ Check email uniqueness
#     if db.query(User).filter(User.email == payload.admin_email).first():
#         raise HTTPException(400, f"Email '{payload.admin_email}' already registered")

#     # ⭐ Check custom domain uniqueness
#     if payload.custom_domain:
#         if db.query(Tenant).filter(Tenant.custom_domain == payload.custom_domain).first():
#             raise HTTPException(400, f"Custom domain '{payload.custom_domain}' already taken")

#     # ⭐ OPTIONAL: Document validation (only if draft_id provided)
#     documents = []
#     if payload.draft_id:
#         documents = (
#             db.query(TenantDocument)
#             .filter(TenantDocument.draft_id == payload.draft_id)
#             .all()
#         )

#         if not documents:
#             raise HTTPException(
#                 400,
#                 f"No documents found for draft_id '{payload.draft_id}'. "
#                 f"Either upload documents or remove draft_id to skip verification."
#             )

#         # All uploaded documents must be verified
#         unverified = [d for d in documents if d.status != DocumentStatus.VERIFIED]
#         if unverified:
#             pending_types = ", ".join(d.document_type.value for d in unverified)
#             raise HTTPException(
#                 400,
#                 f"Cannot create tenant. Unverified documents: {pending_types}. "
#                 f"All documents must be verified OR remove draft_id to skip."
#             )

#         # If documents provided, GST + CIN required
#         REQUIRED_DOCUMENTS = {DocumentType.GST, DocumentType.CIN}
#         verified_types = {d.document_type for d in documents}
#         missing = REQUIRED_DOCUMENTS - verified_types
#         if missing:
#             missing_str = ", ".join(m.value for m in missing)
#             raise HTTPException(
#                 400,
#                 f"Missing required verified documents: {missing_str}. "
#                 f"Either upload them OR remove draft_id to skip."
#             )

#     try:
#         (tenant, admin_user, temp_password,
#          industry_keys, email_sent, email_error) = create_tenant_with_admin(
#             db,
#             name=payload.name,
#             slug=payload.slug,
#             admin_email=payload.admin_email,
#             admin_full_name=payload.admin_full_name,
#             plan=payload.plan,
#             industry_template=payload.industry_template,
#             tagline=payload.tagline,
#             primary_color=payload.primary_color,
#             accent_color=payload.accent_color,
#             logo_url=payload.logo_url,
#             custom_domain=payload.custom_domain,
#             created_by=admin,
#         )
#         db.flush()

#         # ⭐ Link documents to tenant (only if they exist)
#         if payload.draft_id and documents:
#             db.query(TenantDocument).filter(
#                 TenantDocument.draft_id == payload.draft_id
#             ).update({"tenant_id": tenant.id}, synchronize_session=False)

#         db.commit()
#         db.refresh(tenant)
#         db.refresh(admin_user)
#     except Exception as e:
#         db.rollback()
#         raise HTTPException(500, f"Failed to create tenant: {str(e)}")

#     return TenantCreateResponse(
#         tenant_id=tenant.id,
#         tenant_name=tenant.name,
#         tenant_slug=tenant.subdomain,
#         admin_user_id=admin_user.id,
#         admin_email=admin_user.email,
#         admin_full_name=admin_user.full_name,
#         temp_password=temp_password,
#         email_sent=email_sent,
#         email_error=email_error,
#         industries_assigned=industry_keys,
#     )

# # ============================================================
# # RESEND WELCOME EMAIL (SuperAdmin)
# # ============================================================

# @router.post("/{tenant_id}/resend-welcome")
# def resend_welcome_email(
#     tenant_id: int,
#     admin: User = Depends(require_role(SA_CONST)),
#     db: Session = Depends(get_db),
# ):
#     """Regenerate temp password + resend welcome email."""
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")

#     admin_user = (
#         db.query(User)
#         .filter(User.tenant_id == tenant_id, User.role.in_(["admin", "super_admin"]))
#         .order_by(User.id)
#         .first()
#     )
#     if not admin_user:
#         raise HTTPException(404, "No admin user found for this tenant")

#     temp_password = generate_temp_password(12)
#     admin_user.password_hash = hash_password(temp_password)
#     admin_user.must_change_password = True
#     db.commit()

#     email_sent = False
#     email_error = None
#     try:
#         email_sent = send_tenant_welcome_with_credentials(
#             to_email=admin_user.email,
#             admin_name=admin_user.full_name,
#             tenant_name=tenant.name,
#             temp_password=temp_password,
#         )
#     except Exception as e:
#         email_error = str(e)

#     return {
#         "success": True,
#         "email_sent": email_sent,
#         "email_error": email_error,
#         "temp_password": temp_password,
#         "admin_email": admin_user.email,
#     }


# # ============================================================
# # TEMPLATE → INDUSTRY MAPPING (SuperAdmin, for frontend dropdown)
# # ============================================================

# @router.get("/templates")
# def list_industry_templates(
#     admin: User = Depends(require_role(SA_CONST)),
#     db: Session = Depends(get_db),
# ):
#     """
#     Return all available industries for the New Tenant form.
#     Dynamically reads from the `industries` table.
#     """
#     from app.models.industry import Industry

#     industries = (
#         db.query(Industry)
#         .filter(Industry.is_active == True)
#         .order_by(Industry.order_index, Industry.name)
#         .all()
#     )

#     result = {}
#     for ind in industries:
#         result[ind.key] = {
#             "label": ind.name,
#             "industries": [ind.key],
#         }

#     return result










# # app/api/v1/tenant.py
# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from typing import Optional, List
# import secrets
# import copy

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.config import settings
# from app.core.permissions import require_role
# from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST, ADMIN_ROLE
# from app.models.user import User
# from app.models.tenant import Tenant
# from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
# from app.models.industry import Industry, TenantIndustry
# from app.schemas.tenant import (
#     AutoFollowupSettingsUpdate, AutoFollowupSettingsResponse,
#     TenantResponse, TenantUpdate, TenantBrandingUpdate, TenantSettingsUpdate, TenantListItem,
#     TenantCreateWithAdmin, TenantCreateResponse
# )
# from app.services.tenant_service import create_tenant_with_admin, TEMPLATE_TO_INDUSTRIES
# from app.utils.password import generate_temp_password
# from app.core.security import hash_password
# from app.utils.email import send_tenant_welcome_with_credentials
# from app.models.tenant_document import TenantDocument, DocumentStatus, DocumentType
# from sqlalchemy.orm.attributes import flag_modified

# router = APIRouter(prefix="/tenant", tags=["Tenant"])

# def _get_own_tenant(db: Session, user: User) -> Tenant:
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     return tenant

# # ============================================================
# # GET / UPDATE MY TENANT
# # ============================================================
# @router.get("/me", response_model=TenantResponse)
# def get_my_tenant(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
#     if not user.tenant_id:
#         return TenantResponse(id=0, name="Platform Admin", status="superadmin")
#     tenant = _get_own_tenant(db, user)
#     can_see_secret = user.role in ("super_admin", "admin")
#     webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}" if tenant.webhook_id and can_see_secret else None
#     return TenantResponse(
#         id=tenant.id, name=tenant.name, subdomain=tenant.subdomain,
#         webhook_id=tenant.webhook_id if can_see_secret else None,
#         webhook_url=webhook_url, api_key=tenant.api_key if can_see_secret else None,
#         branding=tenant.branding or {}, settings=tenant.settings or {},
#         status=tenant.status, created_at=tenant.created_at,
#         is_onboarded=tenant.is_onboarded, industry=tenant.industry,
#         business_type=tenant.business_type, currency=tenant.base_currency,
#         timezone=tenant.timezone, language=tenant.language,
#         enabled_modules=tenant.enabled_modules or []
#     )

# @router.put("/me", response_model=TenantResponse)
# def update_my_tenant(payload: TenantUpdate, user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)), db: Session = Depends(get_db)):
#     tenant = _get_own_tenant(db, user)
#     update_data = payload.model_dump(exclude_unset=True)
#     for key, value in update_data.items():
#         setattr(tenant, key, value)
#     db.commit()
#     db.refresh(tenant)
#     return get_my_tenant(user, db)

# # ============================================================
# # CREATE TENANT WITH ADMIN (SuperAdmin)
# # ============================================================
# @router.post("/with-admin", response_model=TenantCreateResponse, status_code=201)
# def create_tenant_with_admin_user(payload: TenantCreateWithAdmin, admin: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
#     if db.query(Tenant).filter(Tenant.subdomain == payload.slug).first():
#         raise HTTPException(400, f"Slug '{payload.slug}' already taken")
#     if db.query(User).filter(User.email == payload.admin_email).first():
#         raise HTTPException(400, f"Email '{payload.admin_email}' already registered")

#     documents = []
#     if payload.draft_id:
#         documents = db.query(TenantDocument).filter(TenantDocument.draft_id == payload.draft_id).all()
#         if not documents:
#             raise HTTPException(400, f"No documents found for draft_id '{payload.draft_id}'.")
#         unverified = [d for d in documents if d.status != DocumentStatus.VERIFIED]
#         if unverified:
#             raise HTTPException(400, "Cannot create tenant. Unverified documents found.")

#     try:
#         (tenant, admin_user, temp_password, industry_keys, email_sent, email_error) = create_tenant_with_admin(
#             db, name=payload.name, slug=payload.slug, admin_email=payload.admin_email,
#             admin_full_name=payload.admin_full_name, plan=payload.plan,
#             industry_template=payload.industry_template, tagline=payload.tagline,
#             primary_color=payload.primary_color, accent_color=payload.accent_color,
#             logo_url=payload.logo_url, custom_domain=payload.custom_domain, created_by=admin,
#         )
#         db.flush()
#         if payload.draft_id and documents:
#             db.query(TenantDocument).filter(TenantDocument.draft_id == payload.draft_id).update({"tenant_id": tenant.id})
#         db.commit()
#         db.refresh(tenant)
#         db.refresh(admin_user)
#     except Exception as e:
#         db.rollback()
#         raise HTTPException(500, f"Failed to create tenant: {str(e)}")

#     return TenantCreateResponse(
#         tenant_id=tenant.id, tenant_name=tenant.name, tenant_slug=tenant.subdomain,
#         admin_user_id=admin_user.id, admin_email=admin_user.email, admin_full_name=admin_user.full_name,
#         temp_password=temp_password, email_sent=email_sent, email_error=email_error, industries_assigned=industry_keys
#     )

# # ============================================================
# # LIST ALL TENANTS (SuperAdmin only)
# # ============================================================
# @router.get("/all", response_model=List[TenantListItem])
# def list_all_tenants(search: Optional[str] = None, status: Optional[str] = None, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), user: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
#     query = db.query(Tenant)
#     if search:
#         pattern = f"%{search}%"
#         query = query.filter((Tenant.name.ilike(pattern)) | (Tenant.subdomain.ilike(pattern)))
#     if status:
#         query = query.filter(Tenant.status == status)
#     tenants = query.order_by(desc(Tenant.created_at)).offset(skip).limit(limit).all()
#     return [TenantListItem.model_validate(t) for t in tenants]

# # ============================================================
# # ⭐ SUPERADMIN LAUNCH CRM FLOW
# # ============================================================
# @router.get("/{tenant_id}/draft")
# def get_tenant_draft_superadmin(tenant_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_role(SA_CONST))):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     return {"config": tenant.launch_config or {}, "is_onboarded": tenant.is_onboarded}

# @router.put("/{tenant_id}/step-{step_no}")
# def save_tenant_step_superadmin(tenant_id: int, step_no: int, payload: dict, db: Session = Depends(get_db), current_user: User = Depends(require_role(SA_CONST))):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     config = dict(tenant.launch_config or {})
#     config[f"step{step_no}"] = payload
#     tenant.launch_config = config
#     flag_modified(tenant, "launch_config")
#     db.commit()
#     return {"message": f"Step {step_no} saved", "config": config}

# @router.post("/{tenant_id}/final-launch")
# def final_launch_superadmin(tenant_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_role(SA_CONST))):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
    
#     config = tenant.launch_config or {}
#     if not config.get("step1") or not config.get("step2") or not config.get("step3"):
#         raise HTTPException(400, "Incomplete form")

#     step1 = config.get("step1", {})
#     step2 = config.get("step2", {})
#     step3 = config.get("step3", {})
#     step5 = config.get("step5", {})

#     # ⭐ Currency yahan se aayegi (dynamic)
#     tenant.base_currency = step1.get("currency") 
#     tenant.timezone = step1.get("timezone")
#     tenant.language = step1.get("language")
#     tenant.industry = step2.get("industry")
#     tenant.business_type = step2.get("business_type")

#     selected_keys = set(step3.get("modules", []))
#     all_modules = db.query(ModuleMaster).all()
#     for m in all_modules:
#         if m.parent_key in selected_keys:
#             selected_keys.add(m.key)
#     tenant.enabled_modules = list(selected_keys)

#     enabled_features = {}
#     for m_key in selected_keys:
#         module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
#         if module and module.category != "group":
#             feats = db.query(FeatureMaster).filter(FeatureMaster.module_id == module.id).all()
#             enabled_features[m_key] = [f.key for f in feats]
#     tenant.enabled_features = enabled_features

#     custom_stages = step5.get("pipeline_stages", [])
#     if not tenant.settings:
#         tenant.settings = {}
#     tenant.settings["pipeline_stages"] = custom_stages
#     flag_modified(tenant, "settings")

#     tenant.is_onboarded = True
#     db.commit()
#     return {"status": "success", "message": "Workspace launched successfully", "redirect_url": "/dashboard"}

# # ============================================================
# # RESEND WELCOME
# # ============================================================
# @router.post("/{tenant_id}/resend-welcome")
# def resend_welcome_email(tenant_id: int, admin: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
#     tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     admin_user = db.query(User).filter(User.tenant_id == tenant_id, User.role.in_(["admin", "super_admin"])).order_by(User.id).first()
#     if not admin_user:
#         raise HTTPException(404, "No admin user found")
#     temp_password = generate_temp_password(12)
#     admin_user.password_hash = hash_password(temp_password)
#     admin_user.must_change_password = True
#     db.commit()
#     email_sent = False
#     email_error = None
#     try:
#         email_sent = send_tenant_welcome_with_credentials(admin_user.email, admin_user.full_name, tenant.name, temp_password)
#     except Exception as e:
#         email_error = str(e)
#     return {"success": True, "email_sent": email_sent, "email_error": email_error, "temp_password": temp_password, "admin_email": admin_user.email}











# app/api/v1/tenant.py
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import Optional, List
import secrets
import copy

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.config import settings
from app.core.permissions import require_role
from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST, ADMIN_ROLE
from app.models.user import User
from app.models.tenant import Tenant
from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
from app.models.industry import Industry, TenantIndustry
from app.schemas.tenant import (
    AutoFollowupSettingsUpdate, AutoFollowupSettingsResponse,
    TenantResponse, TenantUpdate, TenantBrandingUpdate, TenantSettingsUpdate, TenantListItem,
    TenantCreateWithAdmin, TenantCreateResponse
)
from app.services.tenant_service import create_tenant_with_admin, TEMPLATE_TO_INDUSTRIES
from app.utils.password import generate_temp_password
from app.core.security import hash_password
from app.utils.email import send_tenant_welcome_with_credentials
from app.models.tenant_document import TenantDocument, DocumentStatus, DocumentType
from sqlalchemy.orm.attributes import flag_modified

router = APIRouter(prefix="/tenant", tags=["Tenant"])

def _get_own_tenant(db: Session, user: User) -> Tenant:
    if not user.tenant_id:
        raise HTTPException(400, "User has no tenant")
    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    return tenant

# ============================================================
# ⭐ GET TEMPLATES (Yeh missing tha, isliye 404 aa raha tha)
# ============================================================
@router.get("/templates")
def list_industry_templates(
    admin: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    """
    Return all available industries for the New Tenant form.
    Dynamically reads from the `industries` table.
    """
    industries = (
        db.query(Industry)
        .filter(
            Industry.is_active.is_(True),
            Industry.status == "available",
        )
        .order_by(Industry.order_index, Industry.name)
        .all()
    )

    result = {}
    for ind in industries:
        result[ind.key] = {
            "label": ind.name,
            "industries": [ind.key],
        }

    return result


# ============================================================
# GET / UPDATE MY TENANT
# ============================================================
@router.get("/me", response_model=TenantResponse)
def get_my_tenant(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.tenant_id:
        return TenantResponse(id=0, name="Platform Admin", status="superadmin")
    tenant = _get_own_tenant(db, user)
    
    # ⭐ Country nikaalein launch_config se
    launch_config = tenant.launch_config or {}
    step1 = launch_config.get("step1", {})
    tenant_country = step1.get("country") 
    
    can_see_secret = user.role in ("super_admin", "admin")
    webhook_url = f"{settings.WEBHOOK_BASE_URL}/{tenant.webhook_id}" if tenant.webhook_id and can_see_secret else None
    
    return TenantResponse(
        id=tenant.id, name=tenant.name, subdomain=tenant.subdomain,
        webhook_id=tenant.webhook_id if can_see_secret else None,
        webhook_url=webhook_url, api_key=tenant.api_key if can_see_secret else None,
        branding=tenant.branding or {}, settings=tenant.settings or {},
        status=tenant.status, created_at=tenant.created_at,
        is_onboarded=tenant.is_onboarded, industry=tenant.industry,
        business_type=tenant.business_type, currency=tenant.base_currency,
        timezone=tenant.timezone, language=tenant.language,
        enabled_modules=tenant.enabled_modules or [],
        country=tenant_country # ⭐ Yeh bhejein
    )

@router.put("/me", response_model=TenantResponse)
def update_my_tenant(payload: TenantUpdate, user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)), db: Session = Depends(get_db)):
    tenant = _get_own_tenant(db, user)
    update_data = payload.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(tenant, key, value)
    db.commit()
    db.refresh(tenant)
    return get_my_tenant(user, db)

# ============================================================
# CREATE TENANT WITH ADMIN (SuperAdmin)
# ============================================================
@router.post("/with-admin", response_model=TenantCreateResponse, status_code=201)
def create_tenant_with_admin_user(payload: TenantCreateWithAdmin, admin: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
    if db.query(Tenant).filter(Tenant.subdomain == payload.slug).first():
        raise HTTPException(400, f"Slug '{payload.slug}' already taken")
    if db.query(User).filter(User.email == payload.admin_email).first():
        raise HTTPException(400, f"Email '{payload.admin_email}' already registered")

    documents = []
    if payload.draft_id:
        documents = db.query(TenantDocument).filter(TenantDocument.draft_id == payload.draft_id).all()
        if not documents:
            raise HTTPException(400, f"No documents found for draft_id '{payload.draft_id}'.")
        unverified = [d for d in documents if d.status != DocumentStatus.VERIFIED]
        if unverified:
            raise HTTPException(400, "Cannot create tenant. Unverified documents found.")

    try:
        (tenant, admin_user, temp_password, industry_keys, email_sent, email_error) = create_tenant_with_admin(
            db, name=payload.name, slug=payload.slug, admin_email=payload.admin_email,
            admin_full_name=payload.admin_full_name, plan=payload.plan,
            industry_template=payload.industry_template, tagline=payload.tagline,
            primary_color=payload.primary_color, accent_color=payload.accent_color,
            logo_url=payload.logo_url, custom_domain=payload.custom_domain, created_by=admin,
        )
        db.flush()
        if payload.draft_id and documents:
            db.query(TenantDocument).filter(TenantDocument.draft_id == payload.draft_id).update({"tenant_id": tenant.id})
        db.commit()
        db.refresh(tenant)
        db.refresh(admin_user)
    except ValueError as e:
        db.rollback()
        raise HTTPException(400, str(e))
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(500, f"Failed to create tenant: {str(e)}")

    return TenantCreateResponse(
        tenant_id=tenant.id, tenant_name=tenant.name, tenant_slug=tenant.subdomain,
        admin_user_id=admin_user.id, admin_email=admin_user.email, admin_full_name=admin_user.full_name,
        temp_password=temp_password, email_sent=email_sent, email_error=email_error, industries_assigned=industry_keys
    )

# ============================================================
# LIST ALL TENANTS (SuperAdmin only)
# ============================================================
@router.get("/all", response_model=List[TenantListItem])
def list_all_tenants(search: Optional[str] = None, status: Optional[str] = None, skip: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=500), user: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
    query = db.query(Tenant)
    if search:
        pattern = f"%{search}%"
        query = query.filter((Tenant.name.ilike(pattern)) | (Tenant.subdomain.ilike(pattern)))
    if status:
        query = query.filter(Tenant.status == status)
    tenants = query.order_by(desc(Tenant.created_at)).offset(skip).limit(limit).all()
    return [TenantListItem.model_validate(t) for t in tenants]

# ============================================================
# ⭐ SUPERADMIN LAUNCH CRM FLOW
# ============================================================
@router.get("/{tenant_id}/draft")
def get_tenant_draft_superadmin(
    tenant_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_role(SA_CONST)),
):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    # A tenant created from the Super Admin form already has its industry
    # assigned. Seed that selection into the onboarding draft when step 2 has
    # not yet been saved, so Launch CRM does not ask the Super Admin to select
    # the same industry again or risk choosing a different template.
    config = copy.deepcopy(tenant.launch_config or {})
    step2 = config.get("step2")
    if not isinstance(step2, dict) or not step2.get("industry"):
        industry_key = tenant.industry or tenant.industry_template
        if industry_key:
            config["step2"] = {
                **(step2 if isinstance(step2, dict) else {}),
                "industry": industry_key,
                "business_type": tenant.business_type or "",
            }

    return {
        "config": config,
        "is_onboarded": tenant.is_onboarded,
    }

@router.put("/{tenant_id}/step-{step_no}")
def save_tenant_step_superadmin(tenant_id: int, step_no: int, payload: dict, db: Session = Depends(get_db), current_user: User = Depends(require_role(SA_CONST))):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    config = dict(tenant.launch_config or {})
    config[f"step{step_no}"] = payload
    tenant.launch_config = config
    flag_modified(tenant, "launch_config")
    db.commit()
    return {"message": f"Step {step_no} saved", "config": config}

@router.post("/{tenant_id}/final-launch")
def final_launch_superadmin(tenant_id: int, db: Session = Depends(get_db), current_user: User = Depends(require_role(SA_CONST))):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    config = tenant.launch_config or {}
    step1 = config.get("step1") or {}
    step2 = config.get("step2") or {}
    step3 = config.get("step3") or {}
    if not step1 or not step2 or not step3:
        raise HTTPException(status_code=400, detail="Incomplete form")

    industry_key = step2.get("industry")
    if not industry_key:
        raise HTTPException(status_code=400, detail="Industry is required")

    template = (
        db.query(IndustryTemplate)
        .filter(
            IndustryTemplate.key == industry_key,
            IndustryTemplate.is_active == True,
        )
        .first()
    )
    if not template:
        raise HTTPException(
            status_code=404,
            detail=f"Active industry template not found: {industry_key}",
        )

    allowed_keys = {
        item.module_key
        for item in (template.modules or [])
        if item.module_key
    }
    requested_keys = set(step3.get("modules") or [])
    if not requested_keys:
        raise HTTPException(
            status_code=400,
            detail="Select at least one module before continuing",
        )

    disallowed = requested_keys - allowed_keys
    if disallowed:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Selected modules are not available for this industry",
                "modules": sorted(disallowed),
            },
        )

    allowed_modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.is_active == True,
            ModuleMaster.key.in_(allowed_keys),
        )
        .all()
    )
    module_map = {module.key: module for module in allowed_modules}

    missing = requested_keys - set(module_map)
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "One or more selected modules are inactive or unavailable",
                "modules": sorted(missing),
            },
        )

    # Resolve dependencies recursively, without crossing the industry allowlist.
    selected_keys = set(requested_keys)
    pending = list(selected_keys)
    while pending:
        module_key = pending.pop()
        module = module_map.get(module_key)
        if not module:
            continue

        for dependency in (module.dependencies or []):
            if dependency not in allowed_keys:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Module '{module_key}' depends on '{dependency}', but that module "
                        "is not included in this industry's template."
                    ),
                )

            if dependency not in module_map:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Module '{module_key}' depends on inactive or missing module "
                        f"'{dependency}'. Please check the industry template."
                    ),
                )

            if dependency not in selected_keys:
                selected_keys.add(dependency)
                pending.append(dependency)

    industry = (
        db.query(Industry)
        .filter(
            Industry.key == industry_key,
            Industry.is_active == True,
        )
        .first()
    )
    if not industry:
        raise HTTPException(
            status_code=400,
            detail=f"Active industry not found: {industry_key}",
        )

    step5 = config.get("step5") or {}
    tenant.base_currency = step1.get("currency")
    tenant.timezone = step1.get("timezone")
    tenant.language = step1.get("language")
    tenant.industry = industry_key
    # Keep the legacy industry_template field synchronized with the
    # canonical industry key used by qualification and industry-aware logic.
    tenant.industry_template = industry_key
    tenant.business_type = step2.get("business_type")
    tenant.enabled_modules = sorted(selected_keys)

    enabled_features = {}
    selected_modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.key.in_(selected_keys),
            ModuleMaster.is_active == True,
        )
        .all()
    )
    for module in selected_modules:
        if module.category != "group":
            features = (
                db.query(FeatureMaster)
                .filter(
                    FeatureMaster.module_id == module.id,
                    FeatureMaster.is_active == True,
                )
                .all()
            )
            enabled_features[module.key] = [feature.key for feature in features]
    tenant.enabled_features = enabled_features

    custom_stages = step5.get("pipeline_stages", [])
    settings = copy.deepcopy(tenant.settings or {})
    settings["pipeline_stages"] = custom_stages
    tenant.settings = settings
    flag_modified(tenant, "settings")

    industry_link = (
        db.query(TenantIndustry)
        .filter(
            TenantIndustry.tenant_id == tenant.id,
            TenantIndustry.industry_id == industry.id,
        )
        .first()
    )
    if industry_link:
        industry_link.status = "active"
    else:
        db.add(
            TenantIndustry(
                tenant_id=tenant.id,
                industry_id=industry.id,
                granted_by=current_user.id,
                status="active",
            )
        )

    tenant.is_onboarded = True
    db.commit()
    return {"status": "success", "message": "Workspace launched successfully", "redirect_url": "/dashboard"}
# ============================================================
# RESEND WELCOME
# ============================================================
@router.post("/{tenant_id}/resend-welcome")
def resend_welcome_email(tenant_id: int, admin: User = Depends(require_role(SA_CONST)), db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    admin_user = db.query(User).filter(User.tenant_id == tenant_id, User.role.in_(["admin", "super_admin"])).order_by(User.id).first()
    if not admin_user:
        raise HTTPException(404, "No admin user found")
    temp_password = generate_temp_password(12)
    admin_user.password_hash = hash_password(temp_password)
    admin_user.must_change_password = True
    db.commit()
    email_sent = False
    email_error = None
    try:
        email_sent = send_tenant_welcome_with_credentials(admin_user.email, admin_user.full_name, tenant.name, temp_password)
    except Exception as e:
        email_error = str(e)
    return {"success": True, "email_sent": email_sent, "email_error": email_error, "temp_password": temp_password, "admin_email": admin_user.email}
