# # # app/api/v1/onboarding.py
# # from fastapi import APIRouter, Depends, HTTPException
# # from sqlalchemy.orm import Session
# # import copy

# # from app.db.database import get_db
# # from app.models.user import User
# # from app.models.tenant import Tenant
# # from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
# # from app.models.industry import Industry, TenantIndustry
# # from app.core.deps import get_current_user
from app.services.tenant_onboarding_service import activate_modules_for_tenant
# # from app.schemas.onboarding import (
# #     BusinessRegionSchema, IndustrySchema, ModulesSchema,
# #     BrandSchema, TeamAutomationSchema, LaunchWorkspaceResponse,
# #     ModuleCreate, FeatureCreate
# # )

# # router = APIRouter(prefix="/onboarding", tags=["Onboarding"])

# # INDUSTRY_BUSINESS_TYPES = {
# #     "financial_services": ["DSA", "Microfinance", "Gold Loan", "NBFC", "Co-Operative Bank"],
# #     "real_estate": ["Builder / Developer", "Broker", "Channel Partner", "Rental / PG"],
# #     "healthcare": ["Hospital", "Clinic", "Diagnostic Lab", "Pharmacy"],
# #     "default": ["B2B", "B2C", "B2B2C", "Services / Agency", "Marketplace", "Other"]
# # }

# # COUNTRY_CURRENCY_MAP = {
# #     "United Kingdom": "GBP",
# #     "India": "INR",
# #     "United States": "USD",
# #     "United Arab Emirates": "AED",
# #     "Canada": "CAD",
# #     "Australia": "AUD",
# #     "Germany": "EUR",
# #     "France": "EUR",
# #     "Singapore": "SGD",
# # }


# # def get_tenant_draft(db: Session, user: User):
# #     if not user.tenant_id:
# #         raise HTTPException(400, "User has no tenant")
# #     if user.role not in ("super_admin", "admin"):
# #         raise HTTPException(403, "Only workspace admin can complete onboarding")
# #     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
# #     if not tenant:
# #         raise HTTPException(404, "Tenant not found")
# #     if not tenant.launch_config:
# #         tenant.launch_config = {}
# #     return tenant


# # @router.get("/master/countries")
# # def get_countries(db: Session = Depends(get_db)):
# #     countries = db.query(CountryMaster).filter(CountryMaster.is_active == True).all()
# #     return [
# #         {
# #             "name": c.name, 
# #             "currency": c.currency or "USD",
# #             "timezone": c.timezone or "UTC", 
# #             "timezones": c.timezones or [c.timezone or "UTC"],
# #             "language": c.language or "English", 
# #             "languages": c.languages or [c.language or "English"],
# #             "phone_code": c.phone_code or "+1",
# #             "date_format": c.date_format or "DD/MM/YYYY",   # ⭐ NEW
# #         }
# #         for c in countries
# #     ]


# # @router.get("/master/modules")
# # def get_modules(db: Session = Depends(get_db)):
# #     """Launch CRM form ke liye — Groups + Modules dono return karo"""
# #     modules = db.query(ModuleMaster).filter(ModuleMaster.is_active == True).order_by(ModuleMaster.sort_order).all()
# #     result = []
# #     for m in modules:
# #         features = db.query(FeatureMaster).filter(
# #             FeatureMaster.module_id == m.id, FeatureMaster.is_active == True
# #         ).all()
# #         result.append({
# #             "key": m.key, "name": m.name, "description": m.description,
# #             "icon": m.icon, "category": m.category, "is_core": m.is_core,
# #             "default_enabled": m.default_enabled,
# #             "dependencies": m.dependencies or [],  # ⭐ SAFE: None handle
# #             "parent_key": m.parent_key, "url_path": m.url_path,
# #             "features": [{"key": f.key, "name": f.name, "description": f.description} for f in features]
# #         })
# #     return result


# # @router.post("/admin/modules")
# # def create_module(payload: ModuleCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     if current_user.role != "super_admin":
# #         raise HTTPException(403, "Only SuperAdmin")
# #     if db.query(ModuleMaster).filter(ModuleMaster.key == payload.key).first():
# #         raise HTTPException(400, "Module key exists")
# #     m = ModuleMaster(**payload.model_dump())
# #     db.add(m)
# #     db.commit()
# #     return {"message": "Module added", "id": m.id}


# # @router.post("/admin/features")
# # def create_feature(payload: FeatureCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     if current_user.role != "super_admin":
# #         raise HTTPException(403, "Only SuperAdmin")
# #     module = db.query(ModuleMaster).filter(ModuleMaster.key == payload.module_key).first()
# #     if not module:
# #         raise HTTPException(404, "Module not found")
# #     f = FeatureMaster(module_id=module.id, key=payload.key, name=payload.name, description=payload.description)
# #     db.add(f)
# #     db.commit()
# #     return {"message": "Feature added", "id": f.id}


# # @router.get("/draft")
# # def get_draft(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     return {"config": tenant.launch_config, "is_onboarded": tenant.is_onboarded}


# # @router.put("/step-1")
# # def save_step_1(payload: BusinessRegionSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     country_data = db.query(CountryMaster).filter(CountryMaster.name == payload.country).first()
# #     currency = country_data.currency if country_data else "USD"
# #     timezone = payload.timezone or (country_data.timezone if country_data else "UTC")
# #     language = payload.preferred_language or (country_data.language if country_data else "English")
# #     if country_data and not payload.phone:
# #         payload.phone = country_data.phone_code

# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step1"] = {**payload.model_dump(), "currency": currency, "timezone": timezone, "language": language}
# #     tenant.launch_config = config
# #     tenant.name = payload.workspace_name
# #     db.commit()
# #     return {
# #         "message": "Step 1 saved", "config": config,
# #         "autofilled": {
# #             "currency": currency,
# #             "timezones": country_data.timezones if country_data else ["UTC"],
# #             "languages": country_data.languages if country_data else ["English"],
# #         }
# #     }


# # @router.put("/step-2")
# # def save_step_2(payload: IndustrySchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step2"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 2 saved", "config": config}


# # @router.put("/step-3")
# # def save_step_3(payload: ModulesSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     """Yaha hum user ke select kiye hue modules ko save karte hain (groups as-is)"""
# #     tenant = get_tenant_draft(db, current_user)
# #     requested = set(payload.modules)
# #     all_modules = db.query(ModuleMaster).all()
    
# #     # ⭐ Auto-include dependencies (par group ko nahi)
# #     changed = True
# #     while changed:
# #         changed = False
# #         for m in all_modules:
# #             if m.key in requested:
# #                 # ⭐ SAFE: None / empty list dono handle
# #                 deps = m.dependencies or []
# #                 for dep in deps:
# #                     if dep not in requested:
# #                         requested.add(dep)
# #                         changed = True

# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step3"] = {"modules": list(requested)}
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 3 saved", "config": config}


# # @router.put("/step-4")
# # def save_step_4(payload: BrandSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step4"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 4 saved", "config": config}


# # @router.put("/step-5")
# # def save_step_5(payload: TeamAutomationSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step5"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 5 saved", "config": config}

# # # app/api/v1/onboarding.py

# # @router.post("/final-launch", response_model=LaunchWorkspaceResponse)
# # def final_launch(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     if tenant.is_onboarded:
# #         raise HTTPException(400, "Already onboarded")

# #     config = tenant.launch_config
# #     if not config.get("step1") or not config.get("step2") or not config.get("step3"):
# #         raise HTTPException(400, "Incomplete form")

# #     step1 = config.get("step1", {})
# #     step2 = config.get("step2", {})
# #     step3 = config.get("step3", {})
# #     step5 = config.get("step5", {})

# #     # 1. Save basic info
# #     tenant.currency = step1.get("currency")
# #     tenant.timezone = step1.get("timezone")
# #     tenant.language = step1.get("language")
# #     tenant.industry = step2.get("industry")
# #     tenant.business_type = step2.get("business_type")

# #     # 2. Save Modules (Jo user ne Step 3 me select kiye)
# #     selected_keys = set(step3.get("modules", []))
# #     all_modules = db.query(ModuleMaster).all()
    
# #     # Auto-include dependencies
# #     for m in all_modules:
# #         if m.parent_key in selected_keys:
# #             selected_keys.add(m.key)
    
# #     tenant.enabled_modules = list(selected_keys)

# #     # 3. Save Features
# #     enabled_features = {}
# #     for m_key in selected_keys:
# #         module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
# #         if module and module.category != "group":
# #             feats = db.query(FeatureMaster).filter(
# #                 FeatureMaster.module_id == module.id, FeatureMaster.is_active == True
# #             ).all()
# #             enabled_features[m_key] = [f.key for f in feats]
# #     tenant.enabled_features = enabled_features

# #     # 4. Save Pipeline Stages (Jo user ne Step 5 me drag/edit kiye)
# #     # Ye stages user ne jo select kiye, wahi save honge
# #     custom_stages = step5.get("pipeline_stages", [])
# #     if not tenant.settings:
# #         tenant.settings = {}
    
# #     tenant.settings["pipeline_stages"] = custom_stages
# #     from sqlalchemy.orm.attributes import flag_modified
# #     flag_modified(tenant, "settings")
    
# #     # 5. Save Industry Link (if needed)
# #     if step2.get("industry"):
# #         industry = db.query(Industry).filter(Industry.key == step2["industry"], Industry.is_active == True).first()
# #         if industry:
# #             link = db.query(TenantIndustry).filter(
# #                 TenantIndustry.tenant_id == tenant.id,
# #                 TenantIndustry.industry_id == industry.id
# #             ).first()
# #             if link:
# #                 link.status = "active"
# #             else:
# #                 db.add(TenantIndustry(tenant_id=tenant.id, industry_id=industry.id, status="active"))

