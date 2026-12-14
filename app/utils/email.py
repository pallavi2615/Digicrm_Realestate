import logging
import smtplib
import ssl
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from typing import Any, Mapping, Optional

from app.core.config import settings

logger = logging.getLogger(__name__)
DEFAULT_SMTP_TIMEOUT = 20


def send_email(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: Optional[str] = None,
) -> bool:
    """SMTP se email bhejo."""
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{settings.SMTP_FROM_NAME} <{settings.SMTP_FROM_EMAIL}>"
        msg["To"] = to_email

        # Plain text version
        if text_body:
            msg.attach(MIMEText(text_body, "plain"))

        # HTML version
        msg.attach(MIMEText(html_body, "html"))

        # Send
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT) as server:
            if settings.SMTP_USE_TLS:
                server.starttls()
            server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)

        return True
    except Exception as e:
        print(f"[EMAIL ERROR] {e}")
        return False



def _tenant_smtp_values(smtp_config: Mapping[str, Any]) -> dict[str, Any]:
    """Validate and normalize explicitly supplied tenant SMTP credentials.

    Expected keys: host, port, username, password, encryption, from_email,
    and optional from_name. Encryption accepts tls/starttls, ssl/smtps, none.
    This helper intentionally does not read platform SMTP settings.
    """
    if not isinstance(smtp_config, Mapping):
        raise ValueError("Tenant SMTP configuration is required.")

    encryption = str(smtp_config.get("encryption", "tls")).strip().lower()
    if encryption in {"tls", "starttls"}:
        use_tls, use_ssl = True, False
    elif encryption in {"ssl", "smtps"}:
        use_tls, use_ssl = False, True
    elif encryption in {"none", "plain"}:
        use_tls, use_ssl = False, False
    else:
        raise ValueError("Unsupported SMTP encryption mode.")

    host = str(smtp_config.get("host") or "").strip()
    username = str(smtp_config.get("username") or "").strip()
    password = smtp_config.get("password")
    from_email = str(smtp_config.get("from_email") or username).strip()
    from_name = str(smtp_config.get("from_name") or "").strip()

    try:
        port = int(smtp_config.get("port") or 0)
    except (TypeError, ValueError):
        raise ValueError("A valid SMTP port is required.")

    if not host:
        raise ValueError("SMTP host is required.")
    if not 1 <= port <= 65535:
        raise ValueError("A valid SMTP port is required.")
    if not username or not isinstance(password, str) or not password:
        raise ValueError("Tenant SMTP username and password are required.")
    if not from_email:
        raise ValueError("Tenant sender email is required.")
    if use_ssl and use_tls:
        raise ValueError("Choose either SSL or STARTTLS, not both.")

    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "use_ssl": use_ssl,
        "use_tls": use_tls,
        "from_email": from_email,
        "from_name": from_name,
    }


def _connect_tenant_smtp(config: Mapping[str, Any]):
    """Open and authenticate an SMTP connection for a tenant."""
    context = ssl.create_default_context()
    if config["use_ssl"]:
        server = smtplib.SMTP_SSL(
            config["host"], config["port"], timeout=DEFAULT_SMTP_TIMEOUT,
            context=context,
        )
    else:
        server = smtplib.SMTP(
            config["host"], config["port"], timeout=DEFAULT_SMTP_TIMEOUT
        )
    try:
        if not config["use_ssl"]:
            server.ehlo()
            if config["use_tls"]:
                server.starttls(context=context)
                server.ehlo()
        server.login(config["username"], config["password"])
        return server
    except Exception:
        server.quit()
        raise


