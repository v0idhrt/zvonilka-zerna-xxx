from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import dotenv_values, set_key

from app.kernel.settings_models import (
    CredentialsUpdateRequest,
    DEFAULT_FALLBACK_VOICE_ID,
    ENV_KEY_MAP,
    HealthResponse,
    RuntimeSettings,
)

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
REPO_ROOT_DIR = BACKEND_DIR.parent
DEFAULT_BACKEND_ENV_PATH = BACKEND_DIR / ".env"
REPO_ROOT_ENV_PATH = REPO_ROOT_DIR / ".env"

_NON_EMPTY_DEFAULTS = frozenset(
    {
        "elevenlabs_llm_model",
        "elevenlabs_tts_model",
        "postcall_llm_base_url",
        "postcall_llm_model",
        "whatsapp_provider",
        "telephony_provider",
        "asterisk_stasis_app",
    }
)
_FLOAT_FIELDS = frozenset(
    {
        "elevenlabs_tts_speed",
        "elevenlabs_tts_stability",
        "elevenlabs_bg_volume",
    }
)


def mask_secret(val: str) -> str:
    clean = (val or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••••••"
    return f"{clean[:4]}••••{clean[-4:]}"


def _maybe_int(val: str) -> int | str:
    return int(val) if val and val.isdigit() else val


class SettingsManager:
    """Container-owned live process credentials manager persisting updates to .env."""

    def __init__(self, env_path: Path | None = None, load_process_env: bool = True) -> None:
        self.env_path = env_path or DEFAULT_BACKEND_ENV_PATH
        self._load_process_env = load_process_env
        self.settings = self._load_initial()

    def _collect_env_values(self) -> dict[str, str]:
        merged: dict[str, str] = {}
        if self._load_process_env and REPO_ROOT_ENV_PATH.exists():
            for k, v in dotenv_values(REPO_ROOT_ENV_PATH).items():
                if v is not None:
                    merged[k] = v
        if self.env_path.exists():
            for k, v in dotenv_values(self.env_path).items():
                if v is not None:
                    merged[k] = v
        if self._load_process_env:
            for env_name in ENV_KEY_MAP.values():
                if os.environ.get(env_name, "") != "":
                    merged[env_name] = os.environ[env_name]
            if "BACKEND_PORT" in os.environ:
                merged["BACKEND_PORT"] = os.environ["BACKEND_PORT"]
        return merged

    def _load_initial(self) -> RuntimeSettings:
        merged = self._collect_env_values()
        kwargs: dict[str, Any] = {}
        for field_name, env_name in ENV_KEY_MAP.items():
            if env_name in merged and merged[env_name] != "":
                raw_v = merged[env_name].strip()
                if field_name in _FLOAT_FIELDS:
                    try:
                        kwargs[field_name] = float(raw_v)
                    except ValueError:
                        pass
                elif field_name == "smtp_port":
                    try:
                        kwargs[field_name] = int(raw_v)
                    except ValueError:
                        pass
                else:
                    kwargs[field_name] = raw_v
        if "BACKEND_PORT" in merged:
            try:
                kwargs["backend_port"] = int(merged["BACKEND_PORT"])
            except ValueError:
                pass
        return RuntimeSettings(**kwargs)

    def update_credentials(self, req: CredentialsUpdateRequest) -> RuntimeSettings:
        updates = req.model_dump(exclude_none=True)
        if not updates:
            return self.settings

        self.env_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.env_path.exists():
            self.env_path.write_text("", encoding="utf-8")

        current_data = self.settings.model_dump()
        for field_name, raw_value in updates.items():
            clean_val = raw_value.strip() if isinstance(raw_value, str) else raw_value
            if field_name in _NON_EMPTY_DEFAULTS and not clean_val:
                continue
            current_data[field_name] = clean_val
            env_key = ENV_KEY_MAP.get(field_name)
            if env_key:
                set_key(str(self.env_path), env_key, str(clean_val))

        self.settings = RuntimeSettings(**current_data)
        return self.settings

    def get_health(self) -> HealthResponse:
        s = self.settings
        return HealthResponse(
            status="ok",
            elevenlabs_configured=bool(s.elevenlabs_api_key),
            elevenlabs_voice_id=s.elevenlabs_voice_id or DEFAULT_FALLBACK_VOICE_ID,
            elevenlabs_llm_model=s.elevenlabs_llm_model or "gemini-2.0-flash",
            elevenlabs_tts_model=s.elevenlabs_tts_model or "eleven_v4_turbo",
            elevenlabs_tts_speed=s.elevenlabs_tts_speed,
            elevenlabs_bg_sound=s.elevenlabs_bg_sound or "office1",
            elevenlabs_bg_volume=s.elevenlabs_bg_volume,
            elevenlabs_filter_preset=s.elevenlabs_filter_preset or "bright_phone",
            voximplant_configured=bool(s.voximplant_account_id and s.voximplant_api_key),
            asterisk_configured=bool(
                s.asterisk_ari_url and s.asterisk_ari_username and s.asterisk_ari_password
            ),
            telephony_provider=s.telephony_provider or "voximplant_ru",
            postcall_llm_configured=bool(s.postcall_llm_api_key),
            telegram_configured=bool(
                s.telegram_session_string
                or s.telegram_bot_token
                or (s.telegram_gateway_url and s.telegram_gateway_token)
                or (s.telegram_channel_id and s.telegram_gateway_token)
            ),
            whatsapp_configured=bool(
                (s.whatsapp_instance_id and s.whatsapp_api_token) or s.whatsapp_api_url
            ),
            email_configured=bool(
                (s.smtp_host and s.smtp_user and s.smtp_password)
                or (s.smtp_password.strip().startswith("re_") and (s.smtp_from_email or "@" in s.smtp_user))
            ),
        )

    def get_public_credentials(self) -> dict[str, Any]:
        s = self.settings
        out: dict[str, Any] = {
            "elevenlabs_voice_id": s.elevenlabs_voice_id,
            "elevenlabs_llm_model": s.elevenlabs_llm_model,
            "elevenlabs_tts_model": s.elevenlabs_tts_model,
            "elevenlabs_tts_speed": s.elevenlabs_tts_speed,
            "elevenlabs_tts_stability": s.elevenlabs_tts_stability,
            "elevenlabs_bg_sound": s.elevenlabs_bg_sound,
            "elevenlabs_bg_volume": s.elevenlabs_bg_volume,
            "elevenlabs_filter_preset": s.elevenlabs_filter_preset,
            "elevenlabs_room_reverb": s.elevenlabs_room_reverb,
            "voximplant_caller_id": s.voximplant_caller_id,
            "telephony_provider": s.telephony_provider or "voximplant_ru",
            "asterisk_ari_url": s.asterisk_ari_url,
            "asterisk_ari_username": s.asterisk_ari_username,
            "asterisk_stasis_app": s.asterisk_stasis_app or "zvonilka-ai",
            "asterisk_sip_trunk": s.asterisk_sip_trunk,
            "asterisk_caller_id": s.asterisk_caller_id,
            "asterisk_context": s.asterisk_context,
            "asterisk_endpoint_template": s.asterisk_endpoint_template,
            "postcall_llm_base_url": s.postcall_llm_base_url,
            "postcall_llm_model": s.postcall_llm_model,
            "public_webhook_base_url": s.public_webhook_base_url,
            "whatsapp_provider": s.whatsapp_provider,
            "whatsapp_instance_id": s.whatsapp_instance_id,
            "whatsapp_api_url": s.whatsapp_api_url,
            "smtp_host": s.smtp_host,
            "smtp_port": s.smtp_port,
            "smtp_user": s.smtp_user,
            "smtp_from_email": s.smtp_from_email,
            "telegram_default_chat_id": s.telegram_default_chat_id,
            "elevenlabs_api_key_configured": bool(s.elevenlabs_api_key),
            "voximplant_api_key_configured": bool(s.voximplant_api_key),
            "asterisk_configured": bool(
                s.asterisk_ari_url and s.asterisk_ari_username and s.asterisk_ari_password
            ),
            "asterisk_ari_password_configured": bool(s.asterisk_ari_password),
            "postcall_llm_api_key_configured": bool(s.postcall_llm_api_key),
            "secret_masks": {
                "elevenlabs_api_key": mask_secret(s.elevenlabs_api_key),
                "voximplant_api_key": mask_secret(s.voximplant_api_key),
                "asterisk_ari_password": mask_secret(s.asterisk_ari_password),
                "telegram_session_string": mask_secret(s.telegram_session_string),
                "telegram_bot_token": mask_secret(s.telegram_bot_token),
                "whatsapp_api_token": mask_secret(s.whatsapp_api_token),
                "smtp_password": mask_secret(s.smtp_password),
                "postcall_llm_api_key": mask_secret(s.postcall_llm_api_key),
            },
        }
        if s.voximplant_account_id:
            out["voximplant_account_id"] = _maybe_int(s.voximplant_account_id)
        if s.voximplant_application_id:
            out["voximplant_application_id"] = _maybe_int(s.voximplant_application_id)
        if s.voximplant_rule_id:
            out["voximplant_rule_id"] = _maybe_int(s.voximplant_rule_id)
        return out
