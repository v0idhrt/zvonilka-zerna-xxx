from __future__ import annotations

import re

import httpx

from app.kernel.settings_models import RuntimeSettings

_MissingCreds = tuple[str, str, str | None, str | None]


async def _deliver_green_api(
    recipient_e164: str, message: str, http_client: httpx.AsyncClient, s: RuntimeSettings,
) -> _MissingCreds:
    if not (s.whatsapp_instance_id and s.whatsapp_api_token):
        return "queued_no_credentials", "outbox_queue", None, None
    digits = re.sub(r"\D", "", recipient_e164)
    base = (s.whatsapp_api_url or "https://api.green-api.com").rstrip("/")
    url = f"{base}/waInstance{s.whatsapp_instance_id}/sendMessage/{s.whatsapp_api_token}"
    resp = await http_client.post(url, json={"chatId": f"{digits}@c.us", "message": message})
    if 200 <= resp.status_code < 300:
        data = resp.json() if resp.content else {}
        return "sent", "green_api", str(data.get("idMessage") or ""), None
    return "failed", "green_api", None, f"Green-API HTTP {resp.status_code}: {resp.text[:200]}"


async def _deliver_cloud_api(
    recipient_e164: str, message: str, http_client: httpx.AsyncClient, s: RuntimeSettings,
) -> _MissingCreds:
    if not (s.whatsapp_instance_id and s.whatsapp_api_token):
        return "queued_no_credentials", "outbox_queue", None, None
    digits = re.sub(r"\D", "", recipient_e164)
    url = f"https://graph.facebook.com/v21.0/{s.whatsapp_instance_id}/messages"
    headers = {
        "Authorization": f"Bearer {s.whatsapp_api_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp", "to": digits, "type": "text",
        "text": {"body": message},
    }
    resp = await http_client.post(url, headers=headers, json=payload)
    if 200 <= resp.status_code < 300:
        data = resp.json() if resp.content else {}
        msgs = data.get("messages") or []
        mid = str(msgs[0].get("id")) if msgs and isinstance(msgs[0], dict) else ""
        return "sent", "cloud_api", mid, None
    return "failed", "cloud_api", None, f"WhatsApp Cloud API HTTP {resp.status_code}: {resp.text[:200]}"


async def _deliver_wazzup(
    recipient_e164: str, message: str, http_client: httpx.AsyncClient, s: RuntimeSettings,
) -> _MissingCreds:
    if not (s.whatsapp_instance_id and s.whatsapp_api_token):
        return "queued_no_credentials", "outbox_queue", None, None
    digits = re.sub(r"\D", "", recipient_e164)
    url = (s.whatsapp_api_url or "https://api.wazzup24.com/v3/message").strip()
    headers = {
        "Authorization": f"Bearer {s.whatsapp_api_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "channelId": s.whatsapp_instance_id, "chatType": "whatsapp",
        "chatId": digits, "text": message,
    }
    resp = await http_client.post(url, headers=headers, json=payload)
    if 200 <= resp.status_code < 300:
        data = resp.json() if resp.content else {}
        return "sent", "wazzup", str(data.get("messageId") or ""), None
    return "failed", "wazzup", None, f"Wazzup HTTP {resp.status_code}: {resp.text[:200]}"


async def _deliver_webhook(
    recipient_e164: str, message: str, attempt_id: str | None, campaign_id: str,
    http_client: httpx.AsyncClient, s: RuntimeSettings,
) -> _MissingCreds:
    if not s.whatsapp_api_url:
        return "queued_no_credentials", "outbox_queue", None, None
    digits = re.sub(r"\D", "", recipient_e164)
    headers = {"Content-Type": "application/json"}
    if s.whatsapp_api_token:
        headers["Authorization"] = f"Bearer {s.whatsapp_api_token}"
    payload = {
        "channel": "whatsapp", "recipient": recipient_e164, "phone_digits": digits,
        "message": message, "attempt_id": attempt_id, "campaign_id": campaign_id,
    }
    resp = await http_client.post(s.whatsapp_api_url, headers=headers, json=payload)
    if 200 <= resp.status_code < 300:
        return "sent", "webhook", None, None
    return "failed", "webhook", None, f"Webhook HTTP {resp.status_code}: {resp.text[:200]}"


async def deliver_whatsapp(
    recipient_e164: str, message: str, attempt_id: str | None, campaign_id: str,
    http_client: httpx.AsyncClient, creds: RuntimeSettings,
) -> tuple[str, str, str | None, str | None]:
    """Returns (status, provider_used, provider_message_id, error)."""
    provider = (creds.whatsapp_provider or "green_api").strip().lower()
    if provider == "green_api":
        return await _deliver_green_api(recipient_e164, message, http_client, creds)
    if provider == "cloud_api":
        return await _deliver_cloud_api(recipient_e164, message, http_client, creds)
    if provider == "wazzup":
        return await _deliver_wazzup(recipient_e164, message, http_client, creds)
    return await _deliver_webhook(
        recipient_e164, message, attempt_id, campaign_id, http_client, creds
    )
