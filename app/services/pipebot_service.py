
import json
import re
from typing import Any, Optional

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.communication_activity_service import (
    create_communication_activity,
    update_communication_activity,
    mark_communication_activity_failed,
)


class PipebotError(Exception):
    """Raised when a Pipebot API request fails."""

    def __init__(self, message: str, *, outcome_unknown: bool = False):
        super().__init__(message)
        self.outcome_unknown = outcome_unknown


class PipebotClient:
    def __init__(self):
        self.base_url = settings.PIPEBOT_BASE_URL.rstrip("/")
        self.api_key = settings.PIPEBOT_API_KEY

        if not self.base_url:
            raise PipebotError("Pipebot base URL is not configured.")

        if not self.api_key or not self.api_key.strip():
            raise PipebotError("Pipebot API key is not configured.")

        self.timeout = httpx.Timeout(30.0, connect=10.0)

    def _get_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self.api_key.strip()}",
            "Accept": "application/json",
        }

    @staticmethod
    def _validate_phone_number(phone_number: str) -> str:
        if not isinstance(phone_number, str):
            raise ValueError("Phone number must be a string.")

        normalized = re.sub(r"[\s()-]", "", phone_number)

        if not re.fullmatch(r"\+?\d{7,15}", normalized):
            raise ValueError(
                "Phone number must contain 7 to 15 digits, "
                "optionally beginning with +."
            )

        return normalized

    @staticmethod
    def _parse_response(response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            data = {"raw_response": response.text[:2000]}

        if not isinstance(data, dict):
            data = {"response": data}

        if response.is_error:
            message = (
                data.get("message")
                or data.get("error")
                or f"Pipebot returned HTTP {response.status_code}."
            )
            raise PipebotError(str(message))

        return {
            "request_accepted": True,
            "delivered": False,
            "http_status": response.status_code,
            "provider_response": data,
        }

    async def send_text_message(
        self,
        phone_number: str,
        message_body: str,
    ) -> dict[str, Any]:
        """Send a normal WhatsApp text message."""

        phone = self._validate_phone_number(phone_number)

        if not isinstance(message_body, str) or not message_body.strip():
            raise ValueError("Message body cannot be empty.")

        url = f"{self.base_url}/messages/send"

        payload = {
            "phone_number": phone,
            "message_body": message_body.strip(),
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url,
                    json=payload,
                    headers=self._get_headers(),
                )

            return self._parse_response(response)

        except httpx.TimeoutException as exc:
            raise PipebotError(
                "Pipebot text message request timed out. "
                "The final provider status is unknown; verify before retrying.",
                outcome_unknown=True,
            ) from exc

        except httpx.RequestError as exc:
            raise PipebotError(
                f"Could not connect to Pipebot: {str(exc)}",
                outcome_unknown=True,
            ) from exc

    async def send_template_message(
        self,
        phone_number: str,
        template_name: str,
        template_language: str,
        contact: dict[str, Any],
        fields: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        """Send a WhatsApp template message using multipart form-data."""

        phone = self._validate_phone_number(phone_number)

        if not isinstance(template_name, str) or not template_name.strip():
            raise ValueError("Template name cannot be empty.")

        if (
            not isinstance(template_language, str)
            or not template_language.strip()
        ):
            raise ValueError("Template language cannot be empty.")

        if not isinstance(contact, dict):
            raise ValueError("Contact must be provided as a dictionary.")

        if fields is None:
            fields = {}

        if not isinstance(fields, dict):
            raise ValueError("Template fields must be a dictionary.")

        multipart_data = {
            "contact": json.dumps(contact, ensure_ascii=False),
            "phone_number": phone,
            "template_language": template_language.strip(),
            "template_name": template_name.strip(),
        }

        for field_name, field_value in fields.items():
            if not isinstance(field_name, str) or not re.fullmatch(
                r"field_\d+", field_name
            ):
                raise ValueError(
                    f"Invalid template field name: {field_name}. "
                    "Expected format: field_1, field_2, etc."
                )

            if not isinstance(field_value, str):
                raise ValueError(
                    f"Template value for {field_name} must be a string."
                )

            multipart_data[field_name] = field_value

        url = f"{self.base_url}/messages/template"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    url,
                    data=multipart_data,
                    headers=self._get_headers(),
                )

            return self._parse_response(response)

        except httpx.TimeoutException as exc:
            raise PipebotError(
                "Pipebot template message request timed out. "
                "The final provider status is unknown; verify before retrying.",
                outcome_unknown=True,
            ) from exc

        except httpx.RequestError as exc:
            raise PipebotError(
                f"Could not connect to Pipebot: {str(exc)}",
                outcome_unknown=True,
            ) from exc


# ---------------------------------------------------------
# PROVIDER RESPONSE HELPERS
# ---------------------------------------------------------

def _extract_provider_message_id(response: dict[str, Any]) -> Optional[str]:
    """
    Extract a message ID when Pipebot includes one in its response.

    Only explicit message-ID keys are accepted. Generic IDs are not
    treated as WhatsApp message IDs because they may identify a
    request, contact, or another provider resource.
    """
    accepted_keys = {
        "message_id",
        "whatsapp_message_id",
        "wamid",
    }

    def search(value: Any) -> Optional[str]:
        if isinstance(value, dict):
            for key, item in value.items():
                if str(key).lower() in accepted_keys and item:
                    return str(item).strip()

            for item in value.values():
                found = search(item)
                if found:
                    return found

        elif isinstance(value, list):
            for item in value:
                found = search(item)
                if found:
                    return found

        return None

    provider_response = response.get("provider_response")
    if not isinstance(provider_response, dict):
        return None

    return search(provider_response)


def _provider_metadata(response: dict[str, Any]) -> dict[str, Any]:
    """Build metadata without assuming Pipebot response field names."""
    return {
        "http_status": response.get("http_status"),
        "provider_response": response.get("provider_response"),
        "delivery_confirmed": False,
    }


def _record_unknown_outcome(
    db: Session,
    tenant_id: int,
    activity_id: int,
    error_message: str,
) -> None:
    """
    Preserve an uncertain request as submitted instead of marking it failed.
    A timeout does not prove that Pipebot did not process the message.
    """
    update_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity_id,
        status="submitted",
        provider_status="outcome_unknown",
        error_message=error_message,
    )


