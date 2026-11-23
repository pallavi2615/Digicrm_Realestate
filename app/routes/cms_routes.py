# """CMS API — pages, posts, slides, menus, campaigns, SEO."""

# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy.orm import Session
# from sqlalchemy import desc
# from typing import List, Optional
# from uuid import UUID
# import logging

# from app.db.database import get_db
# from app.core.deps import get_current_user
# from app.core.permissions import require_role
# from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST, ADMIN_ROLE
# from app.models.user import User
# from app.models.cms import (
#     CmsPage, CmsPost, CmsHomeSlide, CmsMenuItem, CmsCampaign, CmsSeoSettings
# )
# from app.schemas.cms import (
#     CmsPageCreate, CmsPageUpdate, CmsPageResponse,
#     CmsPostCreate, CmsPostUpdate, CmsPostResponse,
#     CmsSlideCreate, CmsSlideUpdate, CmsSlideResponse,
#     CmsMenuCreate, CmsMenuUpdate, CmsMenuResponse,
#     CmsCampaignCreate, CmsCampaignUpdate, CmsCampaignResponse,
#     CmsSeoUpdate, CmsSeoResponse,
# )

# logger = logging.getLogger(__name__)

# router = APIRouter(prefix="/cms", tags=["CMS"])


# # ═══════════════════════════════════════════════════════
# # PAGES
# # ═══════════════════════════════════════════════════════

# @router.get("/pages", response_model=List[CmsPageResponse])
# def list_pages(
#     published_only: bool = False,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(CmsPage)
#     if published_only:
#         query = query.filter(CmsPage.published == True)
#     return query.order_by(desc(CmsPage.updated_at)).all()


# @router.get("/pages/{slug}", response_model=CmsPageResponse)
# def get_page(slug: str, db: Session = Depends(get_db)):
#     page = db.query(CmsPage).filter(CmsPage.slug == slug).first()
#     if not page:
#         raise HTTPException(404, "Page not found")
#     return page


# @router.post("/pages", response_model=CmsPageResponse, status_code=201)
# def create_page(
#     payload: CmsPageCreate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     page = CmsPage(**payload.model_dump(), created_by=user.id)
#     db.add(page)
#     db.commit()
#     db.refresh(page)
#     return page


# @router.put("/pages/{page_id}", response_model=CmsPageResponse)
# def update_page(
#     page_id: UUID,
#     payload: CmsPageUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     page = db.query(CmsPage).filter(CmsPage.id == page_id).first()
#     if not page:
#         raise HTTPException(404, "Page not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(page, k, v)
#     db.commit()
#     db.refresh(page)
#     return page


# @router.delete("/pages/{page_id}", status_code=204)
# def delete_page(
#     page_id: UUID,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     page = db.query(CmsPage).filter(CmsPage.id == page_id).first()
#     if not page:
#         raise HTTPException(404, "Page not found")
#     db.delete(page)
#     db.commit()


# # ═══════════════════════════════════════════════════════
# # POSTS
# # ═══════════════════════════════════════════════════════

# @router.get("/posts", response_model=List[CmsPostResponse])
# def list_posts(
#     status: Optional[str] = None,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(CmsPost)
#     if status:
#         query = query.filter(CmsPost.status == status)
#     return query.order_by(desc(CmsPost.created_at)).all()


# @router.post("/posts", response_model=CmsPostResponse, status_code=201)
# def create_post(
#     payload: CmsPostCreate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     post = CmsPost(**payload.model_dump(), created_by=user.id)
#     db.add(post)
#     db.commit()
#     db.refresh(post)
#     return post


# @router.put("/posts/{post_id}", response_model=CmsPostResponse)
# def update_post(
#     post_id: UUID,
#     payload: CmsPostUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     post = db.query(CmsPost).filter(CmsPost.id == post_id).first()
#     if not post:
#         raise HTTPException(404, "Post not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(post, k, v)
#     db.commit()
#     db.refresh(post)
#     return post


