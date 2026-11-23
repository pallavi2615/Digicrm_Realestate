
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
import os
import logging

os.makedirs("uploads/tasks", exist_ok=True)

from app.core.config import settings
from app.db.database import Base, engine, SessionLocal          # ⭐ SessionLocal add karo
from app.models.master import CountryMaster, ModuleMaster, FeatureMaster
from app.models import *
from app.routes import ( auth_routes,
                        onboarding_routes,
                         superadmin_routes, 
                         lead_routes, 
                         webhook_routes,
                        proposal_routes,  
                        proposal_template_routes, 
                        dashboard_routes, 
                        webhook_setting_routes,
                        webhook_event_routes,
                        company_routes,         
                        contact_routes,
                        pipelines_routes,
                        followup_routes, 
                        calendar_routes,
                        meeting_routes,
                        automation_routes,
                        )
from app.api.v1.ai import router as ai_router
from app.routes import tenants_routes
from app.core.seeder import seed_industries
from app.worker.followup_worker import start_worker, stop_worker
from app.routes import task_routes, ticket_routes
from app.worker.automation_worker import (
    start_automation_worker,
    stop_automation_worker,
)
from app.routes import audit_routes
from app.routes import report_routes
from app.routes import report_run_routes
from app.routes import notification_routes
from app.routes import landing_routes
from app.routes import user_routes
from app.routes import tenant_billing_routes
from app.routes import industry_routes
from app.routes import it_project_routes, it_ticket_routes, it_dashboard_routes
from app.routes import it_pipeline_routes
from app.routes import role_change_routes
from app.routes import cashflow_routes
from app.routes import payment_routes 
from app.routes import portal_routes
from app.routes import lead_source_routes
from app.routes import pack_routes
from app.routes import proposal_event_routes
from app.routes import cms_routes
from app.models.cms import (
    CmsPage,
    CmsPost,
    CmsHomeSlide,
    CmsMenuItem,
    CmsCampaign,
    CmsSeoSettings,
    CmsMedia,
)
from app.routes import workspace_template_routes
from app.models.workspace_template import WorkspaceTemplateLibrary
from app.routes import payout_routes
from app.routes import brand_routes
from app.routes import verification_settings_routes
from app.routes import education_routes
from app.routes import realestate_routes
from app.routes import re_buyer_routes
from app.routes import agency_routes
from app.routes import workspace_routes
from app.routes import wallet_routes
from app.models.wallet import Wallet, WalletTransaction
from app.models.digiverify import VerificationCheck
from app.models.system_setting import SystemSettings
from app.routes import wallet_routes, digiverify_routes
from app.worker.bharat_verify_monitor import (
    start_bharat_verify_monitor,
    stop_bharat_verify_monitor,
)
from app.routes import lead_schedule_routes
from app.worker.schedule_reminder import (
    start_schedule_reminder_worker,
    stop_schedule_reminder_worker,
)
from app.routes import tenant_document_routes 
from app.routes import status_label_routes
from apscheduler.schedulers.background import BackgroundScheduler
from app.tasks.sla_tasks import check_sla_breaches_background
from app.routes import tenant_module_routes
from app.routes import role_routes
from app.routes import launch_routes
from app.routes import (
    fintech_commission_routes,
    fintech_credit_checks_routes,
    fintech_kyc_routes,
    fintech_lender_routes,
    fintech_loan_routes,
)
from app.routes import b2c_integration_routes

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    debug=settings.DEBUG,
    docs_url="/docs",
    redoc_url="/redoc",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

# Only create tables that are NOT marked with skip_create
tables_to_create = [
    t for t in Base.metadata.sorted_tables
    if not t.info.get("skip_create", False)
]
Base.metadata.create_all(bind=engine, tables=tables_to_create)

