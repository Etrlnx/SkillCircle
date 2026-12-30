"""Outgoing email: only codes are ever sent. Needs SMTP_HOST (plus SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM)."""
import os
import smtplib
import ssl
from email.message import EmailMessage
from threading import Thread

from flask import current_app

FAILURES = (OSError, smtplib.SMTPException)


def mail_ready():
    return bool(os.environ.get("SMTP_HOST"))


def send_mail(address, subject, text):
    """Send now. Raises one of FAILURES if it can't."""
    message = EmailMessage()
    message["Subject"], message["To"] = subject, address
    message["From"] = os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER", "")
    message.set_content(text)
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587)), timeout=15) as server:
        server.starttls(context=ssl.create_default_context())  # or a fake server could read the password
        if os.environ.get("SMTP_USER"):
            server.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        server.send_message(message)


def send_later(address, subject, text):
    """Send in the background, so the time an answer takes doesn't show whether an email went out."""
    logger = current_app.logger

    def work():
        try:
            send_mail(address, subject, text)
        except FAILURES as e:
            logger.warning("email failed: %s", type(e).__name__)

    Thread(target=work, daemon=True).start()
