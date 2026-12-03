"""
Tenant onboarding service.
"""

import logging
from typing import Optional, List, Tuple

from sqlalchemy.orm import Session

from app.models.tenant import Tenant
from app.models.user import User
from app.models.industry import Industry, TenantIndustry
from app.core.security import hash_password
from app.utils.password import generate_temp_password
from app.utils.email import send_tenant_welcome_with_credentials
from app.services.automation_service import create_default_automation_rules
from app.services.template_services import create_default_templates_for_industry

logger = logging.getLogger(__name__)


# Backward-compatible aliases used by older tenant-creation forms.
# Current forms submit the industry key from the industries table directly.
TEMPLATE_TO_INDUSTRIES = {
    "it_services": ["it_company"],
    "real_estate": ["real_estate"],
    "coaching": ["coaching"],
}


def _resolve_available_industry(
    db: Session,
    industry_template: Optional[str],
) -> Optional[Industry]:
    """Resolve a submitted template/industry key to an available catalog entry."""
    if not industry_template:
        return None

    submitted_key = industry_template.strip()
    if not submitted_key:
        raise ValueError("Industry must not be empty.")

    industry_key = TEMPLATE_TO_INDUSTRIES.get(submitted_key, [submitted_key])[0]
    industry = (
        db.query(Industry)
        .filter(
            Industry.key == industry_key,
            Industry.is_active.is_(True),
            Industry.status == "available",
        )
        .first()
    )

    if not industry:
        raise ValueError(
            f"Industry '{submitted_key}' is not available for tenant creation."
        )

    return industry


def create_tenant_with_admin(
    db: Session,
    *,
    name: str,
    slug: str,
    admin_email: str,
    admin_full_name: str,
    admin_role: str = "admin",
    plan: Optional[str] = "lite",
    industry_template: Optional[str] = None,
    tagline: Optional[str] = None,
    primary_color: Optional[str] = "#4F46E5",
    accent_color: Optional[str] = "#a855f7",
    logo_url: Optional[str] = None,
    custom_domain: Optional[str] = None,
    created_by: Optional[User] = None,
) -> Tuple[Tenant, User, str, List[str], bool, Optional[str]]:
    """
    Create a tenant and its initial admin user.

    Returns:
        (tenant, admin_user, temp_password, assigned_industry_keys, email_sent, email_error)

    When an industry is supplied, it must resolve to an active catalog entry
    whose status is ``available``. The canonical catalog key is stored in
    Tenant.industry and subscribed through TenantIndustry.
    """

    # Validate the industry before creating any records or running seed logic.
    industry = _resolve_available_industry(db, industry_template)
    industry_key = industry.key if industry else None

    # 1. Create Tenant.
    tenant = Tenant(
        name=name,
        subdomain=slug,
        plan=plan or "lite",
        # Store the canonical industry key in both fields so legacy
        # industry-aware code cannot read a stale submitted alias.
        industry_template=industry_key,
        industry=industry_key,
        tagline=tagline,
        primary_color=primary_color or "#4F46E5",
        accent_color=accent_color or "#a855f7",
        logo_url=logo_url,
        custom_domain=custom_domain,
        status="active",
        settings={"webhook_enabled": True},
        branding={},
    )
    db.add(tenant)
    db.flush()

    # 2. Seed default automation rules.
    create_default_automation_rules(db, tenant.id)

    # 3. Generate temporary password and create the tenant admin.
    temp_password = generate_temp_password(12)
    password_hash = hash_password(temp_password)

    admin_user = User(
        full_name=admin_full_name,
        email=admin_email,
        password_hash=password_hash,
        role=admin_role,
        status="active",
        tenant_id=tenant.id,
        must_change_password=True,
        email_verified=False,
        invited_by=created_by.id if created_by else None,
    )
    db.add(admin_user)
    db.flush()

    # 4. Subscribe the tenant to the selected, validated industry.
    assigned_keys: List[str] = []
    if industry:
        db.add(
            TenantIndustry(
                tenant_id=tenant.id,
                industry_id=industry.id,
                granted_by=created_by.id if created_by else None,
                status="active",
            )
        )
        assigned_keys.append(industry.key)

    db.flush()

    # 5. Seed proposal templates for the subscribed industry.
    for assigned_key in assigned_keys:
        create_default_templates_for_industry(
            db,
            tenant_id=tenant.id,
            industry_key=assigned_key,
            created_by=created_by.id if created_by else None,
        )

    # 6. Send the welcome email. Email failure does not undo tenant creation.
    email_sent = False
    email_error: Optional[str] = None
    try:
        email_sent = send_tenant_welcome_with_credentials(
            to_email=admin_email,
            admin_name=admin_full_name,
            tenant_name=name,
            temp_password=temp_password,
        )
        if not email_sent:
            email_error = "SMTP send failed — check SMTP settings"
    except Exception as exc:
        logger.exception("Welcome email failed: %s", exc)
        email_error = str(exc)

    return tenant, admin_user, temp_password, assigned_keys, email_sent, email_error
