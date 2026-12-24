from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from app.kernel.settings import SettingsManager
from app.modules.campaigns.public import build_agro_procurement_campaign
from app.modules.voice.public import (
    VoiceService,
    build_elevenlabs_agent_payload,
    parse_elevenlabs_json,
    router,
)


def _make_settings(tmp_path: Path, *, api_key: str = "", voice_id: str = "") -> SettingsManager:
    sm = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    sm.settings.elevenlabs_api_key = api_key
    sm.settings.elevenlabs_voice_id = voice_id
    return sm


def _client_factory(handler: Any) -> Any:
    transport = httpx.MockTransport(handler)
    return lambda **kwargs: httpx.AsyncClient(transport=transport, **kwargs)


def _build_test_app(service: VoiceService) -> FastAPI:
    app = FastAPI()
    app.state.container = SimpleNamespace(voice=service)
    app.include_router(router)
    return app


async def test_sync_campaign_agent_dry_run_and_live_create_patch(tmp_path: Path) -> None:
    campaign = build_agro_procurement_campaign()
    dry_res = await VoiceService(_make_settings(tmp_path)).sync_campaign_agent(campaign)
    assert dry_res.synced is False
    assert dry_res.mode == "dry_run"
    assert "search_knowledge_base" in dry_res.registered_tools

    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        calls.append((request.method, request.url.path, body))
        routes = {
            "/v1/voices/12345678901234567890": {"voice_id": "12345678901234567890"},
            "/v1/pronunciation-dictionaries": {"pronunciation_dictionaries": []},
            "/v1/pronunciation-dictionaries/add-from-rules": {"id": "dict_1", "version_id": "ver_1"},
            "/v1/convai/agents/create": {"agent_id": "agent_created_1"},
            "/v1/convai/agents/agent_created_1": {"agent_id": "agent_created_1"},
        }
        if request.url.path in routes:
            return httpx.Response(200, json=routes[request.url.path])
        return httpx.Response(404, json={"detail": "not found"})

    svc = VoiceService(
        _make_settings(tmp_path, api_key="el-test-key", voice_id="12345678901234567890"),
        http_client_factory=_client_factory(handler),
    )
    created = await svc.sync_campaign_agent(campaign)
    assert created.synced is True and created.mode == "live" and created.elevenlabs_agent_id == "agent_created_1"
    create_call = next(c for c in calls if c[1] == "/v1/convai/agents/create")
    assert create_call[0] == "POST" and create_call[2] is not None
    tts_cfg = create_call[2]["conversation_config"]["tts"]
    assert tts_cfg["pronunciation_dictionary_locators"] == [{"pronunciation_dictionary_id": "dict_1", "version_id": "ver_1"}]
    assert create_call[2]["conversation_config"]["agent"]["prompt"]["tools"][-1]["name"] == "end_call"

    campaign.elevenlabs_agent_id = "agent_created_1"
    dict_hits_before = sum(1 for c in calls if c[1].startswith("/v1/pronunciation-dictionaries"))
    patched = await svc.sync_campaign_agent(campaign)
    assert patched.synced is True and patched.elevenlabs_agent_id == "agent_created_1"
    assert any(c[0] == "PATCH" and c[1] == "/v1/convai/agents/agent_created_1" for c in calls)
    assert sum(1 for c in calls if c[1].startswith("/v1/pronunciation-dictionaries")) == dict_hits_before

    svc.reset_caches()
    await svc.sync_campaign_agent(campaign)
    assert sum(1 for c in calls if c[1].startswith("/v1/pronunciation-dictionaries")) > dict_hits_before


def test_parse_elevenlabs_json_302_geo_redirect_and_payload_builder() -> None:
    geo_resp = httpx.Response(
        302,
        headers={"location": "https://geo-restriction.elevenlabs.io/blocked"},
        text="<html>Moved Temporarily</html>",
    )
    with pytest.raises(HTTPException) as exc_info:
        parse_elevenlabs_json(geo_resp, "синхронизации агента")
    assert exc_info.value.status_code == 502
    assert "геолокации IP сервера" in exc_info.value.detail
    assert "HTTP 302" in exc_info.value.detail

    with pytest.raises(HTTPException) as auth_exc:
        parse_elevenlabs_json(httpx.Response(401, text='{"detail":"bad key"}'), "получении WebRTC токена")
    assert auth_exc.value.status_code == 400
    assert parse_elevenlabs_json(httpx.Response(204, content=b""), "патче", allow_empty=True) == {}

    payload = build_elevenlabs_agent_payload(
        build_agro_procurement_campaign(),
        "system prompt",
        [{"type": "client", "name": "search_knowledge_base"}],
        "voice_1",
        "gpt-6-astra",
        bg_sound="none",
        filter_preset="off",
        room_reverb="none",
    )
    assert payload["conversation_config"]["agent"]["prompt"]["reasoning_effort"] == "low"
    assert payload["conversation_config"]["tts"]["audio_effects"] is None
    assert payload["conversation_config"]["conversation"]["background_sound"]["source_type"] is None


