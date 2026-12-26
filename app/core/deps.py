
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.core.security import decode_token
from app.models.user import User
from app.models.tenant import Tenant
from app.models.master import ModuleMaster, IndustryTemplate, IndustryTemplateModule


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Extract and validate the currently authenticated user."""

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_token(credentials.credentials)

    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    user_id = payload.get("sub")

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token payload",
        )

    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user ID in token",
        )

    user = db.query(User).filter(User.id == user_id).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    if user.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User inactive",
        )

    return user


def require_roles(*allowed_roles: str):
    """Role-based access control — dependency factory."""

    def checker(
        user: User = Depends(get_current_user),
    ) -> User:

        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )

        return user

    return checker


def require_enabled_module(module_key: str):
    """
    Require the authenticated user's tenant to have a module explicitly
    enabled, available in its industry template, and active in ModuleMaster.

    Super Admin users without a tenant context cannot use tenant-scoped
    module APIs through this dependency.
    """

    def checker(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> User:

        # A tenant-scoped module requires a tenant context.
        if not user.tenant_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="A valid tenant context is required to access this module",
            )

        # Load the authenticated user's tenant.
        tenant = (
            db.query(Tenant)
            .filter(Tenant.id == user.tenant_id)
            .first()
        )

        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found",
            )

        if tenant.status != "active":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant is inactive",
            )

        # The tenant must have an active industry template.
        if not tenant.industry:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant industry is not configured",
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
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant industry template is unavailable",
            )

        # The requested module must be explicitly allowed by that template.
        allowed_module = (
            db.query(IndustryTemplateModule)
            .filter(
                IndustryTemplateModule.template_id == template.id,
                IndustryTemplateModule.module_key == module_key,
            )
            .first()
        )

        if not allowed_module:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Module '{module_key}' is not available for this industry",
            )

        # The module must also exist and be active in the global catalogue.
        module = (
            db.query(ModuleMaster)
            .filter(
                ModuleMaster.key == module_key,
                ModuleMaster.is_active.is_(True),
            )
            .first()
        )

        if not module:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Module '{module_key}' is inactive or unavailable",
            )

        # Finally, the tenant must have explicitly activated this module.
        enabled_modules = tenant.enabled_modules or []

        if not isinstance(enabled_modules, list):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Tenant module configuration is invalid",
            )

        if module_key not in enabled_modules:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Module '{module_key}' has not been activated for this tenant",
            )

        return user

    return checker
