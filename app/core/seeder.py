from sqlalchemy.orm import Session

from app.db.database import SessionLocal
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

            # Keep existing non-Real-Estate industry configurations untouched.
            if ind_data["key"] == "real_estate":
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

        db.commit()
        print("✅ Industry seeding completed successfully.")

    except Exception as exc:
        print(f"❌ Seeder Error: {exc}")
        db.rollback()
        raise
    finally:
        db.close()
