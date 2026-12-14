import asyncio
import re
from typing import Any, Optional
from urllib.parse import urlparse

import httpx


class DialShreeError(Exception):
    """Raised when a DialShree API operation fails."""


class DialShreeClient:
    """
    Async DialShree API client.

    Credentials must be supplied after decryption by the backend.
    Provider configuration is supplied through tenant-specific settings.

    Expected credentials:
        {
            "user": "...",
            "password": "..."
        }

    Expected settings:
        {
            "base_url": "https://your-dialshree-domain",
            "source": "12"
        }

    Never pass provider credentials from frontend requests.
    """

    TOKEN_VALIDITY_SECONDS = 30 * 60

    def __init__(
        self,
        credentials: dict[str, Any],
        settings: dict[str, Any],
        timeout: float = 30.0,
    ):
        if not isinstance(credentials, dict):
            raise ValueError("DialShree credentials must be a dictionary.")

        if not isinstance(settings, dict):
            raise ValueError("DialShree settings must be a dictionary.")

        self.username = credentials.get("user")
        self.password = credentials.get("password")

        if not self.username or not self.password:
            raise ValueError(
                "DialShree username and password are required."
            )

        self.base_url = (
            settings.get("base_url")
            or settings.get("api_base_url")
            or ""
        ).strip().rstrip("/")

        if not self.base_url:
            raise ValueError(
                "DialShree base_url is missing from tenant settings."
            )

        parsed_url = urlparse(self.base_url)

        if (
            parsed_url.scheme != "https"
            or not parsed_url.netloc
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError(
                "DialShree base_url must be a valid HTTPS URL "
                "without embedded credentials, query, or fragment."
            )

        self.source = str(settings.get("source") or "").strip()
        self.timeout = timeout
        self._access_token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._token_lock = asyncio.Lock()

    @staticmethod
    def _validate_agent_user(agent_user: str) -> str:
        if not isinstance(agent_user, str):
            raise ValueError("agent_user must be a string.")

        agent_user = agent_user.strip()

        if not re.fullmatch(r"[A-Za-z0-9]{2,20}", agent_user):
            raise ValueError(
                "agent_user must contain 2-20 alphanumeric characters."
            )

        return agent_user

    @staticmethod
    def _validate_source(source: Optional[str]) -> str:
        source = str(source or "").strip()

        if not re.fullmatch(r"\d{2,}", source):
            raise ValueError(
                "DialShree source must contain at least two digits."
            )

        return source

    @staticmethod
    def _validate_phone_number(phone_number: str) -> str:
        phone_number = str(phone_number or "").strip()

        if not re.fullmatch(r"\d{7,13}", phone_number):
            raise ValueError(
                "Phone number must contain 7-13 numeric digits."
            )

        return phone_number

    @staticmethod
    def _multipart_data(data: dict[str, Any]) -> dict:
        """
        Convert values into multipart form-data fields.

        DialShree documentation specifies form-data requests.
        """
        return {
            key: (None, str(value))
            for key, value in data.items()
            if value is not None
        }

    async def _request(
        self,
        method: str,
        endpoint: str,
        *,
        data: Optional[dict[str, Any]] = None,
        authenticated: bool = True,
    ) -> dict[str, Any]:
        headers = {}

        if authenticated:
            token = await self.get_access_token()
            headers["Authorization"] = f"Bearer {token}"

        url = f"{self.base_url}/api/{endpoint.lstrip('/')}"

        try:
            async with httpx.AsyncClient(
                timeout=self.timeout
            ) as client:
                response = await client.request(
                    method=method,
                    url=url,
                    data=self._multipart_data(data or {}),
                    headers=headers,
                )

        except httpx.TimeoutException as exc:
            raise DialShreeError(
                "DialShree request timed out."
            ) from exc

        except httpx.RequestError as exc:
            raise DialShreeError(
                "Unable to connect to DialShree."
            ) from exc

        try:
            result = response.json()
        except ValueError as exc:
            raise DialShreeError(
                f"DialShree returned a non-JSON response "
                f"(HTTP {response.status_code})."
            ) from exc

        if not isinstance(result, dict):
            raise DialShreeError(
                "DialShree returned an unexpected response format."
            )

        if response.status_code in (401, 403) and authenticated:
            self._access_token = None
            self._token_expires_at = 0.0

        if not response.is_success:
            message = result.get("message") or (
                f"HTTP {response.status_code}"
            )
            raise DialShreeError(
                f"DialShree API request failed: {message}"
            )

        return result

    async def get_access_token(self) -> str:
        """
        Authenticate using the DialShree Login API.

        POST /api/login
        form-data: user, password

        The access token is cached for the documented 30-minute
        validity period, with a 60-second safety margin.
        """
        now = asyncio.get_running_loop().time()

        if self._access_token and now < self._token_expires_at:
            return self._access_token

        async with self._token_lock:
            now = asyncio.get_running_loop().time()

            if self._access_token and now < self._token_expires_at:
                return self._access_token

            result = await self._request(
                "POST",
                "login",
                data={
                    "user": self.username,
                    "password": self.password,
                },
                authenticated=False,
            )

            if result.get("status") is False:
                raise DialShreeError(
                    result.get("message") or "DialShree login failed."
                )

            token = (
                result.get("access_token")
                or result.get("token")
            )

            if not token and isinstance(result.get("data"), dict):
                token = (
                    result["data"].get("access_token")
                    or result["data"].get("token")
                )

            if not isinstance(token, str) or not token.strip():
                raise DialShreeError(
                    "DialShree login response did not contain "
                    "a recognized access token field."
                )

            self._access_token = token.strip()
            self._token_expires_at = (
                asyncio.get_running_loop().time()
                + self.TOKEN_VALIDITY_SECONDS
                - 60
            )

            return self._access_token

    async def manual_dial(
        self,
        *,
        phone_number: str,
        agent_user: str,
        lead_id: str,
        search: str,
        preview: str,
        focus: str,
        vendor_id: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        POST /api/manual-dial.

        A successful response means the dial function was set.
        It does not confirm that the call connected or was answered.
        """
        phone_number = self._validate_phone_number(phone_number)
        agent_user = self._validate_agent_user(agent_user)
        lead_id = str(lead_id or "").strip()

        if not lead_id:
            raise ValueError("DialShree lead_id is required.")

        normalized_flags = {}

        for field_name, value in (
            ("search", search),
            ("preview", preview),
            ("focus", focus),
        ):
            normalized = str(value).strip().upper()

            if normalized not in {"YES", "NO"}:
                raise ValueError(
                    f"{field_name} must be YES or NO."
                )

            normalized_flags[field_name] = normalized

        data = {
            "value": phone_number,
            "search": normalized_flags["search"],
            "preview": normalized_flags["preview"],
            "focus": normalized_flags["focus"],
            "agent_user": agent_user,
            "lead_id": lead_id,
        }

        if vendor_id is not None:
            data["vendor_id"] = str(vendor_id).strip()

        result = await self._request(
            "POST",
            "manual-dial",
            data=data,
        )

        return {
            "request_accepted": result.get("status") is True,
            "call_connected": False,
            "provider_response": result,
        }

    async def external_hangup(
        self,
        agent_user: str,
    ) -> dict[str, Any]:
        """POST /api/external-hangup."""
        agent_user = self._validate_agent_user(agent_user)

        return await self._request(
            "POST",
            "external-hangup",
            data={
                "value": "1",
                "agent_user": agent_user,
            },
        )

    async def hangup_call(
        self,
        agent_user: str,
    ) -> dict[str, Any]:
        """Backward-compatible method name for existing route callers."""
        return await self.external_hangup(agent_user)

    async def external_pause(
        self,
        agent_user: str,
        value: str,
    ) -> dict[str, Any]:
        """POST /api/external-pause; value must be PAUSE or RESUME."""
        agent_user = self._validate_agent_user(agent_user)
        value = str(value or "").strip().upper()

        if value not in {"PAUSE", "RESUME"}:
            raise ValueError("value must be PAUSE or RESUME.")

        return await self._request(
            "POST",
            "external-pause",
            data={
                "value": value,
                "agent_user": agent_user,
            },
        )

    async def set_agent_pause(
        self,
        agent_user: str,
        action: str,
    ) -> dict[str, Any]:
        """Backward-compatible method name for existing route callers."""
        return await self.external_pause(agent_user, action)

    async def external_status(
        self,
        agent_user: str,
        value: str,
        callback_datetime: Optional[str] = None,
        callback_type: str = "ANYONE",
        callback_comments: Optional[str] = None,
    ) -> dict[str, Any]:
        """
        POST /api/external-status.

        callback_datetime format: YYYY-MM-DD+HH:MM:SS
        callback_type: USERONLY or ANYONE
        """
        agent_user = self._validate_agent_user(agent_user)
        value = str(value or "").strip()

        if not value:
            raise ValueError("DialShree external status value is required.")

        callback_type = str(callback_type or "ANYONE").strip().upper()

        if callback_type not in {"USERONLY", "ANYONE"}:
            raise ValueError(
                "callback_type must be USERONLY or ANYONE."
            )

        if callback_datetime is not None:
            callback_datetime = str(callback_datetime).strip()
            if not re.fullmatch(
                r"\d{4}-\d{2}-\d{2}\+\d{2}:\d{2}:\d{2}",
                callback_datetime,
            ):
                raise ValueError(
                    "callback_datetime must use YYYY-MM-DD+HH:MM:SS format."
                )

        if callback_comments is not None:
            callback_comments = str(callback_comments)
            if len(callback_comments) >= 200:
                raise ValueError(
                    "callback_comments must be shorter than 200 characters."
                )

        return await self._request(
            "POST",
            "external-status",
            data={
                "value": value,
                "agent_user": agent_user,
                "callback_datetime": callback_datetime,
                "callback_type": callback_type,
                "callback_comments": callback_comments,
            },
        )

    async def park_call(
        self,
        agent_user: str,
        value: str,
    ) -> dict[str, Any]:
        """
        POST /api/park-call.

        Supported values:
        PARK_CUSTOMER, GRAB_CUSTOMER,
        PARK_IVR_CUSTOMER, GRAB_IVR_CUSTOMER.
        """
        agent_user = self._validate_agent_user(agent_user)
        value = str(value or "").strip().upper()

        allowed_values = {
            "PARK_CUSTOMER",
            "GRAB_CUSTOMER",
            "PARK_IVR_CUSTOMER",
            "GRAB_IVR_CUSTOMER",
        }

        if value not in allowed_values:
            raise ValueError(
                "value must be one of: "
                "PARK_CUSTOMER, GRAB_CUSTOMER, "
                "PARK_IVR_CUSTOMER, GRAB_IVR_CUSTOMER."
            )

        return await self._request(
            "POST",
            "park-call",
            data={
                "value": value,
                "agent_user": agent_user,
            },
        )

    async def set_pause_code(
        self,
        agent_user: str,
        value: str,
    ) -> dict[str, Any]:
        """POST /api/pause-code."""
        agent_user = self._validate_agent_user(agent_user)
        value = str(value or "").strip()

        if not value:
            raise ValueError("DialShree pause code is required.")

        if len(value) > 6:
            raise ValueError(
                "DialShree pause code must not exceed 6 characters."
            )

        return await self._request(
            "POST",
            "pause-code",
            data={
                "value": value,
                "agent_user": agent_user,
            },
        )

    async def get_logged_in_agents(
        self,
        source: Optional[str] = None,
    ) -> dict[str, Any]:
        """POST /api/logged-in-agents."""
        source = self._validate_source(source or self.source)

        return await self._request(
            "POST",
            "logged-in-agents",
            data={
                "source": source,
            },
        )

    async def list_agents(
        self,
        action: str,
        agent_id: str,
        campaign_id: str,
    ) -> dict[str, Any]:
        """POST /api/agents-list."""
        action = str(action or "").strip()
        agent_id = str(agent_id or "").strip()
        campaign_id = str(campaign_id or "").strip()

        if not action:
            raise ValueError("DialShree agents-list action is required.")

        if not re.fullmatch(r"[A-Za-z0-9]{2,20}", agent_id):
            raise ValueError(
                "agent_id must contain 2-20 alphanumeric characters."
            )

        if not re.fullmatch(r"\d{2,8}", campaign_id):
            raise ValueError(
                "campaign_id must contain 2-8 numeric digits."
            )

        return await self._request(
            "POST",
            "agents-list",
            data={
                "action": action,
                "agent_id": agent_id,
                "campaign_id": campaign_id,
            },
        )

    async def change_ingroups(
        self,
        value: str,
        blended: str,
        agent_user: str,
        ingroup_choices: str,
    ) -> dict[str, Any]:
        """POST /api/change-ingroups."""
        value = str(value or "").strip()
        blended = str(blended or "").strip().upper()
        agent_user = self._validate_agent_user(agent_user)
        ingroup_choices = str(ingroup_choices or "").strip()

        if not value:
            raise ValueError("DialShree change-ingroups value is required.")

        if blended not in {"YES", "NO"}:
            raise ValueError("blended must be YES or NO.")

        if not ingroup_choices:
            raise ValueError("ingroup_choices is required.")

        return await self._request(
            "POST",
            "change-ingroups",
            data={
                "value": value,
                "blended": blended,
                "agent_user": agent_user,
                "ingroup_choices": ingroup_choices,
            },
        )
