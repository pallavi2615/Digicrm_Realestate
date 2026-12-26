"""Best-effort reverse geocoding for attendance punch coordinates.

Provider: OpenStreetMap Nominatim public API.

The public Nominatim service is intended for modest, compliant usage. This
module applies a per-process one-request-per-second throttle and an in-memory
cache. For multi-worker or higher-volume production deployments, use a shared
cache/rate limiter or a self-hosted/contracted geocoding service.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from typing import Any, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

_NOMINATIM_URL = "https://nominatim.openstreetmap.org/reverse"
_REQUEST_TIMEOUT_SECONDS = 4.0
_CACHE_TTL_SECONDS = 30 * 24 * 60 * 60
_CACHE_MAX_ENTRIES = 10_000
_MIN_REQUEST_INTERVAL_SECONDS = 1.0

_cache: dict[tuple[float, float, str], tuple[float, Optional[dict[str, str]]]] = {}
_cache_lock = threading.Lock()
_last_request_at = 0.0


def _normalise_result(payload: Any) -> Optional[dict[str, str]]:
    if not isinstance(payload, dict):
        return None

    display_name = payload.get("display_name")
    if not isinstance(display_name, str) or not display_name.strip():
        return None

    address = payload.get("address")
    if not isinstance(address, dict):
        address = {}

    # Prefer a meaningful locality/road label; retain the full display name
    # as a fallback so that a useful approximate name is still available.
    locality = (
        address.get("neighbourhood")
        or address.get("suburb")
        or address.get("city_district")
        or address.get("town")
        or address.get("city")
        or address.get("village")
        or address.get("county")
        or address.get("road")
        or display_name
    )

    return {
        "location_name": str(locality).strip()[:255],
        "location_address": display_name.strip()[:4000],
    }


def reverse_geocode_nominatim(
    latitude: Any,
    longitude: Any,
    *,
    enabled: bool,
    language: str = "en",
) -> Optional[dict[str, str]]:
    """Return approximate place/address fields, or None if lookup is unavailable.

    Geocoding is deliberately non-fatal: callers must still save the punch and
    its original GPS evidence when this function returns None.
    """
    if not enabled or latitude is None or longitude is None:
        return None

    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        return None

    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None

    # Five decimal places are sufficient for an approximate address and help
    # coalesce nearby repeat lookups into the same cache entry.
    cache_key = (round(lat, 5), round(lon, 5), language)
    now = time.monotonic()

    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and now - cached[0] < _CACHE_TTL_SECONDS:
            return dict(cached[1]) if cached[1] else None

    user_agent = os.getenv("DIGICRM_NOMINATIM_USER_AGENT", "DigiCRM-AI/1.0").strip()
    if not user_agent:
        logger.warning("Nominatim lookup skipped: DIGICRM_NOMINATIM_USER_AGENT is empty.")
        return None

    global _last_request_at
    with _cache_lock:
        wait_seconds = _MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        _last_request_at = time.monotonic()

    query = urlencode({
        "format": "jsonv2",
        "lat": f"{lat:.7f}",
        "lon": f"{lon:.7f}",
        "zoom": "18",
        "addressdetails": "1",
        "accept-language": language,
    })
    request = Request(
        f"{_NOMINATIM_URL}?{query}",
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json",
        },
        method="GET",
    )

    result: Optional[dict[str, str]] = None
    try:
        with urlopen(request, timeout=_REQUEST_TIMEOUT_SECONDS) as response:
            if response.status == 200:
                result = _normalise_result(json.loads(response.read().decode("utf-8")))
            else:
                logger.warning("Nominatim returned HTTP %s.", response.status)
    except HTTPError as exc:
        logger.warning("Nominatim returned HTTP %s.", exc.code)
    except (URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        logger.warning("Nominatim reverse-geocoding lookup failed: %s", exc)
    except Exception:
        logger.exception("Unexpected Nominatim reverse-geocoding error.")

    with _cache_lock:
        if len(_cache) >= _CACHE_MAX_ENTRIES:
            # Remove expired entries first; otherwise evict the oldest entry.
            expired_keys = [
                key for key, (cached_at, _) in _cache.items()
                if time.monotonic() - cached_at >= _CACHE_TTL_SECONDS
            ]
            for key in expired_keys:
                _cache.pop(key, None)
            if len(_cache) >= _CACHE_MAX_ENTRIES:
                oldest_key = min(_cache, key=lambda key: _cache[key][0])
                _cache.pop(oldest_key, None)
        _cache[cache_key] = (time.monotonic(), result)

    return dict(result) if result else None