# #     tenant.is_onboarded = True
# #     db.commit()

# #     return LaunchWorkspaceResponse(
# #         status="success",
# #         message="Workspace launched successfully",
# #         redirect_url="/dashboard",
# #     )


# # # @router.get("/my-modules")
# # # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# # #     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# # #     if not tenant: return []

# # #     enabled_keys = set(tenant.enabled_modules or [])
    
# # #     # ⭐ System modules force include karo
# # #     system_modules = db.query(ModuleMaster).filter(
# # #         ModuleMaster.category == 'system', 
# # #         ModuleMaster.is_active == True
# # #     ).all()
# # #     for sm in system_modules:
# # #         enabled_keys.add(sm.key)

# # #     # ⭐ NAYA: Support modules force include karo (Ye missing tha!)
# # #     support_modules = db.query(ModuleMaster).filter(
# # #         ModuleMaster.category == 'support',
# # #         ModuleMaster.is_active == True
# # #     ).all()
# # #     for sm in support_modules:
# # #         enabled_keys.add(sm.key)
    
# # #     all_modules = db.query(ModuleMaster).filter(
# # #         ModuleMaster.key.in_(enabled_keys),
# # #         ModuleMaster.is_active == True
# # #     ).order_by(ModuleMaster.sort_order).all()

# # #     module_map = {}
# # #     for m in all_modules:
# # #         enabled_feats = (tenant.enabled_features or {}).get(m.key, [])
# # #         module_map[m.key] = {
# # #             "key": m.key, "name": m.name, "icon": m.icon,
# # #             "category": m.category, "url_path": m.url_path or f"/{m.key}",
# # #             "enabled_features": enabled_feats, "children": [],
# # #         }

# # #     top_level = []
# # #     for m in all_modules:
# # #         node = module_map[m.key]
# # #         if m.parent_key and m.parent_key in module_map:
# # #             module_map[m.parent_key]["children"].append(node)
# # #         else:
# # #             top_level.append(node)

# # #     # Sirf wahi top-level items return karo jo groups nahi hain
# # #     final_result = []
# # #     for node in top_level:
# # #         if node["category"] == "group":
# # #             final_result.extend(node["children"])
# # #         else:
# # #             final_result.append(node)

# # #     return final_result

# # # @router.get("/my-modules")
# # # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# # #     raise Exception("RESTART_SUCCESSFUL_12345") 
# # #     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# # #     if not tenant: return []

# # #     enabled_keys = set(tenant.enabled_modules or [])
    
# # #     # ⭐ 100% DYNAMIC: is_always_on = True wale saare modules force include karo
# # #     always_on_modules = db.query(ModuleMaster).filter(
# # #         ModuleMaster.is_always_on == True,
# # #         ModuleMaster.is_active == True
# # #     ).all()
    
# # #     print(f"DEBUG: always_on_modules = {[m.key for m in always_on_modules]}")
    
# # #     for sm in always_on_modules:
# # #         enabled_keys.add(sm.key)
    
# # #     all_modules = db.query(ModuleMaster).filter(
# # #         ModuleMaster.key.in_(enabled_keys),
# # #         ModuleMaster.is_active == True
# # #     ).order_by(ModuleMaster.sort_order).all()

# # #     module_map = {}
# # #     for m in all_modules:
# # #         module_map[m.key] = {
# # #             "key": m.key, "name": m.name, "icon": m.icon,
# # #             "category": m.category, "url_path": m.url_path or f"/{m.key}",
# # #             "parent_key": m.parent_key,
# # #             "children": [],
# # #         }

# # #     top_level = []
# # #     for m in all_modules:
# # #         node = module_map[m.key]
# # #         if m.parent_key and m.parent_key in module_map:
# # #             module_map[m.parent_key]["children"].append(node)
# # #         else:
# # #             top_level.append(node)

# # #     return top_level

# # @router.get("/my-modules")
# # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     print(f"\n{'='*60}")
# #     print(f"🔍 DEBUG: /my-modules called")
# #     print(f"🔍 User: {current_user.email}, Role: {current_user.role}")
# #     print(f"🔍 Tenant ID: {current_user.tenant_id}")

# #     # ⭐⭐ SUPERADMIN CHECK PEHLE — kyunki superadmin ka tenant_id None hota hai
# #     if current_user.role == "super_admin":
# #         print(f"⭐ SUPER ADMIN: Fetching ALL modules (no tenant required)")
# #         all_modules = db.query(ModuleMaster).filter(
# #             ModuleMaster.is_active == True
# #         ).order_by(ModuleMaster.sort_order).all()
# #         print(f"⭐ Found {len(all_modules)} modules")
# #     else:
# #         # Baaki users ke liye tenant check karo
# #         tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# #         if not tenant:
# #             print(f"❌ No tenant for normal user, returning empty")
# #             return {"modules": []}
        
# #         enabled_keys = set(tenant.enabled_modules or [])
        
# #         # Always-on modules force include karo
# #         always_on = db.query(ModuleMaster).filter(
# #             ModuleMaster.is_always_on == True,
# #             ModuleMaster.is_active == True
# #         ).all()
# #         for sm in always_on:
# #             enabled_keys.add(sm.key)

# #         all_modules = db.query(ModuleMaster).filter(
# #             ModuleMaster.key.in_(enabled_keys),
# #             ModuleMaster.is_active == True
# #         ).order_by(ModuleMaster.sort_order).all()
# #         print(f"👤 Normal user ({tenant.name}): Found {len(all_modules)} modules")

# #     # Build tree structure
# #     module_map = {}
# #     for m in all_modules:
# #         module_map[m.key] = {
# #             "key": m.key,
# #             "title": m.name,
# #             "icon": m.icon or "Circle",
# #             "url": m.url_path or f"/{m.key}",
# #             "parent_key": m.parent_key,
# #             "category": m.category or "other",
# #             "sort_order": m.sort_order,
# #             "children": [],
# #         }

# #     top_level = []
# #     for m in all_modules:
# #         node = module_map[m.key]
# #         if m.parent_key and m.parent_key in module_map:
# #             module_map[m.parent_key]["children"].append(node)
# #         else:
# #             top_level.append(node)

# #     top_level.sort(key=lambda x: x.get("sort_order", 999))

# #     # Group by category
# #     CATEGORY_ICONS = {
# #         "core": "Layers", "sales": "KanbanSquare", "fintech": "Landmark",
# #         "marketing": "Megaphone", "support": "Headphones", "ops": "Zap",
# #         "analytics": "BarChart3", "system": "Settings", "admin": "Crown",
# #     }
# #     CATEGORY_ORDER = ["core", "sales", "fintech", "marketing", "support", "ops", "analytics", "system", "admin"]

# #     groups = {}
# #     for node in top_level:
# #         cat = (node["category"] or "other").lower()
# #         if cat not in groups:
# #             groups[cat] = {
# #                 "key": cat,
# #                 "label": cat.upper(),
# #                 "icon": CATEGORY_ICONS.get(cat, "Layers"),
# #                 "items": [],
# #             }
# #         groups[cat]["items"].append(node)

# #     sorted_groups = sorted(
# #         groups.values(),
# #         key=lambda g: CATEGORY_ORDER.index(g["key"]) if g["key"] in CATEGORY_ORDER else 999
# #     )

# #     print(f"✅ Returning {len(sorted_groups)} groups with {sum(len(g['items']) for g in sorted_groups)} modules")
# #     print(f"{'='*60}\n")

# #     return {"modules": sorted_groups}

# # @router.get("/master/industries")
# # def get_industries(db: Session = Depends(get_db)):
# #     """Frontend dropdown ke liye saari active industries fetch karega"""
# #     industries = db.query(IndustryTemplate).filter(IndustryTemplate.is_active == True).all()
# #     return [{"key": ind.key, "label": ind.label} for ind in industries]


# # @router.get("/master/industry-templates/{industry_key}")
# # def get_industry_template(industry_key: str, db: Session = Depends(get_db)):
# #     template = db.query(IndustryTemplate).filter(IndustryTemplate.key == industry_key).first()
# #     if not template:
# #         raise HTTPException(404, "Industry template not found")
        
# #     default_modules = [m.module_key for m in template.modules if m.is_default]
# #     pipeline_stages = [s.name for s in sorted(template.stages, key=lambda x: x.sort_order)]
    
# #     # ⭐ Business Types fetch karo
# #     business_types = INDUSTRY_BUSINESS_TYPES.get(industry_key, INDUSTRY_BUSINESS_TYPES["default"])
    
# #     return {
# #         "modules": default_modules, 
# #         "pipeline_stages": pipeline_stages,
# #         "business_types": business_types   # ⭐ Frontend ko bhejo
# #     }

# # # app/api/v1/onboarding.py
# # from fastapi import APIRouter, Depends, HTTPException
# # from sqlalchemy.orm import Session
# # import copy

# # from app.db.database import get_db
# # from app.models.user import User
# # from app.models.tenant import Tenant
# # from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
# # from app.models.industry import Industry, TenantIndustry
# # from app.core.deps import get_current_user
# # from app.schemas.onboarding import (
# #     BusinessRegionSchema, IndustrySchema, ModulesSchema,
# #     BrandSchema, TeamAutomationSchema, LaunchWorkspaceResponse,
# #     ModuleCreate, FeatureCreate
# # )

# # router = APIRouter(prefix="/onboarding", tags=["Onboarding"])

