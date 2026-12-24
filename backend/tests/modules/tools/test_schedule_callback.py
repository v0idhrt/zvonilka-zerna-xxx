from __future__ import annotations

from datetime import datetime, timezone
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
from app.modules.tools.domain.callback_schedule import apply_schedule_callback
from app.modules.tools.public import ToolsService, router as tools_router


def _build_app(tmp_path: Path) -> tuple[FastAPI, CallsService]:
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
    return app, calls


def _client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")


async def test_schedule_callback_persists_fields_provenance_and_tool_log(tmp_path: Path) -> None:
    app, calls = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, attempt_id="att_cb", tech_status="answered")
    async with _client(app) as client:
        res = await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": "att_cb",
                "campaign_id": campaign.id,
                "tool_name": "schedule_callback",
                "parameters": {
                    "callback_at": "завтра в 15:00",
                    "callback_crop": "Пшеница",
                    "reason": "уточнить параметры",
                },
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["http_status"] == 200
    assert body["tool_name"] == "schedule_callback"
    assert body["result"]["callback_scheduled_at_iso"].endswith("Z")
    assert body["result"]["callback_crop"] == "Пшеница"
    assert body["result"]["reason"] == "уточнить параметры"
    assert "agent_text" not in body["result"]
    assert "Перезвон зафиксирован" in body["agent_text"]

    refreshed = calls.get_call("att_cb")
    assert refreshed is not None
    assert refreshed.callback_scheduled_at == "завтра в 15:00"
    assert refreshed.callback_scheduled_at_iso == body["result"]["callback_scheduled_at_iso"]
    assert refreshed.extracted_fields["callback_at"] == "завтра в 15:00"
    assert refreshed.extracted_fields["callback_crop"] == "Пшеница"
    for field_name in ("callback_at", "callback_crop"):
        prov = refreshed.provenance[f"extracted_fields.{field_name}"]
        assert prov.source_type == "tool_call"
        assert prov.tool_call_id == "tc_01"
    assert len(refreshed.tool_calls) == 1
    log = refreshed.tool_calls[0]
    assert log.tool_name == "schedule_callback"
    assert log.ok is True and log.parameters["callback_crop"] == "Пшеница"


async def test_schedule_callback_webhook_resolves_iso_with_future_date(tmp_path: Path) -> None:
    app, calls = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, attempt_id="att_cb_wh", tech_status="answered")
    async with _client(app) as client:
        res = await client.post(
            "/api/webhooks/elevenlabs/tool/schedule_callback",
            params={"attempt_id": "att_cb_wh", "campaign_id": campaign.id},
            json={"parameters": {"callback_at": "15 августа в 16:00", "callback_crop": "Ячмень"}},
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["http_status"] == 200
    assert body["result"]["callback_scheduled_at_iso"].startswith("20")
    assert body["result"]["callback_scheduled_at_iso"].endswith("Z")
    assert body["result"]["callback_at"] == "15 августа в 16:00"

    refreshed = calls.get_call("att_cb_wh")
    assert refreshed is not None
    assert refreshed.callback_scheduled_at_iso == body["result"]["callback_scheduled_at_iso"]
    assert refreshed.extracted_fields["callback_crop"] == "Ячмень"
    assert len(refreshed.tool_calls) == 1


async def test_schedule_callback_empty_callback_at_returns_validation_error(tmp_path: Path) -> None:
    app, calls = _build_app(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, attempt_id="att_cb_empty", tech_status="answered")
    async with _client(app) as client:
        res = await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": "att_cb_empty",
                "tool_name": "schedule_callback",
                "parameters": {"callback_at": "   "},
            },
        )

    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False and body["http_status"] == 400
    assert "callback_at" in body["result"]["error"]
    assert "VALIDATION_ERROR (400)" in body["agent_text"]

    refreshed = calls.get_call("att_cb_empty")
    assert refreshed is not None
    assert refreshed.callback_scheduled_at is None
    assert len(refreshed.tool_calls) == 1
    assert refreshed.tool_calls[0].ok is False


def test_schedule_callback_domain_uses_campaign_timezone() -> None:
    campaign = build_agro_procurement_campaign()
    reference = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)
    outcome = apply_schedule_callback(
        None,
        campaign,
        {"callback_at": "завтра в 15:00", "callback_crop": "Пшеница"},
        "tc_01",
        reference_utc=reference,
    )
    # Europe/Moscow is UTC+3 -> tomorrow 15:00 local is 12:00 UTC.
    assert outcome["callback_scheduled_at_iso"] == "2026-12-24T12:00:00Z"
    assert outcome["reason"] is None
    assert "Пшеница" in outcome["agent_text"]
