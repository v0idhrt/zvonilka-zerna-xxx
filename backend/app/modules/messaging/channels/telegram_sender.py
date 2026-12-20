from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any
from uuid import uuid4

import httpx

from app.kernel.settings_models import RuntimeSettings

PyrogramSendResult = tuple[str, str, str | None, str | None]
PyrogramSender = Callable[..., Awaitable[PyrogramSendResult]]


async def deliver_telegram_pyrogram(
    session_string: str,
    recipient: str,
    message: str,
    api_id: str = "",
    api_hash: str = "",
    contact_label: str = "Поставщик",
) -> tuple[str, str, str | None, str | None]:
    """Delivers a direct personal Telegram message via Pyrogram MTProto user session (+7 phone or @username)."""
    from pyrogram import Client
    from pyrogram.types import InputPhoneContact

    resolved_api_id = (
        int(str(api_id).strip()) if (api_id and str(api_id).strip().isdigit()) else 2040
    )
    client_kwargs: dict[str, Any] = {
        "name": f"sender_{uuid4().hex[:8]}",
        "api_id": resolved_api_id,
        "session_string": session_string.strip(),
        "in_memory": True,
        "no_updates": True,
        "device_model": "Desktop",
        "system_version": "Windows 10",
        "app_version": "5.9.0 x64",
    }
    if api_hash and str(api_hash).strip():
        client_kwargs["api_hash"] = str(api_hash).strip()

    app = Client(**client_kwargs)
    await app.start()
    try:
        target: int | str
        if recipient.startswith("+"):
            imported = await app.import_contacts(
                [InputPhoneContact(phone=recipient, first_name=contact_label or "Поставщик")]
            )
            users = getattr(imported, "users", None) or []
            if not users:
                return (
                    "failed",
                    "pyrogram_mtproto",
                    None,
                    f"Номер {recipient} не зарегистрирован в Telegram или скрыт настройками приватности",
                )
            target = users[0].id
        elif recipient.startswith("@"):
            target = recipient.lstrip("@")
        elif re.fullmatch(r"-?\d+", recipient):
            target = int(recipient)
        else:
            target = recipient

        sent = await app.send_message(chat_id=target, text=message)
        return "sent", "pyrogram_mtproto", str(getattr(sent, "id", "") or ""), None
    finally:
        await app.stop()


async def _deliver_telegram_wazzup(
    recipient: str,
    message: str,
    http_client: httpx.AsyncClient,
    s: RuntimeSettings,
) -> tuple[str, str, str | None, str | None]:
    url = (s.telegram_gateway_url or "https://api.wazzup24.com/v3/message").strip()
    chat_id_clean = recipient.lstrip("@") if recipient.startswith("@") else re.sub(r"\D", "", recipient)
    resp = await http_client.post(
        url,
        headers={
            "Authorization": f"Bearer {s.telegram_gateway_token}",
            "Content-Type": "application/json",
        },
        json={
            "channelId": s.telegram_channel_id,
            "chatType": "telegram",
            "chatId": chat_id_clean,
            "text": message,
        },
    )
    if 200 <= resp.status_code < 300:
        data = resp.json() if resp.content else {}
        return "sent", "wazzup_telegram", str(data.get("messageId") or ""), None
    return (
        "failed",
        "wazzup_telegram",
        None,
        f"Telegram Wazzup HTTP {resp.status_code}: {resp.text[:200]}",
    )


async def _deliver_telegram_gateway(
    recipient: str,
    message: str,
    attempt_id: str | None,
    campaign_id: str,
    http_client: httpx.AsyncClient,
    s: RuntimeSettings,
) -> tuple[str, str, str | None, str | None]:
    headers = {"Content-Type": "application/json"}
    if s.telegram_gateway_token:
        headers["Authorization"] = f"Bearer {s.telegram_gateway_token}"
    resp = await http_client.post(
        s.telegram_gateway_url,
        headers=headers,
        json={
            "channel": "telegram",
            "recipient": recipient,
            "message": message,
            "attempt_id": attempt_id,
            "campaign_id": campaign_id,
        },
    )
    if 200 <= resp.status_code < 300:
        data = resp.json() if resp.content else {}
        return "sent", "telegram_gateway", str(data.get("message_id") or ""), None
    return (
        "failed",
        "telegram_gateway",
        None,
        f"Telegram Gateway HTTP {resp.status_code}: {resp.text[:200]}",
    )


async def _deliver_telegram_bot(
    recipient: str,
    message: str,
    campaign_id: str,
    http_client: httpx.AsyncClient,
    s: RuntimeSettings,
) -> tuple[str, str, str | None, str | None]:
    if s.telegram_bot_token:
        bot_url = f"https://api.telegram.org/bot{s.telegram_bot_token}/sendMessage"
        if not recipient.startswith("+"):
            resp = await http_client.post(
                bot_url,
                json={"chat_id": recipient, "text": message},
            )
            if 200 <= resp.status_code < 300:
                data = resp.json().get("result") or {}
                return "sent", "telegram_bot", str(data.get("message_id") or ""), None
        if s.telegram_default_chat_id:
            tg_link = (
                f"https://t.me/{recipient}"
                if recipient.startswith("+")
                else f"https://t.me/{recipient.lstrip('@')}"
            )
            relay_text = (
                f"📨 Запрос из звонка ({campaign_id}):\n"
                f"Контакт Telegram: {recipient} ({tg_link})\n\n"
                f"Текст:\n{message}"
            )
            resp = await http_client.post(
                bot_url,
                json={"chat_id": s.telegram_default_chat_id, "text": relay_text},
            )
            if 200 <= resp.status_code < 300:
                data = resp.json().get("result") or {}
                return "sent", "telegram_bot_relay", str(data.get("message_id") or ""), None
            return (
                "failed",
                "telegram_bot",
                None,
                f"Telegram Bot HTTP {resp.status_code}: {resp.text[:200]}",
            )
    return "queued_no_credentials", "outbox_queue", None, None


async def deliver_telegram(
    recipient: str,
    message: str,
    attempt_id: str | None,
    campaign_id: str,
    http_client: httpx.AsyncClient,
    creds: RuntimeSettings,
    *,
    pyrogram_sender: PyrogramSender | None = None,
) -> tuple[str, str, str | None, str | None]:
    """Delivers via native Pyrogram MTProto session, Wazzup/HTTP gateway, or Telegram Bot API."""
    if creds.telegram_session_string:
        sender = pyrogram_sender or deliver_telegram_pyrogram
        return await sender(
            session_string=creds.telegram_session_string,
            recipient=recipient,
            message=message,
            api_id=creds.telegram_api_id,
            api_hash=creds.telegram_api_hash,
        )
    if creds.telegram_channel_id and creds.telegram_gateway_token:
        return await _deliver_telegram_wazzup(recipient, message, http_client, creds)
    if creds.telegram_gateway_url:
        return await _deliver_telegram_gateway(
            recipient, message, attempt_id, campaign_id, http_client, creds
        )
    return await _deliver_telegram_bot(recipient, message, campaign_id, http_client, creds)
