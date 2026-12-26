"""Tenant-scoped Product Category API.

All endpoints require the tenant to have explicitly enabled the Products
module during onboarding. Category reads are available to tenant users;
creation and updates are restricted to Admins and Managers; deletion is
restricted to Admins.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.constants import ADMIN_ROLE, MANAGER_ROLE
from app.db.database import get_db
from app.core.deps import require_enabled_module
from app.models.product_category import ProductCategory
from app.models.user import User
from app.schemas.product_category import (
    ProductCategoryCreate,
    ProductCategoryListResponse,
    ProductCategoryResponse,
    ProductCategoryUpdate,
)

router = APIRouter(prefix="/product-categories", tags=["Product Categories"])

# Keep this key aligned with the Products module key in ModuleMaster,
# IndustryTemplateModule and Tenant.enabled_modules.
PRODUCTS_MODULE_KEY = "products"


def _category_query(db: Session, user: User):
    return db.query(ProductCategory).filter(
        ProductCategory.tenant_id == user.tenant_id
    )


def _get_category_or_404(db: Session, user: User, category_id: int) -> ProductCategory:
    category = _category_query(db, user).filter(
        ProductCategory.id == category_id
    ).first()
    if not category:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product category not found",
        )
    return category


def _validate_parent(
    db: Session,
    user: User,
    parent_id: Optional[int],
    current_category_id: Optional[int] = None,
) -> None:
    if parent_id is None:
        return

    parent = _category_query(db, user).filter(
        ProductCategory.id == parent_id
    ).first()
    if not parent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parent category does not exist in this tenant",
        )

    if current_category_id is not None and parent_id == current_category_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A category cannot be its own parent",
        )

    # Walk ancestors to prevent a cycle when moving an existing category.
    visited = set()
    ancestor_id = parent.parent_id
    while ancestor_id is not None:
        if ancestor_id == current_category_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="This parent would create a category hierarchy cycle",
            )
        if ancestor_id in visited:
            break
        visited.add(ancestor_id)
        ancestor = _category_query(db, user).filter(
            ProductCategory.id == ancestor_id
        ).first()
        if not ancestor:
            break
        ancestor_id = ancestor.parent_id


def _validate_unique_name(
    db: Session,
    user: User,
    name: str,
    parent_id: Optional[int],
    exclude_id: Optional[int] = None,
) -> None:
    query = _category_query(db, user).filter(
        func.lower(ProductCategory.name) == name.strip().lower()
    )
    if parent_id is None:
        query = query.filter(ProductCategory.parent_id.is_(None))
    else:
        query = query.filter(ProductCategory.parent_id == parent_id)
    if exclude_id is not None:
        query = query.filter(ProductCategory.id != exclude_id)

    if query.first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists under the selected parent",
        )


def _manager_or_admin(user: User) -> None:
    if user.role not in {ADMIN_ROLE, MANAGER_ROLE}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only tenant Admins and Managers can manage product categories",
        )


def _admin_only(user: User) -> None:
    if user.role != ADMIN_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the tenant Admin can delete product categories",
        )


@router.get("", response_model=ProductCategoryListResponse)
def list_product_categories(
    search: Optional[str] = Query(default=None, max_length=120),
    product_type: Optional[str] = Query(default=None, max_length=40),
    parent_id: Optional[int] = Query(default=None, gt=0),
    include_inactive: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: User = Depends(require_enabled_module(PRODUCTS_MODULE_KEY)),
    db: Session = Depends(get_db),
):
    query = _category_query(db, user)

    if not include_inactive:
        query = query.filter(ProductCategory.is_active.is_(True))
    if search:
        query = query.filter(ProductCategory.name.ilike(f"%{search.strip()}%"))
    if product_type:
        query = query.filter(ProductCategory.product_type == product_type.strip().lower())
    if parent_id is not None:
        query = query.filter(ProductCategory.parent_id == parent_id)

    total = query.count()
    items = (
        query.order_by(
            ProductCategory.display_order.asc(),
            ProductCategory.name.asc(),
            ProductCategory.id.asc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/{category_id}", response_model=ProductCategoryResponse)
def get_product_category(
    category_id: int,
    user: User = Depends(require_enabled_module(PRODUCTS_MODULE_KEY)),
    db: Session = Depends(get_db),
):
    return _get_category_or_404(db, user, category_id)


@router.post(
    "",
    response_model=ProductCategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product_category(
    payload: ProductCategoryCreate,
    user: User = Depends(require_enabled_module(PRODUCTS_MODULE_KEY)),
    db: Session = Depends(get_db),
):
    _manager_or_admin(user)
    _validate_parent(db, user, payload.parent_id)
    _validate_unique_name(db, user, payload.name, payload.parent_id)

    category = ProductCategory(
        tenant_id=user.tenant_id,
        name=payload.name,
        description=payload.description,
        product_type=payload.product_type,
        parent_id=payload.parent_id,
        is_active=payload.is_active,
        display_order=payload.display_order,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(category)
    try:
        db.commit()
        db.refresh(category)
    except Exception:
        db.rollback()
        raise
    return category


@router.patch("/{category_id}", response_model=ProductCategoryResponse)
def update_product_category(
    category_id: int,
    payload: ProductCategoryUpdate,
    user: User = Depends(require_enabled_module(PRODUCTS_MODULE_KEY)),
    db: Session = Depends(get_db),
):
    _manager_or_admin(user)
    category = _get_category_or_404(db, user, category_id)
    changes = payload.model_dump(exclude_unset=True)

    new_name = changes.get("name", category.name)
    new_parent_id = changes.get("parent_id", category.parent_id)

    _validate_parent(db, user, new_parent_id, current_category_id=category.id)
    _validate_unique_name(
        db,
        user,
        new_name,
        new_parent_id,
        exclude_id=category.id,
    )

    for field, value in changes.items():
        setattr(category, field, value)
    category.updated_by = user.id

    try:
        db.commit()
        db.refresh(category)
    except Exception:
        db.rollback()
        raise
    return category


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product_category(
    category_id: int,
    user: User = Depends(require_enabled_module(PRODUCTS_MODULE_KEY)),
    db: Session = Depends(get_db),
):
    _admin_only(user)
    category = _get_category_or_404(db, user, category_id)

    has_children = _category_query(db, user).filter(
        ProductCategory.parent_id == category.id
    ).first()
    if has_children:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Move or delete subcategories before deleting this category",
        )

    db.delete(category)
    db.commit()
    return None
