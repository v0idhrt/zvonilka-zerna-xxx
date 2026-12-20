from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.events import EventBus
from app.kernel.http import HttpClientFactory
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository
from app.modules.campaigns.public import (
    CampaignRepository,
    CampaignsService,
    build_agro_procurement_campaign,
)
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.messaging.public import MessagingRepository, MessagingService
from app.modules.mock_external.public import MockExternalService, router as mock_router
from app.modules.tools.public import ToolsService, router as tools_router


def _build_app(
    tmp_path: Path,
) -> tuple[FastAPI, CallsService, CampaignRepository, MockExternalService]:
    store = JsonStore(tmp_path / "runtime")
    campaigns_repo = CampaignRepository(store)
    campaigns = CampaignsService(campaigns_repo, EventBus())
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    calls = CallsService(
        CallsRepository(store),
        RefusalsRepository(store),
        ContactsService(ContactsRepository(store)),
        settings,
    )
    messaging = MessagingService(MessagingRepository(store), campaigns_repo, settings)
    http_factory = HttpClientFactory()
    tools = ToolsService(campaigns, calls, messaging, IdempotencyStore(store), http_factory)
    mock_external = MockExternalService()
    app = FastAPI()
    app.state.container = SimpleNamespace(tools=tools, mock_external=mock_external)
    app.include_router(mock_router)
    app.include_router(tools_router)
    http_factory.bind_asgi_app(app)
    return app, calls, campaigns_repo, mock_external


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def test_search_knowledge_base_snippets_webhook_and_tool_call_log(tmp_path: Path) -> None:
    app, calls, _, _ = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    call = calls.create_call_session(campaign, attempt_id="att_kb", tech_status="answered")
    async with _client(app) as client:
        res = await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": call.attempt_id,
                "campaign_id": campaign.id,
                "tool_name": "search_knowledge_base",
                "parameters": {"query": "влажность пшеницы ГОСТ"},
            },
        )
        webhook = await client.post(
            "/api/webhooks/elevenlabs/tool/search_knowledge_base",
            params={"campaign_id": campaign.id, "attempt_id": call.attempt_id},
            json={"parameters": {"query": "влажность пшеницы ГОСТ"}},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["http_status"] == 200
    assert body["result"]["matches"]
    assert "Базе знаний" in body["agent_text"]
    assert webhook.status_code == 200 and webhook.json()["ok"] is True
    refreshed = calls.get_call("att_kb")
    assert refreshed is not None and len(refreshed.tool_calls) == 2
    log = refreshed.tool_calls[0]
    assert log.tool_call_id == "tc_01"
    assert log.tool_name == "search_knowledge_base"
    assert log.ok is True and log.parameters["query"] == "влажность пшеницы ГОСТ"


async def test_upsert_offer_item_adds_two_crops_and_updates_price_in_place(tmp_path: Path) -> None:
    app, calls, _, _ = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, attempt_id="att_items", tech_status="answered")
    payloads = [
        {"crop": "Пшеница 3 класс", "volume_tons": 100, "price_rub_per_ton": 15000},
        {"crop": "Ячмень", "volume_tons": 50, "price_rub_per_ton": 12000},
        {"crop": "пшеница  3  класс", "price_rub_per_ton": 15800},
    ]
    async with _client(app) as client:
        for params in payloads:
            res = await client.post(
                "/api/tools/execute",
                json={
                    "attempt_id": "att_items",
                    "tool_name": "upsert_offer_item",
                    "parameters": params,
                },
            )
            assert res.status_code == 200 and res.json()["ok"] is True

    refreshed = calls.get_call("att_items")
    assert refreshed is not None
    assert len(refreshed.items) == 2
    assert refreshed.items[0]["crop"] == "пшеница  3  класс"
    assert refreshed.items[0]["price_rub_per_ton"] == 15800
    assert refreshed.items[0]["volume_tons"] == 100
    assert refreshed.items[1]["crop"] == "Ячмень"
    assert refreshed.items[1]["price_rub_per_ton"] == 12000
    assert len(refreshed.tool_calls) == 3


