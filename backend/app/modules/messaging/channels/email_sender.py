from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage

import httpx

from app.kernel.settings_models import RuntimeSettings


def send_smtp_sync(
    host: str,
    port: int,
    user: str,
    password: str,
    from_email: str,
    to_email: str,
    subject: str,
    body: str,
) -> None:
    msg = EmailMessage()
    msg["From"] = from_email or user
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)

    if port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=12) as server:
            server.login(user, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=12) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(user, password)
            server.send_message(msg)


async def deliver_email(
    recipient: str,
    subject: str,
    body: str,
    http_client: httpx.AsyncClient,
    creds: RuntimeSettings,
) -> tuple[str, str, str | None, str | None]:
    """Delivers email via Resend REST API or SMTP; returns (status, provider, provider_message_id, error)."""
    password = creds.smtp_password.strip()
    is_resend = password.startswith("re_") or creds.smtp_host.strip().lower() in {
        "smtp.resend.com",
        "api.resend.com",
        "resend",
    }
    from_addr = (
        creds.smtp_from_email.strip()
        or (creds.smtp_user.strip() if "@" in creds.smtp_user else "")
        or ("onboarding@resend.dev" if is_resend else "")
    )
    if is_resend and password and from_addr:
        try:
            resp = await http_client.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {password}",
                    "Content-Type": "application/json",
                },
                json={
                    "from": from_addr,
                    "to": [recipient],
                    "subject": subject,
                    "text": body,
                },
            )
            if 200 <= resp.status_code < 300:
                data = resp.json() if resp.content else {}
                return "sent", "resend_api", str(data.get("id") or ""), None
            return (
                "failed",
                "resend_api",
                None,
                f"Resend HTTP {resp.status_code}: {resp.text[:200]}",
            )
        except Exception as exc:
            return "failed", "resend_api", None, f"Resend error: {exc}"

    if creds.smtp_host and creds.smtp_user and creds.smtp_password:
        try:
            await asyncio.to_thread(
                send_smtp_sync,
                creds.smtp_host,
                creds.smtp_port,
                creds.smtp_user,
                creds.smtp_password,
                creds.smtp_from_email or creds.smtp_user,
                recipient,
                subject,
                body,
            )
            return "sent", "smtp", None, None
        except Exception as exc:
            return "failed", "smtp", None, f"SMTP error: {exc}"

    return "queued_no_credentials", "outbox_queue", None, None