def _update_submitted_activity(
    db: Session,
    tenant_id: int,
    activity_id: int,
    response: dict[str, Any],
) -> Any:
    """
    Record provider acceptance and save its message ID when supplied.

    A successful HTTP response is not treated as delivery confirmation.
    """
    provider_message_id = _extract_provider_message_id(response)

    updated_activity = update_communication_activity(
        db=db,
        tenant_id=tenant_id,
        activity_id=activity_id,
        status="submitted",
        provider_status=f"http_{response['http_status']}",
        provider_reference=provider_message_id,
        metadata_json={
            **_provider_metadata(response),
            "provider_message_id": provider_message_id,
        },
        error_message=None,
    )

    return updated_activity


# ---------------------------------------------------------
# STANDALONE FUNCTIONS (PRESERVED FOR EXISTING CALLERS)
# ---------------------------------------------------------

async def send_text_message(
    phone_number: str,
    message_body: str,
) -> dict[str, Any]:
    client = PipebotClient()
    return await client.send_text_message(phone_number, message_body)


async def send_template_message(
    phone_number: str,
    template_name: str,
    template_language: str,
    contact: dict[str, Any],
    fields: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    client = PipebotClient()

    return await client.send_template_message(
        phone_number=phone_number,
        template_name=template_name,
        template_language=template_language,
        contact=contact,
        fields=fields,
    )


# ---------------------------------------------------------
# CRM-AWARE TEXT MESSAGE FUNCTION
# ---------------------------------------------------------

async def send_text_message_for_lead(
    db: Session,
    tenant_id: int,
    lead_id: int,
    phone_number: str,
    message_body: str,
    *,
    initiated_by_user_id: Optional[int] = None,
    assigned_to_user_id: Optional[int] = None,
) -> dict[str, Any]:
    """
    Send a WhatsApp text message and record it against a CRM lead.

    The activity is created before contacting Pipebot.
    A successful HTTP response is recorded as submitted, not delivered.
    """

    phone = PipebotClient._validate_phone_number(phone_number)

    if not isinstance(message_body, str) or not message_body.strip():
        raise ValueError("Message body cannot be empty.")

    activity = create_communication_activity(
        db=db,
        tenant_id=tenant_id,
        channel="whatsapp",
        provider="pipebot",
        lead_id=lead_id,
        initiated_by_user_id=initiated_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
        direction="outbound",
        status="initiated",
        recipient=phone,
        content=message_body.strip(),
    )

    try:
        response = await send_text_message(
            phone_number=phone,
            message_body=message_body,
        )

    except PipebotError as exc:
        if exc.outcome_unknown:
            _record_unknown_outcome(
                db,
                tenant_id,
                activity.id,
                str(exc),
            )
        else:
            mark_communication_activity_failed(
                db=db,
                tenant_id=tenant_id,
                activity_id=activity.id,
                error_message=str(exc),
                provider_status="provider_error",
            )
        raise

    except Exception:
        mark_communication_activity_failed(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            error_message="Unexpected error while sending WhatsApp message.",
            provider_status="internal_error",
        )
        raise

    updated_activity = _update_submitted_activity(
        db,
        tenant_id,
        activity.id,
        response,
    )

    if updated_activity is None:
        raise RuntimeError(
            "WhatsApp request was submitted, but its CRM activity "
            "could not be retrieved."
        )

    return {
        **response,
        "activity_id": updated_activity.id,
        "activity_status": updated_activity.status,
        "provider_message_id": updated_activity.provider_reference,
    }


# ---------------------------------------------------------
# CRM-AWARE TEMPLATE MESSAGE FUNCTION
# ---------------------------------------------------------

async def send_template_message_for_lead(
    db: Session,
    tenant_id: int,
    lead_id: int,
    phone_number: str,
    template_name: str,
    template_language: str,
    contact: dict[str, Any],
    fields: Optional[dict[str, str]] = None,
    *,
    initiated_by_user_id: Optional[int] = None,
    assigned_to_user_id: Optional[int] = None,
) -> dict[str, Any]:
    """
    Send a WhatsApp template and record it against a CRM lead.
    """

    phone = PipebotClient._validate_phone_number(phone_number)

    if not isinstance(template_name, str) or not template_name.strip():
        raise ValueError("Template name cannot be empty.")

    if not isinstance(template_language, str) or not template_language.strip():
        raise ValueError("Template language cannot be empty.")

    if not isinstance(contact, dict):
        raise ValueError("Contact must be provided as a dictionary.")

    activity = create_communication_activity(
        db=db,
        tenant_id=tenant_id,
        channel="whatsapp",
        provider="pipebot",
        lead_id=lead_id,
        initiated_by_user_id=initiated_by_user_id,
        assigned_to_user_id=assigned_to_user_id,
        direction="outbound",
        status="initiated",
        recipient=phone,
        subject=f"WhatsApp template: {template_name.strip()}",
        content=json.dumps(
            {
                "template_name": template_name.strip(),
                "template_language": template_language.strip(),
                "contact": contact,
                "fields": fields or {},
            },
            ensure_ascii=False,
        ),
    )

    try:
        response = await send_template_message(
            phone_number=phone,
            template_name=template_name,
            template_language=template_language,
            contact=contact,
            fields=fields,
        )

    except PipebotError as exc:
        if exc.outcome_unknown:
            _record_unknown_outcome(
                db,
                tenant_id,
                activity.id,
                str(exc),
            )
        else:
            mark_communication_activity_failed(
                db=db,
                tenant_id=tenant_id,
                activity_id=activity.id,
                error_message=str(exc),
                provider_status="provider_error",
            )
        raise

    except Exception:
        mark_communication_activity_failed(
            db=db,
            tenant_id=tenant_id,
            activity_id=activity.id,
            error_message="Unexpected error while sending WhatsApp template.",
            provider_status="internal_error",
        )
        raise

    updated_activity = _update_submitted_activity(
        db,
        tenant_id,
        activity.id,
        response,
    )

    if updated_activity is None:
        raise RuntimeError(
            "WhatsApp template was submitted, but its CRM activity "
            "could not be retrieved."
        )

    return {
        **response,
        "activity_id": updated_activity.id,
        "activity_status": updated_activity.status,
        "provider_message_id": updated_activity.provider_reference,
    }
