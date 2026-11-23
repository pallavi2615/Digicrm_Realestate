import ipaddress
from urllib.parse import urlparse

from app.core.config import settings


def _is_private_host(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def get_public_app_url() -> str:
    """Base URL of the frontend that external people (clients) can open."""
    explicit = (getattr(settings, "PUBLIC_APP_URL", "") or "").strip().rstrip("/")
    if explicit:
        return explicit

    # Fallback: pick from the FRONTEND_URL origin list
    raw = settings.FRONTEND_URL
    origins = raw if isinstance(raw, (list, tuple)) else str(raw).split(",")
    origins = [o.strip().rstrip("/") for o in origins if o and o.strip()]

    for o in origins:
        p = urlparse(o)
        host = p.hostname or ""
        if p.scheme == "https" and not _is_private_host(host) and not host.startswith("api."):
            return o
    return origins[0] if origins else ""