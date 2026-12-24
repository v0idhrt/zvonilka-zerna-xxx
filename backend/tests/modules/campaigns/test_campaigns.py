from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.kernel.events import CampaignDeleted, EventBus
from app.kernel.json_store import JsonStore
from app.modules.campaigns.public import (
    AGRO_ANNA_CAMPAIGN_ID,
    CampaignConfig,
    CampaignRepository,
    CampaignsService,
    SyncAgentResponse,
    build_agro_procurement_campaign,
    build_anna_agro_procurement_campaign,
    build_asr_keywords,
    compile_elevenlabs_tools,
    compile_system_prompt,
    resolve_reasoning_effort,
    router,
)


class FakeDialer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bool]] = []

    def set_campaign_enabled(
        self,
        campaign_id: str,
        enabled: bool | None = None,
        concurrency: int | None = None,
    ) -> None:
        if enabled is not None:
            self.calls.append((campaign_id, enabled))


class FakeAgentSync:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def sync_campaign_agent(self, campaign: CampaignConfig) -> SyncAgentResponse:
        self.calls.append(campaign.id)
        return SyncAgentResponse(
            synced=True,
            mode="live",
            elevenlabs_agent_id="agent_sync_1",
            compiled_system_prompt=compile_system_prompt(campaign),
            registered_tools=[t["name"] for t in compile_elevenlabs_tools(campaign)],
            message="Агент синхронизирован с ElevenLabs",
        )


def _build_test_app(
    tmp_path: Path,
) -> tuple[FastAPI, CampaignsService, CampaignRepository, list[Any], FakeDialer, FakeAgentSync]:
    repo = CampaignRepository(JsonStore(tmp_path / "rt"))
    bus = EventBus()
    deleted: list[CampaignDeleted] = []
    bus.campaign_deleted.subscribe(deleted.append)
    dialer = FakeDialer()
    sync_port = FakeAgentSync()
    service = CampaignsService(repo, bus, agent_sync=sync_port, dialer_toggle=dialer)
    app = FastAPI()
    app.state.container = SimpleNamespace(campaigns=service)
    app.include_router(router)
    return app, service, repo, deleted, dialer, sync_port


