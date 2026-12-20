from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import Response

from app.kernel.events import EventBus
from app.kernel.http import HttpClientFactory
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallRecord, CallsRepository, CallsService, RefusalsRepository, TranscriptTurn
from app.modules.campaigns.public import CampaignConfig, CampaignRepository, CampaignsService
from app.modules.contacts.public import ContactRecord, ContactsRepository, ContactsService
from app.modules.extraction.public import ExtractionService
from app.modules.messaging.public import MessagingRepository, MessagingService
from app.modules.mock_external.public import MockExternalService, router as mock_router
from app.modules.postcall.public import PostcallService, router
from app.modules.postcall.webhook import WebhookDispatcher, dispatch_post_call_webhook
from app.modules.tools.public import ToolsService
from app.modules.voice.public import VoiceService

CAMPAIGN_ID = "agro-procurement-default"
SESSION_PATHS = ("/api/webrtc/session", "/api/calls/webrtc-session")


def _build_app(
    tmp_path: Path,
    handler: Callable[[httpx.Request], httpx.Response] | None = None,
    *,
    webhook_dispatcher: WebhookDispatcher = dispatch_post_call_webhook,
) -> FastAPI:
    app = FastAPI()
    store = JsonStore(tmp_path / "rt")
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    settings.settings.elevenlabs_api_key = "rotated-test-key" if handler else ""
    settings.settings.elevenlabs_voice_id = "12345678901234567890"

    def voice_client(**kwargs: Any) -> httpx.AsyncClient:
        assert handler is not None, "ElevenLabs HTTP unexpected in dry run"
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), **kwargs)

    voice = VoiceService(settings, http_client_factory=voice_client)
    campaign_repo = CampaignRepository(store)
    campaigns = CampaignsService(campaign_repo, EventBus(), agent_sync=voice)
    contacts = ContactsService(ContactsRepository(store))
    calls = CallsService(CallsRepository(store), RefusalsRepository(store), contacts, settings)
    messaging = MessagingService(MessagingRepository(store), campaign_repo, settings)
    http_factory = HttpClientFactory(app)
    tools = ToolsService(campaigns, calls, messaging, IdempotencyStore(store), http_factory)
    postcall = PostcallService(
        campaigns, contacts, calls, ExtractionService(settings), voice, tools, settings, http_factory,
        webhook_dispatcher=webhook_dispatcher,
    )
    app.state.container = SimpleNamespace(
        postcall=postcall, mock_external=MockExternalService(), campaigns=campaigns,
        contacts=contacts, calls=calls,
    )
    app.include_router(router)
    app.include_router(mock_router)
    return app


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


def _seed_contact(app: FastAPI, phone: str) -> ContactRecord:
    return app.state.container.contacts.save_contact(ContactRecord(
        id="test-contact", phone=phone, raw_phone=phone, created_at="2025-01-01T10:00:00Z",
        supplier_name=None, lead_source="CRM", next_call_at="2025-01-01T12:00:00Z",
    ))


async def _simulate(app: FastAPI, scenario: str) -> dict[str, Any]:
    async with _client(app) as client:
        response = await client.post("/api/calls/simulate", json={"scenario": scenario})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["completed_at"] and result["axes"]["tech_status"] == "answered"
    return result


async def test_agro_multi_item_correction(tmp_path: Path) -> None:
    body = await _simulate(_build_app(tmp_path), "agro_multi_item_correction")
    assert len(body["items"]) == 3
    items = {item["crop"]: item for item in body["items"]}
    assert {crop: (item["volume_tons"], item["price_rub_per_ton"]) for crop, item in items.items()} == {
        "Пшеница 3 класс": (40, 15400), "Ячмень": (12, 12500), "Подсолнечник": (25, 30000),
    }
    assert items["Ячмень"]["delivery_terms"] == "Доставка"
    assert items["Ячмень"]["vat_mode"] == "Без НДС"
    assert [entry["tool_name"] for entry in body["tool_calls"]] == [
        "search_knowledge_base", "check_market_quotations", "upsert_offer_item", "upsert_offer_item", "upsert_offer_item",
    ]


