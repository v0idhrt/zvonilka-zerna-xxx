from __future__ import annotations

from typing import Any

from app.kernel.settings_models import RuntimeSettings
from app.modules.messaging.contracts import (
    FollowupMessageRecord,
    MessengerAccountProfile,
    MessengerAccountProfilePublic,
)


def resolve_effective_messaging_creds(
    settings: RuntimeSettings,
    profile: MessengerAccountProfile | None = None,
) -> tuple[RuntimeSettings, str | None]:
    """Applies per-manager profile overrides channel-by-channel onto a copy of global settings."""
    base = settings.model_copy()
    if profile is None:
        return base, None

    if (
        profile.telegram_session_string
        or profile.telegram_bot_token
        or profile.telegram_gateway_url
        or (profile.telegram_channel_id and profile.telegram_gateway_token)
    ):
        base.telegram_session_string = profile.telegram_session_string
        base.telegram_api_id = profile.telegram_api_id
        base.telegram_api_hash = profile.telegram_api_hash
        base.telegram_bot_token = profile.telegram_bot_token
        base.telegram_default_chat_id = profile.telegram_default_chat_id
        base.telegram_gateway_url = profile.telegram_gateway_url
        base.telegram_gateway_token = profile.telegram_gateway_token
        base.telegram_channel_id = profile.telegram_channel_id

    if (profile.whatsapp_instance_id and profile.whatsapp_api_token) or profile.whatsapp_api_url:
        base.whatsapp_provider = profile.whatsapp_provider or "green_api"
        base.whatsapp_instance_id = profile.whatsapp_instance_id
        base.whatsapp_api_token = profile.whatsapp_api_token
        base.whatsapp_api_url = profile.whatsapp_api_url

    if profile.smtp_host and profile.smtp_user and profile.smtp_password:
        base.smtp_host = profile.smtp_host
        base.smtp_port = profile.smtp_port
        base.smtp_user = profile.smtp_user
        base.smtp_password = profile.smtp_password
        base.smtp_from_email = profile.smtp_from_email

    return base, profile.id


def to_public_messaging_profile(p: MessengerAccountProfile) -> MessengerAccountProfilePublic:
    tg_mode = (
        "pyrogram_mtproto"
        if p.telegram_session_string
        else "wazzup"
        if (p.telegram_channel_id and p.telegram_gateway_token)
        else "gateway"
        if p.telegram_gateway_url
        else "bot_api"
        if p.telegram_bot_token
        else "unconfigured"
    )
    return MessengerAccountProfilePublic(
        id=p.id,
        name=p.name,
        agent_id=p.agent_id,
        telegram_configured=tg_mode != "unconfigured",
        telegram_mode=tg_mode,
        telegram_default_chat_id=p.telegram_default_chat_id or None,
        whatsapp_configured=bool(
            (p.whatsapp_instance_id and p.whatsapp_api_token) or p.whatsapp_api_url
        ),
        whatsapp_provider=p.whatsapp_provider or "green_api",
        whatsapp_instance_id=p.whatsapp_instance_id or None,
        whatsapp_api_url=p.whatsapp_api_url or None,
        email_configured=bool(p.smtp_host and p.smtp_user and p.smtp_password),
        smtp_host=p.smtp_host or None,
        smtp_port=p.smtp_port,
        smtp_user=p.smtp_user or None,
        smtp_from_email=p.smtp_from_email or p.smtp_user or None,
        created_at=p.created_at,
        updated_at=p.updated_at,
    )


def compute_channels_status(
    settings: RuntimeSettings,
    profiles: list[MessengerAccountProfile],
    messages: list[FollowupMessageRecord] | None = None,
) -> dict[str, Any]:
    s = settings
    all_msgs = messages or []
    public_profiles = [to_public_messaging_profile(p).model_dump() for p in profiles]
    return {
        "telegram": {
            "configured": bool(
                s.telegram_session_string
                or s.telegram_bot_token
                or (s.telegram_gateway_url and s.telegram_gateway_token)
                or (s.telegram_channel_id and s.telegram_gateway_token)
            ),
            "mode": (
                "pyrogram_mtproto"
                if s.telegram_session_string
                else "wazzup"
                if (s.telegram_channel_id and s.telegram_gateway_token)
                else "gateway"
                if s.telegram_gateway_url
                else "bot_api"
                if s.telegram_bot_token
                else "outbox_queue"
            ),
            "default_chat_id": s.telegram_default_chat_id or None,
            "gateway_url": s.telegram_gateway_url or None,
        },
        "whatsapp": {
            "configured": bool(
                (s.whatsapp_instance_id and s.whatsapp_api_token) or s.whatsapp_api_url
            ),
            "provider": s.whatsapp_provider or "green_api",
            "instance_id": s.whatsapp_instance_id or None,
            "api_url": s.whatsapp_api_url or None,
        },
        "email": {
            "configured": bool(
                (s.smtp_host and s.smtp_user and s.smtp_password)
                or (
                    s.smtp_password.strip().startswith("re_")
                    and (s.smtp_from_email or "@" in s.smtp_user)
                )
            ),
            "smtp_host": s.smtp_host or None,
            "smtp_port": s.smtp_port,
            "smtp_user": s.smtp_user or None,
            "smtp_from_email": s.smtp_from_email or s.smtp_user or None,
        },
        "profiles_count": len(profiles),
        "profiles": public_profiles,
        "stats": {
            "total": len(all_msgs),
            "sent": sum(1 for m in all_msgs if m.status == "sent"),
            "queued": sum(1 for m in all_msgs if m.status == "queued_no_credentials"),
            "failed": sum(1 for m in all_msgs if m.status == "failed"),
        },
    }
