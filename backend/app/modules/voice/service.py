from __future__ import annotations

import asyncio
from collections.abc import Callable
import re
from typing import Any
from urllib.parse import quote

import httpx

from app.kernel.settings import SettingsManager
from app.kernel.settings_models import DEFAULT_FALLBACK_VOICE_ID
from app.modules.campaigns.public import (
    CampaignConfig,
    SyncAgentResponse,
    compile_elevenlabs_tools,
    compile_system_prompt,
)
from app.modules.voice import client as voice_client
from app.modules.voice import conversations
from app.modules.voice.contracts import ELEVENLABS_API_BASE, TTSPreview, WebRTCCredentialsResult
from app.modules.voice.domain.payload_builder import build_elevenlabs_agent_payload
from app.modules.voice.pronunciation_sync import PronunciationDictionarySync


def _valid_voice_id(value: str | None) -> str | None:
    candidate = (value or "").strip()
    return candidate if re.fullmatch(r"[a-zA-Z0-9]{20}", candidate) else None


class VoiceService:
    """L3 voice service implementing AgentSyncPort, WebRTC credentials, audio/transcript proxy, and TTS preview."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        *,
        http_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self._settings_manager = settings_manager
        self._http_client_factory = http_client_factory
        self._pronunciation = PronunciationDictionarySync()

    def reset_caches(self) -> None:
        self._pronunciation.reset()

    def is_configured(self) -> bool:
        return bool(self._settings_manager.settings.elevenlabs_api_key)

    async def _push_agent_payload(
        self,
        api_key: str,
        existing_agent_id: str | None,
        payload: dict[str, Any],
        http: httpx.AsyncClient,
    ) -> str:
        headers = {"xi-api-key": api_key, "Content-Type": "application/json"}
        agent_id = existing_agent_id
        resp: httpx.Response | None = None
        if agent_id:
            resp = await http.patch(f"{ELEVENLABS_API_BASE}/v1/convai/agents/{agent_id}", headers=headers, json=payload)
            if resp.status_code == 404:
                agent_id = None
        if not agent_id:
            resp = await http.post(f"{ELEVENLABS_API_BASE}/v1/convai/agents/create", headers=headers, json=payload)

        assert resp is not None
        data = voice_client.parse_elevenlabs_json(resp, "синхронизации агента", allow_empty=bool(agent_id))
        return str(data.get("agent_id") or agent_id or "")

    async def sync_campaign_agent(
        self,
        campaign: CampaignConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> SyncAgentResponse:
        settings = self._settings_manager.settings
        compiled_prompt = compile_system_prompt(campaign)
        tools = compile_elevenlabs_tools(campaign, settings.public_webhook_base_url)
        registered_tools = [str(tool["name"]) for tool in tools]

        if not settings.elevenlabs_api_key:
            return SyncAgentResponse(
                synced=False,
                mode="dry_run",
                elevenlabs_agent_id=campaign.elevenlabs_agent_id,
                compiled_system_prompt=compiled_prompt,
                registered_tools=registered_tools,
                message="ELEVENLABS_API_KEY не задан — выполнена dry-run компиляция Zero-Code конфигурации",
            )

        owns_client = http_client is None
        http = http_client or self._http_client_factory(timeout=15.0)
        try:
            voice_id = await voice_client.resolve_voice_id(
                settings.elevenlabs_api_key,
                campaign.dialog_kb.voice_id or settings.elevenlabs_voice_id,
                http,
            )
            locators = await self._pronunciation.ensure_dictionary(
                settings.elevenlabs_api_key,
                http,
                tts_model=settings.elevenlabs_tts_model,
            )
            payload = build_elevenlabs_agent_payload(
                campaign=campaign,
                compiled_prompt=compiled_prompt,
                tools=tools,
                voice_id=voice_id,
                llm_model=settings.elevenlabs_llm_model,
                tts_model=settings.elevenlabs_tts_model,
                tts_speed=campaign.dialog_kb.tts_speed or settings.elevenlabs_tts_speed,
                tts_stability=settings.elevenlabs_tts_stability,
                pronunciation_locators=locators,
                bg_sound=settings.elevenlabs_bg_sound,
                bg_volume=settings.elevenlabs_bg_volume,
                filter_preset=settings.elevenlabs_filter_preset,
                room_reverb=settings.elevenlabs_room_reverb,
            )
            resolved_id = await self._push_agent_payload(settings.elevenlabs_api_key, campaign.elevenlabs_agent_id, payload, http)
            return SyncAgentResponse(
                synced=True,
                mode="live",
                elevenlabs_agent_id=resolved_id,
                compiled_system_prompt=compiled_prompt,
                registered_tools=registered_tools,
                message="Агент синхронизирован с ElevenLabs",
            )
        finally:
            if owns_client:
                await http.aclose()

    async def fetch_webrtc_credentials(
        self,
        agent_id: str | None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> WebRTCCredentialsResult:
        return await conversations.fetch_webrtc_credentials(
            self._settings_manager.settings.elevenlabs_api_key,
            agent_id,
            client=http_client,
            async_client_factory=self._http_client_factory,
        )

    async def fetch_audio(
        self,
        conversation_id: str,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> tuple[bytes, str]:
        return await conversations.fetch_audio(
            self._settings_manager.settings.elevenlabs_api_key,
            conversation_id,
            client=http_client,
            async_client_factory=self._http_client_factory,
        )

    async def fetch_transcript(
        self,
        conversation_id: str,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> list[dict[str, Any]]:
        return await conversations.fetch_transcript(
            self._settings_manager.settings.elevenlabs_api_key,
            conversation_id,
            client=http_client,
            async_client_factory=self._http_client_factory,
        )

    async def list_voices(self, *, http_client: httpx.AsyncClient | None = None) -> list[dict[str, Any]]:
        return await voice_client.list_voices(
            self._settings_manager.settings.elevenlabs_api_key,
            client=http_client,
            async_client_factory=self._http_client_factory,
        )

    async def get_quota(self, *, http_client: httpx.AsyncClient | None = None) -> dict[str, Any] | None:
        return await voice_client.get_subscription_quota(
            self._settings_manager.settings.elevenlabs_api_key,
            client=http_client,
            async_client_factory=self._http_client_factory,
        )

    async def preview_tts(self, req: TTSPreview, *, http_client: httpx.AsyncClient | None = None) -> bytes | None:
        settings = self._settings_manager.settings
        api_key = settings.elevenlabs_api_key
        if not api_key:
            return None
        voice_id = _valid_voice_id(req.voice_id) or settings.elevenlabs_voice_id.strip() or DEFAULT_FALLBACK_VOICE_ID
        payload: dict[str, Any] = {
            "text": req.text,
            "model_id": "eleven_v4_turbo",
            "voice_settings": {
                "stability": settings.elevenlabs_tts_stability if req.stability is None else req.stability,
                "similarity_boost": 0.78,
                "speed": settings.elevenlabs_tts_speed if req.speed is None else req.speed,
            },
        }
        owns_client = http_client is None
        http = http_client or self._http_client_factory(timeout=5.0)
        try:
            try:
                locators = await asyncio.wait_for(
                    self._pronunciation.ensure_dictionary(api_key, http, tts_model="eleven_v4_turbo"),
                    timeout=2.0,
                )
            except TimeoutError:
                locators = []
            if locators:
                payload["pronunciation_dictionary_locators"] = locators
            response = await http.post(
                f"{ELEVENLABS_API_BASE}/v1/text-to-speech/{quote(voice_id, safe='')}",
                headers={"xi-api-key": api_key, "Accept": "audio/mpeg"},
                json=payload,
            )
            return response.content if response.is_success and response.content else None
        except httpx.HTTPError:
            return None
        finally:
            if owns_client:
                await http.aclose()
