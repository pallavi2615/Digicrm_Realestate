
import re
from typing import Any, Optional
from urllib.parse import urlparse

import httpx


class GreeterError(Exception):
    """Raised when a Greeter API operation fails."""


class GreeterClient:
    """
    Async client for Greeter Click2Call.

    Confirmed request:
        POST https://greeter.co.in/api/click2call

        multipart/form-data:
            user_id
            customer_number
            agen_number
            number
            Customer_CRM_ID

    Authentication headers and response semantics have not yet been
    independently verified. This client does not invent either.

    The HTTP response only indicates the API request outcome. It does
    not prove that a call was answered or connected.
    """

    DEFAULT_CLICK2CALL_URL = (
        "https://greeter.co.in/api/click2call"
    )

    def __init__(
        self,
        *,
        account_id: str,
        click2call_url: Optional[str] = None,
        timeout: float = 30.0,
    ):
        account_id = str(account_id or "").strip()

        if not account_id:
            raise ValueError("Greeter account ID is required.")

        if len(account_id) > 100:
            raise ValueError("Greeter account ID is too long.")

        self.account_id = account_id

        self.click2call_url = (
            click2call_url or self.DEFAULT_CLICK2CALL_URL
        ).strip()

        parsed_url = urlparse(self.click2call_url)

        if (
            parsed_url.scheme != "https"
            or not parsed_url.netloc
            or parsed_url.username
            or parsed_url.password
            or parsed_url.fragment
        ):
            raise ValueError(
                "Greeter Click2Call URL must be a valid HTTPS URL."
            )

        if isinstance(timeout, bool) or not isinstance(
            timeout, (int, float)
        ) or timeout <= 0:
            raise ValueError("Timeout must be a positive number.")

        self.timeout = float(timeout)

    @staticmethod
    def _validate_phone_number(
        value: str,
        field_name: str,
    ) -> str:
        if not isinstance(value, str):
            raise ValueError(f"{field_name} must be a string.")

        normalized = value.strip()

        # Accept common international phone formats, then send only
        # digits to Greeter. Do not silently accept arbitrary text.
        if not re.fullmatch(r"\+?[0-9][0-9\s().-]{6,19}", normalized):
            raise ValueError(
                f"{field_name} is not a valid phone number."
            )

        digits = re.sub(r"\D", "", normalized)

        if not 7 <= len(digits) <= 15:
            raise ValueError(
                f"{field_name} must contain 7-15 digits."
            )

        return digits

    @staticmethod
    def _validate_crm_lead_id(lead_id: int) -> str:
        if (
            isinstance(lead_id, bool)
            or not isinstance(lead_id, int)
            or lead_id <= 0
        ):
            raise ValueError("A valid CRM lead ID is required.")

        return str(lead_id)

    async def click_to_call(
        self,
        *,
        customer_number: str,
        agent_number: str,
        crm_lead_id: int,
    ) -> dict[str, Any]:
        """
        Request Greeter to initiate a call between the mapped agent
        and the CRM lead's phone number.

        Returns the HTTP status and provider response without treating
        request acceptance as proof of a connected call.
        """
        customer_number = self._validate_phone_number(
            customer_number,
            "Customer number",
        )

        agent_number = self._validate_phone_number(
            agent_number,
            "Agent number",
        )

        crm_lead_id = self._validate_crm_lead_id(
            crm_lead_id
        )

        payload = {
            "user_id": self.account_id,
            "customer_number": customer_number,
            "agen_number": agent_number,
            "number": "1",
            "Customer_CRM_ID": crm_lead_id,
        }

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout
            ) as client:
                response = await client.post(
                    self.click2call_url,
                    files={
                        key: (None, value)
                        for key, value in payload.items()
                    },
                )

        except httpx.TimeoutException as exc:
            raise GreeterError(
                "Greeter Click2Call request timed out. "
                "The final call outcome is unknown."
            ) from exc

        except httpx.RequestError as exc:
            raise GreeterError(
                "Unable to reach the Greeter Click2Call API."
            ) from exc

        response_text = response.text

        try:
            response_json = response.json()
        except ValueError:
            response_json = None

        result = {
            "http_status": response.status_code,
            "http_success": response.is_success,
            "response_text": response_text,
            "response_json": (
                response_json
                if isinstance(response_json, (dict, list))
                else None
            ),
            "request_accepted": False,
            "call_connected": False,
        }

        if not response.is_success:
            raise GreeterError(
                "Greeter Click2Call returned HTTP "
                f"{response.status_code}: "
                f"{response_text[:500]}"
            )

        # Do not infer provider acceptance or call connection until
        # Greeter's actual response contract has been verified.
        return result