# # INDUSTRY_BUSINESS_TYPES = {
# #     "financial_services": ["DSA", "Microfinance", "Gold Loan", "NBFC", "Co-Operative Bank"],
# #     "real_estate": ["Builder / Developer", "Broker", "Channel Partner", "Rental / PG"],
# #     "healthcare": ["Hospital", "Clinic", "Diagnostic Lab", "Pharmacy"],
# #     "default": ["B2B", "B2C", "B2B2C", "Services / Agency", "Marketplace", "Other"]
# # }

# # # ⭐ Country → Currency mapping (static, demo ke liye)
# # COUNTRY_CURRENCY_MAP = {
# #     "United Kingdom": "GBP",
# #     "India": "INR",
# #     "United States": "USD",
# #     "United Arab Emirates": "AED",
# #     "Canada": "CAD",
# #     "Australia": "AUD",
# #     "Germany": "EUR",
# #     "France": "EUR",
# #     "Singapore": "SGD",
# # }

# # # ⭐ Currency symbol helper
# # CURRENCY_SYMBOLS = {
# #     "GBP": "£",
# #     "USD": "$",
# #     "EUR": "€",
# #     "INR": "₹",
# #     "AED": "AED ",
# #     "CAD": "C$",
# #     "AUD": "A$",
# #     "SGD": "S$",
# # }


# # def get_currency_symbol(currency_code: str) -> str:
# #     return CURRENCY_SYMBOLS.get(currency_code or "GBP", "£")


# # def get_tenant_draft(db: Session, user: User):
# #     if not user.tenant_id:
# #         raise HTTPException(400, "User has no tenant")
# #     if user.role not in ("super_admin", "admin"):
# #         raise HTTPException(403, "Only workspace admin can complete onboarding")
# #     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
# #     if not tenant:
# #         raise HTTPException(404, "Tenant not found")
# #     if not tenant.launch_config:
# #         tenant.launch_config = {}
# #     return tenant


# # @router.get("/master/countries")
# # def get_countries(db: Session = Depends(get_db)):
# #     countries = db.query(CountryMaster).filter(CountryMaster.is_active == True).all()
# #     return [
# #         {
# #             "name": c.name,
# #             "currency": c.currency or "USD",
# #             "timezone": c.timezone or "UTC",
# #             "timezones": c.timezones or [c.timezone or "UTC"],
# #             "language": c.language or "English",
# #             "languages": c.languages or [c.language or "English"],
# #             "phone_code": c.phone_code or "+1",
# #             "date_format": c.date_format or "DD/MM/YYYY",
# #         }
# #         for c in countries
# #     ]


# # @router.get("/master/modules")
# # def get_modules(db: Session = Depends(get_db)):
# #     """Launch CRM form ke liye — Groups + Modules dono return karo"""
# #     modules = db.query(ModuleMaster).filter(ModuleMaster.is_active == True).order_by(ModuleMaster.sort_order).all()
# #     result = []
# #     for m in modules:
# #         features = db.query(FeatureMaster).filter(
# #             FeatureMaster.module_id == m.id, FeatureMaster.is_active == True
# #         ).all()
# #         result.append({
# #             "key": m.key, "name": m.name, "description": m.description,
# #             "icon": m.icon, "category": m.category, "is_core": m.is_core,
# #             "default_enabled": m.default_enabled,
# #             "dependencies": m.dependencies or [],
# #             "parent_key": m.parent_key, "url_path": m.url_path,
# #             "features": [{"key": f.key, "name": f.name, "description": f.description} for f in features]
# #         })
# #     return result


# # @router.post("/admin/modules")
# # def create_module(payload: ModuleCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     if current_user.role != "super_admin":
# #         raise HTTPException(403, "Only SuperAdmin")
# #     if db.query(ModuleMaster).filter(ModuleMaster.key == payload.key).first():
# #         raise HTTPException(400, "Module key exists")
# #     m = ModuleMaster(**payload.model_dump())
# #     db.add(m)
# #     db.commit()
# #     return {"message": "Module added", "id": m.id}


# # @router.post("/admin/features")
# # def create_feature(payload: FeatureCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     if current_user.role != "super_admin":
# #         raise HTTPException(403, "Only SuperAdmin")
# #     module = db.query(ModuleMaster).filter(ModuleMaster.key == payload.module_key).first()
# #     if not module:
# #         raise HTTPException(404, "Module not found")
# #     f = FeatureMaster(module_id=module.id, key=payload.key, name=payload.name, description=payload.description)
# #     db.add(f)
# #     db.commit()
# #     return {"message": "Feature added", "id": f.id}


# # @router.get("/draft")
# # def get_draft(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     return {"config": tenant.launch_config, "is_onboarded": tenant.is_onboarded}


# # @router.put("/step-1")
# # def save_step_1(payload: BusinessRegionSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     country_data = db.query(CountryMaster).filter(CountryMaster.name == payload.country).first()

# #     # ⭐ Country → Currency detect (static map pehle, phir DB fallback)
# #     detected_currency = COUNTRY_CURRENCY_MAP.get(payload.country)
# #     if not detected_currency:
# #         detected_currency = country_data.currency if country_data else "GBP"

# #     timezone = payload.timezone or (country_data.timezone if country_data else "UTC")
# #     language = payload.preferred_language or (country_data.language if country_data else "English")
# #     if country_data and not payload.phone:
# #         payload.phone = country_data.phone_code

# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step1"] = {
# #         **payload.model_dump(),
# #         "currency": detected_currency,
# #         "currency_symbol": get_currency_symbol(detected_currency),
# #         "timezone": timezone,
# #         "language": language,
# #     }
# #     tenant.launch_config = config
# #     tenant.name = payload.workspace_name
# #     db.commit()
# #     return {
# #         "message": "Step 1 saved",
# #         "config": config,
# #         "autofilled": {
# #             "currency": detected_currency,
# #             "currency_symbol": get_currency_symbol(detected_currency),
# #             "timezones": country_data.timezones if country_data else ["UTC"],
# #             "languages": country_data.languages if country_data else ["English"],
# #         }
# #     }


# # @router.put("/step-2")
# # def save_step_2(payload: IndustrySchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step2"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 2 saved", "config": config}


# # @router.put("/step-3")
# # def save_step_3(payload: ModulesSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     """Yaha hum user ke select kiye hue modules ko save karte hain (groups as-is)"""
# #     tenant = get_tenant_draft(db, current_user)
# #     requested = set(payload.modules)
# #     all_modules = db.query(ModuleMaster).all()

# #     changed = True
# #     while changed:
# #         changed = False
# #         for m in all_modules:
# #             if m.key in requested:
# #                 deps = m.dependencies or []
# #                 for dep in deps:
# #                     if dep not in requested:
# #                         requested.add(dep)
# #                         changed = True

# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step3"] = {"modules": list(requested)}
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 3 saved", "config": config}


# # @router.put("/step-4")
# # def save_step_4(payload: BrandSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step4"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 4 saved", "config": config}


# # @router.put("/step-5")
# # def save_step_5(payload: TeamAutomationSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     config = copy.deepcopy(tenant.launch_config)
# #     config["step5"] = payload.model_dump()
# #     tenant.launch_config = config
# #     db.commit()
# #     return {"message": "Step 5 saved", "config": config}


# # @router.post("/final-launch", response_model=LaunchWorkspaceResponse)
# # def final_launch(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = get_tenant_draft(db, current_user)
# #     if tenant.is_onboarded:
# #         raise HTTPException(400, "Already onboarded")

# #     config = tenant.launch_config
# #     if not config.get("step1") or not config.get("step2") or not config.get("step3"):
# #         raise HTTPException(400, "Incomplete form")

# #     step1 = config.get("step1", {})
# #     step2 = config.get("step2", {})
# #     step3 = config.get("step3", {})
# #     step5 = config.get("step5", {})

# #     # ⭐ 1. Base currency LOCK (static — koi conversion nahi)
# #     base_currency = step1.get("currency") or "GBP"
# #     tenant.base_currency = base_currency
# #     tenant.currency = base_currency  # backward compat

# #     # 2. Save basic info
# #     tenant.timezone = step1.get("timezone")
# #     tenant.language = step1.get("language")
# #     tenant.industry = step2.get("industry")
# #     tenant.business_type = step2.get("business_type")

# #     # 3. Save Modules
# #     selected_keys = set(step3.get("modules", []))
# #     all_modules = db.query(ModuleMaster).all()

# #     for m in all_modules:
# #         if m.parent_key in selected_keys:
# #             selected_keys.add(m.key)

# #     tenant.enabled_modules = list(selected_keys)

# #     # 4. Save Features
# #     enabled_features = {}
# #     for m_key in selected_keys:
# #         module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
# #         if module and module.category != "group":
# #             feats = db.query(FeatureMaster).filter(
# #                 FeatureMaster.module_id == module.id, FeatureMaster.is_active == True
# #             ).all()
# #             enabled_features[m_key] = [f.key for f in feats]
# #     tenant.enabled_features = enabled_features

# #     # 5. Save Pipeline Stages
# #     custom_stages = step5.get("pipeline_stages", [])
# #     if not tenant.settings:
# #         tenant.settings = {}

# #     tenant.settings["pipeline_stages"] = custom_stages
# #     from sqlalchemy.orm.attributes import flag_modified
# #     flag_modified(tenant, "settings")

