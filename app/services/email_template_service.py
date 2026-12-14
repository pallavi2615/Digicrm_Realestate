"""Tenant-safe business logic for system and tenant email templates."""

from typing import Optional, Sequence
import re

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.email_template import EmailTemplate


class EmailTemplateServiceError(ValueError):
    """Raised when an email-template operation is invalid or out of scope."""


def _validate_tenant_id(tenant_id: int) -> None:
    if not isinstance(tenant_id, int) or tenant_id <= 0:
        raise EmailTemplateServiceError("A valid tenant_id is required.")


def _validate_template_variables(
    *,
    subject: str,
    html_body: str,
    text_body: Optional[str],
    available_variables: Optional[list[str]],
) -> list[str]:
    """Ensure every template placeholder is declared exactly once by name."""
    if available_variables is None:
        declared_values: list[str] = []
    elif isinstance(available_variables, list):
        declared_values = available_variables
    else:
        raise EmailTemplateServiceError("available_variables must be a list of names.")

    declared: set[str] = set()
    for value in declared_values:
        if not isinstance(value, str):
            raise EmailTemplateServiceError("Every available variable must be a string.")
        name = value.strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise EmailTemplateServiceError(
                "Template variables must use lowercase letters, numbers, and underscores, and start with a letter."
            )
        declared.add(name)

    placeholder_pattern = re.compile(r"\{\{\s*([a-zA-Z][a-zA-Z0-9_]*)\s*\}\}")
    used: set[str] = set()
    for field_name, content in (
        ("subject", subject),
        ("html_body", html_body),
        ("text_body", text_body or ""),
    ):
        if not isinstance(content, str):
            raise EmailTemplateServiceError(f"{field_name} must be text.")
        used.update(placeholder_pattern.findall(content))
        # Catch malformed/unrecognized double-brace expressions rather than
        # silently saving text that the renderer cannot substitute.
        stripped = placeholder_pattern.sub("", content)
        if "{{" in stripped or "}}" in stripped:
            raise EmailTemplateServiceError(
                f"{field_name} contains a malformed template placeholder."
            )

    undeclared = used - declared
    if undeclared:
        names = ", ".join(sorted(undeclared))
        raise EmailTemplateServiceError(
            f"Template uses variable(s) not listed in available_variables: {names}."
        )

    return sorted(declared)


def list_email_templates(
    db: Session,
    tenant_id: int,
    *,
    category: Optional[str] = None,
    include_inactive: bool = False,
) -> Sequence[EmailTemplate]:
    """List active system templates and templates owned by this tenant only."""
    _validate_tenant_id(tenant_id)
    query = db.query(EmailTemplate).filter(
        or_(EmailTemplate.is_system.is_(True), EmailTemplate.tenant_id == tenant_id)
    )
    if not include_inactive:
        query = query.filter(EmailTemplate.is_active.is_(True))
    if category:
        query = query.filter(EmailTemplate.category == category)
    return query.order_by(
        EmailTemplate.is_system.desc(),
        EmailTemplate.category.asc().nullsfirst(),
        EmailTemplate.name.asc(),
    ).all()


def get_email_template(
    db: Session,
    tenant_id: int,
    template_id: int,
    *,
    include_inactive: bool = False,
) -> EmailTemplate:
    """Get a system template or a template belonging to the given tenant."""
    _validate_tenant_id(tenant_id)
    if not isinstance(template_id, int) or template_id <= 0:
        raise EmailTemplateServiceError("A valid template_id is required.")
    query = db.query(EmailTemplate).filter(
        EmailTemplate.id == template_id,
        or_(EmailTemplate.is_system.is_(True), EmailTemplate.tenant_id == tenant_id),
    )
    if not include_inactive:
        query = query.filter(EmailTemplate.is_active.is_(True))
    template = query.first()
    if template is None:
        raise EmailTemplateServiceError("Email template was not found.")
    return template


def _clear_default_for_category(
    db: Session,
    tenant_id: int,
    category: Optional[str],
    *,
    exclude_template_id: Optional[int] = None,
) -> None:
    query = db.query(EmailTemplate).filter(
        EmailTemplate.tenant_id == tenant_id,
        EmailTemplate.is_system.is_(False),
        EmailTemplate.is_default.is_(True),
    )
    if category is None:
        query = query.filter(EmailTemplate.category.is_(None))
    else:
        query = query.filter(EmailTemplate.category == category)
    if exclude_template_id is not None:
        query = query.filter(EmailTemplate.id != exclude_template_id)
    query.update({EmailTemplate.is_default: False}, synchronize_session=False)


