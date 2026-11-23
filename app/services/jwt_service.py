# app/services/jwt_service.py
"""
Dynamic JWT Generator for BharatEVerify / DigiVerification API.
Generates a fresh token on every call — never expires.
"""

import time
import jwt
import logging

from app.core.config import settings

logger = logging.getLogger(__name__)


def generate_jwt_token() -> str:
    """
    Generates a fresh JWT token for BharatEVerify API.
    Token validity is based on 'timestamp' — so a fresh one is always safe.

    Returns:
        str: Freshly signed JWT token
    """
    timestamp = int(time.time())

    payload = {
        "partnerId": settings.BHARAT_VERIFY_PARTNER_ID,
        "timestamp": timestamp,
    }

    token = jwt.encode(
        payload,
        settings.BHARAT_VERIFY_SECRET_KEY,
        algorithm="HS256",
        headers={"typ": "JWT"},
    )

    logger.debug("Generated new BharatEVerify JWT for partner %s at %s", 
                 settings.BHARAT_VERIFY_PARTNER_ID, timestamp)
    return token