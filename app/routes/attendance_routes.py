
import json
import secrets
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_registration_response,
    verify_authentication_response,
)
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from app.core.constants import (
    ADMIN_ROLE,
    EXECUTIVE_ROLE,
    MANAGER_ROLE,
    SUPER_ADMIN_ROLE,
)
from app.core.deps import get_current_user, require_enabled_module
from app.core.attendance_webauthn_config import webauthn_settings
from app.db.database import get_db
from app.models.attendance_policy import AttendancePolicy
from app.models.attendance_activity_policy import AttendanceActivityPolicy
from app.models.attendance_activity_session import AttendanceActivitySession
from app.services.attendance_summary_service import recalculate_attendance_summary
from app.services.attendance_geocoding_service import reverse_geocode_nominatim
from app.services.attendance_geofence_service import (
    DEFAULT_RADIUS_METRES,
    get_attendance_geofence,
    save_attendance_geofence,
    validate_office_attendance_location,
)
from app.services.attendance_register_service import get_attendance_register
from app.services.attendance_export_service import export_attendance
from app.services.attendance_analytics_service import get_attendance_analytics
from app.services.attendance_shift_assignment_service import list_shift_assignments
from app.services.attendance_activity_policy_service import (
    get_activity_policy,
    save_activity_policy,
)
from app.services.attendance_activity_session_service import (
    change_activity_state,
    get_my_activity_status,
    list_activity_sessions,
)
from app.services.attendance_leave_balance_service import (
    get_employee_leave_balance,
    list_team_leave_balances,
)
from app.services.attendance_holiday_import_service import (
    extract_text_file,
    parse_holiday_text,
)
from app.services.attendance_holiday_service import (
    cancel_holiday,
    create_holiday_calendar,
    list_holidays,
    publish_holidays,
)
from app.services.attendance_leave_service import (
    cancel_leave_request,
    create_leave_request,
    create_leave_type,
    list_leave_requests,
    list_leave_types,
)
from app.services.attendance_leave_review_service import (
    decide_leave_as_admin,
    review_leave_as_manager,
)
from app.services.attendance_correction_service import (
    cancel_correction_request,
    create_correction_request,
    list_correction_requests,
)
from app.services.attendance_correction_review_service import (
    override_correction_as_admin,
    review_correction_as_manager,
)
from app.services.attendance_review_service import (
    list_attendance_reviews,
    decide_attendance_review,
)
from app.models.attendance_review import AttendanceReview
from app.models.attendance_correction import AttendanceCorrection
from app.models.attendance_summary import AttendanceSummary
from app.services.attendance_shift_service import (
    assign_shift,
    create_shift_template,
    list_shift_templates,
)
from app.models.attendance_audit import AttendanceAuditLog
from app.models.attendance_holiday import AttendanceHoliday
from app.models.attendance_punch import AttendancePunchEvent
from app.models.attendance_shift import AttendanceShiftAssignment
from app.models.tenant import Tenant
from app.models.attendance_webauthn import AttendanceWebAuthnCredential
from app.models.attendance_webauthn_challenge import (
    AttendanceWebAuthnChallenge,
)
from app.models.user import User


router = APIRouter(
    prefix="/attendance",
    tags=["Attendance"],
    dependencies=[Depends(require_enabled_module("attendance"))],
)


# ============================================================
# SCHEMAS
# ============================================================

class AttendancePolicyUpdate(BaseModel):
    is_active: bool = True
    webauthn_enabled: bool = True
    biometric_device_enabled: bool = False
    pin_fallback_allowed: bool = True
    require_user_verification: bool = True
    allow_multiple_auth_methods: bool = True
    require_gps_on_checkin: bool = True
    require_gps_on_checkout: bool = True
    gps_accuracy_threshold_m: Decimal = Field(
        default=Decimal("100"),
        gt=0,
    )
    flag_poor_gps_accuracy: bool = True
    reverse_geocoding_enabled: bool = False
    location_retention_days: int = Field(default=365, ge=0)


class AttendancePolicyResponse(AttendancePolicyUpdate):
    id: int
    tenant_id: int
    created_at: datetime
    updated_at: datetime

    class Config:
        orm_mode = True


class WeeklyOffRule(BaseModel):
    day: int = Field(ge=0, le=6, description="Monday=0 through Sunday=6")
    week_numbers: List[int] = Field(min_length=1, max_length=5)

    @field_validator("week_numbers")
    @classmethod
    def validate_week_numbers(cls, value):
        if any(
            not isinstance(item, int)
            or isinstance(item, bool)
            or item < 1
            or item > 5
            for item in value
        ):
            raise ValueError("week_numbers must contain integers from 1 to 5")
        if len(set(value)) != len(value):
            raise ValueError("week_numbers cannot contain duplicates")
        return value


class WeeklyOffRulesUpdate(BaseModel):
    weekly_off_rules: List[WeeklyOffRule] = Field(min_length=1, max_length=7)


class WebAuthnRegistrationVerifyRequest(BaseModel):
    credential: Dict[str, Any]
    credential_name: Optional[str] = Field(
        default=None,
        max_length=150,
    )


class WebAuthnAuthenticationVerifyRequest(BaseModel):
    credential: Dict[str, Any]


class WebAuthnCredentialRevokeRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=500)


class AttendanceGpsPayload(BaseModel):
    latitude: Decimal = Field(ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal = Field(ge=Decimal("-180"), le=Decimal("180"))
    accuracy_m: Decimal = Field(ge=Decimal("0"), le=Decimal("100000"))
    captured_at: datetime


class AttendanceGeofenceUpdate(BaseModel):
    latitude: Decimal = Field(ge=Decimal("-90"), le=Decimal("90"))
    longitude: Decimal = Field(ge=Decimal("-180"), le=Decimal("180"))
    radius_m: int = Field(default=DEFAULT_RADIUS_METRES, ge=25, le=5000)
    location_name: Optional[str] = Field(default=None, max_length=200)
    address: Optional[str] = Field(default=None, max_length=500)
    enabled: bool = True


class AttendancePunchRequest(BaseModel):
    event_type: str = Field(pattern="^(check_in|check_out)$")
    request_id: str = Field(min_length=8, max_length=100)
    credential: Dict[str, Any]
    location: Optional[AttendanceGpsPayload] = None
    device_reference: Optional[str] = Field(default=None, max_length=255)


# ============================================================
# COMMON HELPERS
# ============================================================

def _get_tenant_policy(db: Session, tenant_id: int):
    policy = (
        db.query(AttendancePolicy)
        .filter(AttendancePolicy.tenant_id == tenant_id)
        .first()
    )

    if policy:
        return policy

    policy = AttendancePolicy(tenant_id=tenant_id)

    try:
        db.add(policy)
        db.commit()
        db.refresh(policy)
        return policy

    except IntegrityError:
        db.rollback()

        # Another request may have initialized the policy concurrently.
        policy = (
            db.query(AttendancePolicy)
            .filter(AttendancePolicy.tenant_id == tenant_id)
            .first()
        )

        if policy:
            return policy

        raise HTTPException(
            status_code=500,
            detail="Unable to initialize attendance policy.",
        )

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to initialize attendance policy.",
        )


def _validate_attendance_user(user: User):
    if not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Your account is not associated with a tenant.",
        )


def _validate_webauthn_origin(origin: str) -> str:
    normalized_origin = origin.strip().rstrip("/")

    if normalized_origin not in webauthn_settings.origins:
        raise HTTPException(
            status_code=403,
            detail="This browser origin is not permitted for passkey registration.",
        )

    return normalized_origin


# ============================================================
# ATTENDANCE POLICY
# ============================================================

@router.get(
    "/policy",
    response_model=AttendancePolicyResponse,
)
def get_attendance_policy(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
):
    _validate_attendance_user(user)

    return _get_tenant_policy(db, user.tenant_id)


@router.put(
    "/policy",
    response_model=AttendancePolicyResponse,
)
def update_attendance_policy(
    payload: AttendancePolicyUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
):
    _validate_attendance_user(user)

    if user.role not in (ADMIN_ROLE, SUPER_ADMIN_ROLE):
        raise HTTPException(
            status_code=403,
            detail="Only Admin or Super Admin can update attendance policy.",
        )

    policy = _get_tenant_policy(db, user.tenant_id)

    try:
        for field, value in payload.dict().items():
            setattr(policy, field, value)

        db.commit()
        db.refresh(policy)

        return policy

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to update attendance policy.",
        )


# ============================================================
# TENANT OFFICE GEOFENCE CONFIGURATION
# ============================================================

