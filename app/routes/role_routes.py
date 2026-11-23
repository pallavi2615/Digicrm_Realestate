"""
app/api/v1/role_routes.py (new)

Custom role management.

  GET    /api/v1/roles            list built-in + custom roles
  GET    /api/v1/roles/catalog    modules/actions the caller may grant
  GET    /api/v1/roles/{id}       one role
  POST   /api/v1/roles            create custom role
  PATCH  /api/v1/roles/{id}       edit label/description/permissions (name is immutable)
  DELETE /api/v1/roles/{id}       delete (blocked while users hold the role)

Register in main.py:  app.include_router(role_routes.router, prefix="/api/v1")

Permission format stored in roles.permissions (JSONB list): "module:action".
Rules enforced server-side:
  * only admin / super_admin can manage roles
  * a custom role's level must be below the creator's level
  * you can only grant permissions you hold yourself
  * built-in role names are reserved
"""
import re
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.core.constants import SUPER_ADMIN_ROLE, ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE
from app.core.permissions import FEATURE_MATRIX, require_role   # adjust path to your permissions.py
from app.db.database import get_db
from app.models.role import Role
from app.models.user import User

router = APIRouter(prefix="/roles", tags=["roles"])

BUILTIN_LEVEL = {
    SUPER_ADMIN_ROLE: 100,
    ADMIN_ROLE: 75,
    MANAGER_ROLE: 50,
    EXECUTIVE_ROLE: 10,
}
# Built-in names (incl. frontend aliases) that custom roles may not use.
RESERVED = {
    SUPER_ADMIN_ROLE, ADMIN_ROLE, MANAGER_ROLE, EXECUTIVE_ROLE,
    "super_admin", "superadmin", "admin", "manager", "executive",
    "sales_manager", "sales_executive",
}
DEFAULT_CUSTOM_LEVEL = 5

manage_roles = require_role(SUPER_ADMIN_ROLE, ADMIN_ROLE)


# ---------------------------------------------------------------- helpers
def _all_permissions() -> set[str]:
    out: set[str] = set()
    for module, by_role in FEATURE_MATRIX.items():
        for actions in by_role.values():
            out.update(f"{module}:{a}" for a in actions)
    return out


def role_permission_set(db: Session, role_name: str) -> set[str]:
    """Permissions of any role (built-in via matrix, custom via DB)."""
    # Normalise e.g. "Admin", "Super Admin", "super-admin" -> "admin", "super_admin"
    role_name = re.sub(r"[\s-]+", "_", (role_name or "").lower().strip())
    # Admin and SuperAdmin have full access in the matrix, so they can grant everything.
    if role_name in (SUPER_ADMIN_ROLE, ADMIN_ROLE, "superadmin", "super_admin", "admin"):
        return _all_permissions()
    perms: set[str] = set()
    found = False
    for module, by_role in FEATURE_MATRIX.items():
        if role_name in by_role:
            found = True
            perms.update(f"{module}:{a}" for a in by_role[role_name])
    if found:
        return perms
    row = db.query(Role).filter(Role.name == role_name).first()
    return set(row.permissions or []) if row else set()


def role_level(db: Session, role_name: str) -> int:
    if role_name in BUILTIN_LEVEL:
        return BUILTIN_LEVEL[role_name]
    row = db.query(Role).filter(Role.name == role_name).first()
    return row.level or 0 if row else 0