def send_tenant_email(
    to_email: str,
    subject: str,
    html_body: str,
    smtp_config: Mapping[str, Any],
    text_body: Optional[str] = None,
    attachment: Optional[tuple[str, str, bytes]] = None,
    headers: Optional[Mapping[str, str]] = None,
) -> bool:
    """Send a CRM email using only the supplied tenant SMTP account.

    The caller must first ensure the tenant integration is enabled and
    verified. Missing or failed tenant SMTP never falls back to platform SMTP.
    """
    server = None
    try:
        config = _tenant_smtp_values(smtp_config)
        if not to_email or not str(to_email).strip():
            raise ValueError("Recipient email is required.")

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = (
            f'{config["from_name"]} <{config["from_email"]}>'
            if config["from_name"] else config["from_email"]
        )
        msg["To"] = to_email

        # Optional RFC email-threading headers. Header names are allowlisted
        # and values reject CR/LF to prevent header injection. Existing callers
        # that omit headers retain the exact previous behavior.
        allowed_custom_headers = {"message-id", "in-reply-to", "references"}
        if headers is not None:
            if not isinstance(headers, Mapping):
                raise ValueError("Email headers must be a mapping.")
            for header_name, header_value in headers.items():
                if not isinstance(header_name, str) or header_name.strip().lower() not in allowed_custom_headers:
                    raise ValueError("Unsupported custom email header.")
                if not isinstance(header_value, str) or not header_value.strip():
                    raise ValueError("Custom email header values must be non-empty strings.")
                if "\r" in header_value or "\n" in header_value:
                    raise ValueError("Custom email header values cannot contain line breaks.")
                normalized_name = {
                    "message-id": "Message-ID",
                    "in-reply-to": "In-Reply-To",
                    "references": "References",
                }[header_name.strip().lower()]
                if normalized_name in msg:
                    raise ValueError("A custom email header cannot override a standard header.")
                msg[normalized_name] = header_value.strip()

        if text_body:
            msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body or "", "html", "utf-8"))

        if attachment is not None:
            filename, mime_type, attachment_data = attachment
            if not isinstance(attachment_data, bytes):
                raise ValueError("Email attachment data must be bytes.")
            try:
                maintype, subtype = mime_type.split(";", 1)[0].split("/", 1)
            except ValueError as exc:
                raise ValueError("A valid attachment MIME type is required.") from exc
            part = MIMEBase(maintype, subtype)
            part.set_payload(attachment_data)
            encoders.encode_base64(part)
            part.add_header(
                "Content-Disposition",
                "attachment",
                filename=filename,
            )
            msg.attach(part)

        server = _connect_tenant_smtp(config)
        server.send_message(msg)
        server.quit()
        return True
    except Exception:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
        logger.exception("[TENANT EMAIL ERROR] Tenant SMTP delivery failed.")
        return False


def verify_tenant_smtp(
    smtp_config: Mapping[str, Any],
) -> tuple[bool, Optional[str]]:
    """Verify tenant SMTP connectivity and authentication without sending mail."""
    server = None
    try:
        config = _tenant_smtp_values(smtp_config)
        server = _connect_tenant_smtp(config)
        server.quit()
        return True, None
    except Exception as exc:
        if server is not None:
            try:
                server.quit()
            except Exception:
                pass
        logger.warning(
            "[TENANT SMTP VERIFY] Verification failed: %s", type(exc).__name__
        )
        return False, (
            "SMTP verification failed. Check the host, port, encryption "
            "and login details."
        )


def send_reset_password_email(to_email: str, reset_token: str, user_name: str = "User") -> bool:
    """Password reset email bhejo."""
    reset_link = f"{settings.FRONTEND_URL}/reset-password?token={reset_token}"

    subject = "Reset Your Password - DigiCRM AI"

    html_body = f"""
    <html>
        <body style="font-family: Arial, sans-serif; max-width: 600px; margin: auto;">
            <h2 style="color: #4F46E5;">Password Reset Request</h2>
            <p>Hi {user_name},</p>
            <p>We received a request to reset your DigiCRM account password. Click the button below to create a new password.
                    </p>
            <p style="text-align: center; margin: 30px 0;">
                <a href="{reset_link}"
                   style="background: #4F46E5; color: white; padding: 12px 30px;
                          text-decoration: none; border-radius: 6px;">
                    Reset Password
                </a>
            </p>
            <p>If the button above does not work, please copy and paste the following link into your browser:</p>
            <p style="word-break: break-all; color: #666;">{reset_link}</p>
            <p><strong>Note:</strong> This link will expire in {settings.RESET_TOKEN_EXPIRE_MINUTES} minutes.</p>
            <p>If you did not request a password reset, you can safely ignore this email.</p>
            <br>
            <p>Regards,<br>DigiCRM AI Team</p>
        </body>
    </html>
    """

    text_body = f"""
    Password Reset Request

    Hi {user_name},

    Reset your password: {reset_link}

    This link will expire in {settings.RESET_TOKEN_EXPIRE_MINUTES} minutes.

    If you didn't request this, ignore this email.

    - DigiCRM AI
    """

    return send_email(to_email, subject, html_body, text_body)


