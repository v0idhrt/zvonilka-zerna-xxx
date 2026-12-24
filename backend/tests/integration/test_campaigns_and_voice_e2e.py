from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import HTTPException
import httpx
import pytest

from app.bootstrap.container import RuntimeContainer
from app.modules.postcall.public import WebRTCSessionRequest
from app.modules.voice import client as voice_client


async def test_health_credentials_and_seeded_agro_campaign(
    client: httpx.AsyncClient,
    tmp_path: Path,
) -> None:
    res = await client.get("/api/health")
    assert res.status_code == 200
    health = res.json()
    assert health["status"] == "ok"
    assert health["elevenlabs_configured"] is False
    assert health["voximplant_configured"] is False
    assert health["postcall_llm_configured"] is False
    assert health["elevenlabs_llm_model"] == "gemini-2.0-flash"

    cred_res = await client.post(
        "/api/settings/credentials",
        json={
            "elevenlabs_api_key": "xi-test-key-123",
            "elevenlabs_llm_model": "gpt-4o-mini",
            "voximplant_account_id": "998877",
            "voximplant_api_key": "vox-secret",
        },
    )
    assert cred_res.status_code == 200
    updated_health = cred_res.json()
    assert updated_health["elevenlabs_configured"] is True
    assert updated_health["voximplant_configured"] is True
    assert updated_health["elevenlabs_llm_model"] == "gpt-4o-mini"
    env_text = (tmp_path / ".env").read_text(encoding="utf-8")
    assert "ELEVENLABS_API_KEY" in env_text and "xi-test-key-123" in env_text

    list_res = await client.get("/api/campaigns")
    assert list_res.status_code == 200
    agro = next(c for c in list_res.json() if c["id"] == "agro-procurement-default")
    assert agro["name"] == "Менеджер по закупкам сельхозпродукции"
    assert len(agro["dialog_kb"]["kb_documents"]) >= 3
    assert agro["schema_config"]["items_table"]["name"] == "offers"
    assert len(agro["funnel_rules"]["stages"]) == 6
    assert {a["name"] for a in agro["actions"]} == {"check_market_quotations", "reserve_elevator_slot"}
    assert agro["delivery"]["provider"] == "voximplant_ru"