# #     # 6. Save Industry Link
# #     if step2.get("industry"):
# #         industry = db.query(Industry).filter(Industry.key == step2["industry"], Industry.is_active == True).first()
# #         if industry:
# #             link = db.query(TenantIndustry).filter(
# #                 TenantIndustry.tenant_id == tenant.id,
# #                 TenantIndustry.industry_id == industry.id
# #             ).first()
# #             if link:
# #                 link.status = "active"
# #             else:
# #                 db.add(TenantIndustry(tenant_id=tenant.id, industry_id=industry.id, status="active"))

# #     tenant.is_onboarded = True
# #     db.commit()

# #     return LaunchWorkspaceResponse(
# #         status="success",
# #         message="Workspace launched successfully",
# #         redirect_url="/dashboard",
# #     )


# # # ⭐ NEW: Frontend ko base currency + symbol bhejne ke liye
# # @router.get("/tenant-currency")
# # def get_tenant_currency(
# #     db: Session = Depends(get_db),
# #     current_user: User = Depends(get_current_user),
# # ):
# #     """
# #     Frontend isko call karke poore CRM mein correct currency symbol dikha sakta hai.
# #     """
# #     # SuperAdmin ke liye default
# #     if current_user.role == "super_admin" or not current_user.tenant_id:
# #         return {"base_currency": "GBP", "currency_symbol": "£"}

# #     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# #     if not tenant:
# #         return {"base_currency": "GBP", "currency_symbol": "£"}

# #     base_currency = tenant.base_currency or "GBP"
# #     return {
# #         "base_currency": base_currency,
# #         "currency_symbol": get_currency_symbol(base_currency),
# #     }


# # @router.get("/my-modules")
# # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     print(f"\n{'='*60}")
# #     print(f"🔍 DEBUG: /my-modules called")
# #     print(f"🔍 User: {current_user.email}, Role: {current_user.role}")
# #     print(f"🔍 Tenant ID: {current_user.tenant_id}")

# #     if current_user.role == "super_admin":
# #         print(f"⭐ SUPER ADMIN: Fetching ALL modules (no tenant required)")
# #         all_modules = db.query(ModuleMaster).filter(
# #             ModuleMaster.is_active == True
# #         ).order_by(ModuleMaster.sort_order).all()
# #         print(f"⭐ Found {len(all_modules)} modules")
# #     else:
# #         tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# #         if not tenant:
# #             print(f"❌ No tenant for normal user, returning empty")
# #             return {"modules": []}

# #         enabled_keys = set(tenant.enabled_modules or [])

# #         always_on = db.query(ModuleMaster).filter(
# #             ModuleMaster.is_always_on == True,
# #             ModuleMaster.is_active == True
# #         ).all()
# #         for sm in always_on:
# #             enabled_keys.add(sm.key)

# #         all_modules = db.query(ModuleMaster).filter(
# #             ModuleMaster.key.in_(enabled_keys),
# #             ModuleMaster.is_active == True
# #         ).order_by(ModuleMaster.sort_order).all()
# #         print(f"👤 Normal user ({tenant.name}): Found {len(all_modules)} modules")

# #     module_map = {}
# #     for m in all_modules:
# #         module_map[m.key] = {
# #             "key": m.key,
# #             "title": m.name,
# #             "icon": m.icon or "Circle",
# #             "url": m.url_path or f"/{m.key}",
# #             "parent_key": m.parent_key,
# #             "category": m.category or "other",
# #             "sort_order": m.sort_order,
# #             "children": [],
# #         }

# #     top_level = []
# #     for m in all_modules:
# #         node = module_map[m.key]
# #         if m.parent_key and m.parent_key in module_map:
# #             module_map[m.parent_key]["children"].append(node)
# #         else:
# #             top_level.append(node)

# #     top_level.sort(key=lambda x: x.get("sort_order", 999))

# #     CATEGORY_ICONS = {
# #         "core": "Layers", "sales": "KanbanSquare", "fintech": "Landmark",
# #         "marketing": "Megaphone", "support": "Headphones", "ops": "Zap",
# #         "analytics": "BarChart3", "system": "Settings", "admin": "Crown",
# #     }
# #     CATEGORY_ORDER = ["core", "sales", "fintech", "marketing", "support", "ops", "analytics", "system", "admin"]

# #     groups = {}
# #     for node in top_level:
# #         cat = (node["category"] or "other").lower()
# #         if cat not in groups:
# #             groups[cat] = {
# #                 "key": cat,
# #                 "label": cat.upper(),
# #                 "icon": CATEGORY_ICONS.get(cat, "Layers"),
# #                 "items": [],
# #             }
# #         groups[cat]["items"].append(node)

# #     sorted_groups = sorted(
# #         groups.values(),
# #         key=lambda g: CATEGORY_ORDER.index(g["key"]) if g["key"] in CATEGORY_ORDER else 999
# #     )

# #     print(f"✅ Returning {len(sorted_groups)} groups with {sum(len(g['items']) for g in sorted_groups)} modules")
# #     print(f"{'='*60}\n")

# #     return {"modules": sorted_groups}


# # @router.get("/master/industries")
# # def get_industries(db: Session = Depends(get_db)):
# #     industries = db.query(IndustryTemplate).filter(IndustryTemplate.is_active == True).all()
# #     return [{"key": ind.key, "label": ind.label} for ind in industries]


# # @router.get("/master/industry-templates/{industry_key}")
# # def get_industry_template(industry_key: str, db: Session = Depends(get_db)):
# #     template = db.query(IndustryTemplate).filter(IndustryTemplate.key == industry_key).first()
# #     if not template:
# #         raise HTTPException(404, "Industry template not found")

# #     default_modules = [m.module_key for m in template.modules if m.is_default]
# #     pipeline_stages = [s.name for s in sorted(template.stages, key=lambda x: x.sort_order)]

# #     business_types = INDUSTRY_BUSINESS_TYPES.get(industry_key, INDUSTRY_BUSINESS_TYPES["default"])

# #     return {
# #         "modules": default_modules,
# #         "pipeline_stages": pipeline_stages,
# #         "business_types": business_types
# #     }



# # app/api/v1/onboarding.py
# from fastapi import APIRouter, Depends, HTTPException
# from sqlalchemy.orm import Session
# import copy

# from app.db.database import get_db
# from app.models.user import User
# from app.models.tenant import Tenant
# from app.models.master import ModuleMaster, FeatureMaster, CountryMaster, IndustryTemplate
# from app.models.industry import Industry, TenantIndustry
# from app.core.deps import get_current_user
# from app.schemas.onboarding import (
#     BusinessRegionSchema, IndustrySchema, ModulesSchema,
#     BrandSchema, TeamAutomationSchema, LaunchWorkspaceResponse,
#     ModuleCreate, FeatureCreate
# )

# router = APIRouter(prefix="/onboarding", tags=["Onboarding"])

# INDUSTRY_BUSINESS_TYPES = {
#     "financial_services": ["DSA", "Microfinance", "Gold Loan", "NBFC", "Co-Operative Bank"],
#     "real_estate": ["Builder / Developer", "Broker", "Channel Partner", "Rental / PG"],
#     "healthcare": ["Hospital", "Clinic", "Diagnostic Lab", "Pharmacy"],
#     "default": ["B2B", "B2C", "B2B2C", "Services / Agency", "Marketplace", "Other"]
# }

# def get_tenant_draft(db: Session, user: User):
#     if not user.tenant_id:
#         raise HTTPException(400, "User has no tenant")
#     if user.role not in ("super_admin", "admin"):
#         raise HTTPException(403, "Only workspace admin can complete onboarding")
#     tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
#     if not tenant:
#         raise HTTPException(404, "Tenant not found")
#     if not tenant.launch_config:
#         tenant.launch_config = {}
#     return tenant


# @router.get("/master/countries")
# def get_countries(db: Session = Depends(get_db)):
#     countries = db.query(CountryMaster).filter(CountryMaster.is_active == True).all()
#     return [
#         {
#             "name": c.name, 
#             "currency": c.currency or "USD",
#             "timezone": c.timezone or "UTC", 
#             "timezones": c.timezones or [c.timezone or "UTC"],
#             "language": c.language or "English", 
#             "languages": c.languages or [c.language or "English"],
#             "phone_code": c.phone_code or "+1",
#             "date_format": c.date_format or "DD/MM/YYYY",   # ⭐ NEW
#         }
#         for c in countries
#     ]


# @router.get("/master/modules")
# def get_modules(db: Session = Depends(get_db)):
#     """Launch CRM form ke liye — Groups + Modules dono return karo"""
#     modules = db.query(ModuleMaster).filter(ModuleMaster.is_active == True).order_by(ModuleMaster.sort_order).all()
#     result = []
#     for m in modules:
#         features = db.query(FeatureMaster).filter(
#             FeatureMaster.module_id == m.id, FeatureMaster.is_active == True
#         ).all()
#         result.append({
#             "key": m.key, "name": m.name, "description": m.description,
#             "icon": m.icon, "category": m.category, "is_core": m.is_core,
#             "default_enabled": m.default_enabled,
#             "dependencies": m.dependencies or [],  # ⭐ SAFE: None handle
#             "parent_key": m.parent_key, "url_path": m.url_path,
#             "features": [{"key": f.key, "name": f.name, "description": f.description} for f in features]
#         })
#     return result


# @router.post("/admin/modules")
# def create_module(payload: ModuleCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     if current_user.role != "super_admin":
#         raise HTTPException(403, "Only SuperAdmin")
#     if db.query(ModuleMaster).filter(ModuleMaster.key == payload.key).first():
#         raise HTTPException(400, "Module key exists")
#     m = ModuleMaster(**payload.model_dump())
#     db.add(m)
#     db.commit()
#     return {"message": "Module added", "id": m.id}


