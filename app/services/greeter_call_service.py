
from typing import Any

from sqlalchemy.orm import Session

from app.models.lead import Lead
from app.models.platform_communication_integration import (
    PlatformCommunicationIntegration,
)
from app.services.communication_activity_service import (
    create_communication_activity,
    update_communication_activity,
)
from app.services.greeter_mapping_service import (
    get_user_greeter_agent_mapping,
)
from app.services.greeter_service import (
    GreeterClient,
    GreeterError,
)


def get_greeter_call_availability(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
) -> dict[str, Any]:
    """
    Check whether a CRM user can initiate a Greeter call.

    This checks platform configuration and the user's active agent
    mapping. It does not make a request to Greeter.
    """
    integration = (
        db.query(PlatformCommunicationIntegration)
        .filter(
            PlatformCommunicationIntegration.provider == "greeter"
        )
        .first()
    )

    if integration is None:
        return {
            "available": False,
            "reason": "Greeter has not been configured by Super Admin.",
            "agent_number": None,
        }

    if not integration.is_enabled:
        return {
            "available": False,
            "reason": "Greeter calling is currently disabled.",
            "agent_number": None,
        }

    if not integration.account_id:
        return {
            "available": False,
            "reason": "Greeter account ID is missing.",
            "agent_number": None,
        }

    mapping = get_user_greeter_agent_mapping(
        db,
        tenant_id,
        user_id,
        active_only=True,
    )

    if mapping is None:
        return {
            "available": False,
            "reason": "No active Greeter agent number is mapped to your CRM user.",
            "agent_number": None,
        }

    return {
        "available": True,
        "reason": None,
        "agent_number": mapping.agent_number,
    }


async def initiate_greeter_lead_call(
    db: Session,
    *,
    tenant_id: int,
    user_id: int,
    lead_id: int,
) -> dict[str, Any]:
    """
    Initiate an outbound Greeter call for a lead.

    The activity is created before the provider request so the attempt
    is recorded even if the external request fails.

    A successful HTTP response is recorded as submitted, not connected.
    Actual call lifecycle updates must come from Greeter webhooks.
    """
    if (
        isinstance(tenant_id, bool)
        or not isinstance(tenant_id, int)
        or tenant_id <= 0
    ):
        raise ValueError("A valid tenant ID is required.")

    if (
        isinstance(user_id, bool)
        or not isinstance(user_id, int)
        or user_id <= 0
    ):
        raise ValueError("A valid CRM user ID is required.")

    if (
        isinstance(lead_id, bool)
        or not isinstance(lead_id, int)
        or lead_id <= 0
    ):
        raise ValueError("A valid lead ID is required.")

    integration = (
        db.query(PlatformCommunicationIntegration)
        .filter(
            PlatformCommunicationIntegration.provider == "greeter"
        )
        .first()
    )

    if integration is None or not integration.is_enabled:
        raise ValueError(
            "Greeter calling is not configured or enabled."
        )

    if not integration.account_id:
        raise ValueError("Greeter account ID is not configured.")

    mapping = get_user_greeter_agent_mapping(
        db,
        tenant_id,
        user_id,
        active_only=True,
    )

    if mapping is None:
        raise ValueError(
            "No active Greeter agent number is mapped to this CRM user."
        )

    lead = (
        db.query(Lead)
        .filter(
            Lead.id == lead_id,
            Lead.tenant_id == tenant_id,
        )
        .first()
    )

    if lead is None:
        raise ValueError(
            "The requested lead was not found in this tenant."
        )

    if not lead.phone or not lead.phone.strip():
        raise ValueError("The lead does not have a phone number.")

    activity = create_communication_activity(
        db,
        tenant_id,
        channel="call",
        provider="greeter",
        lead_id=lead.id,
        initiated_by_user_id=user_id,
        assigned_to_user_id=user_id,
        direction="outbound",
        status="initiated",
        recipient=lead.phone.strip(),
        metadata_json={
            "provider": "greeter",
            "agent_number": mapping.agent_number,
            "crm_lead_id": lead.id,
        },
    )

    client = GreeterClient(
        account_id=integration.account_id,
        click2call_url=integration.api_base_url or None,
    )

    try:
        provider_result = await client.click_to_call(
            customer_number=lead.phone,
            agent_number=mapping.agent_number,
            crm_lead_id=lead.id,
        )

    except GreeterError as exc:
        # A timeout can leave the provider-side outcome unknown.
        # Keep the activity as initiated and record the error rather
        # than falsely claiming that the call definitely failed.
        update_communication_activity(
            db,
            tenant_id,
            activity.id,
            error_message=str(exc),
            provider_status="request_outcome_unknown",
        )
        raise

    except Exception:
        # Unexpected local errors should not be represented as a
        # confirmed provider-side call failure.
        update_communication_activity(
            db,
            tenant_id,
            activity.id,
            error_message="Unexpected error while processing Greeter call request.",
            provider_status="local_processing_error",
        )
        raise

    response_status = provider_result.get("http_status")

    updated_activity = update_communication_activity(
        db,
        tenant_id,
        activity.id,
        status="submitted",
        provider_status=f"http_{response_status}",
        metadata_json={
            "provider": "greeter",
            "agent_number": mapping.agent_number,
            "crm_lead_id": lead.id,
            "http_status": response_status,
            "http_success": provider_result.get("http_success", False),
        },
    )

    return {
        "activity_id": updated_activity.id,
        "lead_id": lead.id,
        "provider": "greeter",
        "status": updated_activity.status,
        "request_accepted": False,
        "call_connected": False,
        "message": (
            "The Click2Call request was submitted to Greeter. "
            "The actual call status will be updated when provider "
            "events are received."
        ),
    }
