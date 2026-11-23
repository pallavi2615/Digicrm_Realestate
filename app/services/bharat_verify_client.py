# """
# BharatEVerify API client.

# Auth: `jwt-token` header + partnerId in URL.
# Endpoint: POST /api/v1/get-balance
# """

# import re
# import logging
# import requests
# from typing import Dict, Any, Optional

# from app.core.config import settings

# logger = logging.getLogger(__name__)


# def _parse_amount(value) -> Optional[float]:
#     """Parse '₹100,000.00' or '100000.00' or 100000.0 -> float"""
#     if value is None:
#         return None
#     if isinstance(value, (int, float)):
#         return float(value)
#     if isinstance(value, str):
#         cleaned = re.sub(r"[^\d.\-]", "", value)
#         try:
#             return float(cleaned)
#         except (ValueError, TypeError):
#             return None
#     return None


# class BharatVerifyClient:
#     def __init__(self):
#         self.base_url = settings.BHARAT_VERIFY_BASE_URL.rstrip("/")
#         self.jwt_key = settings.BHARAT_VERIFY_JWT_KEY
#         self.partner_id = settings.BHARAT_VERIFY_PARTNER_ID

#     def _headers(self) -> Dict[str, str]:
#         """
#         Auth via `jwt-token` header (hyphen, not underscore).
#         """
#         return {
#             "Content-Type": "application/json",
#             "Accept": "application/json",
#             "jwt-token": self.jwt_key,
#         }

#     def _request(
#         self,
#         method: str,
#         path: str,
#         json_body: Optional[Dict[str, Any]] = None,
#     ) -> Any:
#         url = f"{self.base_url}{path}"

#         try:
#             r = requests.request(
#                 method,
#                 url,
#                 headers=self._headers(),
#                 json=json_body,
#                 timeout=30,
#             )
#             r.raise_for_status()
#             return r.json()
#         except requests.exceptions.Timeout:
#             raise Exception("BharatEVerify API timeout")
#         except requests.exceptions.HTTPError:
#             try:
#                 err = r.json()
#             except Exception:
#                 err = r.text[:300]
#             raise Exception(f"BharatEVerify {r.status_code}: {err}")
#         except requests.exceptions.RequestException as e:
#             raise Exception(f"BharatEVerify request failed: {str(e)}")

#     # ═══════════════════════════════════════════════════════
#     # WALLET BALANCE
#     # ═══════════════════════════════════════════════════════
#     def get_wallet_balance(self) -> float:
#         """
#         POST /api/v1/get-balance

#         Response:
#             {"name":"Digi Crm Ai","user_id":62,"wallet":"100000.00"}
#         """
#         try:
#             data = self._request("POST", "/api/v1/get-balance")

#             if isinstance(data, dict):
#                 # Primary field: wallet
#                 for key in ("wallet", "balance", "closing_balance",
#                             "wallet_balance", "available_balance", "amount"):
#                     if key in data:
#                         bal = _parse_amount(data[key])
#                         if bal is not None:
#                             logger.info("BharatEVerify balance: Rs.%.2f", bal)
#                             return bal

#                 # Recursive fallback
#                 bal = self._find_balance(data)
#                 if bal is not None:
#                     logger.info("BharatEVerify balance: Rs.%.2f", bal)
#                     return bal

#             logger.warning("Could not parse balance: %s", str(data)[:300])
#             return 0.0
#         except Exception as e:
#             logger.exception("Failed to fetch wallet: %s", e)
#             return 0.0

#     def _find_balance(self, obj, depth: int = 0) -> Optional[float]:
#         if depth > 5:
#             return None
#         if isinstance(obj, dict):
#             for key in ("wallet", "balance", "closing_balance",
#                         "wallet_balance", "available_balance", "amount", "credit"):
#                 if key in obj:
#                     parsed = _parse_amount(obj[key])
#                     if parsed is not None:
#                         return parsed
#             for v in obj.values():
#                 found = self._find_balance(v, depth + 1)
#                 if found is not None:
#                     return found
#         elif isinstance(obj, list) and obj:
#             return self._find_balance(obj[0], depth + 1)
#         return None

#     # ═══════════════════════════════════════════════════════
#     # PAN
#     # ═══════════════════════════════════════════════════════
#     def verify_pan(self, pan: str, name: Optional[str] = None) -> Dict[str, Any]:
#         return self._request(
#             "POST",
#             "/api/v1/get-pan-details",
#             json_body={"pan": pan.upper(), "name": name},
#         )

#     # ═══════════════════════════════════════════════════════
#     # AADHAAR
#     # ═══════════════════════════════════════════════════════
#     def verify_aadhaar(self, digits: str) -> Dict[str, Any]:
#         return self._request(
#             "POST",
#             "/api/v4/aadhaar-validation",
#             json_body={"id_number": digits},
#         )

#     # ═══════════════════════════════════════════════════════
#     # GSTIN
#     # ═══════════════════════════════════════════════════════
#     def verify_gstin(self, gstin: str) -> Dict[str, Any]:
#         """
#         GSTIN verification via BharatEVerify.
#         Endpoint: /api/v1/get-gst-basic
#         Field: gst_number
#         """
#         return self._request(
#             "POST",
#             "/api/v1/get-gst-basic",
#             json_body={"gst_number": gstin.upper()},
#         )

#     # ═══════════════════════════════════════════════════════
#     # BANK
#     # ═══════════════════════════════════════════════════════
#     def verify_bank(self, account_number: str, ifsc: str) -> Dict[str, Any]:
#         return self._request(
#             "POST",
#             "/api/v2/account-verification/verify",
#             json_body={"account_number": account_number, "ifsc_code": ifsc.upper()},
#         )