def send_welcome_email(to_email: str, user_name: str, company_name: str) -> bool:
    """Welcome email after signup."""
    subject = "Welcome to DigiCRM AI"

    html_body = f"""
    <html>
        <body style="font-family: Arial, sans-serif; max-width: 600px; margin: auto;">
            <h2 style="color: #4F46E5;">Welcome to DigiCRM AI! 🎉</h2>
            <p>Hi {user_name},</p>
            <p>Your company, <strong>{company_name}</strong>, has been successfully onboarded.</p>
            <p>You can now log in to your dashboard to manage leads, proposals, and webhooks.</p>
            <p style="text-align: center; margin: 30px 0;">
                <a href="{settings.EMAIL_URL}/login"
                style="background: #4F46E5; color: white; padding: 12px 30px;
                        text-decoration: none; border-radius: 6px; display: inline-block;">
                    Go to Dashboard
                </a>
            </p>
            <p>Regards,<br>DigiCRM AI Team</p>
        </body>
    </html>
    """

    return send_email(to_email, subject, html_body)

def send_tenant_welcome_with_credentials(
    to_email: str,
    admin_name: str,
    tenant_name: str,
    temp_password: str,
    login_url: Optional[str] = None,
) -> bool:
    """
    Send welcome email to newly onboarded tenant admin with credentials.
    """
    if not login_url:
        # login_url = "https://app.digicrmai.com/auth"
        login_url = f"{settings.FRONTEND_URL}/auth"

    subject = f"Welcome to DigiCRM — Your {tenant_name} Workspace is Ready"

    html_body = f"""
    <html>
        <body style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; color: #333;">
            <h2 style="color: #4F46E5;">Welcome to DigiCRM! 🎉</h2>
            <p>Hi <strong>{admin_name}</strong>,</p>
            <p>
                Your workspace <strong>{tenant_name}</strong> has been
                successfully created. You can now log in and start
                using your CRM.
            </p>

            <div style="background: #F9FAFB; border: 1px solid #E5E7EB; border-radius: 8px;
                        padding: 20px; margin: 24px 0;">
                <h3 style="margin-top: 0; color: #111827;">Your Login Credentials</h3>
                <table style="width: 100%; font-size: 14px;">
                    <tr>
                        <td style="padding: 4px 0; color: #6B7280; width: 120px;">Login URL:</td>
                        <td style="padding: 4px 0;"><a href="{login_url}" style="color: #4F46E5;">{login_url}</a></td>
                    </tr>
                    <tr>
                        <td style="padding: 4px 0; color: #6B7280;">Email:</td>
                        <td style="padding: 4px 0;"><strong>{to_email}</strong></td>
                    </tr>
                    <tr>
                        <td style="padding: 4px 0; color: #6B7280;">Temp Password:</td>
                        <td style="padding: 4px 0;">
                            <code style="background: #E5E7EB; padding: 4px 8px;
                                         border-radius: 4px; font-size: 14px;">
                                {temp_password}
                            </code>
                        </td>
                    </tr>
                </table>
            </div>

            <p style="text-align: center; margin: 30px 0;">
                <a href="{login_url}"
                   style="background: #4F46E5; color: white; padding: 12px 30px;
                          text-decoration: none; border-radius: 6px; display: inline-block;">
                    Login to Your Workspace
                </a>
            </p>

            <div style="background: #FEF3C7; border-left: 4px solid #F59E0B;
                        padding: 12px 16px; margin: 24px 0; border-radius: 4px;">
                <strong>⚠️ Important:</strong> For security, you'll be asked
                to set a new password on your first login.
            </div>

            <p style="color: #6B7280; font-size: 13px;">
                If you did not expect this email or have any questions,
                please contact our support team.
            </p>

            <br>
            <p>Regards,<br><strong>DigiCRM AI Team</strong></p>
        </body>
    </html>
    """

    text_body = f"""
Welcome to DigiCRM!

Hi {admin_name},

Your workspace "{tenant_name}" has been created.

LOGIN CREDENTIALS
-----------------
Login URL:    {login_url}
Email:        {to_email}
Temp Password: {temp_password}

For security, you'll be asked to set a new password on first login.

— DigiCRM AI Team
"""

    return send_email(to_email, subject, html_body, text_body)