# Routes
app.include_router(auth_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(onboarding_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(superadmin_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(lead_routes.router, prefix="/api/v1") 
app.include_router(proposal_routes.router, prefix=settings.API_V1_PREFIX)  
app.include_router(proposal_template_routes.router, prefix=settings.API_V1_PREFIX) 
app.include_router(ai_router, prefix="/api/v1")
app.include_router(dashboard_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(tenants_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(webhook_setting_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(webhook_event_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(company_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(contact_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(pipelines_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(followup_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(task_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(calendar_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(meeting_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(ticket_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(automation_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(audit_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(report_run_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(report_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(report_run_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(notification_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(landing_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(user_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(tenant_billing_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(industry_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(it_project_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(it_ticket_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(it_dashboard_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(it_pipeline_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(role_change_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(cashflow_routes.router, prefix=settings.API_V1_PREFIX,)
app.include_router(payment_routes.router, prefix=settings.API_V1_PREFIX,) 
app.include_router(portal_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(lead_source_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(pack_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(proposal_event_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(cms_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(workspace_template_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(payout_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(brand_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(education_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(realestate_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(re_buyer_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(agency_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(workspace_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(wallet_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(wallet_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(digiverify_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(lead_schedule_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(tenant_document_routes.router, prefix="/api/v1")
app.include_router(tenant_module_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(launch_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(role_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(fintech_commission_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(fintech_kyc_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(fintech_lender_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(fintech_loan_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(fintech_credit_checks_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(status_label_routes.router, prefix=f"{settings.API_V1_PREFIX}/fintech")
app.include_router(verification_settings_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(b2c_integration_routes.router, prefix=settings.API_V1_PREFIX)


# Public webhook (no /api/v1 prefix)
app.include_router(webhook_routes.router)                    


@app.get("/", tags=["Health"])
def root():
    return {"status": "ok sandeep", "app": settings.APP_NAME, "env": settings.APP_ENV}


@app.get("/health", tags=["Health"])
def health():
    return {"status": "healthy"}


# ═══════════════════════════════════════════════════════
# STARTUP — seed defaults (idempotent)
# ═══════════════════════════════════════════════════════
@app.on_event("startup")
def startup_event():
    # 1. Start workers
    start_worker()
    start_automation_worker()
    start_bharat_verify_monitor()
    start_schedule_reminder_worker() 

    # 2. Start SLA Background Job (Har 5 minute mein chalega)
    scheduler.add_job(
        check_sla_breaches_background, 
        'interval', 
        minutes=5, 
        id='sla_breach_checker',
        replace_existing=True
    )
    scheduler.start()
    logger.info(" Started SLA Breach Checker Background Job")

    # 3. Seed default CMS rows
    seed_industries()


@app.on_event("shutdown")
def shutdown_event():
    stop_worker()
    stop_automation_worker()
    stop_bharat_verify_monitor()
    stop_schedule_reminder_worker()

    if scheduler.running:
        scheduler.shutdown()
        logger.info(" Stopped SLA Breach Checker")


def seed_defaults():
    db = SessionLocal()
    try:
        # Existing CMS SEO seed
        existing = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()
        if not existing:
            db.add(CmsSeoSettings(
                id="global", site_name="DigiCRM AI",
                default_title="DigiCRM AI — The AI-native CRM",
                default_description="Multi-tenant AI-powered sales CRM.",
                robots_default="index,follow",
            ))
            logger.info("✅ Seeded CMS SEO settings")

        # ⭐ Country Master
        if not db.query(CountryMaster).first():
            db.add_all([
                CountryMaster(name="India", currency="INR", timezone="Asia/Kolkata", language="Hindi", phone_code="+91"),
                CountryMaster(name="United States", currency="USD", timezone="America/New_York", language="English", phone_code="+1"),
                CountryMaster(name="United Arab Emirates", currency="AED", timezone="Asia/Dubai", language="Arabic", phone_code="+971"),
                CountryMaster(name="United Kingdom", currency="GBP", timezone="Europe/London", language="English", phone_code="+44"),
            ])
            logger.info("✅ Seeded Country Master")

        # ⭐ Modules
        if not db.query(ModuleMaster).first():
            modules_data = [
                {"key": "leads", "name": "Leads Management", "icon": "Users", "category": "core", "is_core": True, "default_enabled": True, "dependencies": [], "sort_order": 1},
                {"key": "contacts", "name": "Contacts", "icon": "UserCheck", "category": "core", "is_core": True, "default_enabled": True, "dependencies": [], "sort_order": 2},
                {"key": "companies", "name": "Companies", "icon": "Building2", "category": "core", "is_core": True, "default_enabled": True, "dependencies": [], "sort_order": 3},
                {"key": "pipeline", "name": "Sales Pipeline", "icon": "KanbanSquare", "category": "core", "is_core": False, "default_enabled": True, "dependencies": ["leads"], "sort_order": 4},
                {"key": "loans", "name": "Loan Applications", "icon": "FileText", "category": "fintech", "is_core": False, "default_enabled": True, "dependencies": ["leads"], "sort_order": 5},
                {"key": "lenders", "name": "Lender Master", "icon": "Landmark", "category": "fintech", "is_core": False, "default_enabled": True, "dependencies": [], "sort_order": 6},
                {"key": "kyc", "name": "KYC Documents", "icon": "ShieldCheck", "category": "fintech", "is_core": False, "default_enabled": True, "dependencies": ["loans"], "sort_order": 7},
                {"key": "commissions", "name": "Commissions & Payouts", "icon": "IndianRupee", "category": "fintech", "is_core": False, "default_enabled": True, "dependencies": ["loans"], "sort_order": 8},
                {"key": "credit_checks", "name": "Credit Bureau Checks", "icon": "CreditCard", "category": "fintech", "is_core": False, "default_enabled": False, "dependencies": ["loans"], "sort_order": 9},
                {"key": "esign", "name": "e-Sign & Agreements", "icon": "FileSignature", "category": "fintech", "is_core": False, "default_enabled": False, "dependencies": ["loans"], "sort_order": 10},
                {"key": "campaigns", "name": "Campaigns & Forms", "icon": "Megaphone", "category": "marketing", "is_core": False, "default_enabled": False, "dependencies": ["leads"], "sort_order": 11},
                {"key": "whatsapp", "name": "WhatsApp & Communications", "icon": "MessageCircle", "category": "marketing", "is_core": False, "default_enabled": True, "dependencies": ["leads"], "sort_order": 12},
                {"key": "tickets", "name": "Customer Support", "icon": "Headphones", "category": "support", "is_core": False, "default_enabled": False, "dependencies": [], "sort_order": 13},
                {"key": "tasks", "name": "Tasks", "icon": "CheckSquare", "category": "ops", "is_core": False, "default_enabled": True, "dependencies": [], "sort_order": 14},
                {"key": "calendar", "name": "Calendar & Meetings", "icon": "Calendar", "category": "ops", "is_core": False, "default_enabled": True, "dependencies": [], "sort_order": 15},
                {"key": "automation", "name": "Workflow Automation", "icon": "Zap", "category": "ops", "is_core": False, "default_enabled": False, "dependencies": ["leads"], "sort_order": 16},
                {"key": "reports", "name": "Reports & Analytics", "icon": "BarChart3", "category": "analytics", "is_core": False, "default_enabled": True, "dependencies": ["leads"], "sort_order": 17},
                {"key": "partners", "name": "Partner Management", "icon": "Users2", "category": "analytics", "is_core": False, "default_enabled": False, "dependencies": ["leads"], "sort_order": 18},
                {"key": "finance", "name": "Finance & Billing", "icon": "Receipt", "category": "analytics", "is_core": False, "default_enabled": False, "dependencies": ["leads"], "sort_order": 19},
            ]
            for m in modules_data:
                db.add(ModuleMaster(**m))
            db.commit()
            logger.info("✅ Seeded Modules")

            # ⭐ Features
            features_map = {
                "leads": ["create", "import", "export", "assign", "bulk_edit", "delete"],
                "loans": ["create", "submit_to_bank", "sanction", "disburse", "reject"],
                "kyc": ["upload", "verify", "reject", "download"],
                "commissions": ["view", "mark_received", "dispute"],
                "lenders": ["create", "edit", "delete", "view_payout"],
                "whatsapp": ["send_message", "send_template", "bulk_send"],
                "reports": ["view_sales", "view_finance", "export_pdf", "export_excel"],
                "tasks": ["create", "assign", "complete"],
                "calendar": ["create_meeting", "reschedule"],
                "tickets": ["create", "assign", "resolve"],
            }
            for m_key, feats in features_map.items():
                module = db.query(ModuleMaster).filter(ModuleMaster.key == m_key).first()
                if module:
                    for f_key in feats:
                        db.add(FeatureMaster(
                            module_id=module.id, key=f_key,
                            name=f_key.replace("_", " ").title(),
                            description=f"{f_key} for {module.name}"
                        ))
            db.commit()
            logger.info("✅ Seeded Module Features")

    except Exception as e:
        logger.exception(f"❌ Seed failed: {e}")
        db.rollback()
    finally:
        db.close()