# @router.delete("/posts/{post_id}", status_code=204)
# def delete_post(
#     post_id: UUID,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     post = db.query(CmsPost).filter(CmsPost.id == post_id).first()
#     if not post:
#         raise HTTPException(404, "Post not found")
#     db.delete(post)
#     db.commit()


# # ═══════════════════════════════════════════════════════
# # SLIDES
# # ═══════════════════════════════════════════════════════

# @router.get("/slides", response_model=List[CmsSlideResponse])
# def list_slides(
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     return db.query(CmsHomeSlide).order_by(CmsHomeSlide.sort_order).all()


# @router.post("/slides", response_model=CmsSlideResponse, status_code=201)
# def create_slide(
#     payload: CmsSlideCreate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     slide = CmsHomeSlide(**payload.model_dump())
#     db.add(slide)
#     db.commit()
#     db.refresh(slide)
#     return slide


# @router.put("/slides/{slide_id}", response_model=CmsSlideResponse)
# def update_slide(
#     slide_id: UUID,
#     payload: CmsSlideUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     slide = db.query(CmsHomeSlide).filter(CmsHomeSlide.id == slide_id).first()
#     if not slide:
#         raise HTTPException(404, "Slide not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(slide, k, v)
#     db.commit()
#     db.refresh(slide)
#     return slide


# @router.delete("/slides/{slide_id}", status_code=204)
# def delete_slide(
#     slide_id: UUID,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     slide = db.query(CmsHomeSlide).filter(CmsHomeSlide.id == slide_id).first()
#     if not slide:
#         raise HTTPException(404, "Slide not found")
#     db.delete(slide)
#     db.commit()


# # ═══════════════════════════════════════════════════════
# # MENU
# # ═══════════════════════════════════════════════════════

# @router.get("/menu", response_model=List[CmsMenuResponse])
# def list_menu(
#     location: Optional[str] = None,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     query = db.query(CmsMenuItem)
#     if location:
#         query = query.filter(CmsMenuItem.location == location)
#     return query.order_by(CmsMenuItem.sort_order).all()


# @router.post("/menu", response_model=CmsMenuResponse, status_code=201)
# def create_menu_item(
#     payload: CmsMenuCreate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     item = CmsMenuItem(**payload.model_dump())
#     db.add(item)
#     db.commit()
#     db.refresh(item)
#     return item


# @router.put("/menu/{item_id}", response_model=CmsMenuResponse)
# def update_menu_item(
#     item_id: UUID,
#     payload: CmsMenuUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     item = db.query(CmsMenuItem).filter(CmsMenuItem.id == item_id).first()
#     if not item:
#         raise HTTPException(404, "Menu item not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(item, k, v)
#     db.commit()
#     db.refresh(item)
#     return item


# @router.delete("/menu/{item_id}", status_code=204)
# def delete_menu_item(
#     item_id: UUID,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     item = db.query(CmsMenuItem).filter(CmsMenuItem.id == item_id).first()
#     if not item:
#         raise HTTPException(404, "Menu item not found")
#     db.delete(item)
#     db.commit()


# # ═══════════════════════════════════════════════════════
# # CAMPAIGNS
# # ═══════════════════════════════════════════════════════

# @router.get("/campaigns", response_model=List[CmsCampaignResponse])
# def list_campaigns(
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     return db.query(CmsCampaign).order_by(desc(CmsCampaign.created_at)).all()


# @router.post("/campaigns", response_model=CmsCampaignResponse, status_code=201)
# def create_campaign(
#     payload: CmsCampaignCreate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     campaign = CmsCampaign(**payload.model_dump())
#     db.add(campaign)
#     db.commit()
#     db.refresh(campaign)
#     return campaign


# @router.put("/campaigns/{campaign_id}", response_model=CmsCampaignResponse)
# def update_campaign(
#     campaign_id: UUID,
#     payload: CmsCampaignUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     campaign = db.query(CmsCampaign).filter(CmsCampaign.id == campaign_id).first()
#     if not campaign:
#         raise HTTPException(404, "Campaign not found")
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(campaign, k, v)
#     db.commit()
#     db.refresh(campaign)
#     return campaign


