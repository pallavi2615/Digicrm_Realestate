"""Public TaskVocal webhook endpoint."""

import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.services.taskvocal_webhook_service import (
    TaskVocalWebhookPayloadError,
    TaskVocalWebhookSignatureError,
    process_taskvocal_webhook,
)


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/webhooks/taskvocal",
    tags=["TaskVocal Webhooks"],
)


@router.post(
    "",
    status_code=status.HTTP_200_OK,
    include_in_schema=True,
)
async def receive_taskvocal_webhook(
    request: Request,
    db: Session = Depends(get_db),
    signature: str | None = Header(
        default=None,
        alias="X-TaskVocal-Signature",
    ),
):
    """Receive a signed TaskVocal call event.

    This endpoint is intentionally public because TaskVocal cannot provide
    DigiCRM's user JWT. Authenticity is established using the provider's
    HMAC signature over the exact raw request body.
    """
    raw_body = await request.body()

    try:
        return process_taskvocal_webhook(
            db,
            raw_body=raw_body,
            signature=signature,
        )
    except TaskVocalWebhookSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid TaskVocal webhook signature or configuration.",
        ) from exc
    except TaskVocalWebhookPayloadError as exc:
        message = str(exc)
        if message.startswith("No DigiCRM TaskVocal call activity matches"):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No matching TaskVocal call was found.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=message,
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception("TaskVocal webhook processing failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="TaskVocal webhook could not be processed.",
        ) from exc
