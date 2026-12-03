"""
Real Estate CRM — analytics service.

Produces funnel, source, team, and lost-reason analytics for the
dashboard and analytics screens. All aggregations honour the caller's
row-level scope, including the visibility of linked records.
"""

from collections import defaultdict
from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.core import re_config
from app.core.re_scope import apply_user_scope
from app.models.realestate import (
    ReClient,
    ReDeal,
    ReFollowup,
    RePaymentSchedule,
    ReSiteVisit,
)


def _pct(numerator: int, denominator: int) -> Optional[float]:
    """Return a rounded percentage, or None when the denominator is zero."""
    if not denominator:
        return None
    return round(numerator / denominator * 100, 2)


def get_analytics(db: Session, user: Any) -> dict:
    """Return analytics calculated only from records visible to the caller."""

    # Load each dataset through its actual ownership field.
    leads = apply_user_scope(
        db.query(ReClient), ReClient, user, owner_field="agent_id"
    ).all()
    deals = apply_user_scope(
        db.query(ReDeal), ReDeal, user, owner_field="agent_id"
    ).all()
    visits = apply_user_scope(
        db.query(ReSiteVisit), ReSiteVisit, user, owner_field="owner_id"
    ).all()
    payments = apply_user_scope(
        db.query(RePaymentSchedule),
        RePaymentSchedule,
        user,
        owner_field="owner_id",
    ).all()
    followups = apply_user_scope(
        db.query(ReFollowup), ReFollowup, user, owner_field="owner_id"
    ).all()

    leads_by_id = {lead.id: lead for lead in leads}
    visible_lead_ids = set(leads_by_id)
    visible_deal_ids = {deal.id for deal in deals}

    # Funnel metrics use unique visible clients rather than raw visit rows.
    visited_client_ids = {
        visit.client_id
        for visit in visits
        if (
            visit.status == "Completed"
            and visit.client_id is not None
            and visit.client_id in visible_lead_ids
        )
    }

    booked_deals = [
        deal for deal in deals
        if deal.stage in re_config.DEAL_BOOKED_STAGES
    ]
    booked_client_ids = {
        deal.client_id for deal in booked_deals
        if deal.client_id is not None and deal.client_id in visible_lead_ids
    }

    # Move-in conversion is measured only against booked deals.
    # "closed" is also counted because a deal may be closed directly after
    # move-in confirmation, while older records may already be at the final
    # successful stage.
    move_in_count = sum(
        1
        for deal in booked_deals
        if deal.stage in ("move_in", "closed")
    )

    booking_value = sum(
        float(deal.final_value or deal.expected_value or 0)
        for deal in booked_deals
    )

    # A payment row contributes only when its linked deal is also visible.
    visible_payments = [
        payment for payment in payments
        if payment.deal_id in visible_deal_ids
    ]
    collected = sum(
        float(payment.paid_amount or 0) for payment in visible_payments
    )
    outstanding = sum(
        max(
            0.0,
            float(payment.amount or 0) - float(payment.paid_amount or 0),
        )
        for payment in visible_payments
    )

    today = date.today()

    kpis = {
        "total_leads": len(leads),
        "new_today": sum(
            1 for lead in leads
            if lead.created_at and lead.created_at.date() == today
        ),
        "hot_leads": sum(1 for lead in leads if lead.temperature == "Hot"),
        "site_visits_done": len(visited_client_ids),
        "bookings": len(booked_deals),
        "booking_value": booking_value,
        "collected": collected,
        "outstanding": outstanding,
        "lead_to_visit_pct": _pct(len(visited_client_ids), len(leads)),
        "visit_to_booking_pct": _pct(
            len(booked_client_ids & visited_client_ids),
            len(visited_client_ids),
        ),
        "booking_to_move_in_pct": _pct(
            move_in_count, len(booked_deals)
        ),
        # Retain the previous response key temporarily so existing frontend
        # consumers do not break before their analytics labels are updated.
        "booking_to_registration_pct": _pct(
            move_in_count, len(booked_deals)
        ),
        "avg_deal_value": (
            booking_value / len(booked_deals) if booked_deals else 0.0
        ),
    }

    # Source performance.
    source_stats: dict[str, dict[str, float]] = defaultdict(
        lambda: {"leads": 0, "visits": 0, "bookings": 0, "revenue": 0.0}
    )

    for lead in leads:
        source = lead.source or "Unknown"
        source_stats[source]["leads"] += 1
        if lead.id in visited_client_ids:
            source_stats[source]["visits"] += 1

    for deal in booked_deals:
        lead = leads_by_id.get(deal.client_id)
        if lead is None:
            # Do not attribute a booking to a client outside visible lead scope.
            continue

        source = lead.source or "Unknown"
        source_stats[source]["bookings"] += 1
        source_stats[source]["revenue"] += float(
            deal.final_value or deal.expected_value or 0
        )

    source_performance = sorted(
        (
            {"source": source, **data}
            for source, data in source_stats.items()
        ),
        key=lambda item: item["revenue"],
        reverse=True,
    )

    # Team performance.
    team_stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {"leads": 0, "contacted": 0, "overdue": 0, "bookings": 0}
    )

    for lead in leads:
        team = lead.assigned_team or "Unassigned"
        team_stats[team]["leads"] += 1

        if lead.last_contacted_at:
            team_stats[team]["contacted"] += 1

        if lead.id in booked_client_ids:
            team_stats[team]["bookings"] += 1

    now = datetime.utcnow()
    for followup in followups:
        if followup.done or not followup.due_at or followup.due_at >= now:
            continue

        lead = leads_by_id.get(followup.client_id)
        if lead is not None:
            team = lead.assigned_team or "Unassigned"
            team_stats[team]["overdue"] += 1

    team_performance = [
        {"team": team, **stats}
        for team, stats in sorted(team_stats.items())
    ]

    # Lost reasons.
    lost_counter: dict[str, int] = defaultdict(int)
    for lead in leads:
        if lead.status == "Lost":
            lost_counter[lead.lost_reason or "Unspecified"] += 1

    lost_reasons = [
        {"reason": reason, "count": count}
        for reason, count in sorted(
            lost_counter.items(), key=lambda item: item[1], reverse=True
        )
    ]

    # Preserve the existing funnel stage definitions and response shape.
    funnel = [
        {"stage": "Leads", "count": len(leads)},
        {"stage": "Visited", "count": len(visited_client_ids)},
        {
            "stage": "Negotiation",
            "count": (
                sum(1 for deal in deals if deal.stage == "negotiation")
                + len(booked_deals)
            ),
        },
        {"stage": "Booked", "count": len(booked_deals)},
        {"stage": "Move In", "count": move_in_count},
    ]

    return {
        "kpis": kpis,
        "funnel": funnel,
        "source_performance": source_performance,
        "team_performance": team_performance,
        "lost_reasons": lost_reasons,
    }