# @router.post("/admin/features")
# def create_feature(payload: FeatureCreate, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     if current_user.role != "super_admin":
#         raise HTTPException(403, "Only SuperAdmin")
#     module = db.query(ModuleMaster).filter(ModuleMaster.key == payload.module_key).first()
#     if not module:
#         raise HTTPException(404, "Module not found")
#     f = FeatureMaster(module_id=module.id, key=payload.key, name=payload.name, description=payload.description)
#     db.add(f)
#     db.commit()
#     return {"message": "Feature added", "id": f.id}


# @router.get("/draft")
# def get_draft(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     return {"config": tenant.launch_config, "is_onboarded": tenant.is_onboarded}


# @router.put("/step-1")
# def save_step_1(payload: BusinessRegionSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     country_data = db.query(CountryMaster).filter(CountryMaster.name == payload.country).first()
#     currency = country_data.currency if country_data else "USD"
#     timezone = payload.timezone or (country_data.timezone if country_data else "UTC")
#     language = payload.preferred_language or (country_data.language if country_data else "English")
#     if country_data and not payload.phone:
#         payload.phone = country_data.phone_code

#     config = copy.deepcopy(tenant.launch_config)
#     config["step1"] = {**payload.model_dump(), "currency": currency, "timezone": timezone, "language": language}
#     tenant.launch_config = config
#     tenant.name = payload.workspace_name
#     db.commit()
#     return {
#         "message": "Step 1 saved", "config": config,
#         "autofilled": {
#             "currency": currency,
#             "timezones": country_data.timezones if country_data else ["UTC"],
#             "languages": country_data.languages if country_data else ["English"],
#         }
#     }

# @router.get("/step-1")
# def get_step_1(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     """Return saved Step 1 data plus country-based autofill options."""
#     tenant = get_tenant_draft(db, current_user)
#     step1 = (tenant.launch_config or {}).get("step1")

#     country_data = None
#     if step1 and step1.get("country"):
#         country_data = db.query(CountryMaster).filter(
#             CountryMaster.name == step1["country"]
#         ).first()

#     return {
#         "saved": step1 is not None,
#         "data": step1 or {},
#         "autofilled": {
#             "currency": country_data.currency if country_data else None,
#             "timezones": (country_data.timezones or [country_data.timezone or "UTC"]) if country_data else [],
#             "languages": (country_data.languages or [country_data.language or "English"]) if country_data else [],
#             "phone_code": country_data.phone_code if country_data else None,
#             "date_format": (country_data.date_format or "DD/MM/YYYY") if country_data else None,
#         },
#     }


# @router.put("/step-2")
# def save_step_2(payload: IndustrySchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     config = copy.deepcopy(tenant.launch_config)
#     config["step2"] = payload.model_dump()
#     tenant.launch_config = config
#     db.commit()
#     return {"message": "Step 2 saved", "config": config}


# @router.put("/step-3")
# def save_step_3(payload: ModulesSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     """Yaha hum user ke select kiye hue modules ko save karte hain (groups as-is)"""
#     tenant = get_tenant_draft(db, current_user)
#     requested = set(payload.modules)
#     all_modules = db.query(ModuleMaster).all()
    
#     # ⭐ Auto-include dependencies (par group ko nahi)
#     changed = True
#     while changed:
#         changed = False
#         for m in all_modules:
#             if m.key in requested:
#                 # ⭐ SAFE: None / empty list dono handle
#                 deps = m.dependencies or []
#                 for dep in deps:
#                     if dep not in requested:
#                         requested.add(dep)
#                         changed = True

#     config = copy.deepcopy(tenant.launch_config)
#     config["step3"] = {"modules": list(requested)}
#     tenant.launch_config = config
#     db.commit()
#     return {"message": "Step 3 saved", "config": config}


# @router.put("/step-4")
# def save_step_4(payload: BrandSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     config = copy.deepcopy(tenant.launch_config)
#     config["step4"] = payload.model_dump()
#     tenant.launch_config = config
#     db.commit()
#     return {"message": "Step 4 saved", "config": config}

# @router.get("/step-4")
# def get_step_4(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     """Return saved Step 4 (Brand) data so the form can be pre-filled."""
#     tenant = get_tenant_draft(db, current_user)
#     step4 = (tenant.launch_config or {}).get("step4") or {}

#     return {
#         "data": step4,
#         "is_saved": bool(step4),
#     }

# @router.put("/step-5")
# def save_step_5(payload: TeamAutomationSchema, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     config = copy.deepcopy(tenant.launch_config)
#     config["step5"] = payload.model_dump()
#     tenant.launch_config = config
#     db.commit()
#     return {"message": "Step 5 saved", "config": config}

# @router.get("/my-branding")
# def get_my_branding(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     """Sidebar ke liye: logged-in user ke apne tenant ka workspace name + logo (koi bhi role)."""
#     default = {"workspace_name": None, "logo": None, "primary_color": None, "secondary_color": None}

#     # super_admin ka tenant_id None hota hai
#     if not current_user.tenant_id:
#         return default

#     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
#     if not tenant:
#         return default

#     config = tenant.launch_config or {}
#     step1 = config.get("step1") or {}
#     step4 = config.get("step4") or {}

#     return {
#         "workspace_name": tenant.name or step1.get("workspace_name"),
#         "logo": step4.get("logo") or None,
#         "primary_color": step4.get("primary_color"),
#         "secondary_color": step4.get("secondary_color"),
#     }
# # app/api/v1/onboarding.py

# @router.post("/final-launch", response_model=LaunchWorkspaceResponse)
# def final_launch(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     tenant = get_tenant_draft(db, current_user)
#     if tenant.is_onboarded:
#         raise HTTPException(400, "Already onboarded")

#     config = tenant.launch_config
#     if not config.get("step1") or not config.get("step2") or not config.get("step3"):
#         raise HTTPException(400, "Incomplete form")

#     step1 = config.get("step1", {})
#     step2 = config.get("step2", {})
#     step3 = config.get("step3", {})
#     step5 = config.get("step5", {})

#     # 1. Save basic info
#     tenant.currency = step1.get("currency")
#     tenant.timezone = step1.get("timezone")
#     tenant.language = step1.get("language")
#     tenant.industry = step2.get("industry")
#     tenant.business_type = step2.get("business_type")

#     # 2. Save Modules (Jo user ne Step 3 me select kiye)
#     selected_keys = set(step3.get("modules", []))
#     all_modules = db.query(ModuleMaster).all()
    
#     # Auto-include dependencies
#     for m in all_modules:
#         if m.parent_key in selected_keys:
#             selected_keys.add(m.key)
    
#     tenant.enabled_modules = list(selected_keys)

#     # 3. Save Features
#     enabled_features = {}
#     for m_key in selected_keys:
#         module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
#         if module and module.category != "group":
#             feats = db.query(FeatureMaster).filter(
#                 FeatureMaster.module_id == module.id, FeatureMaster.is_active == True
#             ).all()
#             enabled_features[m_key] = [f.key for f in feats]
#     tenant.enabled_features = enabled_features

#     # 4. Save Pipeline Stages (Jo user ne Step 5 me drag/edit kiye)
#     # Ye stages user ne jo select kiye, wahi save honge
#     custom_stages = step5.get("pipeline_stages", [])
#     if not tenant.settings:
#         tenant.settings = {}
    
#     tenant.settings["pipeline_stages"] = custom_stages
#     from sqlalchemy.orm.attributes import flag_modified
#     flag_modified(tenant, "settings")
    
#     # 5. Save Industry Link (if needed)
#     if step2.get("industry"):
#         industry = db.query(Industry).filter(Industry.key == step2["industry"], Industry.is_active == True).first()
#         if industry:
#             link = db.query(TenantIndustry).filter(
#                 TenantIndustry.tenant_id == tenant.id,
#                 TenantIndustry.industry_id == industry.id
#             ).first()
#             if link:
#                 link.status = "active"
#             else:
#                 db.add(TenantIndustry(tenant_id=tenant.id, industry_id=industry.id, status="active"))

#     tenant.is_onboarded = True
#     db.commit()

#     return LaunchWorkspaceResponse(
#         status="success",
#         message="Workspace launched successfully",
#         redirect_url="/dashboard",
#     )

# # ⭐ NEW: Frontend ko base currency + symbol bhejne ke liye
# @router.get("/tenant-currency")
# def get_tenant_currency(
#     db: Session = Depends(get_db),
#     current_user: User = Depends(get_current_user),
# ):
#     """
#     Frontend isko call karke poore CRM mein correct currency symbol dikha sakta hai.
#     """
#     # SuperAdmin ke liye default
#     if current_user.role == "super_admin" or not current_user.tenant_id:
#         return {"base_currency": "GBP", "currency_symbol": "£"}

#     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
#     if not tenant:
#         return {"base_currency": "GBP", "currency_symbol": "£"}

#     base_currency = tenant.base_currency or "GBP"
#     return {
#         "base_currency": base_currency,
#         "currency_symbol": get_currency_symbol(base_currency),
#     }
# # @router.get("/my-modules")
# # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# #     if not tenant: return []

# #     enabled_keys = set(tenant.enabled_modules or [])
    
# #     # ⭐ System modules force include karo
# #     system_modules = db.query(ModuleMaster).filter(
# #         ModuleMaster.category == 'system', 
# #         ModuleMaster.is_active == True
# #     ).all()
# #     for sm in system_modules:
# #         enabled_keys.add(sm.key)

