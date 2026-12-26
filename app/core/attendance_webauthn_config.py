
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values


def _get_env(name: str, default: str = "") -> str:
    # Real environment variables take precedence over .env values.
    value = os.environ.get(name)

    if value is None:
        value = dotenv_values(Path(".env")).get(name)

    return str(value if value is not None else default).strip()


def _parse_origins(value: str) -> tuple[str, ...]:
    origins = tuple(
        origin.strip().rstrip("/")
        for origin in value.split(",")
        if origin.strip()
    )

    if not origins:
        raise RuntimeError(
            "ATTENDANCE_WEBAUTHN_ORIGINS must be configured in .env"
        )

    for origin in origins:
        parsed = urlparse(origin)

        if not parsed.scheme or not parsed.netloc:
            raise RuntimeError(f"Invalid WebAuthn origin: {origin}")

        if parsed.path or parsed.params or parsed.query or parsed.fragment:
            raise RuntimeError(
                f"WebAuthn origin must not contain a path or query: {origin}"
            )

        if parsed.scheme != "https" and parsed.hostname not in (
            "localhost",
            "127.0.0.1",
            "::1",
        ):
            raise RuntimeError(
                "WebAuthn requires HTTPS except for localhost development"
            )

    return origins


@dataclass(frozen=True)
class AttendanceWebAuthnSettings:
    rp_id: str
    rp_name: str
    origins: tuple[str, ...]
    challenge_expiry_seconds: int
    timeout_ms: int
    user_verification: str


def load_attendance_webauthn_settings() -> AttendanceWebAuthnSettings:
    app_env = _get_env("APP_ENV", "development").lower()

    rp_id = _get_env("ATTENDANCE_WEBAUTHN_RP_ID")
    rp_name = _get_env("ATTENDANCE_WEBAUTHN_RP_NAME", "DigiCRM AI")
    origins = _parse_origins(
        _get_env("ATTENDANCE_WEBAUTHN_ORIGINS")
    )

    challenge_expiry = int(
        _get_env("ATTENDANCE_WEBAUTHN_CHALLENGE_EXPIRY_SECONDS", "300")
    )
    timeout_ms = int(
        _get_env("ATTENDANCE_WEBAUTHN_TIMEOUT_MS", "60000")
    )
    user_verification = _get_env(
        "ATTENDANCE_WEBAUTHN_USER_VERIFICATION",
        "required",
    ).lower()

    if not rp_id:
        raise RuntimeError(
            "ATTENDANCE_WEBAUTHN_RP_ID must be configured in .env"
        )

    if not rp_name:
        raise RuntimeError("ATTENDANCE_WEBAUTHN_RP_NAME cannot be empty")

    if challenge_expiry < 60 or challenge_expiry > 600:
        raise RuntimeError(
            "Challenge expiry must be between 60 and 600 seconds"
        )

    if timeout_ms < 15000 or timeout_ms > 120000:
        raise RuntimeError(
            "WebAuthn timeout must be between 15000 and 120000 milliseconds"
        )

    if user_verification not in ("required", "preferred", "discouraged"):
        raise RuntimeError("Invalid WebAuthn user verification policy")

    for origin in origins:
        hostname = urlparse(origin).hostname

        if hostname != rp_id and not (
            hostname and hostname.endswith("." + rp_id)
        ):
            raise RuntimeError(
                f"Origin hostname '{hostname}' does not belong to "
                f"WebAuthn RP ID '{rp_id}'"
            )

    if app_env == "production":
        if any(urlparse(origin).scheme != "https" for origin in origins):
            raise RuntimeError(
                "Production WebAuthn origins must use HTTPS"
            )

    return AttendanceWebAuthnSettings(
        rp_id=rp_id,
        rp_name=rp_name,
        origins=origins,
        challenge_expiry_seconds=challenge_expiry,
        timeout_ms=timeout_ms,
        user_verification=user_verification,
    )


webauthn_settings = load_attendance_webauthn_settings()
