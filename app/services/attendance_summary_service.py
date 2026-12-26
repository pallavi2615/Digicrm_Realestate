"""Attendance summary calculation and persistence helpers.

Punch events are immutable source records. This service derives one daily
summary from those events and the effective shift assignment. It deliberately
does not create absent, holiday, week-off, or leave classifications; those
require roster/calendar/leave finalization rules and a configured cutoff.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.attendance_policy import AttendancePolicy
from app.models.attendance_punch import AttendancePunchEvent
from app.models.attendance_shift import (
    AttendanceShiftAssignment,
    AttendanceShiftTemplate,
)
from app.models.attendance_summary import AttendanceSummary
from app.models.tenant import Tenant
from app.services.attendance_work_calendar_service import (
    get_published_holiday_dates,
    get_tenant_weekly_off_rules,
    is_weekly_off,
)
from app.services.attendance_review_service import ensure_attendance_review


CALCULATION_VERSION = 2


def _aware_utc(value: datetime) -> datetime:
    """Normalize database timestamps to aware UTC datetimes."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _minutes_between(start: datetime, end: datetime) -> int:
    """Return whole elapsed minutes, flooring partial minutes."""
    seconds = max(0, (end - start).total_seconds())
    return int(seconds // 60)


def _scheduled_shift_window(
    business_date: date,
    template: AttendanceShiftTemplate,
    tz: ZoneInfo,
) -> Tuple[datetime, datetime]:
    """Build the shift's local start/end, including overnight shifts."""
    start_local = datetime.combine(business_date, template.start_time).replace(tzinfo=tz)
    end_date = business_date + timedelta(days=1) if template.crosses_midnight else business_date
    end_local = datetime.combine(end_date, template.end_time).replace(tzinfo=tz)

    # Be defensive if an older record has an incorrect crosses_midnight flag.
    if end_local <= start_local:
        end_local += timedelta(days=1)

    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _unpaid_break_minutes(template: Optional[AttendanceShiftTemplate]) -> int:
    """Sum configured unpaid break allowances from a shift template."""
    if not template or not isinstance(template.break_rules, list):
        return 0

    total = 0
    for rule in template.break_rules:
        if not isinstance(rule, dict):
            continue
        try:
            duration = int(rule.get("duration_minutes", 0))
        except (TypeError, ValueError):
            continue
        if duration > 0 and rule.get("paid") is False:
            total += duration
    return total




def _effective_punch_time(punch: AttendancePunchEvent) -> datetime:
    """Return the event time used for calculations.

    Ordinary check-in/out events use server_received_at. A compensating event
    created by the approved correction workflow uses its requested timestamp
    (client_captured_at), but only when the server-side metadata marks it as an
    attendance correction and the integrity flag is present.
    """
    metadata = punch.metadata_json if isinstance(punch.metadata_json, dict) else {}
    flags = punch.integrity_flags if isinstance(punch.integrity_flags, list) else []
    is_approved_correction = (
        metadata.get("source") == "attendance_correction"
        and "approved_correction" in flags
        and punch.review_status == "approved"
        and punch.client_captured_at is not None
    )
    if is_approved_correction:
        return _aware_utc(punch.client_captured_at)
    return _aware_utc(punch.server_received_at)

def _pair_punches(
    punches: List[AttendancePunchEvent],
    now_utc: datetime,
) -> Tuple[List[Dict[str, Any]], List[str], Optional[datetime], Optional[datetime]]:
    """Pair chronological check-in/out events and identify sequence issues."""
    pairs: List[Dict[str, Any]] = []
    flags: List[str] = []
    open_check_in: Optional[AttendancePunchEvent] = None
    first_check_in_at: Optional[datetime] = None
    last_check_out_at: Optional[datetime] = None

    ordered_punches = sorted(punches, key=lambda item: (_effective_punch_time(item), item.id or 0))
    for punch in ordered_punches:
        event_at = _effective_punch_time(punch)

        if punch.event_type == "check_in":
            if open_check_in is not None:
                flags.append("check_in_without_previous_check_out")
                # Do not silently discard the earlier open interval. Close it
                # at this new check-in for calculation and retain the flag.
                previous_at = _effective_punch_time(open_check_in)
                pairs.append({
                    "check_in_event_id": open_check_in.id,
                    "check_out_event_id": None,
                    "start_at": previous_at,
                    "end_at": event_at,
                    "is_open": False,
                    "recovered_malformed_interval": True,
                })
            open_check_in = punch
            if first_check_in_at is None:
                first_check_in_at = event_at

        elif punch.event_type == "check_out":
            if open_check_in is None:
                flags.append("check_out_without_matching_check_in")
                continue

            start_at = _effective_punch_time(open_check_in)
            if event_at < start_at:
                flags.append("checkout_precedes_checkin")
                open_check_in = None
                continue

            pairs.append({
                "check_in_event_id": open_check_in.id,
                "check_out_event_id": punch.id,
                "start_at": start_at,
                "end_at": event_at,
                "is_open": False,
                "recovered_malformed_interval": False,
            })
            last_check_out_at = event_at
            open_check_in = None

        else:
            flags.append("unknown_punch_event_type")

    if open_check_in is not None:
        start_at = _effective_punch_time(open_check_in)
        if now_utc >= start_at:
            pairs.append({
                "check_in_event_id": open_check_in.id,
                "check_out_event_id": None,
                "start_at": start_at,
                "end_at": now_utc,
                "is_open": True,
                "recovered_malformed_interval": False,
            })
        flags.append("missing_check_out")

    return pairs, flags, first_check_in_at, last_check_out_at


def recalculate_attendance_summary(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    business_date: date,
    now: Optional[datetime] = None,
    flush: bool = True,
) -> AttendanceSummary:
    """Recalculate and upsert one employee's daily attendance summary.

    The caller owns the transaction and must commit or roll it back. Punch
    creation should call this before committing its punch transaction. To
    avoid concurrent first-insert races, callers that can recalculate the
    same employee/date concurrently should acquire the same per-employee
    PostgreSQL advisory transaction lock used by the punch endpoint.
    """
    now_utc = _aware_utc(now or datetime.now(timezone.utc))

    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if tenant is None:
        raise HTTPException(status_code=404, detail="Attendance tenant was not found.")

    timezone_name = tenant.timezone or "UTC"
    try:
        tenant_tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        raise HTTPException(
            status_code=500,
            detail="Tenant timezone is invalid. Ask an Admin to correct it.",
        )

    punches = (
        db.query(AttendancePunchEvent)
        .filter(
            AttendancePunchEvent.tenant_id == tenant_id,
            AttendancePunchEvent.user_id == user_id,
            AttendancePunchEvent.business_date == business_date,
        )
        .all()
    )

    assignment = (
        db.query(AttendanceShiftAssignment)
        .filter(
            AttendanceShiftAssignment.tenant_id == tenant_id,
            AttendanceShiftAssignment.user_id == user_id,
            AttendanceShiftAssignment.is_active.is_(True),
            AttendanceShiftAssignment.effective_from <= business_date,
            (
                AttendanceShiftAssignment.effective_to.is_(None)
                | (AttendanceShiftAssignment.effective_to >= business_date)
            ),
        )
        .order_by(
            AttendanceShiftAssignment.effective_from.desc(),
            AttendanceShiftAssignment.id.desc(),
        )
        .first()
    )

    template = None
    if assignment is not None:
        template = (
            db.query(AttendanceShiftTemplate)
            .filter(
                AttendanceShiftTemplate.id == assignment.shift_template_id,
                AttendanceShiftTemplate.tenant_id == tenant_id,
            )
            .first()
        )

    policy = (
        db.query(AttendancePolicy)
        .filter(AttendancePolicy.tenant_id == tenant_id)
        .first()
    )

    # Attach the shared work-calendar context to this daily calculation.
    # This is informational only: it must not convert a no-punch day into
    # holiday/week-off/absence status during event-driven recalculation.
    weekly_off_rules = get_tenant_weekly_off_rules(db, tenant_id)
    published_holidays = get_published_holiday_dates(
        db,
        tenant_id=tenant_id,
        start_date=business_date,
        end_date=business_date,
    )
    is_holiday = business_date in published_holidays
    is_weekly_off_day = is_weekly_off(business_date, weekly_off_rules)
    if is_holiday and is_weekly_off_day:
        calendar_reason = "weekly_off_and_holiday"
    elif is_holiday:
        calendar_reason = "holiday"
    elif is_weekly_off_day:
        calendar_reason = "weekly_off"
    else:
        calendar_reason = "working_day"

    pairs, sequence_flags, first_check_in_at, last_check_out_at = _pair_punches(
        punches,
        now_utc,
    )

    worked_minutes = sum(
        _minutes_between(pair["start_at"], pair["end_at"])
        for pair in pairs
    )

    # Gaps between completed work intervals are recorded as break time.
    # This is actual elapsed gap time, not the shift's planned break allowance.
    completed_pairs = [pair for pair in pairs if not pair["is_open"]]
    break_minutes = 0
    for previous, following in zip(completed_pairs, completed_pairs[1:]):
        gap = following["start_at"] - previous["end_at"]
        if gap.total_seconds() > 0:
            break_minutes += int(gap.total_seconds() // 60)

    scheduled_minutes = 0
    late_minutes = 0
    if template is not None:
        shift_start_utc, shift_end_utc = _scheduled_shift_window(
            business_date,
            template,
            tenant_tz,
        )
        scheduled_span = _minutes_between(shift_start_utc, shift_end_utc)
        scheduled_minutes = max(
            0,
            scheduled_span - _unpaid_break_minutes(template),
        )

        if first_check_in_at is not None:
            grace_deadline = shift_start_utc + timedelta(
                minutes=max(0, int(template.grace_period_minutes or 0))
            )
            if first_check_in_at > grace_deadline:
                late_minutes = _minutes_between(grace_deadline, first_check_in_at)

    overtime_minutes = max(0, worked_minutes - scheduled_minutes)
    missing_check_out = "missing_check_out" in sequence_flags

    review_flags = list(sequence_flags)
    for punch in punches:
        if punch.review_status == "pending":
            review_flags.append("punch_pending_review")
        if punch.review_status == "rejected":
            review_flags.append("punch_rejected")
        if punch.integrity_flags:
            for flag in punch.integrity_flags:
                if isinstance(flag, str):
                    review_flags.append(flag)

    # Attendance is classified only after the employee has completed the
    # day's punch sequence with a matching checkout. An open check-in must not
    # be treated as a finalized Present/Half-day result.
    status = "pending"
    classification_reason = None
    is_half_day = False

    has_completed_checkout = (
        first_check_in_at is not None
        and last_check_out_at is not None
        and not missing_check_out
    )

    if has_completed_checkout:
        full_day_threshold = max(
            0,
            int(getattr(template, "minimum_working_minutes", 0) or 0),
        ) if template is not None else 0
        half_day_threshold = max(
            0,
            int(getattr(template, "half_day_working_minutes", 0) or 0),
        ) if template is not None else 0

        if full_day_threshold <= 0:
            classification_reason = "full_day_threshold_not_configured"
        elif worked_minutes >= full_day_threshold:
            status = "present"
            classification_reason = "full_day_threshold_met"
        elif half_day_threshold > 0 and worked_minutes >= half_day_threshold:
            status = "half_day"
            is_half_day = True
            classification_reason = "half_day_threshold_met"
        else:
            # Below the configured half-day threshold (or with no half-day
            # threshold configured), leave the day pending for Manager review.
            classification_reason = (
                "below_half_day_threshold"
                if half_day_threshold > 0
                else "half_day_threshold_not_configured"
            )
            review_flags.append(classification_reason)
    elif first_check_in_at is not None:
        classification_reason = "awaiting_check_out"
    else:
        # An orphan checkout alone is not sufficient evidence of attendance.
        classification_reason = "no_valid_check_in"

    summary = (
        db.query(AttendanceSummary)
        .filter(
            AttendanceSummary.tenant_id == tenant_id,
            AttendanceSummary.user_id == user_id,
            AttendanceSummary.business_date == business_date,
        )
        .with_for_update()
        .first()
    )

    # Site Visit attendance is an approved offsite exception. Preserve its
    # review decision across every ordinary punch-driven recalculation.
    existing_details = (
        dict(summary.calculation_details)
        if summary is not None and isinstance(summary.calculation_details, dict)
        else {}
    )
    site_visit_review = existing_details.get("attendance_review")
    if isinstance(site_visit_review, dict) and site_visit_review.get("source") == "site_visit":
        site_visit_status = str(site_visit_review.get("status") or "").lower()
        if site_visit_status == "approved":
            status = "present"
            is_half_day = False
            missing_check_out = False
            worked_minutes = 0
            scheduled_minutes = 0
            break_minutes = 0
            late_minutes = 0
            overtime_minutes = 0
            first_check_in_at = None
            last_check_out_at = None
            try:
                if site_visit_review.get("checkin_at"):
                    first_check_in_at = _aware_utc(datetime.fromisoformat(
                        str(site_visit_review["checkin_at"]).replace("Z", "+00:00")
                    ))
                if site_visit_review.get("checkout_at"):
                    last_check_out_at = _aware_utc(datetime.fromisoformat(
                        str(site_visit_review["checkout_at"]).replace("Z", "+00:00")
                    ))
            except (TypeError, ValueError):
                first_check_in_at = None
                last_check_out_at = None
            classification_reason = "approved_site_visit_attendance_exception"
            review_flags = [flag for flag in review_flags if flag != "site_visit_attendance_pending_manager_approval"]
        elif site_visit_status in {"pending", "rejected"}:
            status = "pending"
            is_half_day = False
            classification_reason = (
                "site_visit_attendance_pending_manager_approval"
                if site_visit_status == "pending"
                else "site_visit_attendance_rejected"
            )
            review_flags.append(classification_reason)

    review_required = bool(review_flags)
    review_reason = "; ".join(dict.fromkeys(review_flags))[:500] or None

    if summary is None:
        summary = AttendanceSummary(
            tenant_id=tenant_id,
            user_id=user_id,
            business_date=business_date,
        )
        db.add(summary)

    summary.shift_assignment_id = assignment.id if assignment else None
    summary.policy_id = policy.id if policy else None
    summary.status = status
    summary.first_punch_event_id = (
        next((p.id for p in punches if p.event_type == "check_in"), None)
    )
    summary.last_punch_event_id = (
        next((p.id for p in reversed(punches) if p.event_type == "check_out"), None)
    )
    summary.first_check_in_at = first_check_in_at
    summary.last_check_out_at = last_check_out_at
    summary.scheduled_working_minutes = scheduled_minutes
    summary.worked_minutes = worked_minutes
    summary.break_minutes = break_minutes
    summary.late_minutes = late_minutes
    summary.overtime_minutes = overtime_minutes
    summary.is_late = late_minutes > 0
    summary.is_half_day = is_half_day
    summary.missing_check_out = missing_check_out
    summary.calculation_version = CALCULATION_VERSION
    summary.calculated_at = now_utc
    summary.review_required = review_required
    summary.review_reason = review_reason
    summary.calculation_details = {
        **({"attendance_review": site_visit_review} if isinstance(site_visit_review, dict) else {}),
        "timezone": timezone_name,
        "working_calendar": {
            "date": business_date.isoformat(),
            "is_weekly_off": is_weekly_off_day,
            "is_holiday": is_holiday,
            "is_non_working_day": is_weekly_off_day or is_holiday,
            "reason": calendar_reason,
            "note": (
                "Informational calendar context only; attendance status is not "
                "automatically changed by this event-driven calculation."
            ),
        },
        "shift_template_id": template.id if template else None,
        "shift_template_version": template.version if template else None,
        "scheduled_shift_minutes_before_unpaid_breaks": (
            _minutes_between(shift_start_utc, shift_end_utc)
            if template is not None
            else 0
        ),
        "unpaid_break_allowance_minutes": (
            _unpaid_break_minutes(template) if template is not None else 0
        ),
        "completed_intervals": [
            {
                "check_in_event_id": pair["check_in_event_id"],
                "check_out_event_id": pair["check_out_event_id"],
                "worked_minutes": _minutes_between(pair["start_at"], pair["end_at"]),
                "is_open": pair["is_open"],
                "recovered_malformed_interval": pair["recovered_malformed_interval"],
            }
            for pair in pairs
        ],
        "sequence_flags": list(dict.fromkeys(sequence_flags)),
        "review_flags": list(dict.fromkeys(review_flags)),
        "classification": {
            "status": status,
            "reason": classification_reason,
            "full_day_threshold_minutes": (
                int(template.minimum_working_minutes or 0)
                if template is not None else None
            ),
            "half_day_threshold_minutes": (
                int(template.half_day_working_minutes or 0)
                if template is not None else None
            ),
            "worked_minutes_at_classification": worked_minutes,
            "requires_completed_checkout": True,
        },
        "calculation_note": (
            "Worked minutes include an open interval through calculated_at for "
            "live duration display, but attendance classification requires a "
            "completed check-in/check-out sequence. Break minutes represent "
            "gaps between completed punch intervals."
        ),
    }

    if flush:
        db.flush()

    # Open shifts are still in progress; do not notify reviewers merely
    # because the employee has not checked out yet. Completed Pending days
    # that explicitly require review create their review record and notices
    # in the same transaction as the attendance summary. A separate cutoff
    # job will handle unresolved missing-checkout cases after the workday.
    if (
        summary.status == "pending"
        and summary.review_required
        and classification_reason != "awaiting_check_out"
    ):
        ensure_attendance_review(db, summary, now=now_utc)

    return summary
