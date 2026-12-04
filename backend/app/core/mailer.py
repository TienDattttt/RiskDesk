"""Optional SMTP delivery for account onboarding invites and password-reset links."""

import logging
import smtplib
from datetime import datetime
from email.message import EmailMessage

from app.core.config import Settings

logger = logging.getLogger(__name__)


def _build_link(settings: Settings, route_fragment: str, token: str) -> str:
    base = (settings.app_public_url or "").rstrip("/")
    return f"{base}/#{route_fragment}?token={token}" if base else f"#{route_fragment}?token={token}"


def send_email(settings: Settings, *, to_email: str, subject: str, body_text: str) -> bool:
    """Send a plaintext email via configured SMTP; returns False if unconfigured or delivery fails."""
    if not settings.smtp_configured:
        return False
    sender = (settings.smtp_from_email or settings.smtp_username or "").strip()
    message = EmailMessage()
    message["From"] = sender
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body_text)

    host = (settings.smtp_host or "").strip()
    try:
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as client:
                if settings.smtp_username and settings.smtp_password is not None:
                    client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                client.send_message(message)
        else:
            with smtplib.SMTP(host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as client:
                if settings.smtp_use_tls:
                    client.starttls()
                if settings.smtp_username and settings.smtp_password is not None:
                    client.login(settings.smtp_username, settings.smtp_password.get_secret_value())
                client.send_message(message)
        return True
    except (smtplib.SMTPException, OSError):
        logger.warning("smtp_send_failed")
        return False


def send_invite_email(
    settings: Settings, *, to_email: str, full_name: str, token: str, expires_at: datetime,
) -> bool:
    link = _build_link(settings, "/activate", token)
    body = (
        f"Hello {full_name},\n\n"
        f"Your RiskDesk account has been provisioned. Activate your account using the link below:\n"
        f"{link}\n\n"
        f"This link expires at {expires_at.isoformat()} UTC.\n"
    )
    return send_email(settings, to_email=to_email, subject="Activate your RiskDesk account", body_text=body)


def send_password_reset_email(
    settings: Settings, *, to_email: str, full_name: str, token: str, expires_at: datetime,
) -> bool:
    link = _build_link(settings, "/reset-password", token)
    body = (
        f"Hello {full_name},\n\n"
        f"A password reset was requested for your RiskDesk account. Set a new password using the link below:\n"
        f"{link}\n\n"
        f"This link expires at {expires_at.isoformat()} UTC.\n"
    )
    return send_email(settings, to_email=to_email, subject="Reset your RiskDesk password", body_text=body)