async def test_slot_conflict_records_confirmed_booking_provenance(tmp_path: Path) -> None:
    body = await _simulate(_build_app(tmp_path), "slot_conflict_409")
    denied, booked = body["tool_calls"]
    assert denied["http_status"] == 409 and denied["conflict"] is True
    assert booked["ok"] and booked["parameters"]["slot_time"] == "14:00"
    assert body["extracted_fields"]["elevator_booking_id"] == booked["result"]["booking_id"]
    provenance = body["provenance"]["extracted_fields.elevator_booking_id"]
    assert provenance["source_type"] == "tool_call"
    assert provenance["tool_call_id"] == booked["tool_call_id"]


async def test_refusal_creates_record_and_pauses_contact(tmp_path: Path) -> None:
    app = _build_app(tmp_path)
    contact = _seed_contact(app, "+79993334455")
    call = await _simulate(app, "refusal_do_not_call")
    assert call["axes"]["refusal_status"] == "refused_do_not_call"
    [refusal] = app.state.container.calls.list_refusals(CAMPAIGN_ID)
    assert refusal.auto_dial_paused and refusal.attempt_id == call["attempt_id"]
    updated = app.state.container.contacts.find_by_phone(contact.phone, CAMPAIGN_ID)
    assert updated.axes.refusal_status == "refused_do_not_call" and updated.next_call_at is None
    assert updated.touch_count == 1 and updated.last_attempt_id == call["attempt_id"]


async def test_evening_callback_updates_contact_with_iso(tmp_path: Path) -> None:
    app = _build_app(tmp_path)
    contact = _seed_contact(app, "+79994445566")
    call = await _simulate(app, "callback_evening")
    assert call["axes"]["next_action"] == "callback_evening"
    callback = datetime.fromisoformat(call["callback_scheduled_at_iso"])
    tz_name = app.state.container.campaigns.get_campaign(CAMPAIGN_ID).delivery.timezone
    local = callback.astimezone(ZoneInfo(tz_name))
    assert callback.tzinfo is not None and (local.hour, local.minute) == (18, 30)
    updated = app.state.container.contacts.find_by_phone(contact.phone, CAMPAIGN_ID)
    assert updated.next_call_at == call["callback_scheduled_at_iso"]
    assert updated.touch_count == 1 and updated.supplier_name == "ООО «Нива»"


@pytest.mark.parametrize("path", SESSION_PATHS)
async def test_webrtc_dry_run_and_history(tmp_path: Path, path: str) -> None:
    app = _build_app(tmp_path)
    contact = _seed_contact(app, "+79990000001")
    async with _client(app) as client:
        response = await client.post(path, json={"phone": contact.phone})
        body = response.json()
        attempt = body["attempt_id"]
        detail = await client.get(f"/api/calls/{attempt}")
        history = await client.get("/api/calls", params={"campaign_id": CAMPAIGN_ID})
        other_campaign = await client.get("/api/calls", params={"campaign_id": "other"})
        audio = await client.get(f"/api/calls/{attempt}/audio")
    assert response.status_code == 200 and body["mode"] == "mock_no_key"
    assert body["conversation_token"] is None and "ELEVENLABS_API_KEY" in body["error"]
    assert body["dynamic_variables"]["lead_source"] == "CRM"
    assert "search_knowledge_base" in body["client_tools"]
    assert detail.json()["axes"]["tech_status"] == "dialing" and history.json() == [detail.json()]
    assert other_campaign.json() == [] and audio.status_code == 404


@pytest.mark.parametrize(("path", "stale"), [(SESSION_PATHS[0], False), (SESSION_PATHS[1], True)])
async def test_webrtc_sync_and_recreate_stale_agent(tmp_path: Path, path: str, stale: bool) -> None:
    events: list[str] = []

    def elevenlabs(request: httpx.Request) -> httpx.Response:
        assert request.headers["xi-api-key"] == "rotated-test-key"
        if request.url.path == "/v1/convai/conversation/token":
            agent = request.url.params["agent_id"]
            events.append(f"token:{agent}")
            if agent == "old-agent":
                return httpx.Response(404, json={"detail": "Agent not found"})
            return httpx.Response(200, json={"token": "test-token", "conversation_id": "conv-1"})
        if request.url.path == "/v1/convai/agents/create":
            events.append("create")
            assert request.method == "POST"
        return httpx.Response(200, json={
            "agent_id": "new-agent", "voice_id": "12345678901234567890", "signed_url": "wss://example.test/signed",
        })

    app = _build_app(tmp_path, elevenlabs)
    campaigns = app.state.container.campaigns
    if stale:
        campaign = campaigns.get_campaign(CAMPAIGN_ID)
        campaigns.update_campaign(CAMPAIGN_ID, campaign.model_copy(update={"elevenlabs_agent_id": "old-agent"}))
    async with _client(app) as client:
        if stale:
            disabled = await client.post(path, json={"auto_sync": False})
            assert disabled.json()["mode"] == "mock_no_key" and "404" in disabled.json()["error"]
            assert events == ["token:old-agent"]
            events.clear()
        response = await client.post(path, json={})

    body = response.json()
    assert response.status_code == 200 and body["mode"] == "live", body
    assert body["conversation_token"] == "test-token" and body["signed_url"] == "wss://example.test/signed"
    assert body["elevenlabs_agent_id"] == campaigns.get_campaign(CAMPAIGN_ID).elevenlabs_agent_id == "new-agent"
    assert events == (["token:old-agent"] if stale else []) + ["create", "token:new-agent"]
    assert app.state.container.calls.get_call(body["attempt_id"]).elevenlabs_conversation_id == "conv-1"