# @router.delete("/campaigns/{campaign_id}", status_code=204)
# def delete_campaign(
#     campaign_id: UUID,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     campaign = db.query(CmsCampaign).filter(CmsCampaign.id == campaign_id).first()
#     if not campaign:
#         raise HTTPException(404, "Campaign not found")
#     db.delete(campaign)
#     db.commit()


# # ═══════════════════════════════════════════════════════
# # SEO
# # ═══════════════════════════════════════════════════════

# @router.get("/seo", response_model=CmsSeoResponse)
# def get_seo(db: Session = Depends(get_db)):
#     seo = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()
    
#     if not seo:
#         try:
#             seo = CmsSeoSettings(
#                 id="global",
#                 site_name="DigiCRM AI",
#                 default_title="DigiCRM AI — The AI-native CRM",
#                 default_description="Multi-tenant AI-powered sales CRM.",
#                 robots_default="index,follow",
#             )
#             db.add(seo)
#             db.commit()
#             db.refresh(seo)
#         except Exception:
#             # Race condition — another request already created it
#             db.rollback()
#             seo = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()
#             if not seo:
#                 raise HTTPException(500, "Failed to load SEO settings")
    
#     return seo


# @router.put("/seo", response_model=CmsSeoResponse)
# def update_seo(
#     payload: CmsSeoUpdate,
#     user: User = Depends(require_role(SA_CONST, ADMIN_ROLE)),
#     db: Session = Depends(get_db),
# ):
#     seo = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()
#     if not seo:
#         seo = CmsSeoSettings(id="global")
#         db.add(seo)
#     for k, v in payload.model_dump(exclude_unset=True).items():
#         setattr(seo, k, v)
#     db.commit()
#     db.refresh(seo)
#     return seo










"""CMS API — pages, posts, slides, menus, campaigns, SEO, media."""

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    UploadFile,
    File,
    Form,
    Request,
)
from fastapi.responses import Response
from sqlalchemy.orm import Session
from sqlalchemy import desc
from sqlalchemy.exc import IntegrityError
from typing import List, Optional, Dict
from uuid import UUID, uuid4
import logging