def test_repository_autoseeds_agro_campaign_and_invalidates_agents(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "rt"
    repo = CampaignRepository(JsonStore(runtime_dir))

    agro = repo.get("agro-procurement-default")
    assert agro is not None
    assert agro.name == "Менеджер по закупкам сельхозпродукции"
    assert len(agro.dialog_kb.kb_documents) == 3
    assert agro.schema_config.items_table is not None
    assert agro.schema_config.items_table.name == "offers"
    assert len(agro.funnel_rules.stages) == 6
    assert {a.name for a in agro.actions} == {"check_market_quotations", "reserve_elevator_slot"}

    raw = json.loads((runtime_dir / "campaigns.json").read_text(encoding="utf-8"))
    assert [item["id"] for item in raw] == ["agro-procurement-default"]

    agro.elevenlabs_agent_id = "agent_old"
    agro.last_synced_at = "2026-01-01T00:00:00Z"
    repo.save(agro)
    assert repo.invalidate_all_synced_agents() == 1
    invalidated = repo.get("agro-procurement-default")
    assert invalidated is not None
    assert invalidated.elevenlabs_agent_id is None
    assert invalidated.last_synced_at is None

    reloaded = CampaignRepository(JsonStore(runtime_dir))
    fresh = reloaded.get("agro-procurement-default")
    assert fresh is not None
    assert fresh.elevenlabs_agent_id is None
    assert reloaded.invalidate_all_synced_agents() == 0


def test_compiler_prompt_tools_and_helpers() -> None:
    campaign = build_agro_procurement_campaign()
    prompt = compile_system_prompt(campaign)

    assert "Ты — Александр, Менеджер отдела закупок компании «ЮгАгро»" in prompt
    assert "## ЦЕЛЬ" in prompt
    assert "## СЦЕНАРИЙ" in prompt
    assert "## ВЕТКИ И ВОЗРАЖЕНИЯ" in prompt
    assert "## ПОЛЯ 1:1" in prompt
    assert "## ТАБЛИЦА 1:N «Товарные позиции (1:N)»" in prompt
    assert "`kb-agro-prices`" in prompt
    assert "`check_market_quotations`" in prompt
    assert "`reserve_elevator_slot`" in prompt
    assert "schedule_callback" in prompt
    assert "## ВОРОНКА" in prompt

    tools = compile_elevenlabs_tools(campaign)
    names = [t["name"] for t in tools]
    assert names == [
        "search_knowledge_base",
        "upsert_offer_item",
        "send_followup_message",
        "schedule_callback",
        "check_market_quotations",
        "reserve_elevator_slot",
    ]
    assert all(t["type"] == "client" for t in tools)
    by_name = {t["name"]: t for t in tools}
    assert by_name["upsert_offer_item"]["expects_response"] is False
    assert by_name["send_followup_message"]["expects_response"] is True
    assert by_name["schedule_callback"]["expects_response"] is True
    callback_schema = by_name["schedule_callback"]["parameters"]
    assert callback_schema["required"] == ["callback_at"]
    assert {"callback_at", "callback_crop", "reason"} <= set(callback_schema["properties"])
    upsert_schema = by_name["upsert_offer_item"]["parameters"]
    assert "crop" in upsert_schema["properties"]
    assert "price_status" in upsert_schema["properties"]
    assert upsert_schema["required"] == ["crop"]

    webhook_tools = compile_elevenlabs_tools(campaign, "https://public.example.com/")
    assert all(t["type"] == "webhook" for t in webhook_tools)
    kb_tool = webhook_tools[0]
    assert kb_tool["api_schema"]["url"] == (
        "https://public.example.com/api/webhooks/elevenlabs/tool/search_knowledge_base"
        "?campaign_id=agro-procurement-default"
    )
    assert kb_tool["api_schema"]["method"] == "POST"
    assert "expects_response" not in kb_tool

    assert resolve_reasoning_effort("gpt-6-astra") == "low"
    assert resolve_reasoning_effort("gpt-5-mini") == "none"
    assert resolve_reasoning_effort("gemini-3-flash") == "minimal"
    assert resolve_reasoning_effort("gemini-4-pro") == "low"
    assert resolve_reasoning_effort("unknown-model") is None

    keywords = build_asr_keywords(campaign)
    assert keywords[0] == "ЮгАгро"
    assert "пшеница" in keywords
    assert len(keywords) <= 25


async def test_http_campaigns_crud_patch_kb_sync_delete_and_events(tmp_path: Path) -> None:
    app, service, repo, deleted, dialer, sync_port = _build_test_app(tmp_path)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        list_res = await client.get("/api/campaigns")
        assert list_res.status_code == 200
        assert [c["id"] for c in list_res.json()] == ["agro-procurement-default"]

        missing = await client.get("/api/campaigns/nope")
        assert missing.status_code == 404
        assert missing.json()["detail"] == "Кампания 'nope' не найдена"

        agro = repo.get("agro-procurement-default")
        assert agro is not None
        agro.elevenlabs_agent_id = "agent_keep"
        repo.save(agro)
        payload = agro.model_dump()
        payload["name"] = "Обновлённое имя"
        payload["elevenlabs_agent_id"] = None
        put_res = await client.put("/api/campaigns/agro-procurement-default", json=payload)
        assert put_res.status_code == 200
        assert put_res.json()["name"] == "Обновлённое имя"
        assert put_res.json()["elevenlabs_agent_id"] == "agent_keep"

        patch_res = await client.patch(
            "/api/campaigns/agro-procurement-default",
            json={
                "name": "  Патч имя  ",
                "delivery": {"timezone": "Asia/Yekaterinburg", "work_window_start": "08:00"},
                "dialer_enabled": True,
            },
        )
        assert patch_res.status_code == 200
        patch_body = patch_res.json()
        assert patch_body["ok"] is True
        assert patch_body["campaign"]["name"] == "Патч имя"
        assert patch_body["campaign"]["delivery"]["timezone"] == "Asia/Yekaterinburg"
        assert patch_body["campaign"]["delivery"]["work_window_start"] == "08:00"
        assert patch_body["campaign"]["delivery"]["caller_id"] == "+74950000000"
        assert dialer.calls == [("agro-procurement-default", True)]

        patch_nested = await client.patch(
            "/api/campaigns/agro-procurement-default",
            json={"delivery": {"dialer_enabled": False}},
        )
        assert patch_nested.status_code == 200
        assert dialer.calls[-1] == ("agro-procurement-default", False)

        kb_res = await client.post(
            "/api/campaigns/agro-procurement-default/kb/upload",
            files={"file": ("tariffs.csv", "region,rate\nГиагинский,1200\n".encode("utf-8"), "text/csv")},
            data={"title": "Тарифы доставки"},
        )
        assert kb_res.status_code == 200
        last_doc = kb_res.json()["dialog_kb"]["kb_documents"][-1]
        assert last_doc["title"] == "Тарифы доставки"
        assert last_doc["format"] == "csv"
        assert "Гиагинский" in last_doc["content"]

        sync_res = await client.post("/api/campaigns/agro-procurement-default/sync-agent")
        assert sync_res.status_code == 200
        sync_body = sync_res.json()
        assert sync_body["synced"] is True
        assert sync_body["mode"] == "live"
        assert sync_body["elevenlabs_agent_id"] == "agent_sync_1"
        assert "search_knowledge_base" in sync_body["registered_tools"]
        assert sync_port.calls == ["agro-procurement-default"]
        persisted = repo.get("agro-procurement-default")
        assert persisted is not None
        assert persisted.elevenlabs_agent_id == "agent_sync_1"
        assert persisted.last_synced_at is not None

        second_payload = persisted.model_dump()
        second_payload["id"] = "logistics-demo"
        second_payload["name"] = "Диспетчер логистики"
        create_res = await client.post("/api/campaigns", json=second_payload)
        assert create_res.status_code == 200
        assert repo.get("logistics-demo") is not None

        missing_del = await client.delete("/api/campaigns/not-there")
        assert missing_del.status_code == 404

        del_res = await client.delete("/api/campaigns/logistics-demo")
        assert del_res.status_code == 200
        assert del_res.json() == {"ok": True, "deleted_campaign_id": "logistics-demo"}
        assert deleted == [CampaignDeleted(campaign_id="logistics-demo")]

        last_del = await client.delete("/api/campaigns/agro-procurement-default")
        assert last_del.status_code == 400
        assert last_del.json()["detail"] == "Нельзя удалить единственную кампанию"


async def test_service_bind_ports_and_missing_sync_port(tmp_path: Path) -> None:
    repo = CampaignRepository(JsonStore(tmp_path / "rt"))
    service = CampaignsService(repo, EventBus())
    service.bind_agent_sync(FakeAgentSync())
    service.bind_dialer_toggle(FakeDialer())
    assert service.get_campaign("agro-procurement-default").id == "agro-procurement-default"

    unbound = CampaignsService(repo, EventBus())
    with pytest.raises(Exception) as exc_info:
        await unbound.sync_agent("agro-procurement-default")
    assert getattr(exc_info.value, "status_code", None) == 503


def test_anna_agro_profile_feminine_prompt_and_flexible_rules() -> None:
    anna = build_anna_agro_procurement_campaign()
    assert anna.id == AGRO_ANNA_CAMPAIGN_ID and anna.dialog_kb.agent_name == "Анна"
    assert anna.dialog_kb.agent_gender == "female" and anna.dialog_kb.voice_id == "A33YfLcHpQ1Azi0qaIo4"
    assert anna.dialog_kb.filter_preset == "low_quality_phone" and anna.dialog_kb.bg_sound == "office2"
    assert anna.dialog_kb.tts_speed == pytest.approx(0.90) and anna.dialog_kb.tts_stability == pytest.approx(0.45)
    prompt_anna = compile_system_prompt(anna)
    for feminine in ("поняла", "записала", "услышала", "самой", "перезвонила"):
        assert feminine in prompt_anna
    for masculine_leak in ("понял ", "записал ", "самому", "Александр"):
        assert masculine_leak not in prompt_anna
    for builder in (build_agro_procurement_campaign, build_anna_agro_procurement_campaign):
        p = compile_system_prompt(builder())
        for marker in ("1→2→3", "машина-две", "по ГОСТу", "ВСТРЕЧНЫЕ", "ШУТКИ", "УЛИЦА ≠ СТАНИЦА", "schedule_callback"):
            assert marker in p
