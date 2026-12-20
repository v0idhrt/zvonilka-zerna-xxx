from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

ELEVENLABS_API_BASE = "https://api.elevenlabs.io"
PRONUNCIATION_DICT_NAME = "ru-agro-stress-dict"
MIN_QUOTA_CREDITS_FOR_CALL = 150


class TTSPreview(BaseModel):
    text: str
    voice_id: str | None = None
    speed: float | None = None
    stability: float | None = None


class WebRTCCredentialsResult(BaseModel):
    mode: Literal["live", "dry_run", "error"]
    conversation_token: str | None = None
    signed_url: str | None = None
    conversation_id: str | None = None
    error: str | None = None
