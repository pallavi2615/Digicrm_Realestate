
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.models.industry import Industry
from app.models.master import (
    IndustryTemplate,
    IndustryTemplateModule,
    IndustryTemplateStage,
)


# Industry template definitions.
# Module keys must match ModuleMaster.key values.
DEFAULT_INDUSTRIES = [
    {
        "key": "financial_services",
        "label": "Finance & NBFC CRM",
        # Use current ModuleMaster.key values from the module catalogue.
        # Keep this aligned with the existing financial_services template:
        # shared CRM modules plus the currently configured Fintech modules.
        "modules": [
            "crm_core",
            "leads",
            "contacts",
            "companies",
            "pipeline",
            "reports",
            "loans",
            "lenders",
            "kyc",
            "commissions",
            "finance",
        ],
        "stages": [
            "Lead",
            "Application",
            "KYC",
            "Documents",
            "Verification",
            "Underwriting",
            "Sanction",
            "Disbursement",
            "Collection",
        ],
    },
    {
        "key": "real_estate",
        "label": "Real Estate CRM",
        # Shared CRM modules stay outside the Real Estate workspace.
        # "pipeline" is the shared Sales Pipeline; "deals_pipeline" is
        # the separate Real Estate transaction pipeline.
        "modules": [
            "crm_core",
            "leads",
            "contacts",
            "companies",
            "pipeline",
            "reports",
            "industry_workspace",
            "properties",
            "owners",
            "documents",
            "brokerage",
            "site_visits",
            "deals_pipeline",
            "matching",
            "whatsapp",
            "tickets",
            "tasks",
            "calendar",
        ],
        # These are the shared CRM lead/sales pipeline stages.
        # Real Estate transaction stages belong to deals_pipeline.
        "stages": [
            "New",
            "Contacted",
            "Qualified",
            "Visit Scheduled",
            "Negotiation",
            "Won",
        ],
    },
    {
        "key": "service",
        "label": "Service CRM",
        # Service uses shared CRM modules only; it has no industry workspace.
        "modules": [
            "crm_core",
            "leads",
            "contacts",
            "companies",
            "pipeline",
            "lead_sources",
            "proposals",
            "followups",
            "crm_site_visits",
            "payments",
            "whatsapp",
            "tickets",
            "tasks",
            "calendar",
            "reports",
        ],
        "stages": [
            "New",
            "Contacted",
            "Qualified",
            "Proposal Sent",
            "Negotiation",
            "Won",
            "Lost",
        ],
    },
    {
        "key": "healthcare",
        "label": "Healthcare / Clinic",
        "modules": [
            "crm_core",
            "sales_pipeline",
            "reports_analytics",
            "industry_workspace",
            "customer_support",
        ],
        "stages": [
            "Inquiry",
            "Appointment",
            "Consultation",
            "Treatment",
            "Billing",
            "Follow-up",
        ],
    },
]

# Previous Real Estate default stages. If the stored stages still match this
# original seed exactly, they are safe to migrate to the new defaults. If a
# tenant/admin has customized them, preserve those custom stages.
LEGACY_REAL_ESTATE_STAGES = [
    "Lead",
    "Site Visit",
    "Negotiation",
    "Booking",
    "Loan Approval",
    "Registration",
]


def _sync_real_estate_modules(
    db: Session,
    template: IndustryTemplate,
    desired_module_keys: list[str],
) -> None:
    """Synchronize the Real Estate template's allowed module-key set."""
    existing_rows = (
        db.query(IndustryTemplateModule)
        .filter(IndustryTemplateModule.template_id == template.id)
        .all()
    )

    desired_keys = set(desired_module_keys)
    retained_keys: set[str] = set()

    # Remove obsolete keys and collapse any duplicate associations.
    for row in existing_rows:
        if row.module_key not in desired_keys or row.module_key in retained_keys:
            db.delete(row)
            continue

        retained_keys.add(row.module_key)
        row.is_default = True

    for module_key in desired_module_keys:
        if module_key not in retained_keys:
            db.add(
                IndustryTemplateModule(
                    template_id=template.id,
                    module_key=module_key,
                    is_default=True,
                )
            )


def _sync_service_modules(
    db: Session,
    template: IndustryTemplate,
    desired_module_keys: list[str],
) -> None:
    """Keep the Service template limited to its shared CRM module set."""
    existing_rows = (
        db.query(IndustryTemplateModule)
        .filter(IndustryTemplateModule.template_id == template.id)
        .all()
    )

    desired_keys = set(desired_module_keys)
    retained_keys: set[str] = set()

    for row in existing_rows:
        if row.module_key not in desired_keys or row.module_key in retained_keys:
            db.delete(row)
            continue

        retained_keys.add(row.module_key)
        row.is_default = True

    for module_key in desired_module_keys:
        if module_key not in retained_keys:
            db.add(
                IndustryTemplateModule(
                    template_id=template.id,
                    module_key=module_key,
                    is_default=True,
                )
            )


