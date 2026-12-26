"""Tenant-scoped Product Catalogue API."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SALES_EXECUTIVE_ROLE,
    SALES_MANAGER_ROLE,
)
from app.core.deps import require_enabled_module
from app.db.database import get_db
from app.models.product import Product
from app.models.user import User
from app.schemas.product import (
    ProductCreate,
    ProductListResponse,
    ProductResponse,
    ProductUpdate,
)


router = APIRouter(prefix="/products", tags=["Products"])

READ_ROLES = {
    ADMIN_ROLE,
    MANAGER_ROLE,
    EXECUTIVE_ROLE,
    SALES_MANAGER_ROLE,
    SALES_EXECUTIVE_ROLE,
}
WRITE_ROLES = {ADMIN_ROLE, MANAGER_ROLE, SALES_MANAGER_ROLE}
DELETE_ROLES = {ADMIN_ROLE}


def _require_tenant(user: User) -> int:
    if not user.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="A valid tenant context is required to access products.",
        )
    return user.tenant_id


def _require_role(user: User, allowed_roles: set[str]) -> None:
    if user.role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to perform this product action.",
        )


def _get_product_or_404(
    db: Session,
    tenant_id: int,
    product_id: int,
) -> Product:
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.tenant_id == tenant_id,
        )
        .first()
    )
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found.",
        )
    return product


def _handle_integrity_error(db: Session, exc: IntegrityError) -> None:
    db.rollback()
    message = str(getattr(exc, "orig", exc)).lower()
    if "uq_products_tenant_sku" in message or (
        "tenant_id" in message and "sku" in message
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A product with this SKU already exists in your catalogue.",
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="The product could not be saved because it conflicts with existing data.",
    )


@router.get("", response_model=ProductListResponse)
def list_products(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: Optional[str] = Query(None, max_length=200),
    category: Optional[str] = Query(None, max_length=120),
    product_type: Optional[str] = Query(None, max_length=40),
    is_active: Optional[bool] = None,
    user: User = Depends(require_enabled_module("products")),
    db: Session = Depends(get_db),
):
    """List products belonging only to the authenticated user's tenant."""
    _require_role(user, READ_ROLES)
    tenant_id = _require_tenant(user)

    query = db.query(Product).filter(Product.tenant_id == tenant_id)

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            Product.name.ilike(term)
            | Product.sku.ilike(term)
            | Product.short_description.ilike(term)
            | Product.description.ilike(term)
        )
    if category:
        query = query.filter(Product.category == category)
    if product_type:
        query = query.filter(Product.product_type == product_type)
    if is_active is not None:
        query = query.filter(Product.is_active.is_(is_active))

    total = query.count()
    items = (
        query.order_by(Product.display_order.asc(), Product.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return ProductListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{product_id}", response_model=ProductResponse)
def get_product(
    product_id: int,
    user: User = Depends(require_enabled_module("products")),
    db: Session = Depends(get_db),
):
    _require_role(user, READ_ROLES)
    tenant_id = _require_tenant(user)
    return _get_product_or_404(db, tenant_id, product_id)


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    payload: ProductCreate,
    user: User = Depends(require_enabled_module("products")),
    db: Session = Depends(get_db),
):
    _require_role(user, WRITE_ROLES)
    tenant_id = _require_tenant(user)

    data = payload.model_dump()
    product = Product(
        **data,
        tenant_id=tenant_id,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(product)
    try:
        db.commit()
        db.refresh(product)
    except IntegrityError as exc:
        _handle_integrity_error(db, exc)
    return product


@router.patch("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    user: User = Depends(require_enabled_module("products")),
    db: Session = Depends(get_db),
):
    _require_role(user, WRITE_ROLES)
    tenant_id = _require_tenant(user)
    product = _get_product_or_404(db, tenant_id, product_id)

    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(product, field, value)
    product.updated_by = user.id

    try:
        db.commit()
        db.refresh(product)
    except IntegrityError as exc:
        _handle_integrity_error(db, exc)
    return product


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_product(
    product_id: int,
    user: User = Depends(require_enabled_module("products")),
    db: Session = Depends(get_db),
):
    _require_role(user, DELETE_ROLES)
    tenant_id = _require_tenant(user)
    product = _get_product_or_404(db, tenant_id, product_id)
    db.delete(product)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