#     # ═══════════════════════════════════════════════════════
#     # CREDIT BUREAU
#     # ═══════════════════════════════════════════════════════
#     def verify_credit_bureau(self, pan: str, name: str, mobile: str) -> Dict[str, Any]:
#         return self._request(
#             "POST",
#             "/api/v7/cibil-bureau-report",
#             json_body={"pan": pan.upper(), "fullname": name, "mobile": mobile, "consent": "Y",    },
#         )


# bharat_verify_client = BharatVerifyClient()







# app/services/bharat_verify_client.py
"""
BharatEVerify API client.

Auth: `jwt-token` header + partnerId in URL.
Token: Dynamically generated on every request (never expires).
Endpoint: POST /api/v1/get-balance
"""

import re
import logging
import requests
from typing import Dict, Any, Optional

from app.core.config import settings
from app.services.jwt_service import generate_jwt_token  # ⭐ NEW IMPORT

logger = logging.getLogger(__name__)


def _parse_amount(value) -> Optional[float]:
    """Parse '₹100,000.00' or '100000.00' or 100000.0 -> float"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.\-]", "", value)
        try:
            return float(cleaned)
        except (ValueError, TypeError):
            return None
    return None


class BharatVerifyClient:
    def __init__(self):
        self.base_url = settings.BHARAT_VERIFY_BASE_URL.rstrip("/")
        self.partner_id = settings.BHARAT_VERIFY_PARTNER_ID
        # ⭐ No static jwt_key anymore

    def _headers(self) -> Dict[str, str]:
        """
        Auth via `jwt-token` header.
        ⭐ Fresh token generated on every request.
        """
        return {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "jwt-token": generate_jwt_token(),  # ⭐ DYNAMIC
        }

    def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.base_url}{path}"

        try:
            r = requests.request(
                method,
                url,
                headers=self._headers(),
                json=json_body,
                timeout=30,
            )
            r.raise_for_status()
            return r.json()
        except requests.exceptions.Timeout:
            raise Exception("BharatEVerify API timeout")
        except requests.exceptions.HTTPError:
            try:
                err = r.json()
            except Exception:
                err = r.text[:300]
            raise Exception(f"BharatEVerify {r.status_code}: {err}")
        except requests.exceptions.RequestException as e:
            raise Exception(f"BharatEVerify request failed: {str(e)}")

    # ═══════════════════════════════════════════════════════
    # WALLET BALANCE
    # ═══════════════════════════════════════════════════════
    def get_wallet_balance(self) -> Dict[str, Any]:
        """POST /api/v1/get-balance"""
        try:
            data = self._request("POST", "/api/v1/get-balance")
            
            # Agar provider ne status False bheja hai (API Error)
            if isinstance(data, dict) and data.get("status") is False:
                return {"success": False, "message": data.get("message"), "balance": 0.0}

            if isinstance(data, dict):
                for key in ("wallet", "balance", "closing_balance", "wallet_balance", "available_balance", "amount"):
                    if key in data:
                        bal = _parse_amount(data[key])
                        if bal is not None:
                            return {"success": True, "balance": bal, "message": "OK"}

                bal = self._find_balance(data)
                if bal is not None:
                    return {"success": True, "balance": bal, "message": "OK"}

            return {"success": False, "message": "Could not parse balance", "balance": 0.0}
        except Exception as e:
            logger.exception("Failed to fetch wallet: %s", e)
            return {"success": False, "message": str(e), "balance": 0.0}

    def _find_balance(self, obj, depth: int = 0) -> Optional[float]:
        if depth > 5:
            return None
        if isinstance(obj, dict):
            for key in ("wallet", "balance", "closing_balance",
                        "wallet_balance", "available_balance", "amount", "credit"):
                if key in obj:
                    parsed = _parse_amount(obj[key])
                    if parsed is not None:
                        return parsed
            for v in obj.values():
                found = self._find_balance(v, depth + 1)
                if found is not None:
                    return found
        elif isinstance(obj, list) and obj:
            return self._find_balance(obj[0], depth + 1)
        return None

    # ═══════════════════════════════════════════════════════
    # PAN
    # ═══════════════════════════════════════════════════════
    def verify_pan(self, pan: str, name: Optional[str] = None) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/get-pan-details",
            json_body={"pan": pan.upper(), "name": name},
        )

    # ═══════════════════════════════════════════════════════
    # AADHAAR
    # ═══════════════════════════════════════════════════════
    def verify_aadhaar(self, digits: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v4/aadhaar-validation",
            json_body={"id_number": digits},
        )

    # ═══════════════════════════════════════════════════════
    # GSTIN
    # ═══════════════════════════════════════════════════════
    def verify_gstin(self, gstin: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/get-gst-basic",
            json_body={"gst_number": gstin.upper()},
        )

    # ═══════════════════════════════════════════════════════
    # BANK
    # ═══════════════════════════════════════════════════════
    def verify_bank(self, account_number: str, ifsc: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v2/account-verification/verify",
            json_body={"account_number": account_number, "ifsc_code": ifsc.upper()},
        )

    # ═══════════════════════════════════════════════════════
    # CREDIT BUREAU
    # ═══════════════════════════════════════════════════════
    def verify_credit_bureau(self, pan: str, name: str, mobile: str) -> Dict[str, Any]:
        return self._request(
            "POST",
            "/api/v7/cibil-bureau-report",
            json_body={"pan": pan.upper(), "fullname": name, "mobile": mobile, "consent": "Y"},
        )


bharat_verify_client = BharatVerifyClient()