@router.get("/geofence")
def get_attendance_office_geofence(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Return the current tenant's office attendance geofence configuration."""
    _validate_attendance_user(user)
    return get_attendance_geofence(db, user.tenant_id)


@router.put("/geofence")
def update_attendance_office_geofence(
    payload: AttendanceGeofenceUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Create or update the tenant office geofence; tenant Admin only."""
    _validate_attendance_user(user)
    if user.role != ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Only the tenant Admin can configure the office attendance location.",
        )

    try:
        return save_attendance_geofence(
            db=db,
            tenant_id=user.tenant_id,
            configured_by=user.id,
            latitude=float(payload.latitude),
            longitude=float(payload.longitude),
            radius_m=payload.radius_m,
            location_name=payload.location_name,
            address=payload.address,
            enabled=payload.enabled,
        )
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to save the office attendance geofence.",
        )


# ============================================================
# TENANT WEEKLY-OFF CALENDAR CONFIGURATION
# ============================================================

@router.get("/calendar/weekly-offs")
def get_attendance_weekly_off_rules(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    _validate_attendance_user(user)
    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    settings = tenant.settings if isinstance(tenant.settings, dict) else {}
    calendar_settings = settings.get("attendance_calendar", {})
    if not isinstance(calendar_settings, dict):
        raise HTTPException(status_code=500, detail="Tenant attendance calendar settings are invalid.")

    rules = calendar_settings.get("weekly_off_rules")
    if rules is None:
        legacy_days = calendar_settings.get("weekly_off_days", [6])
        rules = [{"day": day, "week_numbers": [1, 2, 3, 4, 5]} for day in legacy_days]

    return {
        "tenant_id": user.tenant_id,
        "weekly_off_rules": rules,
        "weekday_numbering": "Monday=0, Sunday=6",
        "week_numbering": "1-5 occurrence of weekday within each month",
    }


@router.put("/calendar/weekly-offs")
def update_attendance_weekly_off_rules(
    payload: WeeklyOffRulesUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    _validate_attendance_user(user)
    if user.role not in (ADMIN_ROLE, SUPER_ADMIN_ROLE):
        raise HTTPException(status_code=403, detail="Only tenant Admins can configure weekly offs.")

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    if not tenant:
        raise HTTPException(status_code=404, detail="Tenant not found.")

    normalized = {}
    for rule in payload.weekly_off_rules:
        normalized.setdefault(rule.day, set()).update(rule.week_numbers)
    rules = [
        {"day": day, "week_numbers": sorted(weeks)}
        for day, weeks in sorted(normalized.items())
    ]

    settings = dict(tenant.settings) if isinstance(tenant.settings, dict) else {}
    calendar_settings = settings.get("attendance_calendar", {})
    calendar_settings = dict(calendar_settings) if isinstance(calendar_settings, dict) else {}
    calendar_settings["weekly_off_rules"] = rules
    # Keep the legacy fixed-day key aligned for older consumers; the new rules remain authoritative.
    settings["attendance_calendar"] = calendar_settings
    tenant.settings = settings
    flag_modified(tenant, "settings")

    try:
        db.commit()
        db.refresh(tenant)
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to save tenant weekly-off configuration.")

    return {"message": "Weekly-off rules saved.", "tenant_id": tenant.id, "weekly_off_rules": rules}


# ============================================================
# WEBAUTHN REGISTRATION OPTIONS
# ============================================================

@router.post("/webauthn/register/options")
def create_webauthn_registration_options(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
    origin: str = Header(..., alias="Origin"),
):
    _validate_attendance_user(user)
    normalized_origin = _validate_webauthn_origin(origin)

    policy = _get_tenant_policy(db, user.tenant_id)

    if not policy.is_active:
        raise HTTPException(
            status_code=403,
            detail="Attendance is currently inactive for this tenant.",
        )

    if not policy.webauthn_enabled:
        raise HTTPException(
            status_code=403,
            detail="Passkey authentication is disabled for this tenant.",
        )

    existing_credentials = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
            AttendanceWebAuthnCredential.user_id == user.id,
            AttendanceWebAuthnCredential.is_active.is_(True),
        )
        .all()
    )

    challenge = secrets.token_bytes(32)

    verification_preference = (
        UserVerificationRequirement.REQUIRED
        if policy.require_user_verification
        else UserVerificationRequirement.PREFERRED
    )

    try:
        registration_options = generate_registration_options(
            rp_id=webauthn_settings.rp_id,
            rp_name=webauthn_settings.rp_name,
            user_id=user.id.to_bytes(8, byteorder="big"),
            user_name=user.email,
            user_display_name=user.full_name,
            challenge=challenge,
            timeout=webauthn_settings.timeout_ms,
            authenticator_selection=AuthenticatorSelectionCriteria(
                authenticator_attachment=AuthenticatorAttachment.PLATFORM,
                resident_key=ResidentKeyRequirement.PREFERRED,
                user_verification=verification_preference,
            ),
            exclude_credentials=[
                PublicKeyCredentialDescriptor(
                    id=credential.credential_id
                )
                for credential in existing_credentials
            ],
        )

        options_payload = json.loads(
            options_to_json(registration_options)
        )

        now = datetime.now(timezone.utc)

        # Remove expired challenges for this employee.
        db.query(AttendanceWebAuthnChallenge).filter(
            AttendanceWebAuthnChallenge.tenant_id == user.tenant_id,
            AttendanceWebAuthnChallenge.user_id == user.id,
            AttendanceWebAuthnChallenge.expires_at <= now,
        ).delete(synchronize_session=False)

        challenge_record = AttendanceWebAuthnChallenge(
            tenant_id=user.tenant_id,
            user_id=user.id,
            challenge=challenge,
            purpose="registration",
            expected_origin=normalized_origin,
            expected_rp_id=webauthn_settings.rp_id,
            expires_at=now + timedelta(
                seconds=webauthn_settings.challenge_expiry_seconds
            ),
        )

        db.add(challenge_record)
        db.commit()

        return options_payload

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to generate passkey registration options.",
        )




# ============================================================
# WEBAUTHN AUTHENTICATION OPTIONS
# ============================================================

@router.post("/webauthn/authenticate/options")
def create_webauthn_authentication_options(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
    origin: str = Header(..., alias="Origin"),
):
    """
    Create a short-lived WebAuthn assertion challenge for the
    currently authenticated employee.

    This endpoint only starts authentication. It does not record
    a check-in or check-out.
    """
    _validate_attendance_user(user)
    normalized_origin = _validate_webauthn_origin(origin)

    policy = _get_tenant_policy(db, user.tenant_id)

    if not policy.is_active:
        raise HTTPException(
            status_code=403,
            detail="Attendance is currently inactive for this tenant.",
        )

    if not policy.webauthn_enabled:
        raise HTTPException(
            status_code=403,
            detail="Passkey authentication is disabled for this tenant.",
        )

    active_credentials = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
            AttendanceWebAuthnCredential.user_id == user.id,
            AttendanceWebAuthnCredential.is_active.is_(True),
        )
        .all()
    )

    if not active_credentials:
        raise HTTPException(
            status_code=409,
            detail="No active passkey is registered for this account. Register a device first.",
        )

    challenge = secrets.token_bytes(32)

    verification_preference = (
        UserVerificationRequirement.REQUIRED
        if policy.require_user_verification
        else UserVerificationRequirement.PREFERRED
    )

    try:
        authentication_options = generate_authentication_options(
            rp_id=webauthn_settings.rp_id,
            challenge=challenge,
            timeout=webauthn_settings.timeout_ms,
            user_verification=verification_preference,
            allow_credentials=[
                PublicKeyCredentialDescriptor(
                    id=credential.credential_id
                )
                for credential in active_credentials
            ],
        )

        options_payload = json.loads(
            options_to_json(authentication_options)
        )

        now = datetime.now(timezone.utc)

        # Remove expired challenges for this employee. Do not remove
        # unexpired registration or authentication challenges.
        db.query(AttendanceWebAuthnChallenge).filter(
            AttendanceWebAuthnChallenge.tenant_id == user.tenant_id,
            AttendanceWebAuthnChallenge.user_id == user.id,
            AttendanceWebAuthnChallenge.expires_at <= now,
        ).delete(synchronize_session=False)

        challenge_record = AttendanceWebAuthnChallenge(
            tenant_id=user.tenant_id,
            user_id=user.id,
            challenge=challenge,
            purpose="authentication",
            expected_origin=normalized_origin,
            expected_rp_id=webauthn_settings.rp_id,
            expires_at=now + timedelta(
                seconds=webauthn_settings.challenge_expiry_seconds
            ),
        )

        db.add(challenge_record)
        db.commit()

        return options_payload

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to generate passkey authentication options.",
        )


# ============================================================
# WEBAUTHN REGISTRATION VERIFICATION
# ============================================================

@router.post("/webauthn/register/verify")
def verify_webauthn_registration(
    payload: WebAuthnRegistrationVerifyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
    origin: str = Header(..., alias="Origin"),
):
    _validate_attendance_user(user)
    normalized_origin = _validate_webauthn_origin(origin)

    policy = _get_tenant_policy(db, user.tenant_id)

    if not policy.is_active or not policy.webauthn_enabled:
        raise HTTPException(
            status_code=403,
            detail="Passkey registration is disabled for this tenant.",
        )

    credential = payload.credential
    response_data = credential.get("response")

    if not isinstance(response_data, dict):
        raise HTTPException(
            status_code=400,
            detail="Invalid WebAuthn credential response.",
        )

    client_data_encoded = response_data.get("clientDataJSON")

    if not isinstance(client_data_encoded, str):
        raise HTTPException(
            status_code=400,
            detail="Missing WebAuthn client data.",
        )

    try:
        client_data_bytes = base64url_to_bytes(client_data_encoded)
        client_data = json.loads(
            client_data_bytes.decode("utf-8")
        )

        if client_data.get("type") != "webauthn.create":
            raise ValueError("Unexpected WebAuthn ceremony type.")

        challenge_encoded = client_data.get("challenge")

        if not isinstance(challenge_encoded, str):
            raise ValueError("Missing challenge.")

        challenge_bytes = base64url_to_bytes(challenge_encoded)

    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Invalid WebAuthn client data or challenge.",
        )

    now = datetime.now(timezone.utc)

    challenge_record = (
        db.query(AttendanceWebAuthnChallenge)
        .filter(
            AttendanceWebAuthnChallenge.challenge == challenge_bytes,
            AttendanceWebAuthnChallenge.tenant_id == user.tenant_id,
            AttendanceWebAuthnChallenge.user_id == user.id,
            AttendanceWebAuthnChallenge.purpose == "registration",
        )
        .with_for_update()
        .first()
    )

    if not challenge_record:
        raise HTTPException(
            status_code=400,
            detail="Registration challenge was not found or does not belong to this account.",
        )

    if challenge_record.consumed_at is not None:
        raise HTTPException(
            status_code=400,
            detail="This registration challenge has already been used.",
        )

    if challenge_record.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail="Registration challenge has expired. Start registration again.",
        )

    if challenge_record.expected_origin != normalized_origin:
        raise HTTPException(
            status_code=400,
            detail="Registration origin does not match the original request.",
        )

    if challenge_record.expected_rp_id != webauthn_settings.rp_id:
        raise HTTPException(
            status_code=400,
            detail="Registration relying party configuration has changed.",
        )

    try:
        verification = verify_registration_response(
            credential=credential,
            expected_challenge=challenge_record.challenge,
            expected_origin=challenge_record.expected_origin,
            expected_rp_id=challenge_record.expected_rp_id,
            require_user_verification=policy.require_user_verification,
        )

        if (
            policy.require_user_verification
            and not verification.user_verified
        ):
            raise HTTPException(
                status_code=400,
                detail="The authenticator did not verify the user.",
            )

        transports = response_data.get("transports") or []

        if not isinstance(transports, list):
            transports = []

        transports_json = json.dumps(transports)

        if len(transports_json) > 255:
            raise HTTPException(
                status_code=400,
                detail="Authenticator transport information is too long.",
            )

        device_type = getattr(
            verification.credential_device_type,
            "value",
            str(verification.credential_device_type),
        )

        credential_record = AttendanceWebAuthnCredential(
            tenant_id=user.tenant_id,
            user_id=user.id,
            credential_id=verification.credential_id,
            public_key=verification.credential_public_key,
            sign_count=verification.sign_count,
            credential_name=(
                payload.credential_name.strip()
                if payload.credential_name
                and payload.credential_name.strip()
                else None
            ),
            transports=transports_json,
            aaguid=verification.aaguid,
            backup_eligible=(device_type == "multi_device"),
            backup_state=verification.credential_backed_up,
            is_active=True,
        )

        # Save credential and consume challenge in one transaction.
        challenge_record.consumed_at = now
        db.add(credential_record)
        db.commit()
        db.refresh(credential_record)

        return {
            "message": "Passkey registered successfully.",
            "credential": {
                "id": credential_record.id,
                "credential_name": credential_record.credential_name,
                "registered_at": credential_record.registered_at,
                "backup_eligible": credential_record.backup_eligible,
                "backup_state": credential_record.backup_state,
            },
        }

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="This passkey is already registered.",
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Passkey verification failed. Start a new registration attempt.",
        )


# ============================================================
# LIST REGISTERED PASSKEYS
# ============================================================

@router.get("/webauthn/credentials")
def list_webauthn_credentials(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
):
    _validate_attendance_user(user)

    credentials = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
            AttendanceWebAuthnCredential.user_id == user.id,
        )
        .order_by(
            AttendanceWebAuthnCredential.registered_at.desc()
        )
        .all()
    )

    results = []

    for credential in credentials:
        try:
            transports = (
                json.loads(credential.transports)
                if credential.transports
                else []
            )
        except (ValueError, TypeError):
            transports = []

        results.append({
            "id": credential.id,
            "credential_name": credential.credential_name,
            "transports": transports,
            "is_active": credential.is_active,
            "backup_eligible": credential.backup_eligible,
            "backup_state": credential.backup_state,
            "registered_at": credential.registered_at,
            "last_used_at": credential.last_used_at,
            "revoked_at": credential.revoked_at,
        })

    return {
        "total": len(results),
        "credentials": results,
    }




# ============================================================
# ROLE-SCOPED REGISTERED DEVICE MANAGEMENT
# ============================================================

@router.get("/webauthn/managed-credentials")
def list_managed_webauthn_credentials(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
):
    """
    Return registered passkeys within the caller's permitted scope.

    Executive: own devices only.
    Manager: own devices and direct reports assigned through manager_id.
    Admin: all non-super-admin employees in the tenant.
    Super Admin: excluded from this employee-facing management view.
    """
    _validate_attendance_user(user)

    role = (user.role or "").strip().lower()

    if role == SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Super Admin does not use the tenant employee device-management view.",
        )

    if role == EXECUTIVE_ROLE:
        scoped_users = [user]

    elif role == MANAGER_ROLE:
        scoped_users = (
            db.query(User)
            .filter(
                User.tenant_id == user.tenant_id,
                User.manager_id == user.id,
                User.role != SUPER_ADMIN_ROLE,
            )
            .order_by(User.department.asc(), User.full_name.asc())
            .all()
        )
        # Include the manager's own devices in a separate group.
        scoped_users = [user] + scoped_users

    elif role == ADMIN_ROLE:
        scoped_users = (
            db.query(User)
            .filter(
                User.tenant_id == user.tenant_id,
                User.role != SUPER_ADMIN_ROLE,
            )
            .order_by(User.department.asc(), User.full_name.asc())
            .all()
        )

    else:
        raise HTTPException(
            status_code=403,
            detail="Your role is not permitted to manage registered attendance devices.",
        )

    user_ids = [employee.id for employee in scoped_users]
    if not user_ids:
        return {
            "scope": "own",
            "total_employees": 0,
            "total_devices": 0,
            "groups": [],
        }

    credentials = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
            AttendanceWebAuthnCredential.user_id.in_(user_ids),
        )
        .order_by(AttendanceWebAuthnCredential.registered_at.desc())
        .all()
    )

    credentials_by_user = {}
    for credential in credentials:
        try:
            transports = (
                json.loads(credential.transports)
                if credential.transports
                else []
            )
        except (ValueError, TypeError):
            transports = []

        credentials_by_user.setdefault(credential.user_id, []).append({
            "id": credential.id,
            "credential_name": credential.credential_name or "Unnamed device",
            "transports": transports,
            "is_active": credential.is_active,
            "backup_eligible": credential.backup_eligible,
            "backup_state": credential.backup_state,
            "registered_at": credential.registered_at,
            "last_used_at": credential.last_used_at,
            "revoked_at": credential.revoked_at,
        })

    # Keep the hierarchy explicit in the API response so the UI does not
    # have to infer reporting relationships from a flat device list.
    grouped = {}

    for employee in scoped_users:
        department_name = (employee.department or "Unassigned Department").strip()
        if role == EXECUTIVE_ROLE:
            group_key = "my_devices"
            group_label = "My Devices"
        elif role == MANAGER_ROLE and employee.id == user.id:
            group_key = "my_devices"
            group_label = "My Devices"
        else:
            group_key = f"department:{department_name.lower()}"
            group_label = f"Department: {department_name}"

        group = grouped.setdefault(group_key, {
            "key": group_key,
            "label": group_label,
            "employees": [],
        })

        group["employees"].append({
            "user_id": employee.id,
            "employee_name": employee.full_name,
            "email": employee.email,
            "role": employee.role,
            "department": employee.department,
            "manager_id": employee.manager_id,
            "is_current_user": employee.id == user.id,
            "devices": credentials_by_user.get(employee.id, []),
        })

    total_devices = sum(
        len(employee["devices"])
        for group in grouped.values()
        for employee in group["employees"]
    )

    return {
        "scope": (
            "own" if role == EXECUTIVE_ROLE
            else "assigned_team" if role == MANAGER_ROLE
            else "tenant"
        ),
        "total_employees": len(scoped_users),
        "total_devices": total_devices,
        "groups": list(grouped.values()),
    }


# ============================================================
# REVOKE A REGISTERED PASSKEY
# ============================================================

@router.delete("/webauthn/credentials/{credential_id}")
def revoke_webauthn_credential(
    credential_id: int,
    payload: WebAuthnCredentialRevokeRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
):
    """Soft-revoke a passkey within the caller's authorized employee scope.

    Executive: own credentials only.
    Manager: own credentials and credentials of direct reports.
    Admin: any non-Super-Admin employee credential in the same tenant.
    Super Admin: excluded from this tenant employee-management action.
    Every successful revocation is recorded in attendance_audit_logs.
    """
    _validate_attendance_user(user)
    reason = payload.reason.strip()
    if len(reason) < 5:
        raise HTTPException(
            status_code=422,
            detail="Please provide a reason of at least 5 characters.",
        )

    actor_role = (user.role or "").strip().lower()
    if actor_role == SUPER_ADMIN_ROLE:
        raise HTTPException(
            status_code=403,
            detail="Super Admin cannot use tenant employee device management.",
        )
    if actor_role not in (EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE):
        raise HTTPException(
            status_code=403,
            detail="Your role is not permitted to revoke attendance devices.",
        )

    credential = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.id == credential_id,
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
        )
        .with_for_update()
        .first()
    )
    if not credential:
        raise HTTPException(status_code=404, detail="Passkey not found.")

    target_user = (
        db.query(User)
        .filter(
            User.id == credential.user_id,
            User.tenant_id == user.tenant_id,
        )
        .first()
    )
    if not target_user or (target_user.role or "").strip().lower() == SUPER_ADMIN_ROLE:
        raise HTTPException(status_code=404, detail="Passkey not found.")

    # Authorize against the credential owner's current tenant and reporting
    # relationship, never against an employee ID supplied by the browser.
    if target_user.id == user.id:
        pass
    elif actor_role == MANAGER_ROLE and target_user.manager_id == user.id:
        pass
    elif actor_role == ADMIN_ROLE:
        pass
    else:
        # Return 404 for out-of-scope credentials to avoid leaking their existence.
        raise HTTPException(status_code=404, detail="Passkey not found.")

    if not credential.is_active:
        return {
            "message": "This passkey has already been revoked.",
            "credential_id": credential.id,
            "is_active": False,
        }

    now = datetime.now(timezone.utc)
    old_values = {
        "is_active": True,
        "credential_name": credential.credential_name,
        "credential_owner_user_id": target_user.id,
    }
    new_values = {
        "is_active": False,
        "credential_name": credential.credential_name,
        "credential_owner_user_id": target_user.id,
        "revoked_at": now.isoformat(),
    }

    try:
        credential.is_active = False
        credential.revoked_at = now

        # Use the existing audited table directly; no schema change is needed.
        db.execute(
            text("""
                INSERT INTO attendance_audit_logs (
                    tenant_id, actor_user_id, actor_role, action,
                    entity_type, entity_id, description,
                    old_values, new_values, reason, ip_address,
                    user_agent, created_at
                ) VALUES (
                    :tenant_id, :actor_user_id, :actor_role, :action,
                    :entity_type, :entity_id, :description,
                    CAST(:old_values AS json), CAST(:new_values AS json),
                    :reason, :ip_address, :user_agent, :created_at
                )
            """),
            {
                "tenant_id": user.tenant_id,
                "actor_user_id": user.id,
                "actor_role": actor_role,
                "action": "webauthn_credential_revoked",
                "entity_type": "webauthn_credential",
                "entity_id": str(credential.id),
                "description": (
                    f"{user.full_name or user.email} revoked the passkey "
                    f"'{credential.credential_name or 'Unnamed device'}' "
                    f"belonging to {target_user.full_name or target_user.email}."
                ),
                "old_values": json.dumps(old_values),
                "new_values": json.dumps(new_values),
                "reason": reason,
                "ip_address": request.client.host if request.client else None,
                "user_agent": request.headers.get("user-agent"),
                "created_at": now,
            },
        )
        db.commit()

        return {
            "message": "Passkey revoked successfully.",
            "credential_id": credential.id,
            "credential_owner_user_id": target_user.id,
            "is_active": False,
            "revoked_at": now,
        }

    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to revoke this passkey. No changes were saved.",
        )

# ============================================================
# WEBAUTHN AUTHENTICATION VERIFICATION
# ============================================================

@router.post("/webauthn/authenticate/verify")
def verify_webauthn_authentication(
    payload: WebAuthnAuthenticationVerifyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(
        require_enabled_module("attendance")
    ),
    origin: str = Header(..., alias="Origin"),
):
    """Verify a passkey assertion for the authenticated employee.

    Successful verification updates credential usage metadata only.
    It does not create an attendance punch.
    """
    _validate_attendance_user(user)
    normalized_origin = _validate_webauthn_origin(origin)

    policy = _get_tenant_policy(db, user.tenant_id)
    if not policy.is_active or not policy.webauthn_enabled:
        raise HTTPException(
            status_code=403,
            detail="Passkey authentication is disabled for this tenant.",
        )

    credential_data = payload.credential
    response_data = credential_data.get("response")
    if not isinstance(response_data, dict):
        raise HTTPException(
            status_code=400,
            detail="Invalid WebAuthn authentication response.",
        )

    raw_credential_id = credential_data.get("rawId") or credential_data.get("id")
    client_data_encoded = response_data.get("clientDataJSON")
    if not isinstance(raw_credential_id, str) or not isinstance(client_data_encoded, str):
        raise HTTPException(
            status_code=400,
            detail="Missing WebAuthn credential ID or client data.",
        )

    try:
        credential_id_bytes = base64url_to_bytes(raw_credential_id)
        client_data_bytes = base64url_to_bytes(client_data_encoded)
        client_data = json.loads(client_data_bytes.decode("utf-8"))
        if client_data.get("type") != "webauthn.get":
            raise ValueError("Unexpected WebAuthn ceremony type.")
        challenge_encoded = client_data.get("challenge")
        if not isinstance(challenge_encoded, str):
            raise ValueError("Missing challenge.")
        challenge_bytes = base64url_to_bytes(challenge_encoded)
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Invalid WebAuthn client data, credential ID, or challenge.",
        )

    credential_record = (
        db.query(AttendanceWebAuthnCredential)
        .filter(
            AttendanceWebAuthnCredential.credential_id == credential_id_bytes,
            AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
            AttendanceWebAuthnCredential.user_id == user.id,
            AttendanceWebAuthnCredential.is_active.is_(True),
        )
        .with_for_update()
        .first()
    )
    if not credential_record:
        raise HTTPException(
            status_code=403,
            detail="This passkey is not registered or is no longer active for this account.",
        )

    now = datetime.now(timezone.utc)
    challenge_record = (
        db.query(AttendanceWebAuthnChallenge)
        .filter(
            AttendanceWebAuthnChallenge.challenge == challenge_bytes,
            AttendanceWebAuthnChallenge.tenant_id == user.tenant_id,
            AttendanceWebAuthnChallenge.user_id == user.id,
            AttendanceWebAuthnChallenge.purpose == "authentication",
        )
        .with_for_update()
        .first()
    )
    if not challenge_record:
        raise HTTPException(
            status_code=400,
            detail="Authentication challenge was not found or does not belong to this account.",
        )
    if challenge_record.consumed_at is not None:
        raise HTTPException(
            status_code=400,
            detail="This authentication challenge has already been used.",
        )
    if challenge_record.expires_at <= now:
        raise HTTPException(
            status_code=400,
            detail="Authentication challenge has expired. Start again.",
        )
    if challenge_record.expected_origin != normalized_origin:
        raise HTTPException(
            status_code=400,
            detail="Authentication origin does not match the original request.",
        )
    if challenge_record.expected_rp_id != webauthn_settings.rp_id:
        raise HTTPException(
            status_code=400,
            detail="Authentication relying party configuration has changed.",
        )

    try:
        verification = verify_authentication_response(
            credential=credential_data,
            expected_challenge=challenge_record.challenge,
            expected_origin=challenge_record.expected_origin,
            expected_rp_id=challenge_record.expected_rp_id,
            credential_public_key=credential_record.public_key,
            credential_current_sign_count=credential_record.sign_count,
            require_user_verification=policy.require_user_verification,
        )

        if policy.require_user_verification and not verification.user_verified:
            raise HTTPException(
                status_code=400,
                detail="The authenticator did not verify the user.",
            )

        # Consume the challenge and update the credential atomically.
        challenge_record.consumed_at = now
        credential_record.sign_count = verification.new_sign_count
        credential_record.last_used_at = now
        if hasattr(verification, "credential_backed_up"):
            credential_record.backup_state = verification.credential_backed_up

        db.commit()
        return {
            "authenticated": True,
            "message": "Passkey authentication successful.",
            "credential_id": credential_record.id,
            "verified_at": now,
        }

    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to save passkey authentication result.",
        )
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Passkey authentication failed. Start a new attempt.",
        )



# ============================================================
# AUTHENTICATED ATTENDANCE PUNCHES WITH GPS
# ============================================================

@router.post("/punches")
def create_attendance_punch(
    payload: AttendancePunchRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
    origin: str = Header(..., alias="Origin"),
):
    """Verify a fresh WebAuthn assertion and record one GPS-stamped punch.

    The browser must first request /webauthn/authenticate/options and then
    submit the resulting assertion here. The assertion challenge is consumed
    in the same transaction as the immutable punch event.
    """
    _validate_attendance_user(user)
    normalized_origin = _validate_webauthn_origin(origin)
    policy = _get_tenant_policy(db, user.tenant_id)

    if not policy.is_active:
        raise HTTPException(status_code=403, detail="Attendance is inactive for this tenant.")
    if not policy.webauthn_enabled:
        raise HTTPException(status_code=403, detail="Passkey attendance is disabled for this tenant.")

    now = datetime.now(timezone.utc)
    location = payload.location
    gps_required = (
        policy.require_gps_on_checkin
        if payload.event_type == "check_in"
        else policy.require_gps_on_checkout
    )
    if gps_required and location is None:
        raise HTTPException(status_code=422, detail="Location permission is required for this attendance action.")

    if location is not None:
        captured_at = location.captured_at
        if captured_at.tzinfo is None:
            raise HTTPException(status_code=422, detail="GPS capture timestamp must include a timezone.")
        age_seconds = (now - captured_at.astimezone(timezone.utc)).total_seconds()
        if age_seconds < -300 or age_seconds > 180:
            raise HTTPException(status_code=422, detail="GPS location is too old or its timestamp is invalid. Please capture your location again.")

    credential_data = payload.credential
    response_data = credential_data.get("response")
    raw_credential_id = credential_data.get("rawId") or credential_data.get("id")
    if not isinstance(response_data, dict) or not isinstance(raw_credential_id, str):
        raise HTTPException(status_code=400, detail="Invalid WebAuthn assertion payload.")

    client_data_encoded = response_data.get("clientDataJSON")
    if not isinstance(client_data_encoded, str):
        raise HTTPException(status_code=400, detail="Missing WebAuthn client data.")

    try:
        credential_id_bytes = base64url_to_bytes(raw_credential_id)
        client_data = json.loads(base64url_to_bytes(client_data_encoded).decode("utf-8"))
        if client_data.get("type") != "webauthn.get":
            raise ValueError("Unexpected WebAuthn ceremony type.")
        challenge_encoded = client_data.get("challenge")
        if not isinstance(challenge_encoded, str):
            raise ValueError("Missing challenge.")
        challenge_bytes = base64url_to_bytes(challenge_encoded)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid WebAuthn client data or challenge.")

    try:
        # Lock the credential and challenge to prevent concurrent reuse.
        credential_record = (
            db.query(AttendanceWebAuthnCredential)
            .filter(
                AttendanceWebAuthnCredential.credential_id == credential_id_bytes,
                AttendanceWebAuthnCredential.tenant_id == user.tenant_id,
                AttendanceWebAuthnCredential.user_id == user.id,
                AttendanceWebAuthnCredential.is_active.is_(True),
            )
            .with_for_update()
            .first()
        )
        if not credential_record:
            raise HTTPException(status_code=403, detail="This passkey is not active for this employee.")

        challenge_record = (
            db.query(AttendanceWebAuthnChallenge)
            .filter(
                AttendanceWebAuthnChallenge.challenge == challenge_bytes,
                AttendanceWebAuthnChallenge.tenant_id == user.tenant_id,
                AttendanceWebAuthnChallenge.user_id == user.id,
                AttendanceWebAuthnChallenge.purpose == "authentication",
            )
            .with_for_update()
            .first()
        )
        if not challenge_record:
            raise HTTPException(status_code=400, detail="Authentication challenge not found.")
        if challenge_record.consumed_at is not None:
            raise HTTPException(status_code=409, detail="Authentication challenge has already been used.")
        if challenge_record.expires_at <= now:
            raise HTTPException(status_code=400, detail="Authentication challenge expired. Start again.")
        if challenge_record.expected_origin != normalized_origin:
            raise HTTPException(status_code=400, detail="Authentication origin mismatch.")
        if challenge_record.expected_rp_id != webauthn_settings.rp_id:
            raise HTTPException(status_code=400, detail="Authentication relying-party mismatch.")

        verification = verify_authentication_response(
            credential=credential_data,
            expected_challenge=challenge_record.challenge,
            expected_origin=challenge_record.expected_origin,
            expected_rp_id=challenge_record.expected_rp_id,
            credential_public_key=credential_record.public_key,
            credential_current_sign_count=credential_record.sign_count,
            require_user_verification=policy.require_user_verification,
        )
        if policy.require_user_verification and not verification.user_verified:
            raise HTTPException(status_code=403, detail="Device user verification was not completed.")

        tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
        timezone_name = (tenant.timezone if tenant and tenant.timezone else "UTC")
        try:
            tenant_tz = ZoneInfo(timezone_name)
        except ZoneInfoNotFoundError:
            raise HTTPException(status_code=500, detail="Tenant timezone is invalid. Ask an Admin to correct it.")

        local_now = now.astimezone(tenant_tz)
        business_date = local_now.date()

        # Serialize punch sequencing even when the employee has no prior event.
        # A row lock alone cannot protect the first-ever punch from concurrent requests.
        db.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": (int(user.tenant_id) << 32) | int(user.id)},
        )

        latest_event = (
            db.query(AttendancePunchEvent)
            .filter(
                AttendancePunchEvent.tenant_id == user.tenant_id,
                AttendancePunchEvent.user_id == user.id,
            )
            .order_by(AttendancePunchEvent.server_received_at.desc(), AttendancePunchEvent.id.desc())
            .with_for_update()
            .first()
        )

        if payload.event_type == "check_in":
            if latest_event and latest_event.event_type == "check_in":
                raise HTTPException(status_code=409, detail="You are already checked in. Check out before starting another attendance session.")
        else:
            if not latest_event or latest_event.event_type != "check_in":
                raise HTTPException(status_code=409, detail="There is no open attendance session to check out from.")
            # A checkout belongs to the business date of its open check-in,
            # including overnight shifts.
            business_date = latest_event.business_date

        # Enforce the configured office boundary for both check-in and checkout.
        # The geofence is optional and has no effect until a tenant Admin enables it.
        geofence_result = validate_office_attendance_location(
            db=db,
            tenant_id=user.tenant_id,
            latitude=float(location.latitude) if location is not None else None,
            longitude=float(location.longitude) if location is not None else None,
        )

        assignment = (
            db.query(AttendanceShiftAssignment)
            .filter(
                AttendanceShiftAssignment.tenant_id == user.tenant_id,
                AttendanceShiftAssignment.user_id == user.id,
                AttendanceShiftAssignment.is_active.is_(True),
                AttendanceShiftAssignment.effective_from <= business_date,
                (AttendanceShiftAssignment.effective_to.is_(None) | (AttendanceShiftAssignment.effective_to >= business_date)),
            )
            .order_by(AttendanceShiftAssignment.effective_from.desc(), AttendanceShiftAssignment.id.desc())
            .first()
        )

        integrity_flags = []
        review_status = "not_required"
        review_reason = None
        if location is not None and location.accuracy_m > policy.gps_accuracy_threshold_m:
            integrity_flags.append("gps_accuracy_exceeds_tenant_threshold")
            if policy.flag_poor_gps_accuracy:
                review_status = "pending"
                review_reason = (
                    f"Reported GPS accuracy {location.accuracy_m}m exceeds "
                    f"the tenant threshold of {policy.gps_accuracy_threshold_m}m."
                )
            else:
                raise HTTPException(status_code=422, detail="GPS accuracy is outside the allowed threshold. Please retry from a location with a better GPS fix.")

        punch = AttendancePunchEvent(
            tenant_id=user.tenant_id,
            user_id=user.id,
            shift_assignment_id=assignment.id if assignment else None,
            event_type=payload.event_type,
            business_date=business_date,
            auth_source="webauthn",
            credential_reference=str(credential_record.id),
            device_reference=payload.device_reference,
            user_verified=bool(verification.user_verified),
            latitude=location.latitude if location else None,
            longitude=location.longitude if location else None,
            gps_accuracy_m=location.accuracy_m if location else None,
            location_captured_at=location.captured_at.astimezone(timezone.utc) if location else None,
            client_captured_at=location.captured_at.astimezone(timezone.utc) if location else None,
            server_received_at=now,
            request_id=payload.request_id,
            review_status=review_status,
            review_reason=review_reason,
            integrity_flags=integrity_flags,
            ip_address=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            metadata_json={
                "gps_source": "browser_geolocation" if location else None,
                "office_geofence": geofence_result,
            },
        )
        db.add(punch)
        # Flush the immutable event so its generated ID is available to the
        # summary calculation. All changes remain in this same transaction.
        db.flush()

        summary = recalculate_attendance_summary(
            db,
            tenant_id=user.tenant_id,
            user_id=user.id,
            business_date=business_date,
            now=now,
            flush=True,
        )

        challenge_record.consumed_at = now
        credential_record.sign_count = verification.new_sign_count
        credential_record.last_used_at = now
        if hasattr(verification, "credential_backed_up"):
            credential_record.backup_state = verification.credential_backed_up

        # Keep the employee's explicit work/break session in the same
        # transaction as the verified attendance punch. If the tenant has
        # disabled activity tracking, attendance continues without creating
        # or changing an activity session.
        activity_session = None
        activity_policy = (
            db.query(AttendanceActivityPolicy)
            .filter(AttendanceActivityPolicy.tenant_id == user.tenant_id)
            .first()
        )
        if activity_policy and activity_policy.is_enabled:
            existing_activity_session = (
                db.query(AttendanceActivitySession)
                .filter(
                    AttendanceActivitySession.tenant_id == user.tenant_id,
                    AttendanceActivitySession.user_id == user.id,
                    AttendanceActivitySession.business_date == business_date,
                )
                .with_for_update()
                .first()
            )

            if payload.event_type == "check_in":
                # Start once for the day's activity session. Existing active
                # sessions are left intact; an ended daily session is not
                # silently reset because the model stores one session per day.
                if existing_activity_session is None or existing_activity_session.current_status == "not_started":
                    activity_session = change_activity_state(
                        db,
                        actor=user,
                        action="start",
                        business_date=business_date,
                    )
                elif existing_activity_session.current_status not in {"ended", "not_started"}:
                    activity_session = get_my_activity_status(db, actor=user)
            else:
                # Use the business date of the original check-in (already
                # resolved above), including for overnight attendance.
                if existing_activity_session and existing_activity_session.current_status not in {"not_started", "ended"}:
                    activity_session = change_activity_state(
                        db,
                        actor=user,
                        action="end",
                        business_date=business_date,
                    )
                elif existing_activity_session:
                    activity_session = get_my_activity_status(db, actor=user)

        db.commit()
        db.refresh(punch)

        # Reverse-geocode only after the immutable punch has been committed.
        # A provider/network failure must never undo or delay the saved GPS punch.
        if location is not None and policy.reverse_geocoding_enabled:
            location_details = reverse_geocode_nominatim(
                location.latitude,
                location.longitude,
                enabled=True,
            )
            if location_details:
                try:
                    punch.location_name = location_details.get("location_name")
                    punch.location_address = location_details.get("location_address")
                    db.commit()
                    db.refresh(punch)
                except SQLAlchemyError:
                    # The punch and raw GPS coordinates were already committed.
                    # Keep them even if the optional address update cannot be saved.
                    db.rollback()
                    punch = (
                        db.query(AttendancePunchEvent)
                        .filter(
                            AttendancePunchEvent.id == punch.id,
                            AttendancePunchEvent.tenant_id == user.tenant_id,
                            AttendancePunchEvent.user_id == user.id,
                        )
                        .first()
                    )

        return {
            "message": "Attendance check-in recorded successfully." if payload.event_type == "check_in" else "Attendance check-out recorded successfully.",
            "punch": {
                "id": punch.id,
                "event_type": punch.event_type,
                "business_date": punch.business_date,
                "server_received_at": punch.server_received_at,
                "latitude": float(punch.latitude) if punch.latitude is not None else None,
                "longitude": float(punch.longitude) if punch.longitude is not None else None,
                "gps_accuracy_m": float(punch.gps_accuracy_m) if punch.gps_accuracy_m is not None else None,
                "location_name": punch.location_name,
                "location_address": punch.location_address,
                "review_status": punch.review_status,
                "review_reason": punch.review_reason,
                "auth_source": punch.auth_source,
                "user_verified": punch.user_verified,
                "office_geofence": geofence_result,
            },
            "activity_session": activity_session,
            "summary": {
                "id": summary.id,
                "status": summary.status,
                "worked_minutes": summary.worked_minutes,
                "break_minutes": summary.break_minutes,
                "scheduled_working_minutes": summary.scheduled_working_minutes,
                "late_minutes": summary.late_minutes,
                "overtime_minutes": summary.overtime_minutes,
                "is_late": summary.is_late,
                "missing_check_out": summary.missing_check_out,
                "review_required": summary.review_required,
                "review_reason": summary.review_reason,
                "calculated_at": summary.calculated_at,
            },
        }

    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This attendance request was already processed. Refresh your attendance status.")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Unable to record attendance. No punch was saved.")
    except Exception:
        db.rollback()
        raise HTTPException(status_code=400, detail="Attendance authentication or punch processing failed.")


# ============================================================
# EMPLOYEE ATTENDANCE STATUS AND TODAY'S PUNCH HISTORY
# ============================================================

@router.get("/status")
def get_attendance_status(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Return the authenticated employee's current attendance state and
    punch history for the tenant-local business date.

    This endpoint is read-only. It never creates or modifies punch events.
    """
    _validate_attendance_user(user)

    tenant = db.query(Tenant).filter(Tenant.id == user.tenant_id).first()
    timezone_name = tenant.timezone if tenant and tenant.timezone else "UTC"
    try:
        tenant_tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        raise HTTPException(
            status_code=500,
            detail="Tenant timezone is invalid. Ask an Admin to correct it.",
        )

    now = datetime.now(timezone.utc)
    business_date = now.astimezone(tenant_tz).date()

    punches = (
        db.query(AttendancePunchEvent)
        .filter(
            AttendancePunchEvent.tenant_id == user.tenant_id,
            AttendancePunchEvent.user_id == user.id,
            AttendancePunchEvent.business_date == business_date,
        )
        .order_by(
            AttendancePunchEvent.server_received_at.asc(),
            AttendancePunchEvent.id.asc(),
        )
        .all()
    )

    latest_event = (
        db.query(AttendancePunchEvent)
        .filter(
            AttendancePunchEvent.tenant_id == user.tenant_id,
            AttendancePunchEvent.user_id == user.id,
        )
        .order_by(
            AttendancePunchEvent.server_received_at.desc(),
            AttendancePunchEvent.id.desc(),
        )
        .first()
    )

    is_checked_in = bool(latest_event and latest_event.event_type == "check_in")

    return {
        "business_date": business_date.isoformat(),
        "timezone": timezone_name,
        "attendance_state": "checked_in" if is_checked_in else "checked_out",
        "is_checked_in": is_checked_in,
        "open_check_in_at": (
            latest_event.server_received_at
            if is_checked_in and latest_event
            else None
        ),
        "total_punches": len(punches),
        "punches": [
            {
                "id": punch.id,
                "event_type": punch.event_type,
                "business_date": punch.business_date.isoformat(),
                "server_received_at": punch.server_received_at,
                "client_captured_at": punch.client_captured_at,
                "latitude": float(punch.latitude) if punch.latitude is not None else None,
                "longitude": float(punch.longitude) if punch.longitude is not None else None,
                "gps_accuracy_m": float(punch.gps_accuracy_m) if punch.gps_accuracy_m is not None else None,
                "location_name": punch.location_name,
                "location_address": punch.location_address,
                "review_status": punch.review_status,
                "review_reason": punch.review_reason,
                "auth_source": punch.auth_source,
            }
            for punch in punches
        ],
    }


# ============================================================
# ATTENDANCE REGISTER
# ============================================================

@router.get("/register")
def attendance_register(
    start_date: date,
    end_date: date,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
    status: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Return daily attendance summaries within the caller's role scope."""
    _validate_attendance_user(user)

    return get_attendance_register(
        db,
        user=user,
        start_date=start_date,
        end_date=end_date,
        employee_id=employee_id,
        department=department,
        status=status,
        page=page,
        page_size=page_size,
    )


@router.get("/export")
def export_attendance_register(
    start_date: date,
    end_date: date,
    file_format: str = "csv",
    employee_id: Optional[int] = None,
    employee_ids: Optional[List[int]] = Query(default=None),
    department: Optional[str] = None,
    status: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Download a role-scoped CSV or Excel attendance report."""
    _validate_attendance_user(user)

    content, media_type, filename, _metadata = export_attendance(
        db,
        user=user,
        start_date=start_date,
        end_date=end_date,
        file_format=file_format,
        employee_id=employee_id,
        employee_ids=employee_ids,
        department=department,
        status=status,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ============================================================
# ATTENDANCE ANALYTICS
# ============================================================

@router.get("/analytics")
def attendance_analytics(
    start_date: date,
    end_date: date,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    _module_access: User = Depends(require_enabled_module("attendance")),
):
    """Return role-scoped attendance totals for a selected date range."""
    _validate_attendance_user(user)

    return get_attendance_analytics(
        db,
        user=user,
        start_date=start_date,
        end_date=end_date,
        employee_id=employee_id,
        department=department,
    )

# ============================================================
# SHIFT MANAGEMENT
# ============================================================

class AttendanceShiftTemplateCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    description: Optional[str] = Field(default=None, max_length=500)
    start_time: time
    end_time: time
    crosses_midnight: bool = False
    grace_period_minutes: int = Field(default=0, ge=0)
    minimum_working_minutes: int = Field(default=0, ge=0)
    half_day_working_minutes: int = Field(default=0, ge=0)
    break_rules: list = Field(default_factory=list)


class AttendanceShiftAssignmentCreate(BaseModel):
    employee_id: int = Field(..., gt=0)
    shift_template_id: int = Field(..., gt=0)
    effective_from: date
    effective_to: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)


@router.get("/shifts/templates")
def get_attendance_shift_templates(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "items": list_shift_templates(db, actor=user),
    }


@router.post("/shifts/templates", status_code=201)
def post_attendance_shift_template(
    payload: AttendanceShiftTemplateCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        template = create_shift_template(
            db,
            actor=user,
            name=payload.name,
            description=payload.description,
            start_time=payload.start_time,
            end_time=payload.end_time,
            crosses_midnight=payload.crosses_midnight,
            grace_period_minutes=payload.grace_period_minutes,
            minimum_working_minutes=payload.minimum_working_minutes,
            half_day_working_minutes=payload.half_day_working_minutes,
            break_rules=payload.break_rules,
        )
        db.commit()
        db.refresh(template)
        return {
            "message": "Attendance shift template created successfully.",
            "item": {
                "id": template.id,
                "name": template.name,
                "description": template.description,
                "version": template.version,
                "start_time": template.start_time.isoformat(),
                "end_time": template.end_time.isoformat(),
                "crosses_midnight": template.crosses_midnight,
                "grace_period_minutes": template.grace_period_minutes,
                "minimum_working_minutes": template.minimum_working_minutes,
                "half_day_working_minutes": template.half_day_working_minutes,
                "break_rules": template.break_rules or [],
                "is_active": template.is_active,
            },
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise


@router.post("/shifts/assignments", status_code=201)
def post_attendance_shift_assignment(
    payload: AttendanceShiftAssignmentCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        assignment = assign_shift(
            db,
            actor=user,
            employee_id=payload.employee_id,
            shift_template_id=payload.shift_template_id,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            notes=payload.notes,
        )
        db.commit()
        db.refresh(assignment)
        return {
            "message": "Attendance shift assigned successfully.",
            "item": {
                "id": assignment.id,
                "employee_id": assignment.user_id,
                "shift_template_id": assignment.shift_template_id,
                "effective_from": assignment.effective_from.isoformat(),
                "effective_to": (
                    assignment.effective_to.isoformat()
                    if assignment.effective_to else None
                ),
                "is_active": assignment.is_active,
                "assigned_by": assignment.assigned_by,
                "notes": assignment.notes,
            },
        }
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

@router.get("/shifts/assignments")
def get_attendance_shift_assignments(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    employee_id: Optional[int] = None,
    department: Optional[str] = None,
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "items": list_shift_assignments(
            db,
            actor=user,
            start_date=start_date,
            end_date=end_date,
            employee_id=employee_id,
            department=department,
            include_inactive=include_inactive,
        ),
    }

# ============================================================
# SYSTEM-GENERATED ATTENDANCE REVIEWS
# ============================================================

class AttendanceReviewDecision(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    reason: str = Field(..., min_length=1, max_length=4000)

    @field_validator("reason")
    @classmethod
    def validate_review_reason(cls, value):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A decision reason is required.")
        return cleaned


def _attendance_review_error(exc: Exception):
    if isinstance(exc, PermissionError):
        raise HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ValueError):
        # Invalid decision / already decided / attendance not eligible.
        raise HTTPException(status_code=409, detail=str(exc))
    raise exc


@router.get("/reviews")
def get_system_generated_attendance_reviews(
    status: Optional[str] = Query(default="pending"),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """List system-generated attendance reviews within the caller's role scope."""
    try:
        reviews = list_attendance_reviews(
            db,
            actor=user,
            status=status,
            start_date=start_date,
            end_date=end_date,
            skip=skip,
            limit=limit,
        )
        items = []
        for review in reviews:
            employee = (
                db.query(User)
                .filter(
                    User.id == review.user_id,
                    User.tenant_id == review.tenant_id,
                )
                .first()
            )
            summary = (
                db.query(AttendanceSummary)
                .filter(
                    AttendanceSummary.id == review.attendance_summary_id,
                    AttendanceSummary.tenant_id == review.tenant_id,
                )
                .first()
            )
            items.append(
                {
                    "id": review.id,
                    "attendance_summary_id": review.attendance_summary_id,
                    "tenant_id": review.tenant_id,
                    "employee_id": review.user_id,
                    "employee_name": (
                        employee.full_name or employee.email
                        if employee is not None
                        else None
                    ),
                    "employee_email": employee.email if employee is not None else None,
                    "business_date": (
                        review.business_date.isoformat()
                        if review.business_date
                        else None
                    ),
                    "assigned_manager_id": review.assigned_manager_id,
                    "status": review.status,
                    "review_reason": review.review_reason,
                    "worked_minutes": summary.worked_minutes if summary is not None else None,
                    "late_minutes": summary.late_minutes if summary is not None else None,
                    "first_check_in_at": (
                        summary.first_check_in_at.isoformat()
                        if summary is not None and summary.first_check_in_at
                        else None
                    ),
                    "last_check_out_at": (
                        summary.last_check_out_at.isoformat()
                        if summary is not None and summary.last_check_out_at
                        else None
                    ),
                    "missing_check_out": (
                        bool(summary.missing_check_out)
                        if summary is not None
                        else None
                    ),
                    "reviewed_by_user_id": review.reviewed_by_user_id,
                    "reviewed_by_role": review.reviewed_by_role,
                    "reviewed_at": (
                        review.reviewed_at.isoformat()
                        if review.reviewed_at
                        else None
                    ),
                    "decision_reason": review.decision_reason,
                    "created_at": (
                        review.created_at.isoformat()
                        if review.created_at
                        else None
                    ),
                }
            )
        return {"items": items, "count": len(items)}
    except Exception as exc:
        _attendance_review_error(exc)


@router.post("/reviews/{review_id}/decision")
def post_system_generated_attendance_review_decision(
    review_id: int,
    payload: AttendanceReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Approve/reject one system-generated review as tenant Admin or assigned Manager."""
    try:
        review = decide_attendance_review(
            db,
            actor=user,
            review_id=review_id,
            decision=payload.decision,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(review)
        return {
            "message": f"Attendance review {review.status}.",
            "item": {
                "id": review.id,
                "attendance_summary_id": review.attendance_summary_id,
                "employee_id": review.user_id,
                "business_date": (
                    review.business_date.isoformat()
                    if review.business_date
                    else None
                ),
                "status": review.status,
                "reviewed_by_user_id": review.reviewed_by_user_id,
                "reviewed_by_role": review.reviewed_by_role,
                "reviewed_at": (
                    review.reviewed_at.isoformat()
                    if review.reviewed_at
                    else None
                ),
                "decision_reason": review.decision_reason,
            },
        }
    except Exception as exc:
        db.rollback()
        _attendance_review_error(exc)


@router.get("/audit-history/{entity_type}/{entity_id}")
def get_attendance_review_audit_history(
    entity_type: str,
    entity_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Return the audit timeline for one attendance review or correction.

    Tenant Admins can view any item in their tenant. Managers can view only
    items assigned to them. Executives can view only their own items. Platform
    Super Admin accounts are deliberately excluded from employee attendance.
    """
    role = (user.role or "").strip().lower()
    if role == SUPER_ADMIN_ROLE or not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Platform accounts cannot access employee attendance audit history.",
        )

    normalized_type = (entity_type or "").strip().lower()
    if normalized_type not in {"attendance_review", "attendance_correction"}:
        raise HTTPException(status_code=422, detail="Unsupported attendance audit entity type.")

    if normalized_type == "attendance_correction":
        record = (
            db.query(AttendanceCorrection)
            .filter(
                AttendanceCorrection.id == entity_id,
                AttendanceCorrection.tenant_id == user.tenant_id,
            )
            .first()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Attendance correction not found.")
        if role == EXECUTIVE_ROLE and record.user_id != user.id:
            raise HTTPException(status_code=404, detail="Attendance correction not found.")
        if role == MANAGER_ROLE and record.manager_id != user.id:
            raise HTTPException(status_code=404, detail="Attendance correction not found.")
        if role not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
            raise HTTPException(status_code=403, detail="Your role cannot view attendance audit history.")
    else:
        record = (
            db.query(AttendanceReview)
            .filter(
                AttendanceReview.id == entity_id,
                AttendanceReview.tenant_id == user.tenant_id,
            )
            .first()
        )
        if record is None:
            raise HTTPException(status_code=404, detail="Attendance review not found.")
        if role == EXECUTIVE_ROLE and record.user_id != user.id:
            raise HTTPException(status_code=404, detail="Attendance review not found.")
        if role == MANAGER_ROLE and record.assigned_manager_id != user.id:
            raise HTTPException(status_code=404, detail="Attendance review not found.")
        if role not in {EXECUTIVE_ROLE, MANAGER_ROLE, ADMIN_ROLE}:
            raise HTTPException(status_code=403, detail="Your role cannot view attendance audit history.")

    logs = (
        db.query(AttendanceAuditLog)
        .filter(
            AttendanceAuditLog.tenant_id == user.tenant_id,
            AttendanceAuditLog.entity_type == normalized_type,
            AttendanceAuditLog.entity_id == str(entity_id),
        )
        .order_by(AttendanceAuditLog.created_at.asc(), AttendanceAuditLog.id.asc())
        .limit(200)
        .all()
    )

    actor_ids = {log.actor_user_id for log in logs if log.actor_user_id is not None}
    actors = {}
    if actor_ids:
        actors = {
            actor.id: actor
            for actor in db.query(User).filter(
                User.tenant_id == user.tenant_id,
                User.id.in_(actor_ids),
            ).all()
        }

    return {
        "items": [
            {
                "id": log.id,
                "action": log.action,
                "description": log.description,
                "reason": log.reason,
                "actor_user_id": log.actor_user_id,
                "actor_name": (
                    (actors[log.actor_user_id].full_name or actors[log.actor_user_id].email)
                    if log.actor_user_id in actors else "System"
                ),
                "actor_role": log.actor_role,
                "old_values": log.old_values,
                "new_values": log.new_values,
                "created_at": log.created_at.isoformat() if log.created_at else None,
            }
            for log in logs
        ],
        "count": len(logs),
    }


# ============================================================
# ATTENDANCE CORRECTION REQUESTS
# ============================================================

class AttendanceCorrectionCreate(BaseModel):
    business_date: date
    correction_type: str = Field(..., min_length=1, max_length=30)
    reason: str = Field(..., min_length=1, max_length=4000)
    requested_event_type: Optional[str] = None
    requested_at: Optional[datetime] = None
    existing_punch_event_id: Optional[int] = Field(default=None, gt=0)
    supporting_document_reference: Optional[str] = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A non-empty reason is required.")
        return value


class AttendanceCorrectionDecision(BaseModel):
    decision: str = Field(..., min_length=1, max_length=20)
    reason: str = Field(..., min_length=1, max_length=4000)
    attendance_status: Optional[str] = Field(default=None, max_length=20)

    @field_validator("decision")
    @classmethod
    def validate_decision(cls, value: str) -> str:
        value = value.strip().lower()
        if value not in {"approved", "rejected"}:
            raise ValueError("Decision must be either 'approved' or 'rejected'.")
        return value

    @field_validator("attendance_status")
    @classmethod
    def validate_attendance_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        value = value.strip().lower()
        if value not in {"present", "half_day"}:
            raise ValueError("Attendance status must be either 'present' or 'half_day'.")
        return value

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A non-empty decision reason is required.")
        return value


class AttendanceCorrectionCancel(BaseModel):
    reason: str = Field(..., min_length=1, max_length=4000)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A non-empty cancellation reason is required.")
        return value


@router.post("/corrections", status_code=201)
def post_attendance_correction(
    payload: AttendanceCorrectionCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        correction = create_correction_request(
            db,
            actor=user,
            business_date=payload.business_date,
            correction_type=payload.correction_type,
            reason=payload.reason,
            requested_event_type=payload.requested_event_type,
            requested_at=payload.requested_at,
            existing_punch_event_id=payload.existing_punch_event_id,
            supporting_document_reference=payload.supporting_document_reference,
        )
        db.commit()
        db.refresh(correction)
        return {
            "message": "Attendance correction request submitted.",
            "item": {
                "id": correction.id,
                "business_date": correction.business_date.isoformat(),
                "correction_type": correction.correction_type,
                "requested_event_type": correction.requested_event_type,
                "requested_at": correction.requested_at.isoformat() if correction.requested_at else None,
                "status": correction.status,
                "manager_id": correction.manager_id,
                "created_at": correction.created_at.isoformat() if correction.created_at else None,
            },
        }
    except Exception:
        db.rollback()
        raise


@router.get("/corrections")
def get_attendance_corrections(
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "items": list_correction_requests(
            db,
            actor=user,
            status=status,
            employee_id=employee_id,
            start_date=start_date,
            end_date=end_date,
        ),
    }


@router.post("/corrections/{correction_id}/cancel")
def post_cancel_attendance_correction(
    correction_id: int,
    payload: AttendanceCorrectionCancel,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        correction = cancel_correction_request(
            db,
            actor=user,
            correction_id=correction_id,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(correction)
        return {
            "message": "Attendance correction request cancelled.",
            "id": correction.id,
            "status": correction.status,
        }
    except Exception:
        db.rollback()
        raise


@router.post("/corrections/{correction_id}/manager-review")
def post_manager_attendance_correction_review(
    correction_id: int,
    payload: AttendanceCorrectionDecision,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        correction = review_correction_as_manager(
            db,
            actor=user,
            correction_id=correction_id,
            decision=payload.decision,
            reason=payload.reason,
            attendance_status=payload.attendance_status,
        )
        db.commit()
        db.refresh(correction)
        return {
            "message": "Attendance correction reviewed by Manager.",
            "id": correction.id,
            "status": correction.status,
            "manager_decision": correction.manager_decision,
            "resulting_punch_event_id": correction.resulting_punch_event_id,
        }
    except Exception:
        db.rollback()
        raise


@router.post("/corrections/{correction_id}/admin-override")
def post_admin_attendance_correction_override(
    correction_id: int,
    payload: AttendanceCorrectionDecision,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        correction = override_correction_as_admin(
            db,
            actor=user,
            correction_id=correction_id,
            decision=payload.decision,
            reason=payload.reason,
            attendance_status=payload.attendance_status,
        )
        db.commit()
        db.refresh(correction)
        return {
            "message": "Attendance correction Admin override recorded.",
            "id": correction.id,
            "status": correction.status,
            "admin_override_decision": correction.admin_override_decision,
            "resulting_punch_event_id": correction.resulting_punch_event_id,
        }
    except Exception:
        db.rollback()
        raise

# ============================================================
# ATTENDANCE LEAVE MANAGEMENT
# ============================================================

class AttendanceLeaveTypeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    code: str = Field(..., min_length=1, max_length=30)
    description: Optional[str] = None
    annual_quota: Optional[Decimal] = Field(default=None, ge=0)
    is_paid: bool = True
    requires_approval: bool = True
    requires_document: bool = False
    max_consecutive_days: Optional[int] = Field(default=None, gt=0)
    allow_carry_forward: bool = False


class AttendanceLeaveRequestCreate(BaseModel):
    leave_type_id: int = Field(..., gt=0)
    start_date: date
    end_date: date
    total_days: Decimal = Field(..., gt=0)
    reason: str = Field(..., min_length=1, max_length=4000)
    supporting_document_reference: Optional[str] = Field(default=None, max_length=500)


class AttendanceLeaveDecision(BaseModel):
    decision: str = Field(..., min_length=1, max_length=20)
    reason: str = Field(..., min_length=1, max_length=4000)


class AttendanceLeaveCancel(BaseModel):
    reason: str = Field(..., min_length=1, max_length=4000)


@router.get("/leave/types")
def get_attendance_leave_types(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "items": list_leave_types(
            db,
            actor=user,
            include_inactive=include_inactive,
        ),
    }


@router.post("/leave/types", status_code=201)
def post_attendance_leave_type(
    payload: AttendanceLeaveTypeCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        leave_type = create_leave_type(
            db,
            actor=user,
            name=payload.name,
            code=payload.code,
            description=payload.description,
            annual_quota=payload.annual_quota,
            is_paid=payload.is_paid,
            requires_approval=payload.requires_approval,
            requires_document=payload.requires_document,
            max_consecutive_days=payload.max_consecutive_days,
            allow_carry_forward=payload.allow_carry_forward,
        )
        db.commit()
        db.refresh(leave_type)
        return {
            "message": "Leave type created successfully.",
            "item": {
                "id": leave_type.id,
                "name": leave_type.name,
                "code": leave_type.code,
                "annual_quota": float(leave_type.annual_quota) if leave_type.annual_quota is not None else None,
                "is_paid": leave_type.is_paid,
                "requires_approval": leave_type.requires_approval,
                "requires_document": leave_type.requires_document,
                "max_consecutive_days": leave_type.max_consecutive_days,
                "allow_carry_forward": leave_type.allow_carry_forward,
                "is_active": leave_type.is_active,
            },
        }
    except Exception:
        db.rollback()
        raise


@router.post("/leave/requests", status_code=201)
def post_attendance_leave_request(
    payload: AttendanceLeaveRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        leave_request = create_leave_request(
            db,
            actor=user,
            leave_type_id=payload.leave_type_id,
            start_date=payload.start_date,
            end_date=payload.end_date,
            total_days=payload.total_days,
            reason=payload.reason,
            supporting_document_reference=payload.supporting_document_reference,
        )
        db.commit()
        db.refresh(leave_request)
        return {
            "message": "Leave request submitted successfully.",
            "item": {
                "id": leave_request.id,
                "leave_type_id": leave_request.leave_type_id,
                "start_date": leave_request.start_date.isoformat(),
                "end_date": leave_request.end_date.isoformat(),
                "total_days": float(leave_request.total_days),
                "status": leave_request.status,
                "manager_id": leave_request.manager_id,
                "created_at": leave_request.created_at.isoformat() if leave_request.created_at else None,
            },
        }
    except Exception:
        db.rollback()
        raise


@router.get("/leave/requests")
def get_attendance_leave_requests(
    status: Optional[str] = None,
    employee_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "items": list_leave_requests(
            db,
            actor=user,
            status=status,
            employee_id=employee_id,
            start_date=start_date,
            end_date=end_date,
        ),
    }


@router.post("/leave/requests/{leave_request_id}/cancel")
def post_cancel_attendance_leave_request(
    leave_request_id: int,
    payload: AttendanceLeaveCancel,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        leave_request = cancel_leave_request(
            db,
            actor=user,
            leave_request_id=leave_request_id,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(leave_request)
        return {
            "message": "Leave request cancelled.",
            "id": leave_request.id,
            "status": leave_request.status,
        }
    except Exception:
        db.rollback()
        raise


@router.post("/leave/requests/{leave_request_id}/manager-review")
def post_manager_attendance_leave_review(
    leave_request_id: int,
    payload: AttendanceLeaveDecision,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        leave_request = review_leave_as_manager(
            db,
            actor=user,
            leave_request_id=leave_request_id,
            decision=payload.decision,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(leave_request)
        return {
            "message": "Leave request reviewed by Manager.",
            "id": leave_request.id,
            "status": leave_request.status,
            "manager_decision": leave_request.manager_decision,
        }
    except Exception:
        db.rollback()
        raise


@router.post("/leave/requests/{leave_request_id}/admin-decision")
def post_admin_attendance_leave_decision(
    leave_request_id: int,
    payload: AttendanceLeaveDecision,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        leave_request = decide_leave_as_admin(
            db,
            actor=user,
            leave_request_id=leave_request_id,
            decision=payload.decision,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(leave_request)
        return {
            "message": "Admin leave decision recorded.",
            "id": leave_request.id,
            "status": leave_request.status,
            "admin_decision": leave_request.admin_decision,
        }
    except Exception:
        db.rollback()
        raise

# ============================================================
# ATTENDANCE HOLIDAY CALENDAR
# ============================================================

class AttendanceHolidayItem(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    description: Optional[str] = None
    holiday_date: date
    scope: str = Field(default="tenant", pattern="^(tenant|branch)$")
    branch_reference: Optional[str] = Field(default=None, max_length=100)
    is_optional: bool = False


class AttendanceHolidayBatchCreate(BaseModel):
    holidays: list[AttendanceHolidayItem] = Field(..., min_length=1, max_length=500)
    source: str = Field(default="manual", pattern="^(manual|import)$")
    import_batch_reference: Optional[str] = Field(default=None, max_length=100)


class AttendanceHolidayImportPreview(BaseModel):
    text: str = Field(..., min_length=1, max_length=250000)
    year: int = Field(..., ge=1900, le=2200)


class AttendanceHolidayImportCommit(BaseModel):
    year: int = Field(..., ge=1900, le=2200)
    holidays: list[AttendanceHolidayItem] = Field(..., min_length=1, max_length=500)
    publish_immediately: bool = False
    replace_existing_year: bool = False


class AttendanceHolidayPublish(BaseModel):
    holiday_ids: list[int] = Field(..., min_length=1, max_length=500)


class AttendanceHolidayCancel(BaseModel):
    reason: str = Field(..., min_length=1, max_length=4000)


def _require_holiday_import_admin(user: User) -> None:
    if user.role != ADMIN_ROLE or not user.tenant_id:
        raise HTTPException(
            status_code=403,
            detail="Only a tenant Admin can preview or import the annual holiday calendar.",
        )


@router.post("/holidays/import/preview")
def preview_attendance_holiday_text_import(
    payload: AttendanceHolidayImportPreview,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_holiday_import_admin(user)
    result = parse_holiday_text(payload.text, expected_year=payload.year)
    existing = list_holidays(
        db,
        actor=user,
        year=payload.year,
        holiday_status=None,
        scope="tenant",
    )
    existing_dates = {item["holiday_date"] for item in existing}
    conflicts = [
        {
            "name": item["name"],
            "holiday_date": item["holiday_date"],
            "existing_holidays": [
                row["name"] for row in existing
                if row["holiday_date"] == item["holiday_date"]
            ],
        }
        for item in result["holidays"]
        if item["holiday_date"] in existing_dates
    ]
    return {
        "year": payload.year,
        "source": "pasted_text",
        **result,
        "existing_conflict_count": len(conflicts),
        "existing_conflicts": conflicts,
        "message": (
            "Review parsing errors and existing-calendar conflicts. "
            "No database records have been created."
        ),
    }


@router.post("/holidays/import/file/preview")
async def preview_attendance_holiday_file_import(
    year: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    _require_holiday_import_admin(user)
    if not 1900 <= year <= 2200:
        raise HTTPException(status_code=422, detail="Year must be between 1900 and 2200.")

    content = await file.read(5 * 1024 * 1024 + 1)
    try:
        extracted_text = extract_text_file(file.filename or "", content)
        result = parse_holiday_text(extracted_text, expected_year=year)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    existing = list_holidays(
        db,
        actor=user,
        year=year,
        holiday_status=None,
        scope="tenant",
    )
    existing_dates = {item["holiday_date"] for item in existing}
    conflicts = [
        {
            "name": item["name"],
            "holiday_date": item["holiday_date"],
            "existing_holidays": [
                row["name"] for row in existing
                if row["holiday_date"] == item["holiday_date"]
            ],
        }
        for item in result["holidays"]
        if item["holiday_date"] in existing_dates
    ]
    return {
        "year": year,
        "filename": file.filename,
        "source": "uploaded_file",
        **result,
        "existing_conflict_count": len(conflicts),
        "existing_conflicts": conflicts,
        "message": (
            "Review parsing errors and existing-calendar conflicts. "
            "No database records have been created."
        ),
    }


@router.post("/holidays/import/commit", status_code=201)
def commit_attendance_holiday_import(
    payload: AttendanceHolidayImportCommit,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """Create reviewed annual-import entries as drafts; publishing stays separate."""
    _require_holiday_import_admin(user)

    if not payload.holidays:
        raise HTTPException(status_code=422, detail="At least one holiday is required.")

    seen_dates = set()
    holiday_items = []
    for item in payload.holidays:
        if item.holiday_date.year != payload.year:
            raise HTTPException(
                status_code=422,
                detail=f"Holiday '{item.name}' is outside the selected year {payload.year}.",
            )
        # Annual import currently creates tenant-wide holidays. Branch-specific
        # holidays remain available through the existing manual bulk endpoint.
        if item.scope != "tenant" or item.branch_reference is not None:
            raise HTTPException(
                status_code=422,
                detail="Annual file/text imports currently support tenant-wide holidays only.",
            )
        date_key = item.holiday_date.isoformat()
        if date_key in seen_dates:
            raise HTTPException(
                status_code=422,
                detail=f"The import contains more than one holiday for {date_key}.",
            )
        seen_dates.add(date_key)
        holiday_items.append(item.model_dump())

    batch_reference = f"annual-{payload.year}-{secrets.token_hex(8)}"
    try:
        created = []
        replaced_count = 0

        if payload.replace_existing_year:
            existing_rows = (
                db.query(AttendanceHoliday)
                .filter(
                    AttendanceHoliday.tenant_id == user.tenant_id,
                    AttendanceHoliday.holiday_date >= date(payload.year, 1, 1),
                    AttendanceHoliday.holiday_date <= date(payload.year, 12, 31),
                    AttendanceHoliday.scope == "tenant",
                )
                .order_by(AttendanceHoliday.id.asc())
                .all()
            )
            existing_by_date = {
                row.holiday_date.isoformat(): row for row in existing_rows
            }
            incoming_by_date = {
                item["holiday_date"].isoformat() if isinstance(item["holiday_date"], date)
                else item["holiday_date"]: item
                for item in holiday_items
            }

            # Reuse matching rows to respect the database's unique
            # tenant/date index, which also applies to cancelled records.
            for date_key, incoming in incoming_by_date.items():
                existing_row = existing_by_date.get(date_key)
                if existing_row is None:
                    continue

                old_values = {
                    "name": existing_row.name,
                    "status": existing_row.status,
                    "is_optional": existing_row.is_optional,
                }
                existing_row.name = incoming["name"]
                existing_row.description = incoming.get("description")
                existing_row.is_optional = bool(incoming.get("is_optional", False))
                existing_row.status = "draft"
                existing_row.source = "import"
                existing_row.import_batch_reference = batch_reference
                existing_row.published_by = None
                existing_row.published_at = None
                existing_row.cancelled_by = None
                existing_row.cancelled_at = None
                existing_row.cancellation_reason = None
                db.add(
                    AttendanceAuditLog(
                        tenant_id=user.tenant_id,
                        actor_user_id=user.id,
                        actor_role=user.role,
                        action="holiday_replaced_by_import",
                        entity_type="attendance_holiday",
                        entity_id=str(existing_row.id),
                        description=(
                            f"Updated holiday '{existing_row.name}' from annual "
                            f"calendar import for {payload.year}."
                        ),
                        old_values=old_values,
                        new_values={
                            "name": existing_row.name,
                            "holiday_date": date_key,
                            "status": "draft",
                            "import_batch_reference": batch_reference,
                        },
                    )
                )
                created.append(existing_row)
                replaced_count += 1

            # Holidays removed from the new list are retained as cancelled
            # historical records rather than deleted.
            incoming_dates = set(incoming_by_date)
            for existing_row in existing_rows:
                if existing_row.holiday_date.isoformat() not in incoming_dates:
                    if existing_row.status != "cancelled":
                        cancel_holiday(
                            db,
                            actor=user,
                            holiday_id=existing_row.id,
                            reason=(
                                f"Removed from annual holiday calendar import "
                                f"{batch_reference} for {payload.year}."
                            ),
                        )
                        replaced_count += 1

            new_items = [
                item for item in holiday_items
                if (
                    item["holiday_date"].isoformat()
                    if isinstance(item["holiday_date"], date)
                    else item["holiday_date"]
                ) not in existing_by_date
            ]
        else:
            new_items = holiday_items

        if new_items:
            created.extend(
                create_holiday_calendar(
                    db,
                    actor=user,
                    holidays=new_items,
                    source="import",
                    import_batch_reference=batch_reference,
                )
            )

        if payload.publish_immediately:
            published = publish_holidays(
                db,
                actor=user,
                holiday_ids=[item.id for item in created],
            )
            final_status = "published"
            message = "Annual holiday calendar imported and published successfully."
        else:
            published = []
            final_status = "draft"
            message = (
                "Annual holiday import created as drafts. Review the entries and "
                "publish them to activate the calendar."
            )

        db.commit()
        for item in created:
            db.refresh(item)
        return {
            "message": message,
            "year": payload.year,
            "batch_reference": batch_reference,
            "count": len(created),
            "status": final_status,
            "published_count": len(published),
            "replaced_existing_count": replaced_count,
            "items": [
                {
                    "id": item.id,
                    "name": item.name,
                    "holiday_date": item.holiday_date.isoformat(),
                    "scope": item.scope,
                    "branch_reference": item.branch_reference,
                    "is_optional": item.is_optional,
                    "status": item.status,
                }
                for item in created
            ],
        }
    except Exception:
        db.rollback()
        raise


@router.get("/holidays")
def get_attendance_holidays(
    year: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    holiday_status: Optional[str] = "published",
    scope: Optional[str] = None,
    branch_reference: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if year is not None and not 1900 <= year <= 2200:
        raise HTTPException(status_code=422, detail="Year must be between 1900 and 2200.")
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date cannot be after end_date.")
    if holiday_status not in (None, "draft", "published", "cancelled"):
        raise HTTPException(status_code=422, detail="Invalid holiday status.")
    if scope not in (None, "tenant", "branch"):
        raise HTTPException(status_code=422, detail="Invalid holiday scope.")
    return {
        "items": list_holidays(
            db,
            actor=user,
            year=year,
            start_date=start_date,
            end_date=end_date,
            holiday_status=holiday_status,
            scope=scope,
            branch_reference=branch_reference,
        ),
    }


@router.post("/holidays/bulk", status_code=201)
def post_attendance_holiday_batch(
    payload: AttendanceHolidayBatchCreate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        created = create_holiday_calendar(
            db,
            actor=user,
            holidays=[item.model_dump() for item in payload.holidays],
            source=payload.source,
            import_batch_reference=payload.import_batch_reference,
        )
        db.commit()
        for item in created:
            db.refresh(item)
        return {
            "message": "Holiday calendar entries created as drafts. Publish them to activate the calendar.",
            "count": len(created),
            "items": [
                {
                    "id": item.id,
                    "name": item.name,
                    "holiday_date": item.holiday_date.isoformat(),
                    "scope": item.scope,
                    "branch_reference": item.branch_reference,
                    "status": item.status,
                }
                for item in created
            ],
        }
    except Exception:
        db.rollback()
        raise


@router.post("/holidays/publish")
def post_publish_attendance_holidays(
    payload: AttendanceHolidayPublish,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        published = publish_holidays(
            db,
            actor=user,
            holiday_ids=payload.holiday_ids,
        )
        db.commit()
        for item in published:
            db.refresh(item)
        return {
            "message": "Holiday calendar entries published successfully.",
            "count": len(published),
            "items": [
                {
                    "id": item.id,
                    "name": item.name,
                    "holiday_date": item.holiday_date.isoformat(),
                    "status": item.status,
                    "published_at": item.published_at.isoformat() if item.published_at else None,
                }
                for item in published
            ],
        }
    except Exception:
        db.rollback()
        raise


@router.post("/holidays/{holiday_id}/cancel")
def post_cancel_attendance_holiday(
    holiday_id: int,
    payload: AttendanceHolidayCancel,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        holiday = cancel_holiday(
            db,
            actor=user,
            holiday_id=holiday_id,
            reason=payload.reason,
        )
        db.commit()
        db.refresh(holiday)
        return {
            "message": "Holiday cancelled successfully.",
            "id": holiday.id,
            "name": holiday.name,
            "holiday_date": holiday.holiday_date.isoformat(),
            "status": holiday.status,
        }
    except Exception:
        db.rollback()
        raise

# ============================================================
# ATTENDANCE LEAVE BALANCES
# ============================================================

@router.get("/leave/balances/me")
def get_my_attendance_leave_balance(
    year: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_employee_leave_balance(
        db,
        actor=user,
        year=year,
    )


@router.get("/leave/balances/team")
def get_team_attendance_leave_balances(
    year: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "year": year,
        "items": list_team_leave_balances(
            db,
            actor=user,
            year=year,
        ),
    }


@router.get("/leave/balances/{employee_id}")
def get_employee_attendance_leave_balance(
    employee_id: int,
    year: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_employee_leave_balance(
        db,
        actor=user,
        year=year,
        employee_id=employee_id,
    )

# ============================================================
# ATTENDANCE CRM ACTIVITY TRACKING
# ============================================================

class AttendanceActivityPolicyUpdate(BaseModel):
    is_enabled: bool = False
    work_start_time: time = time(9, 0)
    work_end_time: time = time(18, 0)
    lunch_duration_minutes: int = Field(default=45, ge=0, le=480)
    tea_break_duration_minutes: int = Field(default=15, ge=0, le=480)
    number_of_tea_breaks: int = Field(default=2, ge=0, le=4)
    inactivity_threshold_minutes: int = Field(default=15, ge=1, le=720)
    tracking_interval_seconds: int = Field(default=60, ge=15, le=3600)
    tracking_scope: str = Field(default="all", pattern="^(all|department|selected)$")
    tracking_scope_config: Dict[str, Any] = Field(default_factory=dict)
    allowed_timing_rules: Dict[str, Any] = Field(default_factory=dict)
    break_rules: list[Dict[str, Any]] = Field(default_factory=list)
    manager_visibility_enabled: bool = True
    executive_can_manage_breaks: bool = True


class AttendanceActivityStateChange(BaseModel):
    action: str = Field(..., min_length=1, max_length=30)
    break_type: Optional[str] = Field(default=None, max_length=30)
    reason: Optional[str] = Field(default=None, max_length=1000)


@router.get("/activity/policy")
def get_attendance_activity_policy(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_activity_policy(db, actor=user)


@router.put("/activity/policy")
def put_attendance_activity_policy(
    payload: AttendanceActivityPolicyUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        policy = save_activity_policy(
            db,
            actor=user,
            values=payload.model_dump(exclude_unset=True),
        )
        db.commit()
        db.refresh(policy)
        return {
            "message": "Attendance activity policy saved.",
            "policy": get_activity_policy(db, actor=user).get("policy"),
        }
    except Exception:
        db.rollback()
        raise


@router.get("/activity/monitor-access")
def get_attendance_activity_monitor_access(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """
    Return whether the authenticated user may see the tenant Activity Monitor.

    The Activity & Break policy is the single tenant-scoped feature switch.
    Tenant Admins and Managers may view the monitor while it is enabled.
    Manager access does not depend on manager_visibility_enabled.
    """
    _validate_attendance_user(user)

    role = (user.role or "").strip().lower()
    allowed_roles = {
        str(ADMIN_ROLE).strip().lower(),
        str(MANAGER_ROLE).strip().lower(),
    }
    role_allowed = role in allowed_roles

    activity_policy = (
        db.query(AttendanceActivityPolicy)
        .filter(AttendanceActivityPolicy.tenant_id == user.tenant_id)
        .first()
    )
    feature_enabled = bool(
        activity_policy and activity_policy.is_enabled
    )

    return {
        "tenant_id": user.tenant_id,
        "role": role,
        "activity_enabled": feature_enabled,
        "can_view_monitor": bool(feature_enabled and role_allowed),
        "reason": (
            "enabled"
            if feature_enabled and role_allowed
            else "activity_disabled"
            if not feature_enabled
            else "role_not_permitted"
        ),
    }


@router.get("/activity/status")
def get_my_attendance_activity_status(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return get_my_activity_status(db, actor=user)


@router.post("/activity/state")
def post_attendance_activity_state(
    payload: AttendanceActivityStateChange,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        result = change_activity_state(
            db,
            actor=user,
            action=payload.action,
            break_type=payload.break_type,
            reason=payload.reason,
        )
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


@router.get("/activity/sessions")
def get_attendance_activity_sessions(
    business_date: date,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return {
        "business_date": business_date.isoformat(),
        "items": list_activity_sessions(
            db,
            actor=user,
            business_date=business_date,
        ),
    }

