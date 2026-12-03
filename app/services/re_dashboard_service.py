"""
Real Estate CRM — dashboard aggregation service.

Computes KPI metrics in the database while respecting tenant and
record-level visibility for the authenticated user.
"""

from decimal import Decimal
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core import re_config
from app.core.re_scope import apply_user_scope
from app.models.realestate import (
    ReClient,
    ReDeal,
    ReProperty,
    ReSiteVisit,
)


def get_dashboard(db: Session, user: Any) -> dict:
    """Return aggregated KPIs for records visible to the current user."""

    # Properties are assigned through ReProperty.owner_id.
    property_query = apply_user_scope(
        db.query(ReProperty),
        ReProperty,
        user,
        owner_field="owner_id",
    ).filter(ReProperty.is_active.is_(True))

    total_listings = property_query.with_entities(
        func.count(ReProperty.id)
    ).scalar() or 0

    available_listings = property_query.filter(
        ReProperty.inventory_status == "Available"
    ).with_entities(func.count(ReProperty.id)).scalar() or 0

    listings_by_status = dict(
        property_query.with_entities(
            ReProperty.inventory_status,
            func.count(ReProperty.id),
        )
        .group_by(ReProperty.inventory_status)
        .all()
    )

    inventory_by_type = dict(
        property_query.with_entities(
            ReProperty.property_type,
            func.count(ReProperty.id),
        )
        .group_by(ReProperty.property_type)
        .all()
    )

    # Clients/leads are assigned through ReClient.agent_id.
    client_query = apply_user_scope(
        db.query(ReClient),
        ReClient,
        user,
        owner_field="agent_id",
    )

    total_clients = client_query.with_entities(
        func.count(ReClient.id)
    ).scalar() or 0

    kyc_verified = client_query.filter(
        ReClient.kyc_status == "verified"
    ).with_entities(func.count(ReClient.id)).scalar() or 0

    # Deals are assigned through ReDeal.agent_id.
    deal_query = apply_user_scope(
        db.query(ReDeal),
        ReDeal,
        user,
        owner_field="agent_id",
    )

    total_deals = deal_query.with_entities(
        func.count(ReDeal.id)
    ).scalar() or 0

    won_deal_query = deal_query.filter(
        ReDeal.stage.in_(re_config.DEAL_WON_STAGES)
    )

    deals_won = won_deal_query.with_entities(
        func.count(ReDeal.id)
    ).scalar() or 0

    gmv_closed = (
        won_deal_query.with_entities(
            func.coalesce(func.sum(ReDeal.final_value), 0)
        ).scalar()
        or Decimal("0")
    )

    avg_ticket_size = (
        gmv_closed / deals_won if deals_won else Decimal("0")
    )

    deals_by_stage = dict(
        deal_query.with_entities(
            ReDeal.stage,
            func.count(ReDeal.id),
        )
        .group_by(ReDeal.stage)
        .all()
    )

    # Site visits are assigned through ReSiteVisit.owner_id.
    visit_query = apply_user_scope(
        db.query(ReSiteVisit),
        ReSiteVisit,
        user,
        owner_field="owner_id",
    )

    site_visits = visit_query.filter(
        ReSiteVisit.status.in_(["Scheduled", "Arrived", "Completed"])
    ).with_entities(func.count(ReSiteVisit.id)).scalar() or 0

    visit_to_close_pct = (
        deals_won / site_visits * 100 if site_visits else 0.0
    )
    kyc_verified_pct = (
        kyc_verified / total_clients * 100 if total_clients else 0.0
    )

    return {
        "active_listings": available_listings,
        "total_listings": total_listings,
        "total_clients": total_clients,
        "kyc_verified": kyc_verified,
        "deals_won": deals_won,
        "total_deals": total_deals,
        "gmv_closed": float(gmv_closed),
        "site_visits": site_visits,
        "visit_to_close_pct": round(visit_to_close_pct, 2),
        "avg_ticket_size": float(avg_ticket_size),
        "kyc_verified_pct": round(kyc_verified_pct, 2),
        "listings_by_status": listings_by_status,
        "inventory_by_type": inventory_by_type,
        "deals_by_stage": deals_by_stage,
    }
