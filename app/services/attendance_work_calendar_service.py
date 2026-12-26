"""Shared tenant working-calendar rules for Attendance and leave calculations.

Weekly-off rules are stored in Tenant.settings["attendance_calendar"].
Published holidays remain stored in attendance_holidays. This service reads
both sources without creating duplicate calendar-event records.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, Iterable, Optional, Set

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.attendance_holiday import AttendanceHoliday
from app.models.tenant import Tenant


def get_tenant_weekly_off_rules(db: Session, tenant_id: int) -> Dict[int, Set[int]]:
    """Return {weekday: {monthly occurrence numbers}} for a tenant.

    Python weekday numbering: Monday=0 ... Sunday=6.
    Monthly occurrence numbering: first through fifth occurrence = 1 ... 5.
    Existing weekly_off_days settings remain supported; tenants without either
    setting retain the established Sunday-only default.
    """
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    settings = tenant.settings if tenant and isinstance(tenant.settings, dict) else {}
    calendar_settings = settings.get("attendance_calendar", {})
    if not isinstance(calendar_settings, dict):
        raise HTTPException(
            status_code=500,
            detail="Tenant attendance_calendar configuration must be an object.",
        )

    configured_rules = calendar_settings.get("weekly_off_rules")
    if configured_rules is not None:
        if not isinstance(configured_rules, list):
            raise HTTPException(
                status_code=500,
                detail="Tenant weekly_off_rules configuration must be a list.",
            )
        normalized: Dict[int, Set[int]] = {}
        for rule in configured_rules:
            if not isinstance(rule, dict):
                raise HTTPException(
                    status_code=500,
                    detail="Each weekly_off_rules entry must be an object.",
                )
            weekday = rule.get("day")
            occurrences = rule.get("week_numbers")
            if (
                not isinstance(weekday, int)
                or isinstance(weekday, bool)
                or weekday < 0
                or weekday > 6
                or not isinstance(occurrences, list)
                or not occurrences
                or any(
                    not isinstance(item, int)
                    or isinstance(item, bool)
                    or item < 1
                    or item > 5
                    for item in occurrences
                )
            ):
                raise HTTPException(
                    status_code=500,
                    detail=(
                        "Invalid weekly_off_rules entry. Each rule requires "
                        "day 0-6 and week_numbers containing values 1-5."
                    ),
                )
            normalized.setdefault(weekday, set()).update(occurrences)
        return normalized

    legacy_days = calendar_settings.get("weekly_off_days", [6])
    if (
        not isinstance(legacy_days, list)
        or any(
            not isinstance(day, int)
            or isinstance(day, bool)
            or day < 0
            or day > 6
            for day in legacy_days
        )
    ):
        raise HTTPException(
            status_code=500,
            detail="Tenant weekly_off_days configuration is invalid.",
        )
    return {weekday: {1, 2, 3, 4, 5} for weekday in set(legacy_days)}


def is_weekly_off(day: date, rules: Dict[int, Set[int]]) -> bool:
    """Check fixed or alternate weekday rules for a calendar date."""
    occurrence = ((day.day - 1) // 7) + 1
    return occurrence in rules.get(day.weekday(), set())


def get_published_holiday_dates(
    db: Session,
    *,
    tenant_id: int,
    start_date: date,
    end_date: date,
    branch_reference: Optional[str] = None,
) -> Set[date]:
    """Return published tenant-wide holidays and, when supplied, branch holidays."""
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    query = db.query(AttendanceHoliday.holiday_date).filter(
        AttendanceHoliday.tenant_id == tenant_id,
        AttendanceHoliday.status == "published",
        AttendanceHoliday.holiday_date >= start_date,
        AttendanceHoliday.holiday_date <= end_date,
    )
    if branch_reference:
        from sqlalchemy import or_

        query = query.filter(
            or_(
                AttendanceHoliday.scope == "tenant",
                (
                    (AttendanceHoliday.scope == "branch")
                    & (AttendanceHoliday.branch_reference == branch_reference)
                ),
            )
        )
    else:
        query = query.filter(AttendanceHoliday.scope == "tenant")

    return {row[0] for row in query.all()}


def is_non_working_day(
    day: date,
    *,
    weekly_off_rules: Dict[int, Set[int]],
    holiday_dates: Set[date],
) -> bool:
    """Return True for a configured weekly off or a published holiday."""
    return is_weekly_off(day, weekly_off_rules) or day in holiday_dates


def count_working_days(
    db: Session,
    *,
    tenant_id: int,
    start_date: date,
    end_date: date,
    branch_reference: Optional[str] = None,
) -> int:
    """Count working days, excluding weekly offs and applicable published holidays."""
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    rules = get_tenant_weekly_off_rules(db, tenant_id)
    holidays = get_published_holiday_dates(
        db,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
        branch_reference=branch_reference,
    )

    total = 0
    current = start_date
    while current <= end_date:
        if not is_non_working_day(
            current,
            weekly_off_rules=rules,
            holiday_dates=holidays,
        ):
            total += 1
        current += timedelta(days=1)
    return total


def list_non_working_days(
    db: Session,
    *,
    tenant_id: int,
    start_date: date,
    end_date: date,
    branch_reference: Optional[str] = None,
) -> list[Dict[str, Any]]:
    """Return non-working dates with their reason for calendar/report consumers."""
    if end_date < start_date:
        raise HTTPException(status_code=422, detail="end_date cannot be earlier than start_date.")

    rules = get_tenant_weekly_off_rules(db, tenant_id)
    holidays = get_published_holiday_dates(
        db,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
        branch_reference=branch_reference,
    )
    results: list[Dict[str, Any]] = []
    current = start_date
    while current <= end_date:
        weekly_off = is_weekly_off(current, rules)
        holiday = current in holidays
        if weekly_off or holiday:
            reason = "weekly_off_and_holiday" if weekly_off and holiday else (
                "holiday" if holiday else "weekly_off"
            )
            results.append(
                {
                    "date": current.isoformat(),
                    "reason": reason,
                    "is_weekly_off": weekly_off,
                    "is_holiday": holiday,
                }
            )
        current += timedelta(days=1)
    return results