async def test_dynamic_zero_code_update_compilation_and_elevenlabs_sync(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
    tmp_path: Path,
) -> None:
    dry_res = await client.post("/api/campaigns/agro-procurement-default/sync-agent")
    assert dry_res.status_code == 200
    dry_body = dry_res.json()
    assert dry_body["synced"] is False and dry_body["mode"] == "dry_run"
    assert set(dry_body["registered_tools"]) == {
        "search_knowledge_base",
        "upsert_offer_item",
        "send_followup_message",
        "schedule_callback",
        "check_market_quotations",
        "reserve_elevator_slot",
    }

    camp = (await client.get("/api/campaigns/agro-procurement-default")).json()
    camp["schema_config"]["fields"].append({"name": "inn", "label": "ИНН", "type": "string", "required": False})
    camp["schema_config"]["items_table"]["columns"].append(
        {"name": "moisture_pct", "label": "Влажность %", "type": "number", "required": False}
    )
    camp["funnel_rules"]["rules"].append(
        {
            "id": "rule-high-moisture",
            "description": "Если влажность любой партии > 15% -> Требует проверки",
            "condition": "item_number_gt:moisture_pct>15",
            "target_stage": "Требует проверки",
            "next_action": "manager_review",
        }
    )
    camp["actions"].append(
        {
            "name": "check_lab_schedule",
            "description": "Проверить график лаборатории элеватора",
            "kind": "read",
            "method": "GET",
            "url": "http://127.0.0.1:8000/mock-external/quotations",
            "timeout_ms": 2500,
            "parameters_schema": {"type": "object", "properties": {"crop": {"type": "string"}}, "required": ["crop"]},
        }
    )
    assert (await client.put("/api/campaigns/agro-procurement-default", json=camp)).status_code == 200

    reloaded = RuntimeContainer(runtime_dir=tmp_path / "runtime", env_path=tmp_path / ".env", load_process_env=False)
    reloaded_camp = reloaded.campaigns_repo.get("agro-procurement-default")
    assert reloaded_camp is not None and any(f.name == "inn" for f in reloaded_camp.schema_config.fields)

    captured_agent_payloads: list[dict[str, Any]] = []
    captured_dict_rules: list[dict[str, Any]] = []

    def mock_elevenlabs_handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/voices":
            return httpx.Response(200, json={"voices": [{"voice_id": "voice_ru_auto_01"}]})
        if path == "/v1/pronunciation-dictionaries" and request.method == "GET":
            return httpx.Response(200, json={"pronunciation_dictionaries": []})
        if path == "/v1/pronunciation-dictionaries/add-from-rules" and request.method == "POST":
            d_body = json.loads(request.content.decode("utf-8"))
            captured_dict_rules.extend(d_body.get("rules") or [])
            return httpx.Response(200, json={"id": "dict_ru_agro_01", "version_id": "ver_ru_agro_01"})
        if path == "/v1/convai/agents/create":
            captured_agent_payloads.append(json.loads(request.content.decode("utf-8")))
            return httpx.Response(200, json={"agent_id": "agent_ru_live_777"})
        if path == "/v1/user/subscription":
            return httpx.Response(200, json={"tier": "pro", "character_count": 100, "character_limit": 50000})
        if path == "/v1/convai/conversation/token":
            assert request.url.params.get("agent_id") == "agent_ru_live_777"
            return httpx.Response(200, json={"token": "webrtc_jwt_token_xyz", "conversation_id": "conv_live_001"})
        if path == "/v1/convai/conversation/get-signed-url":
            return httpx.Response(
                200, json={"signed_url": "wss://api.elevenlabs.io/v1/convai/conversation?agent_id=agent_ru_live_777"}
            )
        return httpx.Response(404, json={"error": "not mocked"})

    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(mock_elevenlabs_handler), **kw
    )
    await client.post("/api/settings/credentials", json={"elevenlabs_api_key": "xi-live-key"})

    live_sync = (await client.post("/api/campaigns/agro-procurement-default/sync-agent")).json()
    assert live_sync["synced"] is True and live_sync["mode"] == "live"
    assert live_sync["elevenlabs_agent_id"] == "agent_ru_live_777"
    assert "check_lab_schedule" in live_sync["registered_tools"]
    assert "moisture_pct" in live_sync["compiled_system_prompt"] and "inn" in live_sync["compiled_system_prompt"]

    sent_cfg = captured_agent_payloads[0]["conversation_config"]
    assert sent_cfg["agent"]["language"] == "ru"
    assert sent_cfg["tts"]["model_id"] == "eleven_v4_turbo"
    assert sent_cfg["tts"]["voice_id"] == "voice_ru_auto_01"
    assert sent_cfg["tts"]["pronunciation_dictionary_locators"] == [
        {"pronunciation_dictionary_id": "dict_ru_agro_01", "version_id": "ver_ru_agro_01"}
    ]
    assert len(captured_dict_rules) > 30 and any(r["string_to_replace"] == "ЮгАгро" for r in captured_dict_rules)

    rtc_data = (
        await client.post(
            "/api/webrtc/session",
            json={"campaign_id": "agro-procurement-default", "supplier_name": "ООО «Тест-Поле»", "phone": "+79998887766"},
        )
    ).json()
    assert rtc_data["mode"] == "live" and rtc_data["conversation_token"] == "webrtc_jwt_token_xyz"
    assert rtc_data["signed_url"].startswith("wss://api.elevenlabs.io/")
    assert "check_lab_schedule" in rtc_data["client_tools"]

    completed_call = (
        await client.post(
            f"/api/calls/{rtc_data['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {
                        "role": "user",
                        "text": "ООО «Тест-Поле», ИНН 2310054321. Есть пшеница 50 тонн по 14 800 рублей с НДС, влажность 16.5%.",
                        "timestamp_sec": 4.5,
                    }
                ],
            },
        )
    ).json()
    assert completed_call["extracted_fields"]["inn"] == "2310054321"
    assert completed_call["items"][0]["moisture_pct"] == 16.5
    assert completed_call["axes"]["funnel_stage"] == "Требует проверки"
    assert completed_call["axes"]["next_action"] == "manager_review"