def create_email_template(
    db: Session,
    tenant_id: int,
    created_by_user_id: Optional[int],
    *,
    name: str,
    subject: str,
    html_body: str,
    category: Optional[str] = None,
    text_body: Optional[str] = None,
    available_variables: Optional[list[str]] = None,
    is_default: bool = False,
    source_filename: Optional[str] = None,
) -> EmailTemplate:
    """Create a tenant-owned template; callers cannot create system templates."""
    _validate_tenant_id(tenant_id)
    if not name or not name.strip():
        raise EmailTemplateServiceError("Template name is required.")
    if not subject or not subject.strip():
        raise EmailTemplateServiceError("Template subject is required.")
    if not html_body or not html_body.strip():
        raise EmailTemplateServiceError("Template HTML body is required.")

    normalized_variables = _validate_template_variables(
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        available_variables=available_variables,
    )
    normalized_category = category.strip() if category and category.strip() else None
    template = EmailTemplate(
        tenant_id=tenant_id,
        created_by_user_id=created_by_user_id,
        updated_by_user_id=created_by_user_id,
        name=name.strip(),
        category=normalized_category,
        subject=subject.strip(),
        html_body=html_body,
        text_body=text_body,
        available_variables=normalized_variables,
        source_filename=source_filename,
        is_system=False,
        is_default=False,
        is_active=True,
    )
    try:
        if is_default:
            _clear_default_for_category(db, tenant_id, normalized_category)
            template.is_default = True
        db.add(template)
        db.commit()
        db.refresh(template)
        return template
    except IntegrityError as exc:
        db.rollback()
        raise EmailTemplateServiceError(
            "A template with this name already exists for your tenant."
        ) from exc
    except Exception:
        db.rollback()
        raise


def update_email_template(
    db: Session,
    tenant_id: int,
    template_id: int,
    updated_by_user_id: Optional[int],
    updates: dict,
) -> EmailTemplate:
    """Update a tenant-owned template; system templates are always read-only."""
    template = get_email_template(db, tenant_id, template_id, include_inactive=True)
    if template.is_system or template.tenant_id != tenant_id:
        raise EmailTemplateServiceError("System templates cannot be modified.")

    allowed_fields = {
        "name", "category", "subject", "html_body", "text_body",
        "available_variables", "is_default", "is_active",
    }
    unknown_fields = set(updates) - allowed_fields
    if unknown_fields:
        raise EmailTemplateServiceError(
            "Unsupported template fields: " + ", ".join(sorted(unknown_fields))
        )
    if not updates:
        raise EmailTemplateServiceError("At least one update field is required.")

    normalized = dict(updates)
    for field in ("name", "subject"):
        if field in normalized:
            value = normalized[field]
            if not isinstance(value, str) or not value.strip():
                raise EmailTemplateServiceError(f"{field} cannot be blank.")
            normalized[field] = value.strip()
    if "category" in normalized:
        value = normalized["category"]
        normalized["category"] = value.strip() if value and value.strip() else None
    if "html_body" in normalized and (
        not isinstance(normalized["html_body"], str)
        or not normalized["html_body"].strip()
    ):
        raise EmailTemplateServiceError("Template HTML body cannot be blank.")
    if "text_body" in normalized and normalized["text_body"] is not None and not isinstance(normalized["text_body"], str):
        raise EmailTemplateServiceError("text_body must be text or null.")
    if "available_variables" in normalized and not isinstance(normalized["available_variables"], list):
        raise EmailTemplateServiceError("available_variables must be a list of names.")

    effective_variables = _validate_template_variables(
        subject=normalized.get("subject", template.subject),
        html_body=normalized.get("html_body", template.html_body),
        text_body=normalized.get("text_body", template.text_body),
        available_variables=normalized.get("available_variables", template.available_variables),
    )
    if "available_variables" in normalized:
        normalized["available_variables"] = effective_variables

    new_category = normalized.get("category", template.category)
    make_default = normalized.get("is_default", template.is_default)
    try:
        if make_default:
            _clear_default_for_category(
                db,
                tenant_id,
                new_category,
                exclude_template_id=template.id,
            )
        for field, value in normalized.items():
            setattr(template, field, value)
        template.updated_by_user_id = updated_by_user_id
        db.commit()
        db.refresh(template)
        return template
    except IntegrityError as exc:
        db.rollback()
        raise EmailTemplateServiceError(
            "A template with this name already exists for your tenant."
        ) from exc
    except Exception:
        db.rollback()
        raise


def delete_email_template(
    db: Session,
    tenant_id: int,
    template_id: int,
) -> None:
    """Delete a tenant-owned template; system templates cannot be deleted."""
    template = get_email_template(db, tenant_id, template_id, include_inactive=True)
    if template.is_system or template.tenant_id != tenant_id:
        raise EmailTemplateServiceError("System templates cannot be deleted.")
    try:
        db.delete(template)
        db.commit()
    except Exception:
        db.rollback()
        raise
