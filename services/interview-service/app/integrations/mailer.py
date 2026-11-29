"""Email over SMTP (same settings as the auth service). Runs in a worker thread; failures are logged."""
import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional

from app.core.config import settings

logger = logging.getLogger("interview-service.email")


def _send(to: str, subject: str, text: str, html: str, ics: Optional[str]) -> None:
    message = EmailMessage()
    message["From"] = formataddr((settings.SMTP_FROM_NAME, settings.SMTP_FROM or settings.SMTP_USER))
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    if ics:
        message.add_attachment(ics.encode(), maintype="text", subtype="calendar", filename="interview.ics",
                               params={"method": "REQUEST"})
    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.SMTP_USER:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(message)


async def send_email(to: str, subject: str, text: str, html: str, ics: Optional[str] = None) -> bool:
    if not settings.SMTP_HOST:
        print(f"[interview-service] Email not sent (SMTP_HOST is not set): {subject!r} to {to}")
        return False
    try:
        await asyncio.to_thread(_send, to, subject, text, html, ics)
        print(f"[interview-service] Email sent: {subject!r} to {to}")
        return True
    except Exception as e:  # never fail the request because of mail
        print(f"[interview-service] Email failed: {subject!r} to {to}: {e}")
        return False