async def test_webrtc_quota_preflight_and_live_credentials(tmp_path: Path) -> None:
    dry = await VoiceService(_make_settings(tmp_path)).fetch_webrtc_credentials("agent_1")
    assert dry.mode == "dry_run" and dry.error is not None

    token_called = False

    def low_quota_handler(request: httpx.Request) -> httpx.Response:
        nonlocal token_called
        if request.url.path == "/v1/user/subscription":
            return httpx.Response(
                200,
                json={"tier": "starter", "character_count": 9900, "character_limit": 10000, "can_extend_character_limit": False},
            )
        token_called = True
        return httpx.Response(200, json={"token": "never"})

    blocked_svc = VoiceService(_make_settings(tmp_path, api_key="el-key"), http_client_factory=_client_factory(low_quota_handler))
    blocked = await blocked_svc.fetch_webrtc_credentials("agent_1")
    assert blocked.mode == "error" and blocked.error is not None
    assert "Лимит кредитов ElevenLabs исчерпан" in blocked.error and "100" in blocked.error
    assert token_called is False

    def live_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "creator", "character_count": 100, "character_limit": 10000})
        if request.url.path == "/v1/convai/conversation/token":
            return httpx.Response(200, json={"token": "tok_live_1", "conversation_id": "conv_live_1"})
        if request.url.path == "/v1/convai/conversation/get-signed-url":
            return httpx.Response(200, json={"signed_url": "wss://api.elevenlabs.io/signed"})
        return httpx.Response(404)

    live = await VoiceService(_make_settings(tmp_path, api_key="el-key"), http_client_factory=_client_factory(live_handler)).fetch_webrtc_credentials("agent_1")
    assert live.mode == "live" and live.conversation_token == "tok_live_1"
    assert live.signed_url == "wss://api.elevenlabs.io/signed" and live.conversation_id == "conv_live_1"


async def test_audio_zero_duration_guard_and_transcript(tmp_path: Path) -> None:
    audio_hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal audio_hits
        if request.url.path == "/v1/convai/conversations/conv_zero":
            return httpx.Response(200, json={"metadata": {"call_duration_secs": 0}})
        if request.url.path == "/v1/convai/conversations/conv_ok":
            return httpx.Response(
                200,
                json={
                    "metadata": {"call_duration_secs": 34},
                    "transcript": [
                        {"role": "agent", "message": "Здравствуйте!", "time_in_call_secs": 0.5},
                        {"role": "user", "text": "Добрый день", "timestamp_sec": 2.1},
                    ],
                },
            )
        if request.url.path.endswith("/audio"):
            audio_hits += 1
            return httpx.Response(200, content=b"ID3MP3DATA", headers={"content-type": "audio/mpeg; charset=binary"})
        return httpx.Response(404)

    svc = VoiceService(_make_settings(tmp_path, api_key="el-key"), http_client_factory=_client_factory(handler))
    with pytest.raises(HTTPException) as zero_exc:
        await svc.fetch_audio("conv_zero")
    assert zero_exc.value.status_code == 404 and "0 сек" in zero_exc.value.detail and audio_hits == 0

    raw_bytes, media_type = await svc.fetch_audio("conv_ok")
    assert raw_bytes == b"ID3MP3DATA" and media_type == "audio/mpeg" and audio_hits == 1
    assert await svc.fetch_transcript("conv_ok") == [
        {"role": "agent", "text": "Здравствуйте!", "timestamp_sec": 0.5},
        {"role": "user", "text": "Добрый день", "timestamp_sec": 2.1},
    ]


