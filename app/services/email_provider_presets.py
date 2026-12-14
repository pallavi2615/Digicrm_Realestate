"""Editable SMTP/IMAP presets for tenant email configuration.

These values are convenience defaults, not guarantees that a mailbox permits
password-based access. Provider/account policies and data-centre settings win.
"""

from copy import deepcopy
from typing import Any


_EMAIL_PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "gmail": {
        "provider": "gmail",
        "label": "Gmail / Google Workspace",
        "smtp": {
            "host": "smtp.gmail.com",
            "port": 587,
            "encryption": "tls",
        },
        "imap": {
            "host": "imap.gmail.com",
            "port": 993,
            "encryption": "ssl",
        },
        "authentication": {
            "smtp": "password_or_app_password_or_oauth2",
            "imap": "password_or_app_password_or_oauth2",
        },
        "notes": [
            "SMTP port 587 uses STARTTLS; port 465 with SSL/TLS is also supported by Google.",
            "IMAP uses SSL/TLS on port 993.",
            "For password-based access, an App Password may be required; account security policy can require OAuth2 instead.",
            "IMAP access must be enabled for the mailbox where required.",
        ],
        "documentation_url": "https://developers.google.com/workspace/gmail/imap/imap-smtp",
    },
    "outlook": {
        "provider": "outlook",
        "label": "Outlook / Microsoft 365",
        "smtp": {
            "host": "smtp.office365.com",
            "port": 587,
            "encryption": "tls",
        },
        "imap": {
            "host": "outlook.office365.com",
            "port": 993,
            "encryption": "ssl",
        },
        "authentication": {
            "smtp": "oauth2_or_tenant_permitted_smtp_auth",
            "imap": "oauth2",
        },
        "notes": [
            "These are Microsoft 365 / Exchange Online server defaults; personal Outlook.com accounts may use different SMTP settings.",
            "Microsoft requires Modern Authentication (OAuth2) for Outlook.com IMAP. Exchange Online IMAP also requires OAuth2-capable clients.",
            "SMTP AUTH may be disabled by the Microsoft 365 administrator or tenant policy.",
            "The current DigiCRM username/password mail flow does not implement Microsoft OAuth2; successful verification is not guaranteed until OAuth2 support is added where required.",
        ],
        "documentation_url": "https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/pop3-and-imap4/pop3-and-imap4",
    },
    "zoho": {
        "provider": "zoho",
        "label": "Zoho Mail",
        "smtp": {
            "host": "smtp.zoho.com",
            "port": 587,
            "encryption": "tls",
        },
        "imap": {
            "host": "imap.zoho.com",
            "port": 993,
            "encryption": "ssl",
        },
        "authentication": {
            "smtp": "password_or_app_password",
            "imap": "password_or_app_password",
        },
        "notes": [
            "These are common Zoho defaults for personal/free-account configurations.",
            "Paid organization accounts may use imappro.zoho.com and smtppro.zoho.com.",
            "Zoho server names vary by account type and data centre. Confirm the exact values in the Zoho Mail account's Server Configuration Details before connecting.",
            "An application-specific password may be required when two-factor authentication is enabled.",
        ],
        "documentation_url": "https://www.zoho.com/mail/help/imap-access.html",
    },
    "other": {
        "provider": "other",
        "label": "Other email provider",
        "smtp": {
            "host": "",
            "port": None,
            "encryption": "tls",
        },
        "imap": {
            "host": "",
            "port": None,
            "encryption": "ssl",
        },
        "authentication": {
            "smtp": "provider_specific",
            "imap": "provider_specific",
        },
        "notes": [
            "Enter the SMTP and IMAP server settings supplied by your email provider or administrator.",
            "All server, port, and encryption fields are editable.",
        ],
        "documentation_url": None,
    },
}


def list_email_provider_presets() -> list[dict[str, Any]]:
    """Return all supported provider presets as independent dictionaries."""
    return [deepcopy(preset) for preset in _EMAIL_PROVIDER_PRESETS.values()]


def get_email_provider_preset(provider: str) -> dict[str, Any]:
    """Return one provider preset; raises ValueError for unknown providers."""
    if not isinstance(provider, str):
        raise ValueError("Email provider must be a string.")

    normalized = provider.strip().lower()
    try:
        return deepcopy(_EMAIL_PROVIDER_PRESETS[normalized])
    except KeyError as exc:
        raise ValueError(f"Unsupported email provider: {normalized}") from exc