# #     # ⭐ NAYA: Support modules force include karo (Ye missing tha!)
# #     support_modules = db.query(ModuleMaster).filter(
# #         ModuleMaster.category == 'support',
# #         ModuleMaster.is_active == True
# #     ).all()
# #     for sm in support_modules:
# #         enabled_keys.add(sm.key)
    
# #     all_modules = db.query(ModuleMaster).filter(
# #         ModuleMaster.key.in_(enabled_keys),
# #         ModuleMaster.is_active == True
# #     ).order_by(ModuleMaster.sort_order).all()

# #     module_map = {}
# #     for m in all_modules:
# #         enabled_feats = (tenant.enabled_features or {}).get(m.key, [])
# #         module_map[m.key] = {
# #             "key": m.key, "name": m.name, "icon": m.icon,
# #             "category": m.category, "url_path": m.url_path or f"/{m.key}",
# #             "enabled_features": enabled_feats, "children": [],
# #         }

# #     top_level = []
# #     for m in all_modules:
# #         node = module_map[m.key]
# #         if m.parent_key and m.parent_key in module_map:
# #             module_map[m.parent_key]["children"].append(node)
# #         else:
# #             top_level.append(node)

# #     # Sirf wahi top-level items return karo jo groups nahi hain
# #     final_result = []
# #     for node in top_level:
# #         if node["category"] == "group":
# #             final_result.extend(node["children"])
# #         else:
# #             final_result.append(node)

# #     return final_result

# # @router.get("/my-modules")
# # def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
# #     raise Exception("RESTART_SUCCESSFUL_12345") 
# #     tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
# #     if not tenant: return []

# #     enabled_keys = set(tenant.enabled_modules or [])
    
# #     # ⭐ 100% DYNAMIC: is_always_on = True wale saare modules force include karo
# #     always_on_modules = db.query(ModuleMaster).filter(
# #         ModuleMaster.is_always_on == True,
# #         ModuleMaster.is_active == True
# #     ).all()
    
# #     print(f"DEBUG: always_on_modules = {[m.key for m in always_on_modules]}")
    
# #     for sm in always_on_modules:
# #         enabled_keys.add(sm.key)
    
# #     all_modules = db.query(ModuleMaster).filter(
# #         ModuleMaster.key.in_(enabled_keys),
# #         ModuleMaster.is_active == True
# #     ).order_by(ModuleMaster.sort_order).all()

# #     module_map = {}
# #     for m in all_modules:
# #         module_map[m.key] = {
# #             "key": m.key, "name": m.name, "icon": m.icon,
# #             "category": m.category, "url_path": m.url_path or f"/{m.key}",
# #             "parent_key": m.parent_key,
# #             "children": [],
# #         }

# #     top_level = []
# #     for m in all_modules:
# #         node = module_map[m.key]
# #         if m.parent_key and m.parent_key in module_map:
# #             module_map[m.parent_key]["children"].append(node)
# #         else:
# #             top_level.append(node)

# #     return top_level

# @router.get("/my-modules")
# def get_my_modules(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
#     print(f"\n{'='*60}")
#     print(f"🔍 DEBUG: /my-modules called")
#     print(f"🔍 User: {current_user.email}, Role: {current_user.role}")
#     print(f"🔍 Tenant ID: {current_user.tenant_id}")

#     # ⭐⭐ SUPERADMIN CHECK PEHLE — kyunki superadmin ka tenant_id None hota hai
#     if current_user.role == "super_admin":
#         print(f"⭐ SUPER ADMIN: Fetching ALL modules (no tenant required)")
#         all_modules = db.query(ModuleMaster).filter(
#             ModuleMaster.is_active == True
#         ).order_by(ModuleMaster.sort_order).all()
#         print(f"⭐ Found {len(all_modules)} modules")
#     else:
#         # Baaki users ke liye tenant check karo
#         tenant = db.query(Tenant).filter(Tenant.id == current_user.tenant_id).first()
#         if not tenant:
#             print(f"❌ No tenant for normal user, returning empty")
#             return {"modules": []}
        
#         enabled_keys = set(tenant.enabled_modules or [])
        
#         # Always-on modules force include karo
#         always_on = db.query(ModuleMaster).filter(
#             ModuleMaster.is_always_on == True,
#             ModuleMaster.is_active == True
#         ).all()
#         for sm in always_on:
#             enabled_keys.add(sm.key)

#         all_modules = db.query(ModuleMaster).filter(
#             ModuleMaster.key.in_(enabled_keys),
#             ModuleMaster.is_active == True
#         ).order_by(ModuleMaster.sort_order).all()
#         print(f"👤 Normal user ({tenant.name}): Found {len(all_modules)} modules")

#     # Build tree structure
#     module_map = {}
#     for m in all_modules:
#         module_map[m.key] = {
#             "key": m.key,
#             "title": m.name,
#             "icon": m.icon or "Circle",
#             "url": m.url_path or f"/{m.key}",
#             "parent_key": m.parent_key,
#             "category": m.category or "other",
#             "sort_order": m.sort_order,
#             "children": [],
#         }

#     top_level = []
#     for m in all_modules:
#         node = module_map[m.key]
#         if m.parent_key and m.parent_key in module_map:
#             module_map[m.parent_key]["children"].append(node)
#         else:
#             top_level.append(node)

#     top_level.sort(key=lambda x: x.get("sort_order", 999))

#     # Group by category
#     CATEGORY_ICONS = {
#         "core": "Layers", "sales": "KanbanSquare", "fintech": "Landmark",
#         "marketing": "Megaphone", "support": "Headphones", "ops": "Zap",
#         "analytics": "BarChart3", "system": "Settings", "admin": "Crown",
#     }
#     CATEGORY_ORDER = ["core", "sales", "fintech", "marketing", "support", "ops", "analytics", "system", "admin"]

#     groups = {}
#     for node in top_level:
#         cat = (node["category"] or "other").lower()
#         if cat not in groups:
#             groups[cat] = {
#                 "key": cat,
#                 "label": cat.upper(),
#                 "icon": CATEGORY_ICONS.get(cat, "Layers"),
#                 "items": [],
#             }
#         groups[cat]["items"].append(node)

#     sorted_groups = sorted(
#         groups.values(),
#         key=lambda g: CATEGORY_ORDER.index(g["key"]) if g["key"] in CATEGORY_ORDER else 999
#     )

#     print(f"✅ Returning {len(sorted_groups)} groups with {sum(len(g['items']) for g in sorted_groups)} modules")
#     print(f"{'='*60}\n")

#     return {"modules": sorted_groups}

# @router.get("/master/industries")
# def get_industries(db: Session = Depends(get_db)):
#     """Frontend dropdown ke liye saari active industries fetch karega"""
#     industries = db.query(IndustryTemplate).filter(IndustryTemplate.is_active == True).all()
#     return [{"key": ind.key, "label": ind.label} for ind in industries]


# @router.get("/master/industry-templates/{industry_key}")
# def get_industry_template(industry_key: str, db: Session = Depends(get_db)):
#     template = db.query(IndustryTemplate).filter(IndustryTemplate.key == industry_key).first()
#     if not template:
#         raise HTTPException(404, "Industry template not found")
        
#     default_modules = [m.module_key for m in template.modules if m.is_default]
#     pipeline_stages = [s.name for s in sorted(template.stages, key=lambda x: x.sort_order)]
    
#     # ⭐ Business Types fetch karo
#     business_types = INDUSTRY_BUSINESS_TYPES.get(industry_key, INDUSTRY_BUSINESS_TYPES["default"])
    
#     return {
#         "modules": default_modules, 
#         "pipeline_stages": pipeline_stages,
#         "business_types": business_types   # ⭐ Frontend ko bhejo
#     }
from copy import deepcopy

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.db.database import get_db
from app.models.user import User
from app.models.tenant import Tenant
from app.models.master import (
    ModuleMaster,
    FeatureMaster,
    CountryMaster,
    IndustryTemplate,
    IndustryTemplateModule,
)
from app.models.industry import Industry, TenantIndustry
from app.core.deps import get_current_user
from app.schemas.onboarding import (
    BusinessRegionSchema,
    IndustrySchema,
    ModulesSchema,
    BrandSchema,
    TeamAutomationSchema,
    LaunchWorkspaceResponse,
    ModuleCreate,
    FeatureCreate,
)

router = APIRouter(prefix="/onboarding", tags=["Onboarding"])


INDUSTRY_BUSINESS_TYPES = {
    "financial_services": [
        "DSA", "Microfinance", "Gold Loan", "NBFC", "Co-Operative Bank"
    ],
    "real_estate": [
        "Builder / Developer", "Broker", "Channel Partner", "Rental / PG"
    ],
    "healthcare": [
        "Hospital", "Clinic", "Diagnostic Lab", "Pharmacy"
    ],
    "default": [
        "B2B", "B2C", "B2B2C", "Services / Agency", "Marketplace", "Other"
    ],
}

CURRENCY_SYMBOLS = {
    "GBP": "£",
    "USD": "$",
    "EUR": "€",
    "INR": "₹",
    "AED": "AED ",
    "CAD": "C$",
    "AUD": "A$",
    "SGD": "S$",
}


def get_currency_symbol(currency_code: str) -> str:
    return CURRENCY_SYMBOLS.get((currency_code or "GBP").upper(), currency_code or "GBP")


def get_tenant_draft(db: Session, user: User):
    if not user.tenant_id:
        raise HTTPException(status_code=400, detail="User has no tenant")

    if user.role not in ("super_admin", "admin"):
        raise HTTPException(
            status_code=403,
            detail="Only workspace admin can complete onboarding",
        )

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found")

    if not tenant.launch_config:
        tenant.launch_config = {}

    return tenant


