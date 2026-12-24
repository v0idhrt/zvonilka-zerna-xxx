from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi import FastAPI

from app.kernel.events import EventBus
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository, TranscriptTurn
from app.modules.campaigns.public import (
    CampaignRepository,
    CampaignsService,
    build_agro_procurement_campaign,
)
from app.modules.contacts.public import ContactRecord, ContactsRepository, ContactsService
from app.modules.telephony.public import (
    TelephonyService,
    VoximplantCallEventRequest,
    VoximplantDialRequest,
    VoximplantHangupRequest,
    router,
)


class FakePostcallPort:
    def __init__(self) -> None:
        self.completed: list[dict[str, Any]] = []

    async def complete_from_telephony(
        self, call: Any, campaign: Any, *, elevenlabs_conversation_id: str | None,
        tech_status: str, recording_url: str | None, transcript: list[TranscriptTurn],
    ) -> Any:
        self.completed.append({
            "attempt_id": call.attempt_id,
            "conversation_id": elevenlabs_conversation_id,
            "tech_status": tech_status,
            "recording_url": recording_url,
            "transcript_turns": len(transcript),
        })
        call.axes = CallAxes(
            tech_status=tech_status,
            funnel_stage="Завершён",
            next_action="retry" if tech_status == "no_answer" else "complete",
        )
        return call


def _make(tmp_path: Path, *, live: bool = False, handler: Any = None):
    store = JsonStore(tmp_path / "rt")
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    if live:
        settings.settings.voximplant_account_id = "998877"
        settings.settings.voximplant_api_key = "vox-secret"
        settings.settings.voximplant_rule_id = "445566"
        settings.settings.voximplant_caller_id = "+74951234567"
    contacts = ContactsService(ContactsRepository(store))
    calls = CallsService(CallsRepository(store), RefusalsRepository(store), contacts, settings)
    campaigns = CampaignsService(CampaignRepository(store), EventBus())
    port = FakePostcallPort()
    seen: list[Any] = []

    def transport(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if handler is not None:
            return handler(request)
        return httpx.Response(200, json={"result": []})

    service = TelephonyService(
        settings, campaigns, contacts, calls, IdempotencyStore(store),
        postcall_port=port,
        http_client_factory=lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(transport), **kw
        ),
    )
    return service, calls, contacts, port, seen

