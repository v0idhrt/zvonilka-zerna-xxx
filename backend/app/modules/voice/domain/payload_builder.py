from __future__ import annotations

from typing import Any

from app.modules.campaigns.public import (
    CampaignConfig,
    build_asr_keywords,
    resolve_reasoning_effort,
)
from app.modules.speech.public import supports_acute_stress_marks

_END_CALL_DESCRIPTION = (
    "Самостоятельно заверши звонок ТОЛЬКО после спокойной прощальной фразы, когда разговор действительно окончен: "
    "собеседник сказал, что перезвонит сам («я вам перезвоню», «сам наберу»); "
    "собрали параметры партии и пообещали просчитать и набрать; "
    "продавец настаивает на нашей цене — пообещали набрать со своей ценой; "
    "договорились о перезвоне или собеседник за рулём / занят; "
    "подтверждено, что сельхозтовара вообще нет; "
    "прямой отказ «не звоните»; собеседник попрощался. "
    "НЕ вызывай end_call из-за разовой шутки, сарказма или провокации, пока не уточнил наличие зерна. "
    "Если прощальная фраза уже озвучена — НЕ повторяй её повторно в system__message_to_speak (оставь пустым)."
)
_OFF_TOKENS = frozenset({"", "none", "off", "disabled"})


def _clean_effect_id(raw: str | None) -> str | None:
    clean = (raw or "").strip().lower()
    return None if clean in _OFF_TOKENS else clean


def _build_agent_prompt_config(
    compiled_prompt: str,
    tools: list[dict[str, Any]],
    llm_model: str,
) -> dict[str, Any]:
    end_call_tool = {
        "type": "system",
        "name": "end_call",
        "description": _END_CALL_DESCRIPTION,
        "params": {"system_tool_type": "end_call"},
    }
    all_tools = [t for t in tools if t.get("name") != "end_call"] + [end_call_tool]
    resolved_llm = llm_model or "gemini-2.0-flash"
    return {
        "prompt": compiled_prompt,
        "llm": resolved_llm,
        "temperature": 0.25,
        "max_tokens": 180,
        "tools": all_tools,
        "reasoning_effort": resolve_reasoning_effort(resolved_llm),
    }