def send_proposal_email(
    to_email: str,
    client_name: str,
    proposal_title: str,
    proposal_amount: float,
    proposal_currency: str,
    company_name: str,
    sender_name: str,
    public_url: str,
    valid_until: str = None,
    message: str = None,
    smtp_config: Optional[Mapping[str, Any]] = None,
) -> bool:
    """
    Send a proposal through the proposal owner's tenant SMTP account.
    Platform SMTP is never used as a fallback for tenant communications.
    """
    subject = f"Proposal: {proposal_title} from {company_name}"

    amount_str = f"₹{proposal_amount:,.0f}" if proposal_amount else ""

    html_body = f"""
    <html>
      <body style="font-family: Arial, sans-serif; max-width: 600px; margin: auto; color: #333;">
        <h2 style="color: #4F46E5;">Proposal: {proposal_title}</h2>

        <p>Hi {client_name or 'there'},</p>

        <p>{message or f'Please find our proposal for <strong>{proposal_title}</strong>.'}</p>

        <div style="background:#F9FAFB;border:1px solid #E5E7EB;border-radius:8px;padding:20px;margin:24px 0;">
          <table style="width:100%;font-size:14px;">
            <tr>
              <td style="padding:4px 0;color:#6B7280;width:140px;">Proposal:</td>
              <td style="padding:4px 0;"><strong>{proposal_title}</strong></td>
            </tr>
            {'<tr><td style="padding:4px 0;color:#6B7280;">Amount:</td><td style="padding:4px 0;"><strong>' + amount_str + ' ' + proposal_currency + '</strong></td></tr>' if proposal_amount else ''}
            {'<tr><td style="padding:4px 0;color:#6B7280;">Valid until:</td><td style="padding:4px 0;">' + valid_until + '</td></tr>' if valid_until else ''}
          </table>
        </div>

        <p style="text-align:center;margin:30px 0;">
          <a href="{public_url}" style="background:#4F46E5;color:white;padding:12px 30px;text-decoration:none;border-radius:6px;display:inline-block;">
            View Proposal Online
          </a>
        </p>

        <p style="color:#6B7280;font-size:13px;">
          Or copy this link: <a href="{public_url}">{public_url}</a>
        </p>

        <br>
        <p>Regards,<br><strong>{sender_name}</strong><br>{company_name}</p>
      </body>
    </html>
    """

    text_body = f"""
    Proposal: {proposal_title}

    Hi {client_name or 'there'},

    {message or f'Please find our proposal.'}

    Amount: {amount_str} {proposal_currency}
    View online: {public_url}

    Regards,
    {sender_name}
    {company_name}
    """

    if not smtp_config:
        logger.error(
            "[TENANT EMAIL BLOCKED] Proposal email has no tenant SMTP configuration."
        )
        return False

    return send_tenant_email(
        to_email, subject, html_body, smtp_config, text_body
    )