async def test_completion_fetches_transcript_dispatches_webhook_and_proxies_audio(tmp_path: Path) -> None:
    webhook_calls: list[tuple[str, str, dict[str, Any]]] = []

    def elevenlabs(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/convai/conversations/conv-1/audio":
            return httpx.Response(200, content=b"test audio", headers={"content-type": "audio/mpeg"})
        assert request.url.path == "/v1/convai/conversations/conv-1"
        return httpx.Response(200, json={
            "metadata": {"call_duration_secs": 18},
            "transcript": [{"role": "user", "message": "Есть ячмень 12 тонн по 12 500 рублей.", "time_in_call_secs": 3}],
        })

    app = _build_app(tmp_path, elevenlabs)

    @app.post("/mock-external/postcall")
    async def receive_webhook(request: Request) -> Response:
        webhook_calls.append((request.headers["x-attempt-id"], request.headers["x-campaign-id"], await request.json()))
        return Response(status_code=202)

    services = app.state.container
    campaign = services.campaigns.get_campaign(CAMPAIGN_ID)
    campaign.delivery.post_call_webhook_url = " http://testserver/mock-external/postcall "
    campaign = services.campaigns.update_campaign(CAMPAIGN_ID, campaign)
    call = services.calls.create_call_session(campaign)
    async with _client(app) as client:
        path = f"/api/calls/{call.attempt_id}"
        response = await client.post(f"{path}/complete", json={"elevenlabs_conversation_id": "conv-1"})
        audio = await client.get(f"{path}/audio")
        persisted = await client.get(path)

    body = response.json()
    assert response.status_code == 200 and body == persisted.json()
    assert body["transcript"][0]["timestamp_sec"] == 3 and body["items"][0]["crop"] == "Ячмень"
    assert body["recording_url"] == f"{path}/audio" and body["post_call_webhook_status"] == "http_202"
    assert webhook_calls == [(call.attempt_id, CAMPAIGN_ID, {**body, "post_call_webhook_status": None})]
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg" and audio.content == b"test audio"


async def test_telephony_completion_uses_supplied_transcript_and_injected_dispatcher(tmp_path: Path) -> None:
    dispatched: list[str] = []

    def reject_provider_request(request: httpx.Request) -> httpx.Response:
        pytest.fail(f"Unexpected ElevenLabs request: {request.url.path}")

    async def dispatch(call: CallRecord, campaign: CampaignConfig, http_factory: HttpClientFactory) -> str:
        assert call.completed_at and call.campaign_id == campaign.id
        assert call.items[0]["crop"] == "Ячмень" and isinstance(http_factory, HttpClientFactory)
        dispatched.append(call.attempt_id)
        return "http_204"

    services = _build_app(tmp_path, reject_provider_request, webhook_dispatcher=dispatch).state.container
    campaign = services.campaigns.get_campaign(CAMPAIGN_ID)
    call = services.calls.create_call_session(campaign)
    transcript = [TranscriptTurn(role="user", text="Есть ячмень 12 тонн по 12 500 рублей.", timestamp_sec=3)]
    completed = await services.postcall.complete_from_telephony(
        call, campaign, elevenlabs_conversation_id="conv-sip", tech_status="answered",
        recording_url="https://example.test/recording", transcript=transcript,
    )
    assert dispatched == [call.attempt_id] and completed.post_call_webhook_status == "http_204"
    assert completed.elevenlabs_conversation_id == "conv-sip" and completed.transcript == transcript
    assert completed.recording_url == "https://example.test/recording"