def _build_tts_and_audio_config(
    voice_id: str,
    *,
    tts_model: str,
    tts_speed: float,
    tts_stability: float,
    tts_similarity_boost: float,
    pronunciation_locators: list[dict[str, str]] | None,
    bg_sound: str,
    bg_volume: float,
    filter_preset: str,
    room_reverb: str,
    audio_distance: float | None = None,
    bg_noise_id: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    resolved_tts_model = (tts_model or "eleven_v4_turbo").strip()
    filter_id = _clean_effect_id(filter_preset)
    env_id = _clean_effect_id(room_reverb)
    noise_id = _clean_effect_id(bg_noise_id)
    resolved_distance = (
        max(0.0, min(1.0, float(audio_distance)))
        if audio_distance is not None
        else (0.12 if env_id else 0.0)
    )
    has_effects = bool(filter_id or env_id or noise_id or resolved_distance > 0.0)
    audio_effects: dict[str, Any] | None = (
        {
            "filter_preset_id": filter_id,
            "environment_id": env_id,
            "distance": resolved_distance,
            "send_level": 0.18 if env_id else 0.0,
            "background_noise_id": noise_id,
            "pan": 0.0,
        }
        if has_effects
        else None
    )

    bg_clean = _clean_effect_id(bg_sound)
    background_sound_cfg: dict[str, Any] = (
        {
            "source_type": "preset",
            "source_id": bg_clean,
            "volume": max(0.01, min(1.0, float(bg_volume))),
            "crossfade_loop": True,
        }
        if bg_clean
        else {"source_type": None, "source_id": None, "volume": 0.09, "crossfade_loop": True}
    )

    tts_cfg: dict[str, Any] = {
        "model_id": resolved_tts_model,
        "voice_id": voice_id,
        "speed": max(0.7, min(1.2, float(tts_speed))),
        "stability": max(0.0, min(1.0, float(tts_stability))),
        "similarity_boost": max(0.0, min(1.0, float(tts_similarity_boost))),
        "expressive_mode": False,
        "text_normalisation_type": "system_prompt",
        "enable_phoneme_tags": supports_acute_stress_marks(resolved_tts_model),
        "pronunciation_dictionary_locators": list(pronunciation_locators or []),
        "audio_effects": audio_effects,
    }
    return tts_cfg, background_sound_cfg


def _build_turn_config() -> dict[str, Any]:
    return {
        "mode": "turn",
        "turn_eagerness": "normal",
        "speculative_turn": True,
        "spelling_patience": "auto",
        "turn_timeout": 7.0,
        "silence_end_call_timeout": 20.0,
        "interruption_ignore_terms": ["угу", "ага", "мгм"],
        "soft_timeout_config": {
            "timeout_seconds": 1.75,
            "message": "Секундочку.",
            "additional_soft_timeout_messages": ["Так, сейчас.", "Угу, секунду.", "Ага, так."],
            "use_llm_generated_message": False,
            "randomize_fillers": True,
            "max_soft_timeouts_per_generation": 1,
            "pause_after_filler": True,
            "disable_until_first_user_message": True,
        },
    }


def build_elevenlabs_agent_payload(
    campaign: CampaignConfig,
    compiled_prompt: str,
    tools: list[dict[str, Any]],
    voice_id: str,
    llm_model: str,
    *,
    tts_model: str = "eleven_v4_turbo",
    tts_speed: float = 1.03,
    tts_stability: float = 0.65,
    tts_similarity_boost: float = 0.78,
    pronunciation_locators: list[dict[str, str]] | None = None,
    bg_sound: str = "office1",
    bg_volume: float = 0.09,
    filter_preset: str = "bright_phone",
    room_reverb: str = "small_room",
    audio_distance: float | None = None,
    bg_noise_id: str | None = None,
    gain_db: float | None = None,
) -> dict[str, Any]:
    """Builds ElevenLabs ConvAI payload with per-campaign phone acoustics, stress dict, and autonomous end_call."""
    dkb = campaign.dialog_kb
    prompt_cfg = _build_agent_prompt_config(compiled_prompt, tools, llm_model)
    tts_cfg, background_sound_cfg = _build_tts_and_audio_config(
        voice_id,
        tts_model=tts_model,
        tts_speed=dkb.tts_speed if dkb.tts_speed is not None else tts_speed,
        tts_stability=dkb.tts_stability if dkb.tts_stability is not None else tts_stability,
        tts_similarity_boost=(
            dkb.tts_similarity_boost if dkb.tts_similarity_boost is not None else tts_similarity_boost
        ),
        pronunciation_locators=pronunciation_locators,
        bg_sound=dkb.bg_sound if dkb.bg_sound is not None else bg_sound,
        bg_volume=dkb.bg_volume if dkb.bg_volume is not None else bg_volume,
        filter_preset=dkb.filter_preset if dkb.filter_preset is not None else filter_preset,
        room_reverb=dkb.room_reverb if dkb.room_reverb is not None else room_reverb,
        audio_distance=dkb.audio_distance if dkb.audio_distance is not None else audio_distance,
        bg_noise_id=dkb.bg_noise_id if dkb.bg_noise_id is not None else bg_noise_id,
    )
    resolved_gain = dkb.gain_db if dkb.gain_db is not None else gain_db
    if campaign.delivery.provider == "asterisk_mobile":
        # Calibrated speech gain for the Galaxy HFP path, before mixing the office bed.
        tts_cfg["gain_db"] = 9
    elif resolved_gain is not None:
        tts_cfg["gain_db"] = max(-12.0, min(12.0, float(resolved_gain)))
    return {
        "name": campaign.name,
        "conversation_config": {
            "agent": {
                "language": "ru",
                "first_message": dkb.first_message,
                "dynamic_variables": {
                    "dynamic_variable_placeholders": {
                        "caller_phone": "+79990000000",
                        "supplier_name": "сельхозпредприятие",
                        "supplier_name_tts": "сельхозпредприятие",
                        "supplier_greeting_tts": "Удобно сейчас говорить? Я по закупке зерновых.",
                        "lead_source": "неизвестен",
                        "callback_crop": "",
                        "callback_crop_spoken": "",
                        "previous_touches_summary": "первый звонок",
                    }
                },
                "prompt": prompt_cfg,
            },
            "tts": tts_cfg,
            "turn": _build_turn_config(),
            "asr": {"quality": "high", "keywords": build_asr_keywords(campaign)},
            "conversation": {"max_duration_seconds": 600, "background_sound": background_sound_cfg},
        },
    }