def _sync_real_estate_stages(
    db: Session,
    template: IndustryTemplate,
    desired_stages: list[str],
) -> None:
    """Update only untouched legacy defaults; preserve customized stages."""
    existing_rows = (
        db.query(IndustryTemplateStage)
        .filter(IndustryTemplateStage.template_id == template.id)
        .order_by(IndustryTemplateStage.sort_order, IndustryTemplateStage.id)
        .all()
    )

    existing_names = [row.name for row in existing_rows]

    if existing_names == desired_stages:
        for index, row in enumerate(existing_rows, start=1):
            row.sort_order = index
        return

    should_replace = not existing_rows or existing_names == LEGACY_REAL_ESTATE_STAGES

    if not should_replace:
        print(
            "ℹ️ Preserving customized Real Estate pipeline stages; "
            "stored stages differ from the original defaults."
        )
        return

    for row in existing_rows:
        db.delete(row)

    for index, stage_name in enumerate(desired_stages, start=1):
        db.add(
            IndustryTemplateStage(
                template_id=template.id,
                name=stage_name,
                sort_order=index,
            )
        )


def _seed_service_industry_catalog(db: Session) -> None:
    """Register Service for Super Admin tenant creation without publishing it."""
    industry = (
        db.query(Industry)
        .filter(Industry.key == "service")
        .first()
    )

    if industry is None:
        industry = Industry(
            key="service",
            name="Service CRM",
            description=(
                "Shared CRM workspace for service businesses and internal sales teams."
            ),
            icon="briefcase-business",
            price=0,
            currency="INR",
            is_active=True,
            is_public=False,
            order_index=999,
            status="available",
            category="professional_services",
        )
        db.add(industry)
        db.flush()
        print("➕ Added Service to the platform industry catalogue.")
        return

    # Preserve any existing description, icon, pricing, and ordering metadata.
    # Keep this internal-only industry selectable by Super Admin tenant creation.
    industry.is_active = True
    industry.status = "available"
    industry.is_public = False

    if not industry.name:
        industry.name = "Service CRM"


def _ensure_hr_workforce_available_for_all_industries(
    db: Session,
) -> None:
    """
    Make HR & Workforce and its child modules available as optional
    selections in every active industry template without activating them.

    Existing module selections are preserved. Newly added associations use
    is_default=False so existing tenants do not receive HR modules merely
    because the seeder runs.
    """
    db.flush()

    optional_module_keys = [
        "hr_workforce",
        "employee_directory",
        "attendance",
        "leave_management",
        "shifts_work_hours",
        "timesheets",
        "payroll_inputs",
        "performance_appraisals",
        "attendance_configure",
    ]

    active_templates = (
        db.query(IndustryTemplate)
        .filter(IndustryTemplate.is_active.is_(True))
        .all()
    )

    added_count = 0

    for template in active_templates:
        existing_keys = {
            row.module_key
            for row in db.query(IndustryTemplateModule)
            .filter(IndustryTemplateModule.template_id == template.id)
            .all()
        }

        for module_key in optional_module_keys:
            if module_key in existing_keys:
                continue

            db.add(
                IndustryTemplateModule(
                    template_id=template.id,
                    module_key=module_key,
                    is_default=False,
                )
            )
            added_count += 1

    if added_count:
        print(
            f"➕ HR & Workforce made available as optional modules; "
            f"added {added_count} template association(s)."
        )


def seed_industries() -> None:
    print("⏳ Checking and seeding industries...")
    db: Session = SessionLocal()

    try:
        for ind_data in DEFAULT_INDUSTRIES:
            template = (
                db.query(IndustryTemplate)
                .filter(IndustryTemplate.key == ind_data["key"])
                .first()
            )

            if template is None:
                print(f"➕ Inserting new industry: {ind_data['label']}")

                template = IndustryTemplate(
                    key=ind_data["key"],
                    label=ind_data["label"],
                    is_active=True,
                )
                db.add(template)
                db.flush()

                for module_key in ind_data["modules"]:
                    db.add(
                        IndustryTemplateModule(
                            template_id=template.id,
                            module_key=module_key,
                            is_default=True,
                        )
                    )

                for index, stage_name in enumerate(ind_data["stages"], start=1):
                    db.add(
                        IndustryTemplateStage(
                            template_id=template.id,
                            name=stage_name,
                            sort_order=index,
                        )
                    )

                continue

            # Keep existing non-target industry configurations untouched.
            if ind_data["key"] == "service":
                template.label = ind_data["label"]
                template.is_active = True

                _sync_service_modules(
                    db,
                    template,
                    ind_data["modules"],
                )

            elif ind_data["key"] == "real_estate":
                template.label = ind_data["label"]
                template.is_active = True

                _sync_real_estate_modules(
                    db,
                    template,
                    ind_data["modules"],
                )

                _sync_real_estate_stages(
                    db,
                    template,
                    ind_data["stages"],
                )

        _seed_service_industry_catalog(db)

        # Make HR & Workforce and all its child modules available as
        # optional selections without activating them for existing tenants.
        _ensure_hr_workforce_available_for_all_industries(db)

        db.commit()
        print("✅ Industry seeding completed successfully.")

    except Exception as exc:
        print(f"❌ Seeder Error: {exc}")
        db.rollback()
        raise

    finally:
        db.close()
