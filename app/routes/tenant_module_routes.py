from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import List

from app.db.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.models.tenant import Tenant
from app.models.master import ModuleMaster, IndustryTemplate

router = APIRouter(prefix="/tenants", tags=["Tenant Modules"])


class ActivateModulesPayload(BaseModel):
    modules: List[str]


def get_tenant_allowed_module_keys(db: Session, tenant: Tenant) -> set[str]:
    """Return module keys explicitly associated with the tenant's active industry."""
    if not tenant.industry:
        raise HTTPException(
            status_code=400,
            detail="Tenant does not have an industry configured",
        )

    template = (
        db.query(IndustryTemplate)
        .filter(
            IndustryTemplate.key == tenant.industry,
            IndustryTemplate.is_active.is_(True),
        )
        .first()
    )

    if not template:
        raise HTTPException(
            status_code=404,
            detail=f"Active industry template not found: {tenant.industry}",
        )

    return {
        item.module_key
        for item in (template.modules or [])
        if item.module_key
    }


def _get_active_allowed_modules(
    db: Session,
    allowed_keys: set[str],
) -> dict[str, ModuleMaster]:
    """Load only active catalogue entries that the industry template allows."""
    if not allowed_keys:
        return {}

    modules = (
        db.query(ModuleMaster)
        .filter(
            ModuleMaster.key.in_(allowed_keys),
            ModuleMaster.is_active.is_(True),
        )
        .order_by(ModuleMaster.sort_order, ModuleMaster.id)
        .all()
    )
    return {module.key: module for module in modules}


def _include_allowed_ancestors(
    selected_keys: set[str],
    module_map: dict[str, ModuleMaster],
    allowed_keys: set[str],
) -> set[str]:
    """Include parent containers for selected modules, never their siblings."""
    result = set(selected_keys)
    pending = list(selected_keys)

    while pending:
        key = pending.pop()
        module = module_map.get(key)
        if not module or not module.parent_key:
            continue

        parent_key = module.parent_key
        if parent_key not in allowed_keys or parent_key not in module_map:
            continue

        if parent_key not in result:
            result.add(parent_key)
            pending.append(parent_key)

    return result


def _build_navigation_groups(
    modules: list[ModuleMaster],
) -> list[dict]:
    """Build a nested navigation tree and group its root nodes by category."""
    module_map = {
        module.key: {
            "key": module.key,
            "title": module.name,
            "icon": module.icon or "Circle",
            "url": module.url_path or f"/{module.key}",
            "parent_key": module.parent_key,
            "category": module.category or "other",
            "sort_order": module.sort_order or 0,
            "children": [],
        }
        for module in modules
    }

    roots = []
    for module in modules:
        node = module_map[module.key]
        parent = module_map.get(module.parent_key) if module.parent_key else None

        if parent is not None and parent is not node:
            parent["children"].append(node)
        else:
            roots.append(node)

    def sort_tree(nodes: list[dict]) -> None:
        nodes.sort(key=lambda item: (item["sort_order"], item["title"].lower()))
        for node in nodes:
            sort_tree(node["children"])

    sort_tree(roots)

    category_icons = {
        "core": "Layers",
        "sales": "KanbanSquare",
        "fintech": "Landmark",
        "workspace": "House",
        "industry_workspace": "House",
        "marketing": "Megaphone",
        "support": "Headphones",
        "ops": "Zap",
        "analytics": "BarChart3",
        "system": "Settings",
        "admin": "Crown",
    }
    category_labels = {
        "core": "CORE",
        "sales": "SALES",
        "fintech": "FINTECH",
        "workspace": "INDUSTRY WORKSPACE",
        "industry_workspace": "INDUSTRY WORKSPACE",
        "marketing": "MARKETING",
        "support": "CUSTOMER SUPPORT",
        "ops": "OPERATIONS",
        "analytics": "REPORTS & ANALYTICS",
        "system": "SYSTEM",
        "admin": "ADMIN",
    }
    category_order = [
        "core",
        "sales",
        "workspace",
        "industry_workspace",
        "fintech",
        "marketing",
        "support",
        "ops",
        "analytics",
        "system",
        "admin",
    ]

    groups: dict[str, dict] = {}
    for node in roots:
        category = (node["category"] or "other").lower()
        if category not in groups:
            groups[category] = {
                "key": category,
                "label": category_labels.get(category, category.replace("_", " ").upper()),
                "icon": category_icons.get(category, "Layers"),
                "items": [],
            }
        groups[category]["items"].append(node)

    return sorted(
        groups.values(),
        key=lambda group: (
            category_order.index(group["key"])
            if group["key"] in category_order
            else 999,
            group["key"],
        ),
    )


@router.post("/activate-modules")
def activate_modules(
    payload: ActivateModulesPayload,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Activate industry-approved modules for the current tenant."""
    if user.role not in ("admin", "super_admin"):
        raise HTTPException(403, "Only admins can activate modules")

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(404, "Tenant not found")

    allowed_keys = get_tenant_allowed_module_keys(db, tenant)
    requested_keys = set(payload.modules or [])

    disallowed_keys = requested_keys - allowed_keys
    if disallowed_keys:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "One or more modules are not available for this tenant's industry",
                "modules": sorted(disallowed_keys),
            },
        )

    module_map = _get_active_allowed_modules(db, allowed_keys)
    missing_requested = requested_keys - set(module_map)
    if missing_requested:
        raise HTTPException(
            status_code=400,
            detail={
                "message": "One or more requested modules are inactive or unavailable",
                "modules": sorted(missing_requested),
            },
        )

    # Selecting a child also persists its allowed parent container. It does
    # not activate any sibling modules.
    requested_with_parents = _include_allowed_ancestors(
        requested_keys,
        module_map,
        allowed_keys,
    )

    current_modules = set(tenant.enabled_modules or [])
    current_modules.intersection_update(allowed_keys)
    current_modules.update(requested_with_parents)
    tenant.enabled_modules = sorted(current_modules)

    db.commit()
    return {"success": True, "modules": tenant.enabled_modules}


@router.get("/my-modules")
def get_my_modules(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role == "super_admin":
        modules = (
            db.query(ModuleMaster)
            .filter(ModuleMaster.is_active.is_(True))
            .order_by(ModuleMaster.sort_order, ModuleMaster.id)
            .all()
        )
        return {"modules": _build_navigation_groups(modules)}

    tenant = (
        db.query(Tenant)
        .filter(Tenant.id == current_user.tenant_id)
        .first()
    )
    if not tenant:
        return {"modules": []}

    allowed_keys = get_tenant_allowed_module_keys(db, tenant)
    module_map = _get_active_allowed_modules(db, allowed_keys)

    # Tenant selections remain authoritative. Always-on modules are included
    # only when the active industry template explicitly allows them.
    enabled_keys = set(tenant.enabled_modules or [])
    enabled_keys.intersection_update(allowed_keys)

    always_on_keys = {
        module.key
        for module in module_map.values()
        if module.is_always_on
    }
    enabled_keys.update(always_on_keys)

    # Include required parent containers so children never become accidental
    # top-level links when a parent was not separately selected.
    enabled_keys = _include_allowed_ancestors(
        enabled_keys,
        module_map,
        allowed_keys,
    )

    selected_modules = [
        module
        for key, module in module_map.items()
        if key in enabled_keys
    ]

    return {"modules": _build_navigation_groups(selected_modules)}