def get_active_industry_template(db: Session, industry_key: str):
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

    return template


def get_template_module_keys(db: Session, template) -> set[str]:
    """Return every module associated with a template, regardless of is_default.

    Query the association table directly so the industry allowlist does not
    depend on a potentially stale or partially-loaded ORM relationship.
    """
    rows = (
        db.query(IndustryTemplateModule.module_key)
        .filter(
            IndustryTemplateModule.template_id == template.id,
            IndustryTemplateModule.module_key.isnot(None),
        )
        .all()
    )
    return {module_key for (module_key,) in rows if module_key}


def expand_and_validate_modules(
    db: Session,
    requested_keys,
    allowed_keys: set[str],
) -> set[str]:
    """Validate selections against the industry's allowlist and include valid dependencies."""
    requested = set(requested_keys or [])

    if not requested:
        raise HTTPException(
            status_code=400,
            detail="Select at least one module before continuing",
        )

    disallowed = requested - allowed_keys
    if disallowed:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "Selected modules are not available for this industry",
                "modules": sorted(disallowed),
            },
        )

    modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.is_active == True,
            ModuleMaster.key.in_(allowed_keys),
        )
        .all()
    )
    module_map = {module.key: module for module in modules}

    missing = requested - set(module_map)
    if missing:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "One or more selected modules are inactive or unavailable",
                "modules": sorted(missing),
            },
        )

    # Resolve dependencies recursively, but never cross the industry allowlist.
    pending = list(requested)
    while pending:
        key = pending.pop()
        module = module_map.get(key)
        if not module:
            continue

        for dependency in (module.dependencies or []):
            if dependency not in allowed_keys:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Module '{key}' depends on '{dependency}', but that module "
                        "is not included in this industry's template."
                    ),
                )

            if dependency not in module_map:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Module '{key}' depends on inactive or missing module "
                        f"'{dependency}'. Please check the industry template."
                    ),
                )

            if dependency not in requested:
                requested.add(dependency)
                pending.append(dependency)

    # Include the navigation parent of every selected child. This keeps
    # parent containers present in tenant.enabled_modules without enabling
    # unrelated sibling modules.
    pending_parents = list(requested)
    while pending_parents:
        key = pending_parents.pop()
        module = module_map.get(key)
        if not module or not module.parent_key:
            continue

        parent_key = module.parent_key
        if parent_key not in allowed_keys:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Module '{key}' belongs to parent '{parent_key}', but that "
                    "parent is not included in this industry's template."
                ),
            )

        parent = module_map.get(parent_key)
        if not parent:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Parent module '{parent_key}' for '{key}' is inactive or "
                    "missing. Please check the module catalogue."
                ),
            )

        if parent_key not in requested:
            requested.add(parent_key)
            pending_parents.append(parent_key)

    return requested


@router.get("/master/countries")
def get_countries(db: Session = Depends(get_db)):
    countries = (
        db.query(CountryMaster)
        .filter(CountryMaster.is_active == True)
        .all()
    )

    return [
        {
            "name": country.name,
            "currency": country.currency or "USD",
            "timezone": country.timezone or "UTC",
            "timezones": country.timezones or [country.timezone or "UTC"],
            "language": country.language or "English",
            "languages": country.languages or [country.language or "English"],
            "phone_code": country.phone_code or "+1",
            "date_format": country.date_format or "DD/MM/YYYY",
        }
        for country in countries
    ]


@router.get("/master/modules")
def get_modules(
    industry_key: str | None = None,
    db: Session = Depends(get_db),
):
    """
    Return the active module catalogue.
    When industry_key is supplied, return only modules associated with that
    industry's template. is_default is intentionally not used as an allowlist.
    """
    query = db.query(ModuleMaster).filter(ModuleMaster.is_active == True)

    if industry_key:
        template = get_active_industry_template(db, industry_key)
        allowed_keys = get_template_module_keys(db, template)

        if not allowed_keys:
            return []

        query = query.filter(ModuleMaster.key.in_(allowed_keys))

    modules = query.order_by(ModuleMaster.sort_order).all()

    result = []
    for module in modules:
        features = (
            db.query(FeatureMaster)
            .filter(
                FeatureMaster.module_id == module.id,
                FeatureMaster.is_active == True,
            )
            .all()
        )

        result.append(
            {
                "key": module.key,
                "name": module.name,
                "description": module.description,
                "icon": module.icon,
                "category": module.category,
                "is_core": module.is_core,
                "default_enabled": module.default_enabled,
                "dependencies": module.dependencies or [],
                "parent_key": module.parent_key,
                "url_path": module.url_path,
                "features": [
                    {
                        "key": feature.key,
                        "name": feature.name,
                        "description": feature.description,
                    }
                    for feature in features
                ],
            }
        )

    return result


