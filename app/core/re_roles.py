"""
Real Estate CRM — role and permission definitions.

Defines the role hierarchy and permission matrix for the Real Estate CRM
module. Permissions are evaluated at the service layer to enforce
row-level and action-level access control.
"""

from enum import Enum
from typing import Any


class ReRole(str, Enum):
    """Enumerated role identifiers for the Real Estate CRM."""

    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    SALES_MANAGER = "sales_manager"
    SALES_EXECUTIVE = "sales_executive"
    BUYER = "buyer"


# ---------------------------------------------------------------------------
# PERMISSION MATRIX
# ---------------------------------------------------------------------------
# Each role maps to a set of modules. Within each module, actions are
# mapped to either booleans (allowed / denied) or scope strings that
# indicate the row-level filter to apply ('own', 'team', 'tenant',
# 'all_tenants', 'buyer_own', 'none').
# ---------------------------------------------------------------------------
PERMISSIONS: dict[ReRole, dict[str, dict[str, Any]]] = {

    ReRole.SUPER_ADMIN: {
        "leads":       {"view": "all_tenants", "create": True, "edit": True, "delete": True, "assign": True},
        "properties":  {"view": "all_tenants", "create": True, "edit": True, "delete": True},
        "projects":    {"view": "all_tenants", "create": True, "edit": True, "delete": True},
        "deals":       {"view": "all_tenants", "create": True, "edit": True, "delete": True, "move_stage": True},
        "site_visits": {"view": "all_tenants", "create": True, "edit": True, "delete": True},
        "payments":    {"view": "all_tenants", "create": True, "edit": True, "confirm": True},
        "documents":   {"view": "all_tenants", "upload": True, "verify": True},
        "partners":    {"view": "all_tenants", "create": True, "edit": True, "delete": True},
        "commissions": {"view": "all_tenants", "approve": True, "pay": True},
        "analytics":   {"view": "all_tenants"},
        "discounts":   {"approve_up_to": 100.0},
    },

    ReRole.ADMIN: {
        "leads":       {"view": "tenant", "create": True, "edit": True, "delete": True, "assign": True},
        "properties":  {"view": "tenant", "create": True, "edit": True, "delete": True},
        "projects":    {"view": "tenant", "create": True, "edit": True, "delete": True},
        "deals":       {"view": "tenant", "create": True, "edit": True, "delete": True, "move_stage": True},
        "site_visits": {"view": "tenant", "create": True, "edit": True, "delete": True},
        "payments":    {"view": "tenant", "create": True, "edit": True, "confirm": True},
        "documents":   {"view": "tenant", "upload": True, "verify": True},
        "partners":    {"view": "tenant", "create": True, "edit": True, "delete": True},
        "commissions": {"view": "tenant", "approve": True, "pay": True},
        "analytics":   {"view": "tenant"},
        "discounts":   {"approve_up_to": 100.0},
    },

    ReRole.SALES_MANAGER: {
        "leads":       {"view": "team", "create": True, "edit": True, "delete": False, "assign": True},
        "properties":  {"view": "tenant", "create": True, "edit": True, "delete": False},
        "projects":    {"view": "tenant", "create": True, "edit": True, "delete": False},
        "deals":       {"view": "team", "create": True, "edit": True, "delete": False, "move_stage": True},
        "site_visits": {"view": "team", "create": True, "edit": True, "delete": False},
        "payments":    {"view": "team", "create": True, "edit": True, "confirm": True},
        "documents":   {"view": "team", "upload": True, "verify": True},
        # The partner service permits managers and above to create/update
        # partners, but does not permit managers to delete them.
        "partners":    {"view": "tenant", "create": True, "edit": True, "delete": False},
        "commissions": {"view": "team", "approve": True, "pay": False},
        "analytics":   {"view": "tenant"},
        "discounts":   {"approve_up_to": 8.0},
    },

    ReRole.SALES_EXECUTIVE: {
        "leads":       {"view": "own", "create": True, "edit": "own", "delete": False, "assign": False},
        "properties":  {"view": "tenant", "create": False, "edit": False, "delete": False},
        "projects":    {"view": "tenant", "create": False, "edit": False, "delete": False},
        "deals":       {"view": "own", "create": True, "edit": "own", "delete": False, "move_stage": "own"},
        "site_visits": {"view": "own", "create": True, "edit": "own", "delete": False},
        "payments":    {"view": "own", "create": False, "edit": False, "confirm": False},
        "documents":   {"view": "own", "upload": True, "verify": False},
        "partners":    {"view": "tenant", "create": False, "edit": False, "delete": False},
        "commissions": {"view": "own", "approve": False, "pay": False},
        "analytics":   {"view": "own"},
        "discounts":   {"approve_up_to": 5.0},
    },

    ReRole.BUYER: {
        "leads":       {"view": "none"},
        "properties":  {"view": "none"},
        "projects":    {"view": "none"},
        "deals":       {"view": "buyer_own"},
        "site_visits": {"view": "buyer_own"},
        "payments":    {"view": "buyer_own"},
        "documents":   {"view": "buyer_own", "upload": True},
        "partners":    {"view": "none"},
        "commissions": {"view": "none"},
        "analytics":   {"view": "none"},
        "discounts":   {"approve_up_to": 0.0},
    },
}


