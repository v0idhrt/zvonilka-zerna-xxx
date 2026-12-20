from __future__ import annotations

from typing import Any

from pydantic import BaseModel, field_validator

DEFAULT_FALLBACK_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"

ENV_KEY_MAP: dict[str, str] = {
    "elevenlabs_api_key": "ELEVENLABS_API_KEY",
    "elevenlabs_voice_id": "ELEVENLABS_VOICE_ID",
    "elevenlabs_llm_model": "ELEVENLABS_LLM_MODEL",
    "elevenlabs_tts_model": "ELEVENLABS_TTS_MODEL",
    "elevenlabs_tts_speed": "ELEVENLABS_TTS_SPEED",
    "elevenlabs_tts_stability": "ELEVENLABS_TTS_STABILITY",
    "elevenlabs_bg_sound": "ELEVENLABS_BG_SOUND",
    "elevenlabs_bg_volume": "ELEVENLABS_BG_VOLUME",
    "elevenlabs_filter_preset": "ELEVENLABS_FILTER_PRESET",
    "elevenlabs_room_reverb": "ELEVENLABS_ROOM_REVERB",
    "postcall_llm_api_key": "POSTCALL_LLM_API_KEY",
    "postcall_llm_base_url": "POSTCALL_LLM_BASE_URL",
    "postcall_llm_model": "POSTCALL_LLM_MODEL",
    "voximplant_account_id": "VOXIMPLANT_ACCOUNT_ID",
    "voximplant_api_key": "VOXIMPLANT_API_KEY",
    "voximplant_application_id": "VOXIMPLANT_APPLICATION_ID",
    "voximplant_rule_id": "VOXIMPLANT_RULE_ID",
    "voximplant_caller_id": "VOXIMPLANT_CALLER_ID",
    "telephony_provider": "TELEPHONY_PROVIDER",
    "asterisk_ari_url": "ASTERISK_ARI_URL",
    "asterisk_ari_username": "ASTERISK_ARI_USERNAME",
    "asterisk_ari_password": "ASTERISK_ARI_PASSWORD",
    "asterisk_stasis_app": "ASTERISK_STASIS_APP",
    "asterisk_sip_trunk": "ASTERISK_SIP_TRUNK",
    "asterisk_caller_id": "ASTERISK_CALLER_ID",
    "asterisk_context": "ASTERISK_CONTEXT",
    "asterisk_endpoint_template": "ASTERISK_ENDPOINT_TEMPLATE",
    "telegram_bot_token": "TELEGRAM_BOT_TOKEN",
    "telegram_default_chat_id": "TELEGRAM_DEFAULT_CHAT_ID",
    "telegram_session_string": "TELEGRAM_SESSION_STRING",
    "telegram_api_id": "TELEGRAM_API_ID",
    "telegram_api_hash": "TELEGRAM_API_HASH",
    "telegram_gateway_url": "TELEGRAM_GATEWAY_URL",
    "telegram_gateway_token": "TELEGRAM_GATEWAY_TOKEN",
    "telegram_channel_id": "TELEGRAM_CHANNEL_ID",
    "whatsapp_provider": "WHATSAPP_PROVIDER",
    "whatsapp_instance_id": "WHATSAPP_INSTANCE_ID",
    "whatsapp_api_token": "WHATSAPP_API_TOKEN",
    "whatsapp_api_url": "WHATSAPP_API_URL",
    "smtp_host": "SMTP_HOST",
    "smtp_port": "SMTP_PORT",
    "smtp_user": "SMTP_USER",
    "smtp_password": "SMTP_PASSWORD",
    "smtp_from_email": "SMTP_FROM_EMAIL",
    "public_webhook_base_url": "PUBLIC_WEBHOOK_BASE_URL",
}


