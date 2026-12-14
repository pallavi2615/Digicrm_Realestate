
import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


def _get_fernet() -> Fernet:
    """
    Return a Fernet instance using the dedicated communication
    encryption key configured in the backend environment.
    """
    key = settings.COMMUNICATION_ENCRYPTION_KEY

    if not key or not key.strip():
        raise RuntimeError(
            "COMMUNICATION_ENCRYPTION_KEY is not configured. "
            "Set it in the backend environment before using "
            "communication credential encryption."
        )

    try:
        return Fernet(key.strip().encode("utf-8"))
    except (ValueError, TypeError) as exc:
        raise RuntimeError(
            "COMMUNICATION_ENCRYPTION_KEY is invalid. "
            "Provide a valid Fernet key."
        ) from exc


def encrypt_credentials(credentials: dict[str, Any]) -> str:
    """
    Encrypt a dictionary containing provider credentials.

    Returns a Fernet-encrypted token as a string.
    Credentials are never stored or returned in plaintext.
    """
    if not isinstance(credentials, dict):
        raise TypeError("Credentials must be provided as a dictionary.")

    try:
        credentials_json = json.dumps(
            credentials,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "Credentials could not be serialized to JSON."
        ) from exc

    fernet = _get_fernet()

    encrypted = fernet.encrypt(credentials_json.encode("utf-8"))

    return encrypted.decode("utf-8")


def decrypt_credentials(encrypted_credentials: str) -> dict[str, Any]:
    """
    Decrypt a Fernet token and return the original credentials dictionary.

    Raises a clear error if the token is invalid, corrupted,
    or was encrypted with a different key.
    """
    if not isinstance(encrypted_credentials, str):
        raise TypeError("Encrypted credentials must be a string.")

    if not encrypted_credentials.strip():
        raise ValueError("Encrypted credentials cannot be empty.")

    fernet = _get_fernet()

    try:
        decrypted_bytes = fernet.decrypt(
            encrypted_credentials.encode("utf-8")
        )

        credentials = json.loads(decrypted_bytes.decode("utf-8"))

    except InvalidToken as exc:
        raise ValueError(
            "Credential decryption failed. The encrypted value may be "
            "invalid or may have been encrypted using a different key."
        ) from exc

    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            "Decrypted credential data is invalid or corrupted."
        ) from exc

    if not isinstance(credentials, dict):
        raise ValueError(
            "Decrypted credential data must be a JSON object."
        )

    return credentials