# ---------------------------------------------------------------------------
# ROLE RESOLUTION
# ---------------------------------------------------------------------------
def get_re_role(user: Any) -> ReRole:
    """
    Resolve the Real Estate role from a user object.

    Falls back to SALES_EXECUTIVE when the role is unrecognized, ensuring
    least-privilege defaults.

    Args:
        user: A user ORM instance with a `role` attribute.

    Returns:
        The matching ReRole enum value.
    """
    raw = getattr(user, "role", None)
    value = getattr(raw, "value", raw) or ""
    value = str(value).strip().lower().replace("-", "_")

    if value in ("super_admin", "superadmin"):
        return ReRole.SUPER_ADMIN
    if value in ("admin", "tenant_admin"):
        return ReRole.ADMIN
    if value in ("sales_manager", "manager"):
        return ReRole.SALES_MANAGER
    if value in ("buyer", "customer", "client"):
        return ReRole.BUYER
    # Explicit aliases for the common workspace role labels.
    if value in ("sales_executive", "executive"):
        return ReRole.SALES_EXECUTIVE

    return ReRole.SALES_EXECUTIVE


# ---------------------------------------------------------------------------
# PERMISSION CHECKS
# ---------------------------------------------------------------------------
def has_permission(user: Any, module: str, action: str) -> bool:
    """
    Return whether an action is enabled for the user's role.

    Scope-valued actions such as 'own' and 'team' are considered enabled
    here; row ownership/team filtering must still be enforced separately
    using get_scope() and the service-layer scope helpers.
    """
    role = get_re_role(user)
    module_perms = PERMISSIONS.get(role, {}).get(module, {})
    value = module_perms.get(action)
    return bool(value) and value is not False


def get_scope(user: Any, module: str) -> str:
    """
    Return the row-level scope for a module.

    Possible return values:
        'all_tenants' | 'tenant' | 'team' | 'own' | 'buyer_own' | 'none'
    """
    role = get_re_role(user)
    return PERMISSIONS.get(role, {}).get(module, {}).get("view", "none")


def can_approve_discount(user: Any, discount_pct: float) -> bool:
    """Return whether the user can approve a discount of the given magnitude."""
    role = get_re_role(user)
    max_pct = PERMISSIONS.get(role, {}).get("discounts", {}).get("approve_up_to", 0)
    return abs(discount_pct) <= max_pct


def is_manager_or_above(user: Any) -> bool:
    """Return True if the user holds a manager-level role or higher."""
    return get_re_role(user) in (
        ReRole.SUPER_ADMIN,
        ReRole.ADMIN,
        ReRole.SALES_MANAGER,
    )


def is_staff(user: Any) -> bool:
    """Return True if the user holds any staff role (not a buyer)."""
    return get_re_role(user) != ReRole.BUYER


def is_buyer(user: Any) -> bool:
    """Return True if the user holds the buyer role."""
    return get_re_role(user) == ReRole.BUYER