class CredentialsUpdateRequest(BaseModel):
    elevenlabs_api_key: str | None = None
    elevenlabs_voice_id: str | None = None
    elevenlabs_llm_model: str | None = None
    elevenlabs_tts_model: str | None = None
    elevenlabs_tts_speed: float | None = None
    elevenlabs_tts_stability: float | None = None
    elevenlabs_bg_sound: str | None = None
    elevenlabs_bg_volume: float | None = None
    elevenlabs_filter_preset: str | None = None
    elevenlabs_room_reverb: str | None = None
    voximplant_account_id: str | None = None
    voximplant_api_key: str | None = None
    voximplant_application_id: str | None = None
    voximplant_rule_id: str | None = None
    voximplant_caller_id: str | None = None
    telephony_provider: str | None = None
    asterisk_ari_url: str | None = None
    asterisk_ari_username: str | None = None
    asterisk_ari_password: str | None = None
    asterisk_stasis_app: str | None = None
    asterisk_sip_trunk: str | None = None
    asterisk_caller_id: str | None = None
    asterisk_context: str | None = None
    asterisk_endpoint_template: str | None = None
    telegram_bot_token: str | None = None
    telegram_default_chat_id: str | None = None
    telegram_session_string: str | None = None
    telegram_api_id: str | None = None
    telegram_api_hash: str | None = None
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
    postcall_llm_api_key: str | None = None
    postcall_llm_base_url: str | None = None
    postcall_llm_model: str | None = None
    public_webhook_base_url: str | None = None

    @field_validator(
        "voximplant_account_id",
        "voximplant_application_id",
        "voximplant_rule_id",
        "telegram_default_chat_id",
        "telegram_api_id",
        "telegram_channel_id",
        "whatsapp_instance_id",
        mode="before",
    )
    @classmethod
    def coerce_numeric_ids_to_str(cls, v: Any) -> str | None:
        if v is None:
            return None
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return str(int(v))
        return str(v)


class HealthResponse(BaseModel):
    status: str = "ok"
    elevenlabs_configured: bool
    elevenlabs_voice_id: str
    elevenlabs_llm_model: str
    elevenlabs_tts_model: str = "eleven_v4_turbo"
    elevenlabs_tts_speed: float = 1.03
    elevenlabs_bg_sound: str = "office1"
    elevenlabs_bg_volume: float = 0.09
    elevenlabs_filter_preset: str = "bright_phone"
    voximplant_configured: bool
    asterisk_configured: bool = False
    telephony_provider: str = "voximplant_ru"
    postcall_llm_configured: bool
    telegram_configured: bool = False
    whatsapp_configured: bool = False
    email_configured: bool = False


class RuntimeSettings(BaseModel):
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""
    elevenlabs_llm_model: str = "gemini-2.0-flash"
    elevenlabs_tts_model: str = "eleven_v4_turbo"
    elevenlabs_tts_speed: float = 1.03
    elevenlabs_tts_stability: float = 0.65
    elevenlabs_bg_sound: str = "office1"
    elevenlabs_bg_volume: float = 0.09
    elevenlabs_filter_preset: str = "bright_phone"
    elevenlabs_room_reverb: str = "small_room"

    postcall_llm_api_key: str = ""
    postcall_llm_base_url: str = "https://api.openai.com/v1"
    postcall_llm_model: str = "gpt-4o-mini"

    voximplant_account_id: str = ""
    voximplant_api_key: str = ""
    voximplant_application_id: str = ""
    voximplant_rule_id: str = ""
    voximplant_caller_id: str = "+74950000000"

    telephony_provider: str = "voximplant_ru"
    asterisk_ari_url: str = ""
    asterisk_ari_username: str = ""
    asterisk_ari_password: str = ""
    asterisk_stasis_app: str = "zvonilka-ai"
    asterisk_sip_trunk: str = ""
    asterisk_caller_id: str = ""
    asterisk_context: str = "zvonilka-outbound"
    asterisk_endpoint_template: str = ""

    telegram_bot_token: str = ""
    telegram_default_chat_id: str = ""
    telegram_session_string: str = ""
    telegram_api_id: str = ""
    telegram_api_hash: str = ""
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

    backend_port: int = 8000
    public_webhook_base_url: str = ""
