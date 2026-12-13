"""
Email module. Mirrors the simulated-gateway pattern in app/gateway.py:
if MAIL_SERVER is configured (via environment variables — see
app/config.py) a real message is sent over SMTP; otherwise the email
is "sent" by writing it to the EmailLog table, so the confirmed-fraud
workflow (and its tests) don't depend on having real mail credentials
to demonstrate the behaviour.
"""
import smtplib
from email.message import EmailMessage as MimeEmailMessage

from flask import current_app

from app.extensions import db
from app.models import EmailLog


def send_email(to_email: str, subject: str, body: str) -> EmailLog:
    server = current_app.config.get("MAIL_SERVER", "")

    status = "simulated"
    if server:
        try:
            msg = MimeEmailMessage()
            msg["Subject"] = subject
            msg["From"] = current_app.config["MAIL_DEFAULT_SENDER"]
            msg["To"] = to_email
            msg.set_content(body)

            with smtplib.SMTP(server, current_app.config["MAIL_PORT"], timeout=10) as smtp:
                if current_app.config.get("MAIL_USE_TLS"):
                    smtp.starttls()
                username = current_app.config.get("MAIL_USERNAME")
                if username:
                    smtp.login(username, current_app.config.get("MAIL_PASSWORD", ""))
                smtp.send_message(msg)
            status = "sent"
        except Exception:
            status = "failed"

    log = EmailLog(to_email=to_email, subject=subject, body=body, status=status)
    db.session.add(log)
    db.session.commit()
    return log
