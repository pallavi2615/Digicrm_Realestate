"""
Real Estate CRM — query scoping helpers.

Provides reusable SQLAlchemy query filters that enforce row-level access
control based on the authenticated user's role. All service-layer queries
should be routed through these helpers.
"""

from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Query

from app.core.re_roles import ReRole, get_re_role, get_scope


# ---------------------------------------------------------------------------
# TABLE → MODULE MAPPING
# ---------------------------------------------------------------------------
_TABLE_TO_MODULE: dict[str, str] = {
    "re_clients":           "leads",
    "re_properties":        "properties",
    "re_projects":          "projects",
    "re_deals":             "deals",
    "re_site_visits":       "site_visits",
    "re_payment_schedule":  "payments",
    "re_documents":         "documents",
    "re_channel_partners":  "partners",
    "re_commissions":       "commissions",
    "re_negotiations":      "deals",
    "re_loans":             "deals",
    "re_followups":         "leads",
    "re_assignment_rules":  "leads",
}


def _resolve_module(model: Any) -> str:
    """Resolve the permission module for a given ORM model."""
    return _TABLE_TO_MODULE.get(getattr(model, "__tablename__", ""), "leads")


def _has_tenant_context(user: Any) -> bool:
    """Return whether the authenticated user has a concrete tenant ID."""
    return getattr(user, "tenant_id", None) is not None


# ---------------------------------------------------------------------------
# TENANT SCOPING
# ---------------------------------------------------------------------------
def apply_tenant_scope(query: Query, model: Any, user: Any) -> Query:
    """
    Restrict a query to the caller's tenant.

    Super administrators bypass the tenant filter. All other users must
    have a non-null tenant ID; missing tenant context returns no rows.
    """
    if get_re_role(user) == ReRole.SUPER_ADMIN:
        return query

    if not _has_tenant_context(user):
        return query.filter(False)

    return query.filter(model.tenant_id == user.tenant_id)


# ---------------------------------------------------------------------------
# BUYER LINKAGE
# ---------------------------------------------------------------------------
def _buyer_deal_ids(query: Query, user: Any):
    """
    Return a tenant-scoped subquery of deals linked to the buyer account.

    Buyer linkage may be by authenticated user ID or, when present, by
    the authenticated user's email address.
    """
    from app.models.realestate import ReDeal

    if not _has_tenant_context(user):
        return None

    buyer_conditions = []

    user_id = getattr(user, "id", None)
    if user_id is not None:
        buyer_conditions.append(ReDeal.buyer_user_id == user_id)

    email = getattr(user, "email", None)
    if isinstance(email, str) and email.strip():
        buyer_conditions.append(ReDeal.buyer_email == email.strip())

    if not buyer_conditions:
        return None

    return (
        query.session.query(ReDeal.id)
        .filter(
            ReDeal.tenant_id == user.tenant_id,
            or_(*buyer_conditions),
        )
        .subquery()
    )


def _apply_buyer_scope(query: Query, model: Any, user: Any) -> Query:
    """
    Scope buyer-visible records directly or through their linked deal.

    ReDeal has buyer_user_id/buyer_email. Payments, documents and site
    visits are linked to a deal by deal_id and inherit that deal's buyer
    visibility. Models without either linkage are denied.
    """
    if not _has_tenant_context(user):
        return query.filter(False)

    # Deal rows carry the buyer linkage directly.
    if (
        hasattr(model, "buyer_user_id")
        and hasattr(model, "buyer_email")
    ):
        buyer_conditions = []

        user_id = getattr(user, "id", None)
        if user_id is not None:
            buyer_conditions.append(model.buyer_user_id == user_id)

        email = getattr(user, "email", None)
        if isinstance(email, str) and email.strip():
            buyer_conditions.append(model.buyer_email == email.strip())

        if not buyer_conditions:
            return query.filter(False)

        return query.filter(
            model.tenant_id == user.tenant_id,
            or_(*buyer_conditions),
        )

    # Related rows inherit visibility from the buyer-linked deal.
    if hasattr(model, "deal_id"):
        buyer_deals = _buyer_deal_ids(query, user)
        if buyer_deals is None:
            return query.filter(False)

        return query.filter(
            model.tenant_id == user.tenant_id,
            model.deal_id.in_(buyer_deals),
        )

    # No safe buyer relationship exists for this model.
    return query.filter(False)


# ---------------------------------------------------------------------------
# ROLE-BASED ROW SCOPING
# ---------------------------------------------------------------------------
def apply_user_scope(
    query: Query,
    model: Any,
    user: Any,
    owner_field: str = "owner_id",
) -> Query:
    """
    Apply row-level access control based on the caller's role.

    Behaviour by scope:
        'all_tenants'  → no filter (Super Admin permission only)
        'tenant'       → filter by tenant_id
        'team'         → filter by tenant_id (team resolution deferred)
        'own'          → filter by tenant_id AND owner_field == user.id
        'buyer_own'    → filter by buyer linkage directly or via deal_id
        'none'         → no rows

    Returns:
        The filtered SQLAlchemy query.
    """
    module = _resolve_module(model)
    scope = get_scope(user, module)

    if scope == "all_tenants":
        # Do not allow a non-super-admin role configuration to bypass
        # tenant isolation if the permission matrix is changed later.
        if get_re_role(user) == ReRole.SUPER_ADMIN:
            return query
        return query.filter(False)

    if scope in ("tenant", "team"):
        # Team-level resolution requires an org chart. Until then, retain
        # the existing tenant-level fallback for Sales Managers.
        return apply_tenant_scope(query, model, user)

    if scope == "own":
        if not _has_tenant_context(user):
            return query.filter(False)

        owner_column = getattr(model, owner_field, None)
        user_id = getattr(user, "id", None)
        if owner_column is None or user_id is None:
            return query.filter(False)

        return query.filter(
            model.tenant_id == user.tenant_id,
            owner_column == user_id,
        )

    if scope == "buyer_own":
        return _apply_buyer_scope(query, model, user)

    # Unknown scope — deny all rows.
    return query.filter(False)


# ---------------------------------------------------------------------------
# RECORD-LEVEL EDIT CHECKS
# ---------------------------------------------------------------------------
def can_edit_record(
    user: Any,
    record: Any,
    owner_field: str = "owner_id",
) -> bool:
    """
    Return whether the user may modify the given record.

    Rules:
        Super Admin       → allowed across tenants.
        Admin             → allowed only within the caller's tenant.
        Sales Manager     → allowed within the caller's tenant.
        Sales Executive   → only records assigned to that user.
        Buyer             → never allowed.
    """
    role = get_re_role(user)

    if role == ReRole.SUPER_ADMIN:
        return True

    tenant_id = getattr(user, "tenant_id", None)
    record_tenant_id = getattr(record, "tenant_id", None)

    if tenant_id is None or record_tenant_id != tenant_id:
        return False

    if role in (ReRole.ADMIN, ReRole.SALES_MANAGER):
        return True

    if role == ReRole.BUYER:
        return False

    user_id = getattr(user, "id", None)
    owner_id = getattr(record, owner_field, None)

    return user_id is not None and owner_id == user_id
