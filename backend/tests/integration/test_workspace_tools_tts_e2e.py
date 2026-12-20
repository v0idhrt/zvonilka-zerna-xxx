from __future__ import annotations

import json

import httpx

from app.bootstrap.container import RuntimeContainer
from app.modules.workspace.public import AGRO


async def test_http_tool_checks_real_mock_routes_and_simulation(client: httpx.AsyncClient) -> None:
    quotations = await client.post(
        "/api/tools/test-http",
        json={"url": "/mock-external/quotations?crop=barley", "query": "simulate_slow_ms=0", "parameters": {"crop": "Пшеница 4 класс"}},
    )
    assert quotations.status_code == 200
    quote = quotations.json()
    assert quote["ok"] and quote["status"] == 200 and quote["response_json"]["requested_crop"] == "Пшеница 4 класс"

    req = {
        "method": "POST",
        "url": "/mock-external/elevator-slots/reserve",
        "mode": "Запись",
        "body": {"crop": "Пшеница", "slot_time": "10:00"},
        "idempotency_key": "wizard-slot",
    }
    conflict = (await client.post("/api/tools/test-http", json=req)).json()
    assert conflict["status"] == 409 and conflict["conflict"] and conflict["options"] == ["14:00", "16:30", "18:00"]

    req["replacement"] = conflict["options"][0]
    booking = (await client.post("/api/tools/test-http", json=req)).json()
    assert booking["ok"] and booking["response_json"]["confirmed_slot"] == "14:00"
    replay = (await client.post("/api/tools/test-http", json=req)).json()
    assert replay["operation_id"] == booking["operation_id"] and replay["response_json"]["idempotent_replay"]

    demo = (
        await client.post(
            "/api/tools/test-http",
            json={"url": "https://demo.invalid/slots", "mock_code": 409, "mock_response": '{"alternatives":["12:00"]}'},
        )
    ).json()
    assert demo["simulated"] and demo["conflict"] and demo["options"] == ["12:00"]
    timeout = (
        await client.post(
            "/api/tools/test-http",
            json={"url": "/mock-external/quotations", "parameters": {"crop": "barley", "simulate_slow_ms": 600}, "timeout_ms": 1},
        )
    ).json()
    assert timeout["status"] == 504


async def test_tts_preview_forwards_audio_and_returns_503_on_quota(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    assert (await client.post("/api/tts/preview", json={"text": "Здравствуйте"})).status_code == 503
    container.settings_manager.settings.elevenlabs_api_key = "isolated-test-key"
    container.settings_manager.settings.elevenlabs_voice_id = "12345678901234567890"
    status = 200
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/pronunciation-dictionaries":
            return httpx.Response(200, json={"pronunciation_dictionaries": []})
        if request.url.path == "/v1/pronunciation-dictionaries/add-from-rules":
            return httpx.Response(200, json={"id": "dict", "version_id": "version"})
        calls.append(request)
        return httpx.Response(status, content=b"mp3-bytes" if status == 200 else b"quota_exceeded")

    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(respond), **kw
    )
    reply = await client.post(
        "/api/tts/preview",
        json={"text": "Здравствуйте", "voice_id": "Александр", "speed": 0.9, "stability": 0},
    )
    assert reply.status_code == 200 and reply.headers["content-type"] == "audio/mpeg" and reply.content == b"mp3-bytes"
    assert calls[-1].url.path == "/v1/text-to-speech/12345678901234567890"
    payload = json.loads(calls[-1].content)
    assert payload["model_id"] == "eleven_v4_turbo"
    assert payload["voice_settings"] == {"stability": 0, "similarity_boost": 0.78, "speed": 0.9}
    assert payload["pronunciation_dictionary_locators"]

    status = 429
    unavailable = await client.post("/api/tts/preview", json={"text": "Здравствуйте", "voice_id": "abcdefghijklmnopqrst"})
    assert calls[-1].url.path == "/v1/text-to-speech/abcdefghijklmnopqrst"
    assert unavailable.status_code == 503


async def test_voice_api_md_endpoints_credentials_patch_webrtc_and_hangup(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    put_res = await client.put(
        "/api/system/credentials",
        json={
            "voximplant_account_id": 77,
            "voximplant_application_id": 91,
            "voximplant_caller_id": "+79991111111",
            "voximplant_api_key": "SECRET_VOX_KEY",
            "elevenlabs_api_key": "SECRET_XI_KEY",
            "elevenlabs_tts_speed": 1.05,
        },
    )
    assert put_res.status_code == 200 and put_res.json()["ok"] is True
    creds_pub = (await client.get("/api/system/credentials")).json()
    assert creds_pub["voximplant_account_id"] == 77 and creds_pub["voximplant_application_id"] == 91
    assert "voximplant_api_key" not in creds_pub and "elevenlabs_api_key" not in creds_pub

    patch_res = await client.patch(
        f"/api/campaigns/{AGRO}",
        json={
            "delivery": {
                "caller_id": "+79992222222",
                "timezone": "Europe/Moscow",
                "work_window_start": "09:00",
                "work_window_end": "18:00",
                "max_retries": 0,
                "retry_interval_minutes": 45,
                "silence_hangup_seconds": 9,
                "post_call_webhook_url": "https://voice.example.org/callback",
                "concurrency": 4,
            }
        },
    )
    assert patch_res.status_code == 200 and patch_res.json()["ok"] is True
    updated_camp = container.campaigns.get_campaign(AGRO)
    assert updated_camp.delivery.caller_id == "+79992222222" and updated_camp.delivery.max_retries == 0
    assert container.dialer.get_campaign_state(AGRO)["concurrency"] == 4

    call_rec = container.calls.create_call_session(
        campaign=updated_camp,
        phone="+79180001122",
        attempt_id="tel-42",
        tech_status="ringing",
    )
    assert call_rec.attempt_id == "tel-42"
    hang_res = await client.post("/api/telephony/voximplant/hangup", json={"call_id": "tel-42"})
    assert hang_res.status_code == 200 and hang_res.json()["hung_up"] is True
    assert container.calls.get_call("tel-42").axes.tech_status == "rejected"
