"""Envío de emails transaccionales por SMTP (configurable por variables de entorno)."""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger("wiel.mail")


class MailNotConfigured(RuntimeError):
    pass


def is_configured() -> bool:
    s = get_settings()
    return bool(s.smtp_host and (s.smtp_from or s.smtp_user))


def send(to: str, subject: str, body: str) -> None:
    s = get_settings()
    if not is_configured():
        raise MailNotConfigured("SMTP no configurado")
    msg = EmailMessage()
    msg["From"] = s.smtp_from or s.smtp_user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    context = ssl.create_default_context()
    if s.smtp_port == 465:
        server: smtplib.SMTP = smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=10, context=context)
    else:
        server = smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=10)
        server.starttls(context=context)
    with server:
        if s.smtp_user:
            server.login(s.smtp_user, s.smtp_password)
        server.send_message(msg)
    log.info("Email enviado: %s", subject)
