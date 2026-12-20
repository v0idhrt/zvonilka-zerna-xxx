from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.modules.voice.contracts import TTSPreview
from app.modules.voice.service import VoiceService

router = APIRouter(prefix="/api", tags=["voice"])


def _get_service(request: Request) -> VoiceService:
    return request.app.state.container.voice


@router.get("/voices")
async def get_available_voices(
    service: VoiceService = Depends(_get_service),
) -> dict[str, list[dict[str, Any]]]:
    voices = await service.list_voices()
    return {"voices": voices}


@router.get("/elevenlabs/quota")
async def get_elevenlabs_quota(
    service: VoiceService = Depends(_get_service),
) -> dict[str, Any]:
    quota = await service.get_quota()
    return {"configured": service.is_configured(), "quota": quota}


@router.post("/tts/preview")
async def tts_preview(
    payload: TTSPreview,
    service: VoiceService = Depends(_get_service),
) -> Response:
    audio = await service.preview_tts(payload)
    if audio is None:
        raise HTTPException(status_code=503, detail="ElevenLabs TTS preview unavailable")
    return Response(content=audio, media_type="audio/mpeg")
