"""Async HTTP client for the TaskVocal Headless API.

This module deliberately provides a small, endpoint-agnostic request layer.
Provider endpoint paths and payload contracts should be added only after they
are verified against the TaskVocal developer documentation/account.

Tenant API keys are supplied at runtime from the encrypted communication
integration record. Never place tenant credentials in source code or logs.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional
from urllib.parse import quote, urlparse

import httpx


class TaskVocalError(Exception):
    """Base exception for TaskVocal API failures."""


class TaskVocalConfigurationError(TaskVocalError):
    """Raised when TaskVocal client configuration is invalid."""


class TaskVocalAPIError(TaskVocalError):
    """Raised when TaskVocal returns an unsuccessful HTTP response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        response_body: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        # Keep provider response excerpts bounded. Do not include request
        # headers or credentials in exception messages.
        self.response_body = (
            response_body[:1000] if response_body else None
        )


class TaskVocalClient:
    """Minimal async client authenticated with a TaskVocal Bearer token."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout: float = 20.0,
    ) -> None:
        normalized_base_url = str(base_url or "").strip().rstrip("/")
        normalized_api_key = str(api_key or "").strip()

        if not normalized_base_url:
            raise TaskVocalConfigurationError(
                "TaskVocal API base URL is not configured."
            )

        parsed_url = urlparse(normalized_base_url)
        if (
            parsed_url.scheme != "https"
            or not parsed_url.netloc
            or parsed_url.username
            or parsed_url.password
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise TaskVocalConfigurationError(
                "TaskVocal API base URL must be a valid HTTPS URL "
                "without credentials, query parameters, or fragments."
            )

        if not normalized_api_key:
            raise TaskVocalConfigurationError(
                "TaskVocal API key is not configured."
            )

        if (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout <= 0
        ):
            raise TaskVocalConfigurationError(
                "TaskVocal request timeout must be a positive number."
            )

        self.base_url = normalized_base_url
        self.api_key = normalized_api_key
        self.timeout = float(timeout)

    @staticmethod
    def _normalize_path(path: str) -> str:
        if not isinstance(path, str) or not path.strip():
            raise ValueError("A TaskVocal API path is required.")

        normalized = path.strip()
        if normalized.startswith(("http://", "https://", "//")):
            raise ValueError(
                "TaskVocal API path must be relative to the configured base URL."
            )

        normalized = normalized.lstrip("/")
        if not normalized or any(
            segment in {".", ".."}
            for segment in normalized.split("/")
        ):
            raise ValueError("TaskVocal API path is invalid.")

        return normalized

    async def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[dict[str, Any]] = None,
        params: Optional[Mapping[str, Any]] = None,
        headers: Optional[Mapping[str, str]] = None,
        idempotency_key: Optional[str] = None,
        data: Optional[Mapping[str, Any]] = None,
        files: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """Send one request and return decoded JSON or response text.

        No automatic retries are performed. This is intentional: retrying a
        timed-out POST can duplicate a provider-side action such as a call.
        Callers may supply a provider-supported Idempotency-Key when the
        endpoint's contract confirms that header is supported.
        """
        normalized_method = str(method or "").strip().upper()
        if not normalized_method:
            raise ValueError("HTTP method is required.")

        relative_path = self._normalize_path(path)

        # TaskVocal's resource endpoints are versioned under /v1/.
        # The documented health endpoint is the exception: /healthz.
        # Keep this normalization centralized so every client method uses
        # the same API version without duplicating prefixes.
        if relative_path != "healthz" and not relative_path.startswith("v1/"):
            relative_path = f"v1/{relative_path}"

        request_headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
        }

        if json_body is not None and (data is not None or files is not None):
            raise ValueError(
                "JSON body cannot be combined with multipart form data."
            )
        if data is not None and files is None:
            raise ValueError("Multipart form data requires at least one file.")
        if json_body is not None:
            request_headers["Content-Type"] = "application/json"

        if headers:
            for key, value in headers.items():
                if key.lower() == "authorization":
                    raise ValueError(
                        "Authorization header cannot be overridden."
                    )
                request_headers[str(key)] = str(value)

        if idempotency_key:
            request_headers["Idempotency-Key"] = str(idempotency_key).strip()

        url = f"{self.base_url}/{relative_path}"

        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.request(
                    method=normalized_method,
                    url=url,
                    json=json_body,
                    data=data,
                    files=files,
                    params=params,
                    headers=request_headers,
                )
        except httpx.TimeoutException as exc:
            raise TaskVocalError(
                "TaskVocal request timed out. The provider-side outcome "
                "may be unknown; verify the operation before retrying."
            ) from exc
        except httpx.RequestError as exc:
            raise TaskVocalError(
                "Unable to reach the TaskVocal API."
            ) from exc

        if not response.is_success:
            raise TaskVocalAPIError(
                f"TaskVocal API returned HTTP {response.status_code}.",
                status_code=response.status_code,
                response_body=response.text,
            )

        if response.status_code == 204 or not response.content:
            return None

        try:
            return response.json()
        except ValueError:
            return response.text

    # ---------------------------------------------------------
    # SUB-ORGANIZATIONS & API KEYS
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_sub_org_id(client_id: str) -> str:
        """Validate and URL-encode a TaskVocal sub-organization ID."""
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("A TaskVocal sub-organization client ID is required.")
        return quote(client_id.strip(), safe="")

    async def create_sub_org(self, payload: dict[str, Any]) -> Any:
        """Create a sub-organization using the provider-defined JSON schema."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Sub-organization payload must be a non-empty dictionary.")
        return await self.request("POST", "sub-orgs", json_body=payload)

    async def list_sub_orgs(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List sub-organizations; pass provider-supported filters unchanged."""
        return await self.request("GET", "sub-orgs", params=params)

    async def get_sub_org(self, client_id: str) -> Any:
        """Retrieve one sub-organization by its client ID."""
        normalized_id = self._normalize_sub_org_id(client_id)
        return await self.request("GET", f"sub-orgs/{normalized_id}")

    async def update_sub_org(
        self,
        client_id: str,
        payload: dict[str, Any],
    ) -> Any:
        """Update a sub-organization using the provider-defined PATCH schema."""
        normalized_id = self._normalize_sub_org_id(client_id)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Sub-organization update payload must be a non-empty dictionary.")
        return await self.request(
            "PATCH", f"sub-orgs/{normalized_id}", json_body=payload
        )

    async def delete_sub_org(self, client_id: str) -> Any:
        """Delete a sub-organization by its client ID."""
        normalized_id = self._normalize_sub_org_id(client_id)
        return await self.request("DELETE", f"sub-orgs/{normalized_id}")

    async def create_sub_org_key(
        self,
        client_id: str,
        payload: dict[str, Any],
    ) -> Any:
        """Create an API key for a sub-organization."""
        normalized_id = self._normalize_sub_org_id(client_id)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Sub-organization API key payload must be a non-empty dictionary.")
        return await self.request(
            "POST", f"sub-orgs/{normalized_id}/keys", json_body=payload
        )

    async def list_sub_org_keys(
        self,
        client_id: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List API keys belonging to a sub-organization."""
        normalized_id = self._normalize_sub_org_id(client_id)
        return await self.request(
            "GET", f"sub-orgs/{normalized_id}/keys", params=params
        )

    async def revoke_sub_org_key(self, client_id: str, key_id: str) -> Any:
        """Immediately revoke one API key belonging to a sub-organization."""
        normalized_client_id = self._normalize_sub_org_id(client_id)
        if not isinstance(key_id, str) or not key_id.strip():
            raise ValueError("A TaskVocal sub-organization API key ID is required.")
        normalized_key_id = quote(key_id.strip(), safe="")
        return await self.request(
            "POST",
            f"sub-orgs/{normalized_client_id}/keys/{normalized_key_id}/revoke",
        )

    @staticmethod
    def _normalize_assistant_id(agent_id: str) -> str:
        """Validate and URL-encode a TaskVocal assistant identifier."""
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise ValueError("A TaskVocal assistant ID is required.")
        return quote(agent_id.strip(), safe="")

    async def create_assistant(
        self,
        payload: dict[str, Any],
    ) -> Any:
        """Create an assistant using the provider-defined request payload."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Assistant payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "assistants",
            json_body=payload,
        )

    async def list_assistants(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List assistants; optional query parameters pass through unchanged."""
        return await self.request(
            "GET",
            "assistants",
            params=params,
        )

    async def get_assistant(self, agent_id: str) -> Any:
        """Retrieve one assistant by its TaskVocal agent ID."""
        normalized_id = self._normalize_assistant_id(agent_id)
        return await self.request(
            "GET",
            f"assistants/{normalized_id}",
        )

    async def update_assistant(
        self,
        agent_id: str,
        payload: dict[str, Any],
    ) -> Any:
        """Update an assistant using the provider-defined PATCH payload."""
        normalized_id = self._normalize_assistant_id(agent_id)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Assistant payload must be a non-empty dictionary.")
        return await self.request(
            "PATCH",
            f"assistants/{normalized_id}",
            json_body=payload,
        )

    async def delete_assistant(self, agent_id: str) -> Any:
        """Delete one assistant by its TaskVocal agent ID."""
        normalized_id = self._normalize_assistant_id(agent_id)
        return await self.request(
            "DELETE",
            f"assistants/{normalized_id}",
        )

    @staticmethod
    def _normalize_call_sid(call_sid: str) -> str:
        """Validate and URL-encode a TaskVocal call identifier."""
        if not isinstance(call_sid, str) or not call_sid.strip():
            raise ValueError("A TaskVocal call SID is required.")
        return quote(call_sid.strip(), safe="")

    async def create_call(
        self,
        payload: dict[str, Any],
        *,
        idempotency_key: Optional[str] = None,
    ) -> Any:
        """Queue one or more calls using the provider's documented payload."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Call payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "calls",
            json_body=payload,
            idempotency_key=idempotency_key,
        )

    async def list_calls(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List calls with optional provider-supported query filters."""
        return await self.request(
            "GET",
            "calls",
            params=params,
        )

    async def get_call(self, call_sid: str) -> Any:
        """Retrieve one call by its provider call SID."""
        normalized_sid = self._normalize_call_sid(call_sid)
        return await self.request(
            "GET",
            f"calls/{normalized_sid}",
        )

    async def get_call_logs(self, call_sid: str) -> Any:
        """Retrieve call logs and transcript for one call."""
        normalized_sid = self._normalize_call_sid(call_sid)
        return await self.request(
            "GET",
            f"calls/{normalized_sid}/logs",
        )

    async def stop_call(self, call_sid: str) -> Any:
        """Stop an in-progress call."""
        normalized_sid = self._normalize_call_sid(call_sid)
        return await self.request(
            "POST",
            f"calls/{normalized_sid}/stop",
        )

    async def delete_call(self, call_sid: str) -> Any:
        """Delete or cancel a call by its provider call SID."""
        normalized_sid = self._normalize_call_sid(call_sid)
        return await self.request(
            "DELETE",
            f"calls/{normalized_sid}",
        )

    @staticmethod
    def _normalize_campaign_id(campaign_id: str) -> str:
        """Validate and URL-encode a TaskVocal campaign identifier."""
        if not isinstance(campaign_id, str) or not campaign_id.strip():
            raise ValueError("A TaskVocal campaign ID is required.")
        return quote(campaign_id.strip(), safe="")

    async def create_campaign(self, payload: dict[str, Any]) -> Any:
        """Create a campaign using the provider-defined JSON payload."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Campaign payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "campaigns",
            json_body=payload,
        )

    async def list_campaigns(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List campaigns, passing provider-supported filters unchanged."""
        return await self.request(
            "GET",
            "campaigns",
            params=params,
        )

    async def get_campaign(self, campaign_id: str) -> Any:
        """Retrieve one campaign by its provider campaign ID."""
        normalized_id = self._normalize_campaign_id(campaign_id)
        return await self.request(
            "GET",
            f"campaigns/{normalized_id}",
        )

    async def list_campaign_contacts(
        self,
        campaign_id: str,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List contacts associated with one campaign."""
        normalized_id = self._normalize_campaign_id(campaign_id)
        return await self.request(
            "GET",
            f"campaigns/{normalized_id}/contacts",
            params=params,
        )

    async def update_campaign(
        self,
        campaign_id: str,
        payload: dict[str, Any],
    ) -> Any:
        """Update campaign settings using the provider PATCH schema."""
        normalized_id = self._normalize_campaign_id(campaign_id)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Campaign update payload must be a non-empty dictionary.")
        return await self.request(
            "PATCH",
            f"campaigns/{normalized_id}",
            json_body=payload,
        )

    async def delete_campaign(self, campaign_id: str) -> Any:
        """Delete a campaign by its provider campaign ID."""
        normalized_id = self._normalize_campaign_id(campaign_id)
        return await self.request(
            "DELETE",
            f"campaigns/{normalized_id}",
        )

    @staticmethod
    def _normalize_document_name(doc_name: str) -> str:
        """Validate and URL-encode a TaskVocal knowledge document name."""
        if not isinstance(doc_name, str) or not doc_name.strip():
            raise ValueError("A TaskVocal knowledge document name is required.")
        return quote(doc_name.strip(), safe="")

    async def create_knowledge_document(
        self,
        payload: dict[str, Any],
    ) -> Any:
        """Ingest knowledge from the provider-supported JSON payload."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Knowledge document payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "knowledge/documents",
            json_body=payload,
        )

    async def upload_knowledge_files(
        self,
        *,
        files: Mapping[str, Any],
        data: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """Upload knowledge files as multipart form data.

        The caller supplies the multipart field names and file tuples because
        the public documentation identifies multipart upload but does not
        expose a complete field-level schema in the available reference.
        """
        if not files:
            raise ValueError("At least one knowledge file is required.")
        return await self.request(
            "POST",
            "knowledge/files",
            data=data,
            files=files,
        )

    async def search_knowledge(
        self,
        payload: dict[str, Any],
    ) -> Any:
        """Run provider-side semantic search over indexed knowledge."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Knowledge search payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "knowledge/search",
            json_body=payload,
        )

    async def list_knowledge_documents(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List knowledge documents, passing supported filters unchanged."""
        return await self.request(
            "GET",
            "knowledge/documents",
            params=params,
        )

    async def get_knowledge_document(self, doc_name: str) -> Any:
        """Retrieve a knowledge document and its provider-returned chunks."""
        normalized_name = self._normalize_document_name(doc_name)
        return await self.request(
            "GET",
            f"knowledge/documents/{normalized_name}",
        )

    async def replace_knowledge_document(
        self,
        doc_name: str,
        payload: dict[str, Any],
    ) -> Any:
        """Replace an existing knowledge document using provider JSON."""
        normalized_name = self._normalize_document_name(doc_name)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Knowledge document payload must be a non-empty dictionary.")
        return await self.request(
            "PUT",
            f"knowledge/documents/{normalized_name}",
            json_body=payload,
        )

    async def delete_knowledge_document(self, doc_name: str) -> Any:
        """Delete one knowledge document by its provider document name."""
        normalized_name = self._normalize_document_name(doc_name)
        return await self.request(
            "DELETE",
            f"knowledge/documents/{normalized_name}",
        )


    # ---------------------------------------------------------
    # WEBHOOK MANAGEMENT
    # ---------------------------------------------------------

    @staticmethod
    def _normalize_webhook_id(webhook_id: str) -> str:
        """Validate and URL-encode a TaskVocal webhook identifier."""
        if not isinstance(webhook_id, str) or not webhook_id.strip():
            raise ValueError("A TaskVocal webhook ID is required.")
        return quote(webhook_id.strip(), safe="")

    async def create_webhook(self, payload: dict[str, Any]) -> Any:
        """Register a webhook using the provider-supported JSON payload."""
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Webhook payload must be a non-empty dictionary.")
        return await self.request(
            "POST",
            "webhooks",
            json_body=payload,
        )

    async def list_webhooks(
        self,
        *,
        params: Optional[Mapping[str, Any]] = None,
    ) -> Any:
        """List webhooks registered against this TaskVocal API key."""
        return await self.request(
            "GET",
            "webhooks",
            params=params,
        )

    async def update_webhook(
        self,
        webhook_id: str,
        payload: dict[str, Any],
    ) -> Any:
        """Update a registered webhook using provider-supported fields."""
        normalized_id = self._normalize_webhook_id(webhook_id)
        if not isinstance(payload, dict) or not payload:
            raise ValueError("Webhook update payload must be a non-empty dictionary.")
        return await self.request(
            "PATCH",
            f"webhooks/{normalized_id}",
            json_body=payload,
        )

    async def delete_webhook(self, webhook_id: str) -> Any:
        """Delete a registered webhook by its provider ID."""
        normalized_id = self._normalize_webhook_id(webhook_id)
        return await self.request(
            "DELETE",
            f"webhooks/{normalized_id}",
        )

    async def health_check(self) -> Any:
        """Check the documented TaskVocal health endpoint."""
        return await self.request("GET", "healthz")