async def test_root_health_geo_redirect_and_quota_preflight_e2e(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    assert (await client.get("/health")).json()["status"] == "ok"
    assert (await client.get("/v1/models")).json() == {"object": "list", "data": []}

    added_calls: list[str] = []

    def shared_voice_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/voices/h3BAqzEON9FukwNT9K05":
            return httpx.Response(400, json={"detail": {"code": "voice_not_found"}})
        if request.url.path == "/v1/shared-voices":
            return httpx.Response(
                200,
                json={"voices": [{"voice_id": "h3BAqzEON9FukwNT9K05", "public_owner_id": "owner_pub_123"}]},
            )
        if request.url.path == "/v1/voices/add/owner_pub_123/h3BAqzEON9FukwNT9K05":
            added_calls.append(request.url.path)
            return httpx.Response(200, json={"voice_id": "h3BAqzEON9FukwNT9K05"})
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(shared_voice_handler)) as mock_vc:
        resolved = await voice_client.resolve_voice_id("xi-key", "h3BAqzEON9FukwNT9K05", mock_vc)
    assert resolved == "h3BAqzEON9FukwNT9K05"
    assert added_calls == ["/v1/voices/add/owner_pub_123/h3BAqzEON9FukwNT9K05"]

    await client.post("/api/settings/credentials", json={"elevenlabs_api_key": "xi-geo-test", "elevenlabs_voice_id": "voice-123"})
    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                302,
                headers={"Location": "https://geo-restriction.elevenlabs.io/", "Content-Type": "text/html"},
                text="<HTML>302 Moved</HTML>",
            )
        ),
        **kw,
    )
    campaign = container.campaigns.get_campaign("agro-procurement-default")
    with pytest.raises(HTTPException) as exc_info:
        await container.voice.sync_campaign_agent(campaign)
    assert exc_info.value.status_code == 502 and "geo-restriction.elevenlabs.io" in str(exc_info.value.detail)

    sess_geo = await container.postcall.start_webrtc_session(WebRTCSessionRequest(campaign_id=campaign.id, auto_sync=True))
    assert sess_geo.mode == "mock_no_key" and sess_geo.error and "geo-restriction.elevenlabs.io" in sess_geo.error

    # Quota preflight + key rotation clearing old agent_id + 0s failed recording guard
    campaign.elevenlabs_agent_id = "agent_old_account_123"
    container.campaigns_repo.save(campaign)
    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={"tier": "starter", "character_count": 40000, "character_limit": 40000, "can_extend_character_limit": False},
            )
            if req.url.path == "/v1/user/subscription"
            else httpx.Response(404)
        ),
        **kw,
    )
    sess_ex = await container.postcall.start_webrtc_session(WebRTCSessionRequest(campaign_id=campaign.id, auto_sync=True))
    assert sess_ex.mode == "mock_no_key" and sess_ex.error and "40 000" in sess_ex.error

    await client.post("/api/settings/credentials", json={"elevenlabs_api_key": "xi-fresh-new-account-key"})
    assert container.campaigns.get_campaign("agro-procurement-default").elevenlabs_agent_id is None

    failed_sess = (await client.post("/api/webrtc/session", json={"phone": "+79998887766", "auto_sync": False})).json()
    done_failed = (
        await client.post(
            f"/api/calls/{failed_sess['attempt_id']}/complete",
            json={"elevenlabs_conversation_id": "conv_failed_0s", "tech_status": "failed", "transcript": []},
        )
    ).json()
    assert done_failed["recording_url"] is None and done_failed["axes"]["tech_status"] == "failed"