async def test_dry_run_and_live_connect_caller_ids_and_dial(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/GetAccountInfo/"):
            return httpx.Response(200, json={"result": {"account_id": 998877}})
        if request.url.path.endswith("/GetPhoneNumbers/"):
            return httpx.Response(200, json={"result": [{"phone_number": "79181112233"}]})
        if request.url.path.endswith("/StartScenarios/"):
            return httpx.Response(200, json={"result": ["scenario-1"]})
        raise AssertionError(request.url.path)

    campaign = build_agro_procurement_campaign()
    dry, dry_calls, _, _, dry_seen = _make(tmp_path / "dry", handler=handler)
    conn = await dry.connect()
    assert conn["connected"] is False and conn["mode"] == "dry_run"
    assert (await dry.list_caller_ids())["configured"] is False
    dry_dial = await dry.dial(
        VoximplantDialRequest(to="8 (918) 777-88-99", supplier_name="СПК «Заря»"), campaign
    )
    assert dry_dial["ok"] is True and dry_dial["mode"] == "dry_run"
    assert dry_dial["to"] == "+79187778899"
    custom = dry_dial["script_custom_data"]
    assert custom["tool_proxy_url"].endswith("/api/tools/execute")
    assert custom["webhook_url"].endswith("/api/webhooks/voximplant/call-event")
    assert dry_seen == [] and dry_calls.get_call(dry_dial["attempt_id"]) is not None

    live, _, _, _, seen = _make(tmp_path / "live", live=True, handler=handler)
    assert await live.connect() == {
        "connected": True, "mode": "live", "provider": "voximplant_ru", "account_id": "998877",
    }
    cids = await live.list_caller_ids()
    assert cids["configured"] is True
    assert "+74951234567" in cids["caller_ids"] and "+79181112233" in cids["caller_ids"]
    live_dial = await live.dial(
        VoximplantDialRequest(to="+79187778899", caller_id="+74950000000"), campaign
    )
    assert live_dial["ok"] is True and live_dial["mode"] == "live"
    assert live_dial["voximplant_response"] == {"result": ["scenario-1"]}
    assert live_dial["script_custom_data"]["tool_proxy_url"].endswith("/api/tools/execute")
    starts = [r for r in seen if r.url.path.endswith("/StartScenarios/")]
    assert len(starts) == 1 and b"script_custom_data" in starts[0].content

async def test_stop_list_blocks_dial_unless_overridden(tmp_path: Path) -> None:
    service, calls, contacts, _, _ = _make(tmp_path)
    campaign = build_agro_procurement_campaign()
    phone = "+79180002222"
    contacts.save_contact(ContactRecord(
        id="cnt_1", campaign_id=campaign.id, phone=phone, raw_phone=phone, created_at="2026-01-01T00:00:00Z",
    ))
    call = calls.create_call_session(campaign, phone=phone, attempt_id="att_ref")
    call.completed_at = "2026-01-01T00:05:00Z"
    call.axes = CallAxes(
        tech_status="rejected", funnel_stage="Отказ",
        next_action="complete", refusal_status="refused_do_not_call",
    )
    calls.save_call(call)
    refusal = calls.upsert_refusal_from_call(call)
    assert refusal is not None
    blocked = await service.dial(VoximplantDialRequest(to="8 918 000-22-22"), campaign)
    assert blocked["ok"] is False and blocked["blocked_by_stop_list"] is True
    assert blocked["mode"] == "blocked" and blocked["refusal_id"] == refusal.id
    allowed = await service.dial(
        VoximplantDialRequest(to=phone, allow_stop_list_override=True), campaign
    )
    assert allowed["ok"] is True and allowed["mode"] == "dry_run"

async def test_hangup_marks_active_call_rejected_and_updates_contact(tmp_path: Path) -> None:
    service, calls, contacts, _, _ = _make(tmp_path)
    campaign = build_agro_procurement_campaign()
    phone = "+79181110000"
    contact = ContactRecord(
        id="cnt_hang", campaign_id=campaign.id, phone=phone, raw_phone=phone, created_at="2026-01-01T00:00:00Z",
    )
    contacts.save_contact(contact)
    calls.create_call_session(campaign, phone=phone, attempt_id="att_hang")
    res = await service.hangup(VoximplantHangupRequest(attempt_id="att_hang"))
    assert res["ok"] is True and res["hung_up"] is True and res["tech_status"] == "rejected"
    updated = calls.get_call("att_hang")
    assert updated is not None and updated.axes.tech_status == "rejected"
    assert updated.completed_at == updated.created_at
    assert contact.axes.tech_status == "rejected" and contact.last_attempt_id == "att_hang"
    missing = await service.hangup(VoximplantHangupRequest(call_id="nope"))
    assert missing["ok"] is False and "не найдена" in missing["error"]

async def test_webhook_idempotency_and_silence_timeout(tmp_path: Path) -> None:
    service, calls, _, port, _ = _make(tmp_path)
    campaign = build_agro_procurement_campaign()
    calls.create_call_session(campaign, phone="+79187776655", attempt_id="att_wh", tech_status="answered")
    event = VoximplantCallEventRequest(
        event_id="evt_1", attempt_id="att_wh", event_type="completed",
        elevenlabs_conversation_id="conv_1",
        recording_url="https://example.test/rec.mp3",
        transcript=[TranscriptTurn(role="user", text="Есть ячмень")],
    )
    first = await service.handle_webhook_event(event)
    assert first["ok"] is True and first["deduplicated"] is False
    assert port.completed == [{
        "attempt_id": "att_wh", "conversation_id": "conv_1", "tech_status": "answered",
        "recording_url": "https://example.test/rec.mp3", "transcript_turns": 1,
    }]
    assert first["axes"]["funnel_stage"] == "Завершён"
    duplicate = await service.handle_webhook_event(event)
    assert duplicate["ok"] is True and duplicate["deduplicated"] is True
    assert duplicate["axes"]["funnel_stage"] == "Завершён"
    assert len(port.completed) == 1

    calls.create_call_session(campaign, phone="+79187776656", attempt_id="att_to", tech_status="answered")
    timeout = await service.handle_webhook_event(VoximplantCallEventRequest(
        event_id="evt_timeout", attempt_id="att_to",
        event_type="silence_timeout", phone="+79187776656",
    ))
    assert timeout["deduplicated"] is False
    assert port.completed[-1]["attempt_id"] == "att_to"
    assert port.completed[-1]["tech_status"] == "no_answer"
    assert timeout["axes"]["tech_status"] == "no_answer"

async def test_router_endpoints_delegate_to_service(tmp_path: Path) -> None:
    service, calls, _, _, _ = _make(tmp_path)
    app = FastAPI()
    app.state.container = SimpleNamespace(telephony=service)
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        assert (await client.post("/api/telephony/connect")).json()["mode"] == "dry_run"
        cids = await client.get("/api/telephony/caller-ids")
        assert cids.status_code == 200 and "+74950000000" in cids.json()["caller_ids"]
        dial_res = await client.post(
            "/api/telephony/voximplant/dial",
            json={"campaign_id": "agro-procurement-default", "to": "+79187778899"},
        )
        assert dial_res.status_code == 200 and dial_res.json()["ok"] is True
        attempt_id = dial_res.json()["attempt_id"]
        missing = await client.post(
            "/api/telephony/voximplant/dial", json={"campaign_id": "nope", "to": "+79187778899"}
        )
        assert missing.status_code == 404
        hang = await client.post("/api/telephony/voximplant/hangup", json={"call_id": attempt_id})
        assert hang.status_code == 200 and hang.json()["ok"] is True
        wh = await client.post(
            "/api/webhooks/voximplant/call-event",
            json={"event_id": "evt_router", "attempt_id": attempt_id, "event_type": "ringing"},
        )
        assert wh.status_code == 200 and wh.json()["deduplicated"] is False
    assert calls.get_call(attempt_id) is not None


async def test_voximplant_dial_error_marks_call_failed_and_completed(tmp_path: Path) -> None:
    def err_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"error": {"code": 500, "msg": "Rule failed"}})

    service, calls, _, _, _ = _make(tmp_path, handler=err_handler, live=True)
    campaign = service.get_campaign("agro-procurement-default")
    res = await service.dial(
        VoximplantDialRequest(campaign_id=campaign.id, to="+79186316811", attempt_id="att_vox_fail"),
        campaign,
    )
    assert res["ok"] is False
    failed = calls.get_call("att_vox_fail")
    assert failed is not None
    assert failed.axes.tech_status == "failed" and failed.completed_at is not None