async def test_reserve_elevator_conflict_success_and_idempotent_dedup(tmp_path: Path) -> None:
    app, calls, _, _ = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, attempt_id="att_slot", tech_status="answered")
    async with _client(app) as client:
        conflict = await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": "att_slot",
                "tool_name": "reserve_elevator_slot",
                "parameters": {
                    "supplier_name": "ООО «Донское Зерно»",
                    "crop": "Пшеница 3 класс",
                    "volume_tons": 40,
                    "slot_time": "10:00",
                },
                "idempotency_key": "idem-conflict-1000",
            },
        )
        ok_payload = {
            "attempt_id": "att_slot",
            "tool_name": "reserve_elevator_slot",
            "parameters": {
                "supplier_name": "ООО «Донское Зерно»",
                "crop": "Пшеница 3 класс",
                "volume_tons": 40,
                "slot_time": "14:00",
            },
            "idempotency_key": "idem-ok-1400",
        }
        first = await client.post("/api/tools/execute", json=ok_payload)
        replay = await client.post("/api/tools/execute", json=ok_payload)

    assert conflict.status_code == 200
    c_data = conflict.json()
    assert c_data["ok"] is False and c_data["http_status"] == 409 and c_data["conflict"] is True
    assert c_data["result"]["available_slots"] == ["14:00", "16:30", "18:00"]
    assert "instruction_for_agent" in c_data["result"]
    assert "CONFLICT (409)" in c_data["agent_text"] and "14:00" in c_data["agent_text"]

    b1 = first.json()
    assert b1["ok"] is True and b1["http_status"] == 200 and b1["deduplicated"] is False
    assert b1["idempotency_key"] == "idem-ok-1400"
    assert b1["result"]["booking_id"].startswith("BK-")
    b2 = replay.json()
    assert b2["ok"] is True and b2["deduplicated"] is True
    assert b2["result"]["booking_id"] == b1["result"]["booking_id"]

    refreshed = calls.get_call("att_slot")
    assert refreshed is not None
    assert refreshed.extracted_fields["elevator_booking_id"] == b1["result"]["booking_id"]
    prov = refreshed.provenance["extracted_fields.elevator_booking_id"]
    assert prov.tool_call_id == b1["tool_call_id"]
    assert len(refreshed.tool_calls) == 3


async def test_external_action_timeout_returns_504_without_crashing(tmp_path: Path) -> None:
    app, calls, campaigns_repo, _ = _build_app(tmp_path)
    campaign = campaigns_repo.get("agro-procurement-default")
    assert campaign is not None
    action = next(a for a in campaign.actions if a.name == "check_market_quotations")
    action.timeout_ms = 300
    calls.create_call_session(campaign, attempt_id="att_slow", tech_status="answered")
    async with _client(app) as client:
        res = await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": "att_slow",
                "tool_name": "check_market_quotations",
                "parameters": {"crop": "Ячмень", "simulate_slow_ms": 4000},
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False and body["http_status"] == 504 and body["conflict"] is False
    assert body["result"]["timeout"] is True
    assert 200 <= body["result"]["timeout_ms"] <= 300
    assert body["agent_text"].startswith("TIMEOUT (504)")
    assert "Не выдумывайте" in body["agent_text"]
    assert body["latency_ms"] < 2000


async def test_http_tool_tester_mock_external_simulated_and_invalid_url(tmp_path: Path) -> None:
    app, _, _, _ = _build_app(tmp_path)
    async with _client(app) as client:
        local = await client.post(
            "/api/tools/test-http",
            json={
                "method": "GET",
                "url": "/mock-external/quotations",
                "query": "crop=Пшеница",
                "timeout_ms": 3000,
            },
        )
        demo = await client.post(
            "/api/tools/test-http",
            json={
                "method": "POST",
                "url": "https://demo.invalid/booking",
                "mock_code": 409,
                "mock_response": "{\"error\": \"busy\", \"available_slots\": [\"14:00\"]}",
            },
        )
        invalid = await client.post(
            "/api/tools/test-http",
            json={"method": "TRACE", "url": "ftp://example.com"},
        )

    assert local.status_code == 200
    l_data = local.json()
    assert l_data["ok"] is True and l_data["simulated"] is False and l_data["status"] == 200
    assert l_data["response_json"]["requested_crop"] == "Пшеница"
    assert l_data["latency_ms"] >= 1
    assert demo.status_code == 200
    d_data = demo.json()
    assert d_data["ok"] is False and d_data["simulated"] is True
    assert d_data["status"] == 409 and d_data["conflict"] is True
    assert d_data["options"] == ["14:00"]
    assert d_data["response_json"]["error"] == "busy"
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Укажите HTTP-метод и корректный HTTP(S) URL"