@router.post("/admin/modules")
def create_module(
    payload: ModuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Only SuperAdmin")

    existing = (
        db.query(ModuleMaster)
        .filter(ModuleMaster.key == payload.key)
        .first()
    )
    if existing:
        raise HTTPException(status_code=400, detail="Module key exists")

    module = ModuleMaster(**payload.model_dump())
    db.add(module)
    db.commit()
    db.refresh(module)

    return {"message": "Module added", "id": module.id}


@router.post("/admin/features")
def create_feature(
    payload: FeatureCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != "super_admin":
        raise HTTPException(status_code=403, detail="Only SuperAdmin")

    module = (
        db.query(ModuleMaster)
        .filter(ModuleMaster.key == payload.module_key)
        .first()
    )
    if not module:
        raise HTTPException(status_code=404, detail="Module not found")

    feature = FeatureMaster(
        module_id=module.id,
        key=payload.key,
        name=payload.name,
        description=payload.description,
    )
    db.add(feature)
    db.commit()
    db.refresh(feature)

    return {"message": "Feature added", "id": feature.id}


@router.get("/draft")
def get_draft(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)

    # Tenants created by Super Admin already have their industry/template
    # assigned. The self-service onboarding wizard reads /onboarding/draft,
    # so seed that existing selection into step 2 when no draft selection
    # has been saved yet. This lets the wizard load the correct template and
    # its allowed/default modules without asking the admin to choose again.
    config = deepcopy(tenant.launch_config or {})
    step2 = config.get("step2")
    if not isinstance(step2, dict) or not step2.get("industry"):
        industry_key = tenant.industry or tenant.industry_template
        if industry_key:
            config["step2"] = {
                **(step2 if isinstance(step2, dict) else {}),
                "industry": industry_key,
                "business_type": tenant.business_type or "Services / Agency",
            }

    return {
        "config": config,
        "is_onboarded": tenant.is_onboarded,
    }


@router.put("/step-1")
def save_step_1(
    payload: BusinessRegionSchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)

    country_data = (
        db.query(CountryMaster)
        .filter(CountryMaster.name == payload.country)
        .first()
    )

    currency = country_data.currency if country_data else "USD"
    timezone = payload.timezone or (
        country_data.timezone if country_data else "UTC"
    )
    language = payload.preferred_language or (
        country_data.language if country_data else "English"
    )

    if country_data and not payload.phone:
        payload.phone = country_data.phone_code

    config = deepcopy(tenant.launch_config or {})
    config["step1"] = {
        **payload.model_dump(),
        "currency": currency,
        "timezone": timezone,
        "language": language,
    }

    tenant.launch_config = config
    tenant.name = payload.workspace_name
    db.commit()

    return {
        "message": "Step 1 saved",
        "config": config,
        "autofilled": {
            "currency": currency,
            "timezones": country_data.timezones if country_data else ["UTC"],
            "languages": country_data.languages if country_data else ["English"],
        },
    }


@router.get("/step-1")
def get_step_1(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)
    step1 = (tenant.launch_config or {}).get("step1")

    country_data = None
    if step1 and step1.get("country"):
        country_data = (
            db.query(CountryMaster)
            .filter(CountryMaster.name == step1["country"])
            .first()
        )

    return {
        "saved": step1 is not None,
        "data": step1 or {},
        "autofilled": {
            "currency": country_data.currency if country_data else None,
            "timezones": (
                country_data.timezones or [country_data.timezone or "UTC"]
            ) if country_data else [],
            "languages": (
                country_data.languages or [country_data.language or "English"]
            ) if country_data else [],
            "phone_code": country_data.phone_code if country_data else None,
            "date_format": (
                country_data.date_format or "DD/MM/YYYY"
            ) if country_data else None,
        },
    }


@router.put("/step-2")
def save_step_2(
    payload: IndustrySchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)

    # Confirm the selected industry has an active template before saving it.
    get_active_industry_template(db, payload.industry)

    config = deepcopy(tenant.launch_config or {})
    config["step2"] = payload.model_dump()
    # A change of industry invalidates the previous module selection.
    config.pop("step3", None)

    tenant.launch_config = config
    db.commit()

    return {"message": "Step 2 saved", "config": config}


@router.put("/step-3")
def save_step_3(
    payload: ModulesSchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)
    config = deepcopy(tenant.launch_config or {})

    step2 = config.get("step2") or {}
    industry_key = step2.get("industry")
    template = get_active_industry_template(db, industry_key)
    allowed_keys = get_template_module_keys(db, template)

    selected_keys = expand_and_validate_modules(
        db,
        payload.modules,
        allowed_keys,
    )

    config["step3"] = {"modules": sorted(selected_keys)}
    tenant.launch_config = config
    db.commit()

    return {"message": "Step 3 saved", "config": config}


@router.put("/step-4")
def save_step_4(
    payload: BrandSchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)
    config = deepcopy(tenant.launch_config or {})
    config["step4"] = payload.model_dump()
    tenant.launch_config = config
    db.commit()

    return {"message": "Step 4 saved", "config": config}


@router.get("/step-4")
def get_step_4(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)
    step4 = (tenant.launch_config or {}).get("step4") or {}

    return {"data": step4, "is_saved": bool(step4)}


@router.put("/step-5")
def save_step_5(
    payload: TeamAutomationSchema,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)
    config = deepcopy(tenant.launch_config or {})
    config["step5"] = payload.model_dump()
    tenant.launch_config = config
    db.commit()

    return {"message": "Step 5 saved", "config": config}


@router.get("/my-branding")
def get_my_branding(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    default = {
        "workspace_name": None,
        "logo": None,
        "primary_color": None,
        "secondary_color": None,
    }

    if not current_user.tenant_id:
        return default

    tenant = (
        db.query(Tenant)
        .filter(Tenant.id == current_user.tenant_id)
        .first()
    )
    if not tenant:
        return default

    config = tenant.launch_config or {}
    step1 = config.get("step1") or {}
    step4 = config.get("step4") or {}

    return {
        "workspace_name": tenant.name or step1.get("workspace_name"),
        "logo": step4.get("logo") or None,
        "primary_color": step4.get("primary_color"),
        "secondary_color": step4.get("secondary_color"),
    }


@router.post("/final-launch", response_model=LaunchWorkspaceResponse)
def final_launch(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    tenant = get_tenant_draft(db, current_user)

    if tenant.is_onboarded:
        raise HTTPException(status_code=400, detail="Already onboarded")

    config = tenant.launch_config or {}
    step1 = config.get("step1") or {}
    step2 = config.get("step2") or {}
    step3 = config.get("step3") or {}

    if not step1 or not step2 or not step3:
        raise HTTPException(status_code=400, detail="Incomplete form")

    industry_key = step2.get("industry")
    template = get_active_industry_template(db, industry_key)
    allowed_keys = get_template_module_keys(db, template)

    # Revalidate at launch; do not trust previously saved client-side selections.
    selected_keys = expand_and_validate_modules(
        db,
        step3.get("modules", []),
        allowed_keys,
    )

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

    # Persist the selected country currency to the mapped Tenant column.
    # Tenant.currency is not a mapped database field in the current model.
    tenant.base_currency = (step1.get("currency") or tenant.base_currency or "GBP").upper()
    tenant.timezone = step1.get("timezone")
    tenant.language = step1.get("language")
    tenant.industry = industry_key
    # Keep the industry template aligned with the selected industry.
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
            enabled_features[module.key] = [
                feature.key for feature in features
            ]

    tenant.enabled_features = enabled_features

    step5 = config.get("step5") or {}
    custom_stages = step5.get("pipeline_stages", [])

    settings = deepcopy(tenant.settings or {})
    settings["pipeline_stages"] = custom_stages
    tenant.settings = settings
    flag_modified(tenant, "settings")

    link = (
        db.query(TenantIndustry)
        .filter(
            TenantIndustry.tenant_id == tenant.id,
            TenantIndustry.industry_id == industry.id,
        )
        .first()
    )

    if link:
        link.status = "active"
    else:
        db.add(
            TenantIndustry(
                tenant_id=tenant.id,
                industry_id=industry.id,
                status="active",
            )
        )

    tenant.is_onboarded = True
    db.commit()

    # Create tenant-specific navigation/features for the selected modules.
    activate_modules_for_tenant(db, tenant.id, sorted(selected_keys))

    return LaunchWorkspaceResponse(
        status="success",
        message="Workspace launched successfully",
        redirect_url="/dashboard",
    )


@router.get("/tenant-currency")
def get_tenant_currency(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "super_admin" or not current_user.tenant_id:
        return {"base_currency": "GBP", "currency_symbol": "£"}

    tenant = (
        db.query(Tenant)
        .filter(Tenant.id == current_user.tenant_id)
        .first()
    )
    if not tenant:
        return {"base_currency": "GBP", "currency_symbol": "£"}

    # Repair existing tenants whose launch flow previously assigned the
    # unmapped `tenant.currency` attribute instead of persisting base_currency.
    launch_config = tenant.launch_config or {}
    step1 = launch_config.get("step1") or {}
    selected_currency = step1.get("currency")

    if selected_currency:
        selected_currency = str(selected_currency).strip().upper()
        if selected_currency and tenant.base_currency != selected_currency:
            tenant.base_currency = selected_currency
            db.commit()

    base_currency = (tenant.base_currency or "GBP").upper()
    return {
        "base_currency": base_currency,
        "currency_symbol": get_currency_symbol(base_currency),
    }


@router.get("/my-modules")
def get_my_modules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "super_admin":
        all_modules = (
            db.query(ModuleMaster)
            .filter(ModuleMaster.is_active == True)
            .order_by(ModuleMaster.sort_order)
            .all()
        )
    else:
        tenant = (
            db.query(Tenant)
            .filter(Tenant.id == current_user.tenant_id)
            .first()
        )
        if not tenant:
            return {"modules": []}

        enabled_keys = set(tenant.enabled_modules or [])

        # Only allow always-on modules that are also part of this tenant's
        # selected industry template. This prevents cross-industry leakage.
        template = None
        if tenant.industry:
            template = (
                db.query(IndustryTemplate)
                .filter(
                    IndustryTemplate.key == tenant.industry,
                    IndustryTemplate.is_active == True,
                )
                .first()
            )

        # Fail closed: never expose modules without an active industry template.
        if not template:
            return {"modules": []}

        allowed_keys = get_template_module_keys(db, template)
        enabled_keys.intersection_update(allowed_keys)

        always_on = (
            db.query(ModuleMaster)
            .filter(
                ModuleMaster.is_always_on == True,
                ModuleMaster.is_active == True,
                ModuleMaster.key.in_(allowed_keys),
            )
            .all()
        )
        enabled_keys.update(module.key for module in always_on)

        if not enabled_keys:
            return {"modules": []}

        all_modules = (
            db.query(ModuleMaster)
            .filter(
                ModuleMaster.key.in_(enabled_keys),
                ModuleMaster.is_active == True,
            )
            .order_by(ModuleMaster.sort_order)
            .all()
        )

    module_map = {}
    for module in all_modules:
        module_map[module.key] = {
            "key": module.key,
            "title": module.name,
            "icon": module.icon or "Circle",
            "url": module.url_path or f"/{module.key}",
            "parent_key": module.parent_key,
            "category": module.category or "other",
            "sort_order": module.sort_order,
            "children": [],
        }

    top_level = []
    for module in all_modules:
        node = module_map[module.key]
        parent_key = module.parent_key

        if parent_key and parent_key in module_map:
            module_map[parent_key]["children"].append(node)
        else:
            top_level.append(node)

    top_level.sort(key=lambda item: item.get("sort_order", 999))

    category_icons = {
        "core": "Layers",
        "sales": "KanbanSquare",
        "fintech": "Landmark",
        "marketing": "Megaphone",
        "support": "Headphones",
        "ops": "Zap",
        "analytics": "BarChart3",
        "system": "Settings",
        "admin": "Crown",
    }
    category_order = [
        "core", "sales", "fintech", "marketing", "support",
        "ops", "analytics", "system", "admin",
    ]

    groups = {}
    for node in top_level:
        category = (node["category"] or "other").lower()

        if category not in groups:
            groups[category] = {
                "key": category,
                "label": category.upper(),
                "icon": category_icons.get(category, "Layers"),
                "items": [],
            }

        groups[category]["items"].append(node)

    sorted_groups = sorted(
        groups.values(),
        key=lambda group: (
            category_order.index(group["key"])
            if group["key"] in category_order
            else 999
        ),
    )

    return {"modules": sorted_groups}


@router.get("/master/industries")
def get_industries(db: Session = Depends(get_db)):
    industries = (
        db.query(IndustryTemplate)
        .filter(IndustryTemplate.is_active == True)
        .all()
    )
    return [
        {"key": industry.key, "label": industry.label}
        for industry in industries
    ]


@router.get("/master/industry-templates/{industry_key}")
def get_industry_template(
    industry_key: str,
    db: Session = Depends(get_db),
):
    template = get_active_industry_template(db, industry_key)

    allowed_module_keys = get_template_module_keys(db, template)

    # Only active catalogue modules are exposed to onboarding UI. The template
    # may retain associations for planned/inactive modules, but those must not
    # be preselected or offered until their module records are activated.
    active_modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.key.in_(allowed_module_keys),
            ModuleMaster.is_active == True,
        )
        .all()
        if allowed_module_keys
        else []
    )
    active_keys = {module.key for module in active_modules}

    default_module_rows = (
        db.query(IndustryTemplateModule.module_key)
        .filter(
            IndustryTemplateModule.template_id == template.id,
            IndustryTemplateModule.is_default.is_(True),
            IndustryTemplateModule.module_key.in_(active_keys),
        )
        .all()
    ) if active_keys else []
    default_modules = [module_key for (module_key,) in default_module_rows]

    pipeline_stages = [
        stage.name
        for stage in sorted(
            template.stages or [],
            key=lambda item: item.sort_order,
        )
    ]
    business_types = INDUSTRY_BUSINESS_TYPES.get(
        industry_key,
        INDUSTRY_BUSINESS_TYPES["default"],
    )

    return {
        # Existing key retained for frontend compatibility.
        "modules": default_modules,
        # Onboarding may select only active modules from the industry allowlist.
        "available_module_keys": sorted(active_keys),
        "pipeline_stages": pipeline_stages,
        "business_types": business_types,
    }
