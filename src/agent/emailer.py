"""Send an alert email via SMTP, or dry-run to outbox/ when SMTP_HOST is unset."""
import os, smtplib, pathlib, datetime
from email.message import EmailMessage

def send_alert(subject: str, body: str) -> str:
    msg = EmailMessage()
    msg["Subject"], msg["From"] = subject, os.getenv("ALERT_FROM", "bi-agent@example.com")
    msg["To"] = os.getenv("ALERT_TO", "manager@example.com"); msg.set_content(body)
    host = os.getenv("SMTP_HOST")
    if not host:
        p = pathlib.Path("outbox"); p.mkdir(exist_ok=True)
        f = p / f"alert_{datetime.datetime.now():%Y%m%d_%H%M%S}.txt"; f.write_text(str(msg)); return f"dry-run -> {f}"
    with smtplib.SMTP(host, int(os.getenv("SMTP_PORT", 587))) as s:
        s.starttls(); s.login(os.getenv("SMTP_USER", ""), os.getenv("SMTP_PASS", "")); s.send_message(msg)
    return f"sent to {msg['To']}"