def _slugify(label: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    return s[:60]


def _validate_permissions(db: Session, user: User, perms: List[str]) -> List[str]:
    perms = sorted(set(perms))
    valid = _all_permissions()
    unknown = [p for p in perms if p not in valid]
    if unknown:
        raise HTTPException(422, f"Unknown permissions: {', '.join(unknown)}")
    mine = role_permission_set(db, user.role)
    over = [p for p in perms if p not in mine]
    if over:
        raise HTTPException(403, f"You cannot grant permissions you don't have: {', '.join(over)}")
    return perms


# ---------------------------------------------------------------- schemas
class RoleCreate(BaseModel):
    label: str = Field(min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    level: Optional[int] = Field(default=None, ge=1)
    permissions: List[str] = []

    @field_validator("label")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not _slugify(v):
            raise ValueError("Label must contain letters or numbers")
        return v


class RoleUpdate(BaseModel):
    label: Optional[str] = Field(default=None, min_length=2, max_length=100)
    description: Optional[str] = Field(default=None, max_length=500)
    level: Optional[int] = Field(default=None, ge=1)
    permissions: Optional[List[str]] = None


class RoleOut(BaseModel):
    id: Optional[int] = None          # None for built-in roles
    name: str
    label: str
    description: Optional[str] = None
    level: int
    permissions: List[str] = []
    is_custom: bool = True
    user_count: int = 0

    model_config = {"from_attributes": True}


def _to_out(db: Session, r: Role) -> RoleOut:
    return RoleOut(
        id=r.id, name=r.name, label=r.label or r.name, description=r.description,
        level=r.level or 0, permissions=r.permissions or [], is_custom=True,
        user_count=db.query(User).filter(User.role == r.name).count(),
    )


# ---------------------------------------------------------------- routes
@router.get("", response_model=List[RoleOut])
def list_roles(db: Session = Depends(get_db), user: User = Depends(manage_roles)):
    builtin = [
        RoleOut(
            name=n, label=n.replace("_", " ").title(), level=lvl,
            permissions=sorted(role_permission_set(db, n)), is_custom=False,
            user_count=db.query(User).filter(User.role == n).count(),
        )
        for n, lvl in BUILTIN_LEVEL.items() if n != SUPER_ADMIN_ROLE
    ]
    custom = db.query(Role).filter(~Role.name.in_(RESERVED)).order_by(Role.created_at).all()
    return builtin + [_to_out(db, r) for r in custom]


@router.get("/catalog")
def permission_catalog(db: Session = Depends(get_db), user: User = Depends(manage_roles)):
    """Modules and actions the caller is allowed to grant (for the UI matrix)."""
    mine = role_permission_set(db, user.role)
    catalog: dict[str, set[str]] = {}
    for p in mine:
        module, action = p.split(":", 1)
        catalog.setdefault(module, set()).add(action)
    return [{"module": m, "actions": sorted(a)} for m, a in sorted(catalog.items())]


@router.get("/{role_id}", response_model=RoleOut)
def get_role(role_id: int, db: Session = Depends(get_db), user: User = Depends(manage_roles)):
    r = db.get(Role, role_id)
    if not r or r.name in RESERVED:
        raise HTTPException(404, "Role not found")
    return _to_out(db, r)


@router.post("", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(body: RoleCreate, db: Session = Depends(get_db), user: User = Depends(manage_roles)):
    name = _slugify(body.label)
    if name in RESERVED:
        raise HTTPException(409, "That name is reserved for a built-in role")
    if db.query(Role).filter(Role.name == name).first():
        raise HTTPException(409, "A role with this name already exists")

    my_level = role_level(db, user.role)
    level = body.level if body.level is not None else min(DEFAULT_CUSTOM_LEVEL, my_level - 1)
    if level >= my_level:
        raise HTTPException(403, "Role level must be below your own level")

    role = Role(
        name=name, label=body.label, description=body.description, level=level,
        permissions=_validate_permissions(db, user, body.permissions),
    )
    db.add(role)
    db.commit()
    db.refresh(role)
    return _to_out(db, role)


@router.patch("/{role_id}", response_model=RoleOut)
def update_role(role_id: int, body: RoleUpdate, db: Session = Depends(get_db),
                user: User = Depends(manage_roles)):
    role = db.get(Role, role_id)
    if not role or role.name in RESERVED:
        raise HTTPException(404, "Role not found")
    my_level = role_level(db, user.role)
    if (role.level or 0) >= my_level:
        raise HTTPException(403, "You cannot edit a role at or above your level")

    if body.label is not None:
        role.label = body.label.strip()
    if body.description is not None:
        role.description = body.description
    if body.level is not None:
        if body.level >= my_level:
            raise HTTPException(403, "Role level must be below your own level")
        role.level = body.level
    if body.permissions is not None:
        role.permissions = _validate_permissions(db, user, body.permissions)
    db.commit()
    db.refresh(role)
    return _to_out(db, role)


@router.delete("/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(role_id: int, db: Session = Depends(get_db), user: User = Depends(manage_roles)):
    role = db.get(Role, role_id)
    if not role or role.name in RESERVED:
        raise HTTPException(404, "Role not found")
    if (role.level or 0) >= role_level(db, user.role):
        raise HTTPException(403, "You cannot delete a role at or above your level")
    in_use = db.query(User).filter(User.role == role.name).count()
    if in_use:
        raise HTTPException(409, f"{in_use} user(s) still have this role. Reassign them first.")
    db.delete(role)
    db.commit()