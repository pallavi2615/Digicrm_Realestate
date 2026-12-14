"""
Role-based access control utilities.

Provides decorators and helpers to enforce role-based
permissions across API endpoints.
"""

from fastapi import Depends, HTTPException, status
from app.core.deps import get_current_user
from app.core.constants import (
    SUPER_ADMIN_ROLE,
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
)
from app.models.user import User


def require_super_admin(
    user: User = Depends(get_current_user),
) -> User:
    """Dependency that ensures the current user is a SuperAdmin."""
    if user.role != SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="SuperAdmin access required",
        )
    return user


def require_role(*allowed_roles: str):
    """Dependency factory that ensures the current user has one of the specified roles."""
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {', '.join(allowed_roles)}",
            )
        return user
    return checker


FEATURE_MATRIX = {
    "dashboard": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "leads": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "whatsapp": {
        SUPER_ADMIN_ROLE: [],
        ADMIN_ROLE:       ["view", "send_message", "send_template", "manage_consent"],
        MANAGER_ROLE:     ["view", "send_message", "send_template", "manage_consent"],
        EXECUTIVE_ROLE:   ["view", "send_message", "send_template", "manage_consent"],
    },
    "email": {
        # Tenant email is sent through each tenant's own verified SMTP account.
        # Platform Super Admins do not send tenant-originated lead emails.
        SUPER_ADMIN_ROLE: [],
        ADMIN_ROLE:       ["send"],
        MANAGER_ROLE:     ["send"],
        EXECUTIVE_ROLE:   ["send"],
    },
    "contacts": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "companies": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "pipeline": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "tasks": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "calendar": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "meetings": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete"],
        ADMIN_ROLE:       ["view", "create", "edit", "delete"],
        MANAGER_ROLE:     ["view", "create", "edit"],
        EXECUTIVE_ROLE:   ["view", "create", "edit"],
    },
    "cashflow": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "manager": ["view"],
        "sales_executive": [],
    },
    "payments": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": ["view"],
        "sales_executive": [],
    },
    "payout-accounts": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": ["view"],
        "sales_executive": [],
    },
    "payout-history": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": ["view"],
        "sales_executive": ["view"],
    },
    "billing": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": [],
        "sales_executive": [],
    },
    "partner": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": ["view"],
        "sales_executive": ["view"],
    },
    "affiliates": {
        "super_admin": ["view", "create", "edit", "delete"],
        "admin": ["view", "create", "edit", "delete"],
        "sales_manager": ["view"],
        "sales_executive": ["view"],
    },
}


def require_feature_permission(module: str, action: str):
    """
    Enforces the Feature Matrix.
    Example: Depends(require_feature_permission("leads", "delete"))
    """
    def checker(user: User = Depends(get_current_user)) -> User:
        user_role = user.role
        if module not in FEATURE_MATRIX:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Module '{module}' not configured in permissions matrix.",
            )
        allowed = FEATURE_MATRIX[module].get(user_role, [])
        if action not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied: Role '{user_role}' cannot '{action}' in '{module}'.",
            )
        return user
    return checker


# TaskVocal AI Voice permissions.
# Record visibility (own/team/tenant) must still be enforced by the
# route/service query; these permissions only authorize the action.
FEATURE_MATRIX["ai_voice"] = {
    SUPER_ADMIN_ROLE: [
        "view",
        "initiate_call",
        "view_all_calls",
        "manage_assistants",
        "manage_campaigns",
        "manage_integration",
    ],
    ADMIN_ROLE: [
        "view",
        "initiate_call",
        "view_all_calls",
        "manage_assistants",
        "manage_campaigns",
        "manage_integration",
    ],
    MANAGER_ROLE: [
        "view",
        "initiate_call",
        "view_team_calls",
    ],
    EXECUTIVE_ROLE: [
        "view",
        "initiate_call",
        "view_own_calls",
    ],
}


FEATURE_MATRIX.update({
    "reports": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete", "export", "share"],
        ADMIN_ROLE: ["view", "create", "edit", "delete", "export", "share"],
        MANAGER_ROLE: ["view", "create", "edit", "export"],
        EXECUTIVE_ROLE: ["view", "create", "edit", "export"],
    },
    "dashboards": {
        SUPER_ADMIN_ROLE: ["view", "create", "edit", "delete", "share"],
        ADMIN_ROLE: ["view", "create", "edit", "delete", "share"],
        MANAGER_ROLE: ["view", "create", "edit"],
        EXECUTIVE_ROLE: ["view", "create", "edit"],
    },
    "report_exports": {
        SUPER_ADMIN_ROLE: ["csv", "xlsx", "pdf"],
        ADMIN_ROLE: ["csv", "xlsx", "pdf"],
        MANAGER_ROLE: ["csv", "xlsx"],
        EXECUTIVE_ROLE: ["csv"],
    },
})


def require_report_view():
    return require_feature_permission("reports", "view")


def require_report_admin():
    return require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)


def require_export_permission(fmt: str):
    return require_feature_permission("report_exports", fmt)
