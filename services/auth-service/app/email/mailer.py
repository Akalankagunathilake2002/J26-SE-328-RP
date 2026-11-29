"""Sends email over SMTP (Gmail or any provider with STARTTLS). Sending runs in a worker thread so requests
don't wait on the mail server, and a failure is logged, never shown to the user: a reset request answers the
same whether or not the email exists or the mail server is down."""
import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from app.config.settings import Settings

logger = logging.getLogger("auth-service.email")


def _send(settings: Settings, to: str, subject: str, text: str, html: str) -> None:
    message = EmailMessage()
    sender = settings.smtp_from or settings.smtp_user
    message["From"] = formataddr((settings.smtp_from_name, sender))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)


async def send_email(settings: Settings, to: str, subject: str, text: str, html: str) -> bool:
    if not settings.smtp_host:
        logger.warning("Email not sent (SMTP_HOST is not set): %r to %s", subject, to)
        return False
    try:
        await asyncio.to_thread(_send, settings, to, subject, text, html)
        logger.info("Email sent: %r to %s", subject, to)
        return True
    except Exception as exc:  # noqa: BLE001 - never surface mail problems to the requester
        logger.error("Email failed: %r to %s: %s", subject, to, exc)
        return False
