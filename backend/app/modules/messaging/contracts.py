from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

CHANNEL_LABELS_RU: dict[str, str] = {
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "email": "почту",
}

FollowupChannelType = Literal["telegram", "whatsapp", "email"]
FollowupMessageStatusType = Literal["sent", "queued_no_credentials", "failed"]


class FollowupMessageRecord(BaseModel):
    id: str
    attempt_id: str | None = None
    campaign_id: str = "agro-procurement-default"
    messaging_profile_id: str | None = None
    channel: FollowupChannelType
    raw_recipient: str
    normalized_recipient: str
    subject: str | None = None
    message: str
    status: FollowupMessageStatusType
    provider: str
    provider_message_id: str | None = None
    error: str | None = None
    idempotency_key: str | None = None
    created_at: str
    sent_at: str | None = None


class SendFollowupRequest(BaseModel):
    campaign_id: str = "agro-procurement-default"
    attempt_id: str | None = None
    messaging_profile_id: str | None = None
    channel: FollowupChannelType
    recipient: str
    fallback_phone: str | None = None
    subject: str | None = None
    message: str


class MessengerAccountProfile(BaseModel):
    """Per-manager dedicated sender account profile (falls back to global Settings when fields are empty)."""

    id: str
    name: str
    agent_id: str | None = None
    telegram_session_string: str = ""
    telegram_api_id: str = ""
    telegram_api_hash: str = ""
    telegram_bot_token: str = ""
    telegram_default_chat_id: str = ""
    telegram_gateway_url: str = ""
    telegram_gateway_token: str = ""
    telegram_channel_id: str = ""
    whatsapp_provider: str = "green_api"
    whatsapp_instance_id: str = ""
    whatsapp_api_token: str = ""
    whatsapp_api_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = ""
    created_at: str = ""
    updated_at: str = ""


class MessengerAccountProfileUpsert(BaseModel):
    id: str | None = None
    name: str
    agent_id: str | None = None
    telegram_session_string: str | None = None
    telegram_api_id: str | None = None
    telegram_api_hash: str | None = None
    telegram_bot_token: str | None = None
    telegram_default_chat_id: str | None = None
    telegram_gateway_url: str | None = None
    telegram_gateway_token: str | None = None
    telegram_channel_id: str | None = None
    whatsapp_provider: str | None = None
    whatsapp_instance_id: str | None = None
    whatsapp_api_token: str | None = None
    whatsapp_api_url: str | None = None
    smtp_host: str | None = None
    smtp_port: int | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None


class MessengerAccountProfilePublic(BaseModel):
    """Safe public representation of a per-manager profile without leaking raw secrets/sessions."""

    id: str
    name: str
    agent_id: str | None = None
    telegram_configured: bool
    telegram_mode: str
    telegram_default_chat_id: str | None = None
    whatsapp_configured: bool
    whatsapp_provider: str = "green_api"
    whatsapp_instance_id: str | None = None
    whatsapp_api_url: str | None = None
    email_configured: bool
    smtp_host: str | None = None
    smtp_port: int = 465
    smtp_user: str | None = None
    smtp_from_email: str | None = None
    created_at: str = ""
    updated_at: str = ""
