"""Tenant office-geofence configuration and distance validation for Attendance.

The office geofence is stored inside Tenant.settings so it does not require a
separate database table or migration. Employee punch GPS evidence remains in
the attendance punch records; this service only validates that evidence against
an optional configured office boundary.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.tenant import Tenant


CALENDAR_SETTINGS_KEY = "attendance_calendar"
GEOFENCE_SETTINGS_KEY = "office_geofence"
EARTH_RADIUS_METRES = 6_371_000
MIN_RADIUS_METRES = 25
MAX_RADIUS_METRES = 5_000
DEFAULT_RADIUS_METRES = 150


def _get_tenant(db: Session, tenant_id: int) -> Tenant:
    tenant = db.query(Tenant).filter(Tenant.id == tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")
    return tenant


def _read_geofence(tenant: Tenant) -> Dict[str, Any]:
    settings = tenant.settings if isinstance(tenant.settings, dict) else {}
    calendar = settings.get(CALENDAR_SETTINGS_KEY, {})
    if not isinstance(calendar, dict):
        raise HTTPException(
            status_code=500,
            detail="Tenant attendance_calendar configuration must be an object.",
        )
    geofence = calendar.get(GEOFENCE_SETTINGS_KEY, {})
    if not isinstance(geofence, dict):
        raise HTTPException(
            status_code=500,
            detail="Tenant office_geofence configuration must be an object.",
        )
    return geofence


def _serialize(tenant_id: int, values: Dict[str, Any]) -> Dict[str, Any]:
    configured = (
        values.get("latitude") is not None
        and values.get("longitude") is not None
        and values.get("radius_m") is not None
    )
    return {
        "tenant_id": tenant_id,
        "configured": configured,
        "enabled": bool(values.get("enabled", False)) and configured,
        "latitude": values.get("latitude"),
        "longitude": values.get("longitude"),
        "radius_m": values.get("radius_m", DEFAULT_RADIUS_METRES),
        "location_name": values.get("location_name"),
        "address": values.get("address"),
        "configured_by": values.get("configured_by"),
        "configured_at": values.get("configured_at"),
    }


def get_attendance_geofence(db: Session, tenant_id: int) -> Dict[str, Any]:
    """Return the tenant's office geofence, or an unconfigured disabled default."""
    tenant = _get_tenant(db, tenant_id)
    return _serialize(tenant_id, _read_geofence(tenant))


def _validate_coordinate(value: Any, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool):
        raise HTTPException(status_code=422, detail=f"{field} must be a valid number.")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"{field} must be a valid number.")
    if not minimum <= number <= maximum:
        raise HTTPException(
            status_code=422,
            detail=f"{field} must be between {minimum} and {maximum}.",
        )
    return number


def save_attendance_geofence(
    db: Session,
    tenant_id: int,
    configured_by: int,
    latitude: float,
    longitude: float,
    radius_m: int = DEFAULT_RADIUS_METRES,
    location_name: Optional[str] = None,
    address: Optional[str] = None,
    enabled: bool = True,
) -> Dict[str, Any]:
    """Validate and persist an office geofence in Tenant.settings.

    This function commits the tenant settings update and returns the normalized
    configuration. The caller is responsible for enforcing the Admin role.
    """
    lat = _validate_coordinate(latitude, "latitude", -90, 90)
    lng = _validate_coordinate(longitude, "longitude", -180, 180)
    if (
        not isinstance(radius_m, int)
        or isinstance(radius_m, bool)
        or not MIN_RADIUS_METRES <= radius_m <= MAX_RADIUS_METRES
    ):
        raise HTTPException(
            status_code=422,
            detail=f"radius_m must be an integer between {MIN_RADIUS_METRES} and {MAX_RADIUS_METRES} metres.",
        )
    if not isinstance(enabled, bool):
        raise HTTPException(status_code=422, detail="enabled must be a boolean.")

    normalized_name = str(location_name).strip() if location_name is not None else None
    normalized_address = str(address).strip() if address is not None else None
    if normalized_name == "":
        normalized_name = None
    if normalized_address == "":
        normalized_address = None
    if normalized_name and len(normalized_name) > 200:
        raise HTTPException(status_code=422, detail="location_name cannot exceed 200 characters.")
    if normalized_address and len(normalized_address) > 500:
        raise HTTPException(status_code=422, detail="address cannot exceed 500 characters.")

    tenant = _get_tenant(db, tenant_id)
    settings = deepcopy(tenant.settings) if isinstance(tenant.settings, dict) else {}
    calendar = settings.get(CALENDAR_SETTINGS_KEY, {})
    if not isinstance(calendar, dict):
        raise HTTPException(
            status_code=500,
            detail="Tenant attendance_calendar configuration must be an object.",
        )
    calendar = deepcopy(calendar)
    geofence = {
        "latitude": lat,
        "longitude": lng,
        "radius_m": radius_m,
        "location_name": normalized_name,
        "address": normalized_address,
        "enabled": enabled,
        "configured_by": configured_by,
        "configured_at": datetime.now(timezone.utc).isoformat(),
    }
    calendar[GEOFENCE_SETTINGS_KEY] = geofence
    settings[CALENDAR_SETTINGS_KEY] = calendar
    tenant.settings = settings
    db.add(tenant)
    db.commit()
    db.refresh(tenant)
    return _serialize(tenant_id, _read_geofence(tenant))


def calculate_distance_metres(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Calculate great-circle distance between two WGS84 coordinates."""
    lat1 = radians(float(latitude_a))
    lat2 = radians(float(latitude_b))
    delta_lat = radians(float(latitude_b) - float(latitude_a))
    delta_lng = radians(float(longitude_b) - float(longitude_a))
    haversine = (
        sin(delta_lat / 2) ** 2
        + cos(lat1) * cos(lat2) * sin(delta_lng / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METRES * asin(min(1.0, sqrt(haversine)))


def validate_office_attendance_location(
    db: Session,
    tenant_id: int,
    latitude: Optional[float],
    longitude: Optional[float],
) -> Dict[str, Any]:
    """Validate a punch coordinate against the enabled office geofence.

    Disabled or unconfigured geofences do not restrict attendance. When enabled,
    both coordinates are mandatory and a point outside the configured radius is
    rejected with HTTP 403.
    """
    geofence = get_attendance_geofence(db, tenant_id)
    if not geofence["enabled"]:
        return {
            "geofence_enforced": False,
            "inside_geofence": None,
            "distance_from_office_m": None,
            "allowed_radius_m": geofence["radius_m"],
            "office_location_name": geofence["location_name"],
        }

    if latitude is None or longitude is None:
        raise HTTPException(
            status_code=422,
            detail="GPS coordinates are required because office geofence attendance is enabled.",
        )
    employee_lat = _validate_coordinate(latitude, "latitude", -90, 90)
    employee_lng = _validate_coordinate(longitude, "longitude", -180, 180)
    distance = calculate_distance_metres(
        employee_lat,
        employee_lng,
        geofence["latitude"],
        geofence["longitude"],
    )
    inside = distance <= float(geofence["radius_m"])
    result = {
        "geofence_enforced": True,
        "inside_geofence": inside,
        "distance_from_office_m": round(distance, 2),
        "allowed_radius_m": geofence["radius_m"],
        "office_location_name": geofence["location_name"],
    }
    if not inside:
        raise HTTPException(
            status_code=403,
            detail={
                "message": "You are outside the permitted office attendance area.",
                **result,
            },
        )
    return result
