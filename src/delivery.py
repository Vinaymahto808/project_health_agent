import json
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders
from pathlib import Path

import requests

from config.settings import (
    SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM,
    EMAIL_TO, SLACK_WEBHOOK_URL,
)


def send_email(subject: str, body: str, attachments: list[str] | None = None) -> str:
    if not all([SMTP_HOST, SMTP_USER, SMTP_PASSWORD, EMAIL_TO]):
        return "Email not configured. Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD, EMAIL_TO in .env"

    msg = MIMEMultipart()
    msg["From"] = SMTP_FROM or SMTP_USER
    msg["To"] = EMAIL_TO
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    for fp in (attachments or []):
        path = Path(fp)
        if not path.exists():
            continue
        with open(path, "rb") as f:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header("Content-Disposition", f"attachment; filename={path.name}")
        msg.attach(part)

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as s:
            s.starttls()
            s.login(SMTP_USER, SMTP_PASSWORD)
            s.send_message(msg)
        return f"Email sent to {EMAIL_TO}"
    except Exception as e:
        return f"Email failed: {e}"


def send_slack(message: str, attachments: list[str] | None = None) -> str:
    if not SLACK_WEBHOOK_URL:
        return "Slack not configured. Set SLACK_WEBHOOK_URL in .env"

    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": message}}]

    for fp in (attachments or []):
        path = Path(fp)
        if path.exists():
            blocks.append({
                "type": "section",
                "text": {"type": "mrkdwn", "text": f"*Attachment:* {path.name}"},
            })

    payload = {"text": message, "blocks": blocks}
    try:
        resp = requests.post(SLACK_WEBHOOK_URL, json=payload, timeout=10)
        resp.raise_for_status()
        return "Slack message sent"
    except Exception as e:
        return f"Slack failed: {e}"


def deliver_report(results: list[dict], xlsx_path: str | None = None, ppt_path: str | None = None) -> dict:
    n = len(results)
    greens = sum(1 for r in results if r.get("overall_status") == "GREEN")
    ambers = sum(1 for r in results if r.get("overall_status") == "AMBER")
    reds = sum(1 for r in results if r.get("overall_status") == "RED")

    summary = (
        f"*Project Health Report*\n"
        f"Projects: {n}  |  🟢 {greens}  |  🟡 {ambers}  |  🔴 {reds}\n\n"
    )
    for r in results:
        name = r.get("project_name", "?")
        status = r.get("overall_status", "?")
        score = r.get("overall_score", "?")
        summary += f"• {name}: {status} ({score})\n"

    attachments = [p for p in [xlsx_path, ppt_path] if p]

    email_result = send_email(
        subject=f"Project Health Report — {greens}G/{ambers}A/{reds}R",
        body=summary.replace("*", ""),
        attachments=attachments,
    )
    slack_result = send_slack(message=summary, attachments=attachments)

    return {"email": email_result, "slack": slack_result}
