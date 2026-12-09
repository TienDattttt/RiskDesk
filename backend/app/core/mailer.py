"""Optional SMTP delivery for account onboarding invites and password-reset links."""

import logging
import smtplib
import ssl
import re
from html import escape
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr

from app.core.config import Settings
from app.core.otp_delivery import reserve_otp_delivery
from app.core.smtp_secret import read_smtp_password

logger = logging.getLogger(__name__)


def _build_link(settings: Settings, route_fragment: str, token: str) -> str:
    base = (settings.app_public_url or "").rstrip("/")
    return f"{base}/#{route_fragment}?token={token}" if base else f"#{route_fragment}?token={token}"


def send_email(settings: Settings, *, to_email: str, subject: str, body_text: str, body_html: str | None = None, purpose: str | None = None) -> bool:
    """Send a plaintext email via configured SMTP; returns False if unconfigured or delivery fails."""
    if not settings.smtp_configured:
        return False
    if purpose in {'password_reset', 'password_change'} and getattr(settings, 'env', 'test') == 'production':
        if not reserve_otp_delivery(settings, to_email):
            logger.warning("otp_mail_delivery_limited_or_unavailable")
            return False
    sender = (settings.smtp_from_email or settings.smtp_username or "").strip()
    message = EmailMessage()
    message["From"] = formataddr((getattr(settings, 'smtp_from_name', 'RiskDesk'), sender))
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body_text)
    if body_html:
        message.add_alternative(body_html, subtype="html")
    if purpose:
        message['X-RiskDesk-Purpose'] = purpose

    host = (settings.smtp_host or "").strip()
    try:
        password = (read_smtp_password(settings.smtp_password_file) if getattr(settings, "smtp_password_file", None) else
                    settings.smtp_password.get_secret_value() if settings.smtp_password else None)
        if settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(host, settings.smtp_port, timeout=settings.smtp_timeout_seconds, context=ssl.create_default_context()) as client:
                if settings.smtp_username and password is not None:
                    client.login(settings.smtp_username, password)
                client.send_message(message)
        else:
            with smtplib.SMTP(host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as client:
                if settings.smtp_use_tls:
                    client.starttls(context=ssl.create_default_context())
                if settings.smtp_username and password is not None:
                    client.login(settings.smtp_username, password)
                client.send_message(message)
        return True
    except (smtplib.SMTPException, OSError, ValueError):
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


def send_password_otp_email(settings: Settings, *, to_email: str, full_name: str, otp: str, purpose: str) -> bool:
    """OTP exists only in memory and the intended email, never in application logs."""
    if purpose not in {'password_reset', 'password_change'} or not re.fullmatch(r'[0-9]{6}', otp):
        raise ValueError('Invalid password verification message')
    action = 'đặt lại mật khẩu' if purpose == 'password_reset' else 'đổi mật khẩu'
    text = (
        f'Chào {full_name},\n\nBạn vừa yêu cầu {action} tài khoản RiskDesk.\n\n'
        f'Mã xác nhận của bạn: {otp}\n\n'
        'Mã có hiệu lực trong 5 phút và chỉ sử dụng một lần. '
        'Không chia sẻ mã với bất kỳ ai, kể cả người tự nhận là nhân viên hỗ trợ.\n\n'
        'Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua thư. Mật khẩu của bạn chưa bị thay đổi.\n\n'
        'Trân trọng,\nRiskDesk'
    )
    html = (
        '<div style="max-width:560px;margin:24px auto;padding:28px;font-family:Arial,sans-serif;'
        'color:#20332a;background:#f5f7f3;border:1px solid #dbe3d9;border-radius:16px">'
        '<div style="font-size:22px;font-weight:700;color:#225c42">RiskDesk</div>'
        f'<h1 style="font-size:21px;margin-top:28px">Mã xác nhận {action}</h1>'
        f'<p>Chào {escape(full_name)},</p><p>Bạn vừa yêu cầu {action} tài khoản RiskDesk.</p>'
        f'<p style="font-size:34px;letter-spacing:7px;font-weight:700;padding:18px 12px;'
        f'background:#fff;border-radius:10px;text-align:center">{otp}</p>'
        '<p>Mã có hiệu lực trong <strong>5 phút</strong> và chỉ dùng một lần.</p>'
        '<p>Không chia sẻ mã với bất kỳ ai, kể cả người tự nhận là nhân viên hỗ trợ.</p>'
        '<p>Nếu bạn không thực hiện yêu cầu này, hãy bỏ qua thư. Mật khẩu của bạn chưa bị thay đổi.</p>'
        '<p style="margin-top:26px">Trân trọng,<br><strong>RiskDesk</strong></p></div>'
    )
    return send_email(settings, to_email=to_email, subject=f'RiskDesk – Mã xác nhận {action}', body_text=text, body_html=html, purpose=purpose)


def send_password_recovery_guidance(settings: Settings, *, to_email: str, full_name: str) -> bool:
    """Admin help message contains no password reset token or credential bypass."""
    base = (settings.app_public_url or '').rstrip('/')
    link = base + '/#/forgot-password'
    text = (f'Chào {full_name},\n\nĐể đặt lại mật khẩu RiskDesk, hãy mở mục Quên mật khẩu, '
            f'nhập email đã đăng ký và xác nhận mã được gửi tới hộp thư của bạn:\n{link}\n\n'
            'RiskDesk không gửi mật khẩu và không yêu cầu bạn chia sẻ mã xác nhận.\n\nTrân trọng,\nRiskDesk')
    return send_email(settings, to_email=to_email, subject='RiskDesk – Hướng dẫn đặt lại mật khẩu', body_text=text, purpose='password_guidance')
