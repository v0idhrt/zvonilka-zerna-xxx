from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
from fastapi import FastAPI

from app.kernel.events import CampaignDeleted, EventBus
from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import (
    CallsRepository, CallsService, RefusalRecord, RefusalsRepository,
)
from app.modules.campaigns.public import (
    CampaignConfig, CampaignRepository, CampaignsService,
)
from app.modules.contacts.public import (
    ContactRecord, ContactsRepository, ContactsService,
)
from app.modules.dialer.public import (
    DialerRepository, DialerService, is_contact_due, is_within_work_window, router,
)

NOW_IN = datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)  # 13:00 Europe/Moscow
NOW_OUT = datetime(2026, 1, 15, 18, 0, tzinfo=timezone.utc)  # 21:00 Europe/Moscow


class FakeDialPort:
    def __init__(self, ok: bool = True) -> None:
        self.calls: list[dict[str, Any]] = []
        self.ok = ok

    async def dial_contact(
        self, *, campaign: CampaignConfig, to: str, caller_id: str | None,
        supplier_name: str | None, lead_source: str | None, attempt_id: str,
    ) -> dict[str, Any]:
        self.calls.append({
            "campaign": campaign.id, "to": to, "caller_id": caller_id,
            "supplier_name": supplier_name, "lead_source": lead_source,
            "attempt_id": attempt_id,
        })
        return {"ok": self.ok, "attempt_id": attempt_id, "to": to}


def _setup(tmp_path: Path) -> SimpleNamespace:
    store, bus = JsonStore(tmp_path / "rt"), EventBus()
    campaigns = CampaignsService(CampaignRepository(store), bus)
    contacts = ContactsService(ContactsRepository(store))
    refusals = RefusalsRepository(store)
    calls = CallsService(
        CallsRepository(store), refusals, contacts,
        SettingsManager(env_path=tmp_path / ".env", load_process_env=False),
    )
    repo, port = DialerRepository(store), FakeDialPort()
    service = DialerService(repo, campaigns, contacts, calls, bus, dial_port=port)
    campaign = campaigns.get_campaign("agro-procurement-default")
    campaign.delivery.timezone = "Europe/Moscow"
    campaign.delivery.work_window_start = "09:00"
    campaign.delivery.work_window_end = "20:00"
    campaign.delivery.max_retries = 3
    campaigns.create_campaign(campaign)
    return SimpleNamespace(
        store=store, bus=bus, campaigns=campaigns, contacts=contacts, calls=calls,
        refusals=refusals, repo=repo, port=port, service=service, campaign=campaign,
    )


def _contact(
    cid: str, phone: str, *, tech: str = "queued", next_action: str = "complete",
    retry_count: int = 0, next_call_at: str | None = None,
    campaign_id: str = "agro-procurement-default",
) -> ContactRecord:
    return ContactRecord(
        id=cid, campaign_id=campaign_id, phone=phone, raw_phone=phone,
        supplier_name=f"ООО {cid}", lead_source="база",
        axes=CallAxes(tech_status=tech, next_action=next_action),  # type: ignore[arg-type]
        retry_count=retry_count, next_call_at=next_call_at,
        created_at="2026-01-01T00:00:00Z",
    )