async def test_router_voices_quota_and_tts_preview(tmp_path: Path) -> None:
    tts_status = 200
    tts_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/voices":
            return httpx.Response(
                200,
                json={
                    "voices": [
                        {"voice_id": "v_en", "name": "Adam", "labels": {"language": "en", "gender": "male"}},
                        {"voice_id": "v_ru", "name": "Александр", "labels": {"language": "ru", "gender": "male"}},
                    ]
                },
            )
        if request.url.path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "starter", "character_count": 250, "character_limit": 10000})
        if request.url.path == "/v1/pronunciation-dictionaries":
            return httpx.Response(200, json={"pronunciation_dictionaries": []})
        if request.url.path == "/v1/pronunciation-dictionaries/add-from-rules":
            return httpx.Response(200, json={"id": "d_1", "version_id": "v_1"})
        if request.url.path.startswith("/v1/text-to-speech/"):
            tts_requests.append(request)
            if tts_status == 200:
                return httpx.Response(200, content=b"mp3-bytes", headers={"content-type": "audio/mpeg"})
            return httpx.Response(tts_status, json={"detail": "quota exceeded"})
        return httpx.Response(404)

    settings = _make_settings(tmp_path, api_key="", voice_id="12345678901234567890")
    app = _build_test_app(VoiceService(settings, http_client_factory=_client_factory(handler)))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        assert (await client.post("/api/tts/preview", json={"text": "Здравствуйте"})).status_code == 503
        assert (await client.get("/api/elevenlabs/quota")).json() == {"configured": False, "quota": None}

        settings.settings.elevenlabs_api_key = "el-live-key"
        voices_res = await client.get("/api/voices")
        assert voices_res.status_code == 200 and [v["voice_id"] for v in voices_res.json()["voices"]] == ["v_ru", "v_en"]

        quota_res = await client.get("/api/elevenlabs/quota")
        assert quota_res.status_code == 200 and quota_res.json()["configured"] is True
        assert quota_res.json()["quota"]["remaining_credits"] == 9750

        ok_res = await client.post(
            "/api/tts/preview",
            json={"text": "Здравствуйте", "voice_id": "Александр", "speed": 0.9, "stability": 0},
        )
        assert ok_res.status_code == 200 and ok_res.headers["content-type"] == "audio/mpeg" and ok_res.content == b"mp3-bytes"
        assert tts_requests[-1].url.path == "/v1/text-to-speech/12345678901234567890"
        sent = json.loads(tts_requests[-1].content)
        assert sent["voice_settings"] == {"stability": 0, "similarity_boost": 0.78, "speed": 0.9}
        assert sent["pronunciation_dictionary_locators"] == [{"pronunciation_dictionary_id": "d_1", "version_id": "v_1"}]

        tts_status = 429
        fail_res = await client.post("/api/tts/preview", json={"text": "Здравствуйте", "voice_id": "abcdefghijklmnopqrst"})
        assert tts_requests[-1].url.path == "/v1/text-to-speech/abcdefghijklmnopqrst"
        assert fail_res.status_code == 503 and fail_res.json()["detail"] == "ElevenLabs TTS preview unavailable"


def test_mobile_gain_is_applied_to_speech_only() -> None:
    campaign = build_agro_procurement_campaign()
    for profile in ("asterisk", "asterisk_mobile"):
        campaign.delivery.provider = profile
        config = build_elevenlabs_agent_payload(
            campaign, "prompt", [], "voice_1", "gpt-6-astra", bg_volume=0.06,
        )["conversation_config"]
        assert config["tts"].get("gain_db") == (9 if profile == "asterisk_mobile" else None)
        assert config["conversation"]["background_sound"]["volume"] == 0.06


def test_per_campaign_phone_acoustic_overrides_and_normal_turn_eagerness() -> None:
    campaign = build_agro_procurement_campaign()
    campaign.delivery.provider = "voximplant_ru"
    campaign.dialog_kb.voice_id = "A33YfLcHpQ1Azi0qaIo4"
    campaign.dialog_kb.tts_speed = 1.02
    campaign.dialog_kb.tts_stability = 0.42
    campaign.dialog_kb.tts_similarity_boost = 0.70
    campaign.dialog_kb.filter_preset = "low_quality_phone"
    campaign.dialog_kb.audio_distance = 0.10
    campaign.dialog_kb.room_reverb = "none"
    campaign.dialog_kb.bg_sound = "office2"
    campaign.dialog_kb.bg_volume = 0.08
    campaign.dialog_kb.gain_db = 4.0

    cc = build_elevenlabs_agent_payload(
        campaign, "prompt", [], "A33YfLcHpQ1Azi0qaIo4", "gemini-2.0-flash",
    )["conversation_config"]
    tts = cc["tts"]
    assert tts["voice_id"] == "A33YfLcHpQ1Azi0qaIo4"
    assert tts["speed"] == 1.02
    assert tts["stability"] == 0.42
    assert tts["similarity_boost"] == 0.70
    assert tts["gain_db"] == 4.0
    assert tts["audio_effects"] == {
        "filter_preset_id": "low_quality_phone",
        "environment_id": None,
        "distance": 0.10,
        "send_level": 0.0,
        "background_noise_id": None,
        "pan": 0.0,
    }
    assert cc["conversation"]["background_sound"] == {
        "source_type": "preset",
        "source_id": "office2",
        "volume": 0.08,
        "crossfade_loop": True,
    }
    assert cc["turn"]["turn_eagerness"] == "normal"
