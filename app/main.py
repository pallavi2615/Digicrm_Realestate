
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
from app.routes import task_routes, ticket_routes, site_visit_routes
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
from app.worker.tenant_email_sync_worker import (
    start_tenant_email_sync_worker,
    stop_tenant_email_sync_worker,
)
from app.routes import tenant_document_routes 
from app.routes import status_label_routes
from apscheduler.schedulers.background import BackgroundScheduler
from app.tasks.sla_tasks import check_sla_breaches_background
from app.services.attendance_review_service import process_overdue_attendance_reviews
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
from app.routes import communication_routes
from app.routes import taskvocal_call_routes
from app.routes import taskvocal_provisioning_routes
from app.routes import email_template_routes
from app.routes import email_provider_routes
from app.routes import whatsapp_window_routes
from app.routes import greeter_routes
from app.routes import taskvocal_webhook_routes
from app.routes import lead_qualification_routes
from app.routes import attendance_routes
from app.routes import timesheet_routes
from app.routes import timesheet_policy_routes
from app.routes import performance_routes
from app.routes import payslip_routes
from app.routes import payroll_routes
from app.routes import product_routes
from app.routes import product_category_routes

logger = logging.getLogger(__name__)

scheduler = BackgroundScheduler()


def process_attendance_review_sla_background():
    """Process attendance reviews whose 24-hour review deadline has elapsed."""
    db = SessionLocal()
    try:
        result = process_overdue_attendance_reviews(db)
        db.commit()
        if result.get("processed") or result.get("escalated"):
            logger.info("Attendance review SLA processor: %s", result)
    except Exception:
        db.rollback()
        logger.exception("Attendance review SLA processor failed")
    finally:
        db.close()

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
app.include_router(attendance_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(timesheet_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(timesheet_policy_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(performance_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(payslip_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(payroll_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(product_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(product_category_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(auth_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(onboarding_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(superadmin_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(lead_routes.router, prefix="/api/v1") 
app.include_router(
    lead_qualification_routes.router,
    prefix="/api/v1"
)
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
app.include_router(site_visit_routes.router, prefix=settings.API_V1_PREFIX)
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
app.include_router(communication_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(taskvocal_call_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(taskvocal_provisioning_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(email_template_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(email_provider_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(whatsapp_window_routes.router, prefix=settings.API_V1_PREFIX)
app.include_router(greeter_routes.router, prefix=settings.API_V1_PREFIX)


# Public webhook (no /api/v1 prefix)
app.include_router(webhook_routes.router)
app.include_router(taskvocal_webhook_routes.router)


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
    start_tenant_email_sync_worker()

    # 2. Start SLA Background Job (Har 5 minute mein chalega)
    scheduler.add_job(
        check_sla_breaches_background,
        'interval',
        minutes=5,
        id='sla_breach_checker',
        replace_existing=True
    )

    # Attendance review SLA is independent of daily attendance finalization.
    # It only processes pending review records after their 24-hour deadline.
    scheduler.add_job(
        process_attendance_review_sla_background,
        'interval',
        minutes=5,
        id='attendance_review_sla_processor',
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )

    scheduler.start()
    logger.info("Started SLA Breach Checker and Attendance Review SLA Processor")

    # 3. Seed shared defaults first (countries, module catalogue, features, CMS SEO).
    # This function is defined below and is available when the startup event runs.
    seed_defaults()

    # 4. Seed industry templates after the shared module catalogue exists.
    seed_industries()


@app.on_event("shutdown")
def shutdown_event():
    stop_worker()
    stop_automation_worker()
    stop_bharat_verify_monitor()
    stop_schedule_reminder_worker()
    stop_tenant_email_sync_worker()

    if scheduler.running:
        scheduler.shutdown()
        logger.info("Stopped SLA Breach Checker and Attendance Review SLA Processor")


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
        # Keep India’s currency correct even when the country table already
        # contains older seed data. The previous table-empty-only seed skipped
        # updates on existing databases, which could leave India mapped to EUR.
        india = (
            db.query(CountryMaster)
            .filter(CountryMaster.name == "India")
            .first()
        )
        if india:
            india.currency = "INR"
            india.timezone = "Asia/Kolkata"
            india.phone_code = "+91"
            if not india.language:
                india.language = "Hindi"
        else:
            db.add(CountryMaster(
                name="India",
                currency="INR",
                timezone="Asia/Kolkata",
                language="Hindi",
                phone_code="+91",
            ))
            logger.info("✅ Seeded India Country Master")

        if not db.query(CountryMaster).filter(CountryMaster.name == "United States").first():
            db.add(CountryMaster(name="United States", currency="USD", timezone="America/New_York", language="English", phone_code="+1"))
        if not db.query(CountryMaster).filter(CountryMaster.name == "United Arab Emirates").first():
            db.add(CountryMaster(name="United Arab Emirates", currency="AED", timezone="Asia/Dubai", language="Arabic", phone_code="+971"))
        if not db.query(CountryMaster).filter(CountryMaster.name == "United Kingdom").first():
            db.add(CountryMaster(name="United Kingdom", currency="GBP", timezone="Europe/London", language="English", phone_code="+44"))

        # ⭐ Module catalogue
        # Upsert metadata so new navigation fields are applied to existing rows.
        # Existing modules not listed here are deliberately left untouched.
        modules_data = [
            # Shared CRM Core parent and children
            {
                "key": "crm_core", "name": "CRM Core", "icon": "Layers",
                "category": "core", "is_core": True, "default_enabled": True,
                "dependencies": [], "sort_order": 1, "parent_key": None,
                "url_path": "/leads", "is_active": True, "is_always_on": True,
            },
            {
                "key": "leads", "name": "Leads", "icon": "Users",
                "category": "core", "is_core": True, "default_enabled": True,
                "dependencies": [], "sort_order": 2, "parent_key": "crm_core",
                "url_path": "/leads", "is_active": True, "is_always_on": True,
            },
            {
                "key": "contacts", "name": "Contacts", "icon": "UserCheck",
                "category": "core", "is_core": True, "default_enabled": True,
                "dependencies": [], "sort_order": 3, "parent_key": "crm_core",
                "url_path": "/contacts", "is_active": True, "is_always_on": True,
            },
            {
                "key": "companies", "name": "Companies", "icon": "Building2",
                "category": "core", "is_core": True, "default_enabled": True,
                "dependencies": [], "sort_order": 4, "parent_key": "crm_core",
                "url_path": "/companies", "is_active": True, "is_always_on": True,
            },

            # Shared CRM sales pipeline — not the Real Estate deals pipeline
            {
                "key": "pipeline", "name": "Sales Pipeline", "icon": "KanbanSquare",
                "category": "sales", "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 5, "parent_key": None,
                "url_path": "/pipeline", "is_active": True,
            },

            # Legacy catalogue entry retained but retired. The shared Dashboard
            # navigation item routes to the tenant's industry dashboard.
            {
                "key": "realestate_dashboard", "name": "Real Estate CRM Dashboard",
                "icon": "LayoutDashboard", "category": "core", "is_core": False,
                "default_enabled": False, "dependencies": [], "sort_order": 6,
                "parent_key": None, "url_path": "/realestate", "is_active": False,
                "is_always_on": False,
            },
            {
                "key": "industry_workspace", "name": "Industry Workspace",
                "icon": "Home", "category": "workspace", "is_core": False,
                "default_enabled": True, "dependencies": [], "sort_order": 7,
                "parent_key": None, "url_path": "/realestate", "is_active": True,
            },
            {
                "key": "properties", "name": "Properties", "icon": "House",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 8, "parent_key": "industry_workspace",
                "url_path": "/realestate/properties", "is_active": True,
            },
            {
                "key": "owners", "name": "Owners", "icon": "UserRound",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 9, "parent_key": "industry_workspace",
                "url_path": "/realestate/owners", "is_active": True,
            },
            {
                "key": "documents", "name": "Documents", "icon": "FolderOpen",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 10, "parent_key": "industry_workspace",
                "url_path": "/realestate/documents", "is_active": True,
            },
            {
                "key": "brokerage", "name": "Brokerage", "icon": "IndianRupee",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 11, "parent_key": "industry_workspace",
                "url_path": "/realestate/brokerage", "is_active": True,
            },
            {
                "key": "site_visits", "name": "Site Visits", "icon": "MapPin",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": ["leads", "properties"], "sort_order": 12,
                "parent_key": "industry_workspace", "url_path": "/realestate/visits",
                "is_active": True,
            },
            {
                "key": "deals_pipeline", "name": "Deals Pipeline", "icon": "GitBranch",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": ["properties"], "sort_order": 13,
                "parent_key": "industry_workspace", "url_path": "/realestate/pipeline",
                "is_active": True,
            },
            {
                "key": "matching", "name": "Matching", "icon": "Target",
                "category": "workspace", "is_core": False, "default_enabled": True,
                "dependencies": ["leads", "properties"], "sort_order": 14,
                "parent_key": "industry_workspace", "url_path": "/realestate/match",
                "is_active": True,
            },
            {
                "key": "projects", "name": "Projects", "icon": "Building2",
                "category": "workspace", "is_core": False, "default_enabled": False,
                "dependencies": [], "sort_order": 15,
                "parent_key": "industry_workspace", "url_path": "/realestate/projects",
                "is_active": True,
            },
            {
                "key": "clients", "name": "Clients & KYC", "icon": "Contact",
                "category": "workspace", "is_core": False, "default_enabled": False,
                "dependencies": ["leads"], "sort_order": 16,
                "parent_key": "industry_workspace", "url_path": "/realestate/clients",
                "is_active": True,
            },
            {
                "key": "re_analytics", "name": "Real Estate Analytics",
                "icon": "ChartNoAxesCombined", "category": "analytics",
                "is_core": False, "default_enabled": False, "dependencies": [],
                "sort_order": 17, "parent_key": "industry_workspace",
                "url_path": "/realestate/analytics", "is_active": True,
            },

            # Shared Marketing, Support and Operations
            {
                "key": "campaigns", "name": "Campaigns & Forms", "icon": "Megaphone",
                "category": "marketing", "is_core": False, "default_enabled": False,
                "dependencies": ["leads"], "sort_order": 20, "parent_key": None,
                "url_path": "/campaigns", "is_active": True,
            },
            {
                "key": "whatsapp", "name": "WhatsApp & Communications",
                "icon": "MessageCircle", "category": "marketing", "is_core": False,
                "default_enabled": True, "dependencies": ["leads"], "sort_order": 21,
                "parent_key": None, "url_path": "/whatsapp", "is_active": True,
            },
            {
                "key": "tickets", "name": "Customer Support", "icon": "Headphones",
                "category": "support", "is_core": False, "default_enabled": False,
                "dependencies": [], "sort_order": 22, "parent_key": None,
                "url_path": "/tickets", "is_active": True,
            },
            {
                "key": "tasks", "name": "Tasks", "icon": "CheckSquare",
                "category": "ops", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 23, "parent_key": None,
                "url_path": "/tasks", "is_active": True,
            },
            {
                "key": "calendar", "name": "Calendar & Meetings", "icon": "Calendar",
                "category": "ops", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 24, "parent_key": None,
                "url_path": "/calendar", "is_active": True,
            },
            {
                "key": "automation", "name": "Workflow Automation", "icon": "Zap",
                "category": "ops", "is_core": False, "default_enabled": False,
                "dependencies": ["leads"], "sort_order": 25, "parent_key": None,
                "url_path": "/automation", "is_active": True,
            },
            {
                "key": "reports", "name": "Reports & Analytics", "icon": "BarChart3",
                "category": "analytics", "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 26, "parent_key": None,
                "url_path": "/reports", "is_active": True,
            },

            # Shared Service CRM modules
            {
                "key": "lead_sources", "name": "Lead Sources",
                "icon": "TrendingUp", "category": "sales",
                "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 27,
                "parent_key": None, "url_path": "/lead-sources",
                "is_active": True,
            },
            {
                "key": "proposals", "name": "Proposals",
                "icon": "FileText", "category": "sales",
                "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 28,
                "parent_key": None, "url_path": "/proposals",
                "is_active": True,
            },
            {
                "key": "followups", "name": "Follow-ups",
                "icon": "Clock", "category": "ops",
                "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 29,
                "parent_key": None, "url_path": "/followups",
                "is_active": True,
            },
            {
                "key": "payments", "name": "Payments",
                "icon": "CreditCard", "category": "finance",
                "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 40,
                "parent_key": None, "url_path": "/payments",
                "is_active": True,
            },

            # Existing Fintech modules — retain their keys and route identities.
            {
                "key": "loans", "name": "Loan Applications", "icon": "FileText",
                "category": "fintech", "is_core": False, "default_enabled": True,
                "dependencies": ["leads"], "sort_order": 30, "parent_key": None,
                "url_path": "/fintech/loans", "is_active": True,
            },
            {
                "key": "lenders", "name": "Lender Master", "icon": "Landmark",
                "category": "fintech", "is_core": False, "default_enabled": True,
                "dependencies": [], "sort_order": 31, "parent_key": None,
                "url_path": "/fintech/lenders", "is_active": True,
            },
            {
                "key": "kyc", "name": "KYC Documents", "icon": "ShieldCheck",
                "category": "fintech", "is_core": False, "default_enabled": True,
                "dependencies": ["loans"], "sort_order": 32, "parent_key": None,
                "url_path": "/fintech/kyc", "is_active": True,
            },
            {
                "key": "commissions", "name": "Commissions & Payouts",
                "icon": "IndianRupee", "category": "fintech", "is_core": False,
                "default_enabled": True, "dependencies": ["loans"], "sort_order": 33,
                "parent_key": None, "url_path": "/fintech/commissions", "is_active": True,
            },
            {
                "key": "credit_checks", "name": "Credit Bureau Checks",
                "icon": "CreditCard", "category": "fintech", "is_core": False,
                "default_enabled": False, "dependencies": ["loans"], "sort_order": 34,
                "parent_key": None, "url_path": "/fintech/credit-checks", "is_active": True,
            },
            {
                "key": "esign", "name": "e-Sign & Agreements", "icon": "FileSignature",
                "category": "fintech", "is_core": False, "default_enabled": False,
                "dependencies": ["loans"], "sort_order": 35, "parent_key": None,
                "url_path": "/fintech/esign", "is_active": True,
            },
            {
                "key": "partners", "name": "Partner Management", "icon": "Users2",
                "category": "analytics", "is_core": False, "default_enabled": False,
                "dependencies": ["leads"], "sort_order": 36, "parent_key": None,
                "url_path": "/partners", "is_active": True,
            },
            {
                "key": "finance", "name": "Finance & Billing", "icon": "Receipt",
                "category": "analytics", "is_core": False, "default_enabled": False,
                "dependencies": ["leads"], "sort_order": 37, "parent_key": None,
                "url_path": "/finance", "is_active": True,
            },

            # HR & Workforce is an optional module group. Its child modules are
            # independently selectable; Attendance remains optional and is not
            # automatically activated for existing tenants.
            {
                "key": "hr_workforce",
                "name": "HR & Workforce",
                "icon": "Users",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": [],
                "sort_order": 38,
                "parent_key": None,
                "url_path": "/hr-workforce",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "employee_directory",
                "name": "Employee Directory",
                "icon": "ContactRound",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": [],
                "sort_order": 1,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/employees",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "attendance",
                "name": "Attendance",
                "icon": "CalendarCheck",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": [],
                "sort_order": 2,
                "parent_key": "hr_workforce",
                "url_path": "/attendance",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "leave_management",
                "name": "Leave Management",
                "icon": "CalendarDays",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": ["attendance"],
                "sort_order": 3,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/leave",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "shifts_work_hours",
                "name": "Shifts & Work Hours",
                "icon": "Clock",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": ["attendance"],
                "sort_order": 4,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/shifts",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "timesheets",
                "name": "Timesheets",
                "icon": "ClipboardList",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": ["attendance"],
                "sort_order": 5,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/timesheets",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "payroll_inputs",
                "name": "Payroll Inputs",
                "icon": "Wallet",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": ["attendance"],
                "sort_order": 6,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/payroll-inputs",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "performance_appraisals",
                "name": "Performance & Appraisals",
                "icon": "ChartNoAxesCombined",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": [],
                "sort_order": 7,
                "parent_key": "hr_workforce",
                "url_path": "/hr-workforce/performance",
                "is_active": True,
                "is_always_on": False,
            },
            {
                "key": "attendance_configure",
                "name": "Attendance Configure",
                "icon": "Settings",
                "category": "hr_workforce",
                "is_core": False,
                "default_enabled": False,
                "dependencies": ["attendance"],
                "sort_order": 8,
                "parent_key": "hr_workforce",
                "url_path": "/attendance/configure",
                "is_active": True,
                "is_always_on": False,
            },

        ]

        for module_data in modules_data:
            module = (
                db.query(ModuleMaster)
                .filter(ModuleMaster.key == module_data["key"])
                .first()
            )
            if module is None:
                module = ModuleMaster(**module_data)
                db.add(module)
            else:
                for field, value in module_data.items():
                    if field != "key":
                        setattr(module, field, value)

        db.flush()
        logger.info("✅ Module catalogue synchronized")

        # ⭐ Features — add only missing feature keys; preserve existing records.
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
            "properties": ["create", "edit", "archive", "restore"],
            "owners": ["create", "edit", "archive", "restore"],
            "site_visits": ["create", "assign", "check_in", "complete"],
            "deals_pipeline": ["create", "move_stage", "mark_won", "mark_lost"],
            "matching": ["view_matches", "share_listing"],
            "brokerage": ["view", "record_received", "mark_disputed"],
            "documents": ["upload", "verify", "reject", "download"],
        }

        for module_key, feature_keys in features_map.items():
            module = (
                db.query(ModuleMaster)
                .filter(ModuleMaster.key == module_key)
                .first()
            )
            if not module:
                continue

            existing_feature_keys = {
                feature.key
                for feature in db.query(FeatureMaster)
                .filter(FeatureMaster.module_id == module.id)
                .all()
            }

            for feature_key in feature_keys:
                if feature_key in existing_feature_keys:
                    continue
                db.add(
                    FeatureMaster(
                        module_id=module.id,
                        key=feature_key,
                        name=feature_key.replace("_", " ").title(),
                        description=f"{feature_key} for {module.name}",
                    )
                )

        db.commit()
        logger.info("✅ Module features synchronized")

    except Exception as e:
        logger.exception(f"❌ Seed failed: {e}")
        db.rollback()
    finally:
        db.close()