async def test_work_window_and_force_ignore_window(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    in_window, local = is_within_work_window(env.campaign.delivery, NOW_IN)
    assert in_window is True and "13:00" in local
    out_window, local_out = is_within_work_window(env.campaign.delivery, NOW_OUT)
    assert out_window is False and "21:00" in local_out

    env.contacts.save_contact(_contact("c1", "+79990000001"))
    skipped = await env.service.tick_campaign(env.campaign, now_utc=NOW_OUT)
    assert skipped["skipped_reason"] == "outside_work_window"
    assert skipped["dialed"] == [] and env.port.calls == []

    forced = await env.service.tick_campaign(
        env.campaign, now_utc=NOW_OUT, force_ignore_window=True
    )
    assert forced["skipped_reason"] is None and forced["dialed_count"] == 1
    assert env.port.calls[0]["to"] == "+79990000001"
    assert env.port.calls[0]["caller_id"] == env.campaign.delivery.caller_id
    assert env.port.calls[0]["attempt_id"] == "att_d_c1_t1"


async def test_concurrency_cap_and_stop_list_skip(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=2)
    env.refusals.save(RefusalRecord(
        id="ref1", attempt_id="att_ref", campaign_id=env.campaign.id,
        phone="+79990000000", refusal_status="refused_do_not_call",
        refusal_category="Не звоните", refusal_reason="Не звоните",
        created_at="2026-01-01T00:00:00Z",
    ))
    for i in range(4):
        env.contacts.save_contact(_contact(f"c{i}", f"+7999000000{i}"))

    stopped = env.contacts.find_by_phone("+79990000000", env.campaign.id)
    assert stopped is not None
    assert is_contact_due(stopped, env.campaign, NOW_IN, is_stopped=True) is False
    assert is_contact_due(stopped, env.campaign, NOW_IN, is_stopped=False) is True

    first = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert {item["to"] for item in first["dialed"]} == {
        "+79990000001", "+79990000002",
    }
    status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
    assert status["stop_list_count"] == 1
    assert status["active_dialing_count"] == 2
    assert status["queued_count"] == 2
    assert status["due_now_count"] == 1

    second = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert second["skipped_reason"] == "concurrency_limit_reached"
    assert second["dialed"] == []


async def test_retries_max_and_scheduled_callbacks(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.service.set_campaign_enabled(env.campaign.id, concurrency=2)
    exhausted = _contact(
        "r0", "+79990000010", tech="no_answer", next_action="retry",
        retry_count=3, next_call_at="2026-01-15T09:00:00Z",
    )
    retry_due = _contact(
        "r1", "+79990000011", tech="no_answer", next_action="retry",
        retry_count=2, next_call_at="2026-01-15T09:00:00Z",
    )
    future_cb = _contact(
        "cb0", "+79990000020", tech="answered", next_action="callback_evening",
        next_call_at="2026-01-15T12:00:00Z",
    )
    due_cb = _contact(
        "cb1", "+79990000021", tech="answered", next_action="callback_evening",
        next_call_at="2026-01-15T09:30:00Z",
    )
    assert is_contact_due(exhausted, env.campaign, NOW_IN) is False
    assert is_contact_due(retry_due, env.campaign, NOW_IN) is True
    assert is_contact_due(future_cb, env.campaign, NOW_IN) is False
    assert is_contact_due(due_cb, env.campaign, NOW_IN) is True
    for contact in (exhausted, retry_due, future_cb, due_cb):
        env.contacts.save_contact(contact)

    res = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert {item["to"] for item in res["dialed"]} == {
        "+79990000011", "+79990000021",
    }


async def test_http_routes_state_and_campaign_deleted_cleanup(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.contacts.save_contact(_contact("c1", "+79990000001"))
    app = FastAPI()
    app.state.container = SimpleNamespace(dialer=env.service)
    app.include_router(router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        status_res = await client.get("/api/dialer/status")
        assert status_res.status_code == 200
        campaigns = status_res.json()["campaigns"]
        assert campaigns[0]["campaign_id"] == env.campaign.id
        assert campaigns[0]["enabled"] is False

        start_res = await client.post(
            f"/api/dialer/{env.campaign.id}/start", json={"concurrency": 2}
        )
        assert start_res.status_code == 200
        body = start_res.json()
        assert body["enabled"] is True and body["concurrency"] == 2
        state_file = tmp_path / "rt" / "dialer_state.json"
        persisted = json.loads(state_file.read_text(encoding="utf-8"))
        assert persisted[env.campaign.id]["enabled"] is True
        assert env.service.get_campaign_state(env.campaign.id)["enabled"] is True

        tick_res = await client.post(
            f"/api/dialer/{env.campaign.id}/tick",
            json={"force_ignore_window": True, "max_calls": 1},
        )
        assert tick_res.status_code == 200
        assert tick_res.json()["dialed_count"] == 1
        assert env.port.calls[0]["to"] == "+79990000001"

        pause_res = await client.post(f"/api/dialer/{env.campaign.id}/pause")
        assert pause_res.status_code == 200 and pause_res.json()["enabled"] is False

        missing = await client.post("/api/dialer/nope/start")
        assert missing.status_code == 404

    env.bus.campaign_deleted.emit(CampaignDeleted(campaign_id=env.campaign.id))
    assert env.repo.get_state(env.campaign.id)["enabled"] is False
    assert env.campaign.id not in json.loads(state_file.read_text(encoding="utf-8"))


async def test_background_loop_start_stop_without_task_leak(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    env.service.set_campaign_enabled(env.campaign.id, enabled=True)
    env.service.start_background_loop(interval_seconds=0.01)
    task = env.service._bg_task
    assert task is not None
    env.service.start_background_loop(interval_seconds=0.01)
    assert env.service._bg_task is task
    await asyncio.sleep(0.03)
    assert not task.done()
    await env.service.stop_background_loop()
    assert task.done()
    assert env.service._bg_task is None
    assert env.service._stop_event is None