from app.db.database import get_db
from app.core.deps import get_current_user
from app.core.permissions import require_role
from app.core.constants import SUPER_ADMIN_ROLE as SA_CONST
from app.models.user import User
from app.services.page_seo_prerender import generate_page_seo_html
from app.models.cms import (
    CmsPage,
    CmsPost,
    CmsHomeSlide,
    CmsMenuItem,
    CmsCampaign,
    CmsSeoSettings,
    CmsPageSeo,
    CmsMedia,
)
from app.schemas.cms import (
    CmsPageCreate,
    CmsPageUpdate,
    CmsPageResponse,
    CmsPostCreate,
    CmsPostUpdate,
    CmsPostResponse,
    CmsSlideCreate,
    CmsSlideUpdate,
    CmsSlideResponse,
    CmsMenuCreate,
    CmsMenuUpdate,
    CmsMenuResponse,
    CmsCampaignCreate,
    CmsCampaignUpdate,
    CmsCampaignResponse,
    CmsSeoUpdate,
    CmsSeoResponse,
    CmsPageSeoCreate,
    CmsPageSeoUpdate,
    CmsPageSeoResponse,
    CmsPageSeoPublicResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cms", tags=["CMS"])


# ═══════════════════════════════════════════════════════
# PAGES
# ═══════════════════════════════════════════════════════

@router.get("/pages", response_model=List[CmsPageResponse])
def list_pages(
    published_only: bool = False,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    query = db.query(CmsPage)
    if published_only:
        query = query.filter(CmsPage.published == True)
    return query.order_by(desc(CmsPage.updated_at)).all()


@router.get("/pages/{slug}", response_model=CmsPageResponse)
def get_page(slug: str, db: Session = Depends(get_db)):
    page = db.query(CmsPage).filter(CmsPage.slug == slug).first()
    if not page:
        raise HTTPException(404, "Page not found")
    return page


@router.post("/pages", response_model=CmsPageResponse, status_code=201)
def create_page(
    payload: CmsPageCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    page = CmsPage(**payload.model_dump(), created_by=user.id)
    db.add(page)
    db.commit()
    db.refresh(page)
    return page


@router.put("/pages/{page_id}", response_model=CmsPageResponse)
def update_page(
    page_id: UUID,
    payload: CmsPageUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    page = db.query(CmsPage).filter(CmsPage.id == page_id).first()
    if not page:
        raise HTTPException(404, "Page not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(page, k, v)
    db.commit()
    db.refresh(page)
    return page


@router.delete("/pages/{page_id}", status_code=204)
def delete_page(
    page_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    page = db.query(CmsPage).filter(CmsPage.id == page_id).first()
    if not page:
        raise HTTPException(404, "Page not found")
    db.delete(page)
    db.commit()


# ═══════════════════════════════════════════════════════
# POSTS
# ═══════════════════════════════════════════════════════

@router.get("/posts", response_model=List[CmsPostResponse])
def list_posts(
    status: Optional[str] = None,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    query = db.query(CmsPost)
    if status:
        query = query.filter(CmsPost.status == status)
    return query.order_by(desc(CmsPost.created_at)).all()


# Public blog endpoints — published posts only

@router.get("/public/posts", response_model=List[CmsPostResponse])
def list_public_posts(
    db: Session = Depends(get_db),
):
    return (
        db.query(CmsPost)
        .filter(CmsPost.status == "published")
        .order_by(desc(CmsPost.published_at))
        .limit(50)
        .all()
    )


@router.get("/public/posts/{slug}", response_model=Optional[CmsPostResponse])
def get_public_post(
    slug: str,
    db: Session = Depends(get_db),
):
    return (
        db.query(CmsPost)
        .filter(
            CmsPost.slug == slug,
            CmsPost.status == "published",
        )
        .first()
    )


@router.post("/posts", response_model=CmsPostResponse, status_code=201)
def create_post(
    payload: CmsPostCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    post = CmsPost(**payload.model_dump(), created_by=user.id)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


@router.put("/posts/{post_id}", response_model=CmsPostResponse)
def update_post(
    post_id: UUID,
    payload: CmsPostUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    post = db.query(CmsPost).filter(CmsPost.id == post_id).first()
    if not post:
        raise HTTPException(404, "Post not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(post, k, v)
    db.commit()
    db.refresh(post)
    return post


@router.delete("/posts/{post_id}", status_code=204)
def delete_post(
    post_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    post = db.query(CmsPost).filter(CmsPost.id == post_id).first()
    if not post:
        raise HTTPException(404, "Post not found")
    db.delete(post)
    db.commit()


# ═══════════════════════════════════════════════════════
# SLIDES
# ═══════════════════════════════════════════════════════

@router.get("/slides", response_model=List[CmsSlideResponse])
def list_slides(
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    return db.query(CmsHomeSlide).order_by(CmsHomeSlide.sort_order).all()


@router.post("/slides", response_model=CmsSlideResponse, status_code=201)
def create_slide(
    payload: CmsSlideCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    slide = CmsHomeSlide(**payload.model_dump())
    db.add(slide)
    db.commit()
    db.refresh(slide)
    return slide


@router.put("/slides/{slide_id}", response_model=CmsSlideResponse)
def update_slide(
    slide_id: UUID,
    payload: CmsSlideUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    slide = db.query(CmsHomeSlide).filter(CmsHomeSlide.id == slide_id).first()
    if not slide:
        raise HTTPException(404, "Slide not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(slide, k, v)
    db.commit()
    db.refresh(slide)
    return slide


@router.delete("/slides/{slide_id}", status_code=204)
def delete_slide(
    slide_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    slide = db.query(CmsHomeSlide).filter(CmsHomeSlide.id == slide_id).first()
    if not slide:
        raise HTTPException(404, "Slide not found")
    db.delete(slide)
    db.commit()


# ═══════════════════════════════════════════════════════
# MENU
# ═══════════════════════════════════════════════════════

@router.get("/menu", response_model=List[CmsMenuResponse])
def list_menu(
    location: Optional[str] = None,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    query = db.query(CmsMenuItem)
    if location:
        query = query.filter(CmsMenuItem.location == location)
    return query.order_by(CmsMenuItem.sort_order).all()


@router.post("/menu", response_model=CmsMenuResponse, status_code=201)
def create_menu_item(
    payload: CmsMenuCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    item = CmsMenuItem(**payload.model_dump())
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.put("/menu/{item_id}", response_model=CmsMenuResponse)
def update_menu_item(
    item_id: UUID,
    payload: CmsMenuUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    item = db.query(CmsMenuItem).filter(CmsMenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(item, k, v)
    db.commit()
    db.refresh(item)
    return item


@router.delete("/menu/{item_id}", status_code=204)
def delete_menu_item(
    item_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    item = db.query(CmsMenuItem).filter(CmsMenuItem.id == item_id).first()
    if not item:
        raise HTTPException(404, "Menu item not found")
    db.delete(item)
    db.commit()


# ═══════════════════════════════════════════════════════
# CAMPAIGNS
# ═══════════════════════════════════════════════════════

@router.get("/campaigns", response_model=List[CmsCampaignResponse])
def list_campaigns(
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    return db.query(CmsCampaign).order_by(desc(CmsCampaign.created_at)).all()


@router.post("/campaigns", response_model=CmsCampaignResponse, status_code=201)
def create_campaign(
    payload: CmsCampaignCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    campaign = CmsCampaign(**payload.model_dump())
    db.add(campaign)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.put("/campaigns/{campaign_id}", response_model=CmsCampaignResponse)
def update_campaign(
    campaign_id: UUID,
    payload: CmsCampaignUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    campaign = db.query(CmsCampaign).filter(CmsCampaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(404, "Campaign not found")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(campaign, k, v)
    db.commit()
    db.refresh(campaign)
    return campaign


@router.delete("/campaigns/{campaign_id}", status_code=204)
def delete_campaign(
    campaign_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    campaign = db.query(CmsCampaign).filter(CmsCampaign.id == campaign_id).first()
    if not campaign:
        raise HTTPException(404, "Campaign not found")
    db.delete(campaign)
    db.commit()


# ═══════════════════════════════════════════════════════
# SEO
# ═══════════════════════════════════════════════════════

@router.get("/seo", response_model=CmsSeoResponse)
def get_seo(db: Session = Depends(get_db)):
    seo = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()

    if not seo:
        try:
            seo = CmsSeoSettings(
                id="global",
                site_name="DigiCRM AI",
                default_title="DigiCRM AI — The AI-native CRM",
                default_description="Multi-tenant AI-powered sales CRM.",
                robots_default="index,follow",
            )
            db.add(seo)
            db.commit()
            db.refresh(seo)
        except Exception:
            # Race condition — another request already created it
            db.rollback()
            seo = db.query(CmsSeoSettings).filter(
                CmsSeoSettings.id == "global"
            ).first()
            if not seo:
                raise HTTPException(500, "Failed to load SEO settings")

    return seo


@router.put("/seo", response_model=CmsSeoResponse)
def update_seo(
    payload: CmsSeoUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    seo = db.query(CmsSeoSettings).filter(CmsSeoSettings.id == "global").first()
    if not seo:
        seo = CmsSeoSettings(id="global")
        db.add(seo)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(seo, k, v)
    db.commit()
    db.refresh(seo)
    return seo




# ═══════════════════════════════════════════════════════
# PAGE-LEVEL SEO
# ═══════════════════════════════════════════════════════

PAGE_SEO_STATUSES = {"draft", "active", "inactive"}


def _normalize_page_seo_path(path: str) -> str:
    """Normalize a frontend page path before storing or looking it up."""
    path = path.strip()

    if not path:
        raise HTTPException(status_code=400, detail="Page path is required")

    if "://" in path:
        from urllib.parse import urlparse

        parsed = urlparse(path)
        path = parsed.path

    if not path.startswith("/"):
        path = f"/{path}"

    if "?" in path or "#" in path:
        raise HTTPException(
            status_code=400,
            detail="Page path must not contain query parameters or fragments",
        )

    if path != "/":
        path = path.rstrip("/")

    return path


def _validate_page_seo_status(status: Optional[str]) -> None:
    if status is not None and status.lower() not in PAGE_SEO_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Status must be draft, active or inactive",
        )


@router.get("/page-seo")
def list_page_seo(
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    page_category: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    query = db.query(CmsPageSeo)

    if search:
        search_term = f"%{search.strip()}%"
        query = query.filter(
            (CmsPageSeo.page_path.ilike(search_term))
            | (CmsPageSeo.slug.ilike(search_term))
            | (CmsPageSeo.seo_title.ilike(search_term))
            | (CmsPageSeo.meta_description.ilike(search_term))
            | (CmsPageSeo.focus_keyword.ilike(search_term))
        )

    if status:
        _validate_page_seo_status(status)
        query = query.filter(CmsPageSeo.status == status.lower())

    if page_category:
        query = query.filter(CmsPageSeo.page_category == page_category)

    total = query.count()
    items = (
        query.order_by(desc(CmsPageSeo.updated_at))
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    return {
        "items": [CmsPageSeoResponse.model_validate(item) for item in items],
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
    }


@router.post("/page-seo", response_model=CmsPageSeoResponse, status_code=201)
def create_page_seo(
    payload: CmsPageSeoCreate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    data = payload.model_dump()
    data["page_path"] = _normalize_page_seo_path(data["page_path"])
    _validate_page_seo_status(data.get("status"))

    existing = (
        db.query(CmsPageSeo)
        .filter(CmsPageSeo.page_path == data["page_path"])
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=409,
            detail="SEO data already exists for this page path",
        )

    data["status"] = (data.get("status") or "draft").lower()
    seo = CmsPageSeo(**data, created_by=user.id, updated_by=user.id)

    try:
        db.add(seo)
        db.commit()
        db.refresh(seo)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="SEO data already exists for this page path",
        )

    return seo


@router.put("/page-seo/{seo_id}", response_model=CmsPageSeoResponse)
def update_page_seo(
    seo_id: UUID,
    payload: CmsPageSeoUpdate,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    seo = db.query(CmsPageSeo).filter(CmsPageSeo.id == seo_id).first()
    if not seo:
        raise HTTPException(status_code=404, detail="Page SEO record not found")

    data = payload.model_dump(exclude_unset=True)

    if "page_path" in data and data["page_path"] is not None:
        data["page_path"] = _normalize_page_seo_path(data["page_path"])

    if "status" in data:
        _validate_page_seo_status(data["status"])
        if data["status"] is not None:
            data["status"] = data["status"].lower()

    for key, value in data.items():
        setattr(seo, key, value)

    seo.updated_by = user.id

    try:
        db.commit()
        db.refresh(seo)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="SEO data already exists for this page path",
        )

    return seo


@router.delete("/page-seo/{seo_id}", status_code=204)
def delete_page_seo(
    seo_id: UUID,
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    seo = db.query(CmsPageSeo).filter(CmsPageSeo.id == seo_id).first()
    if not seo:
        raise HTTPException(status_code=404, detail="Page SEO record not found")

    db.delete(seo)
    db.commit()


@router.get(
    "/public/page-seo",
    response_model=Optional[CmsPageSeoPublicResponse],
)
def get_public_page_seo(
    path: str = Query(..., min_length=1),
    db: Session = Depends(get_db),
):
    page_path = _normalize_page_seo_path(path)

    return (
        db.query(CmsPageSeo)
        .filter(
            CmsPageSeo.page_path == page_path,
            CmsPageSeo.status == "active",
        )
        .first()
    )


# ═══════════════════════════════════════════════════════
# MEDIA — PostgreSQL image storage
# ═══════════════════════════════════════════════════════

MAX_IMAGE_SIZE = 2 * 1024 * 1024

ALLOWED_IMAGE_TYPES = {
    "image/jpeg",
    "image/png",
    "image/webp",
}


@router.post("/media/upload", status_code=201)
async def upload_cms_media(
    request: Request,
    file: UploadFile = File(...),
    folder: str = Form("uploads"),
    sm: Optional[UploadFile] = File(None),
    md: Optional[UploadFile] = File(None),
    lg: Optional[UploadFile] = File(None),
    user: User = Depends(require_role(SA_CONST)),
    db: Session = Depends(get_db),
):
    if file.content_type not in ALLOWED_IMAGE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="Only JPG, PNG and WebP images are supported",
        )

    original_data = await file.read()

    if not original_data:
        raise HTTPException(status_code=400, detail="Empty image file")

    if len(original_data) > MAX_IMAGE_SIZE:
        raise HTTPException(
            status_code=400,
            detail="Original image must be 2 MB or smaller",
        )

    async def read_variant(
        upload: Optional[UploadFile],
    ) -> Optional[bytes]:
        if upload is None:
            return None

        if upload.content_type != "image/webp":
            raise HTTPException(
                status_code=400,
                detail="Responsive variants must be WebP images",
            )

        data = await upload.read()

        if not data:
            return None

        if len(data) > MAX_IMAGE_SIZE:
            raise HTTPException(
                status_code=400,
                detail="Image variant must be 2 MB or smaller",
            )

        return data

    sm_data = await read_variant(sm)
    md_data = await read_variant(md)
    lg_data = await read_variant(lg)

    media_id = uuid4()

    media = CmsMedia(
        id=media_id,
        filename=file.filename or "upload",
        folder=folder.strip("/")[:100] or "uploads",
        content_type=file.content_type,
        original_data=original_data,
        sm_data=sm_data,
        md_data=md_data,
        lg_data=lg_data,
        created_by=user.id,
    )

    try:
        db.add(media)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("CMS media upload failed")
        raise HTTPException(
            status_code=500,
            detail="Unable to save image",
        )

    base_url = str(request.base_url).rstrip("/")
    media_path = f"/api/v1/cms/media/{media_id}"

    original_url = f"{base_url}{media_path}/original"

    variants: Dict[str, str] = {}

    if sm_data:
        variants["sm"] = f"{base_url}{media_path}/sm"

    if md_data:
        variants["md"] = f"{base_url}{media_path}/md"

    if lg_data:
        variants["lg"] = f"{base_url}{media_path}/lg"

    primary_url = (
        variants.get("md")
        or variants.get("lg")
        or variants.get("sm")
        or original_url
    )

    srcset_parts = []

    if "sm" in variants:
        srcset_parts.append(f"{variants['sm']} 640w")

    if "md" in variants:
        srcset_parts.append(f"{variants['md']} 1280w")

    if "lg" in variants:
        srcset_parts.append(f"{variants['lg']} 1920w")

    return {
        "id": str(media_id),
        "url": primary_url,
        "original": original_url,
        "srcset": ", ".join(srcset_parts),
        "variants": variants,
    }


@router.get("/media/{media_id}/{variant}")
def get_cms_media(
    media_id: UUID,
    variant: str,
    db: Session = Depends(get_db),
):
    if variant not in {"original", "sm", "md", "lg"}:
        raise HTTPException(status_code=404, detail="Image variant not found")

    media = db.query(CmsMedia).filter(CmsMedia.id == media_id).first()

    if not media:
        raise HTTPException(status_code=404, detail="Image not found")

    image_data = {
        "original": media.original_data,
        "sm": media.sm_data,
        "md": media.md_data,
        "lg": media.lg_data,
    }[variant]

    if image_data is None:
        raise HTTPException(status_code=404, detail="Image variant not found")

    content_type = (
        media.content_type if variant == "original"
        else "image/webp"
    )

    return Response(
        content=image_data,
        media_type=content_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable"
        },
    )
