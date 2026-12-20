from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app.kernel.events import EventBus
from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import (
    CallsRepository, CallsService, RefusalRecord, RefusalsRepository,
)
from app.modules.campaigns.public import CampaignRepository, CampaignsService
from app.modules.contacts.public import ContactRecord, ContactsRepository, ContactsService
from app.modules.dialer.public import DialerRepository, DialerService

NOW_IN = datetime(2026, 1, 15, 10, 0, tzinfo=timezone.utc)  # 13:00 Europe/Moscow


class ScriptedDialPort:
    def __init__(
        self,
        actions: list[Any] | None = None,
        *,
        entered: asyncio.Event | None = None,
        gate: asyncio.Event | None = None,
    ) -> None:
        self.actions = list(actions or [])
        self.calls: list[dict[str, Any]] = []
        self.entered = entered
        self.gate = gate
        self.active = 0
        self.max_active = 0

    async def dial_contact(
        self, *, campaign: Any, to: str, caller_id: str | None,
        supplier_name: str | None, lead_source: str | None, attempt_id: str,
    ) -> dict[str, Any]:
        self.calls.append({
            "campaign": campaign.id, "to": to, "caller_id": caller_id,
            "supplier_name": supplier_name, "lead_source": lead_source,
            "attempt_id": attempt_id,
        })
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.entered is not None:
                self.entered.set()
            if self.gate is not None:
                await self.gate.wait()
            action = self.actions.pop(0) if self.actions else {"ok": True}
            if isinstance(action, Exception):
                raise action
            return {"ok": True, "attempt_id": attempt_id, "to": to, **action}
        finally:
            self.active -= 1


def _contact(cid: str, phone: str, *, created_at: str = "2026-01-01T00:00:00Z") -> ContactRecord:
    return ContactRecord(
        id=cid, campaign_id="agro-procurement-default", phone=phone, raw_phone=phone,
        supplier_name=f"ООО {cid}", lead_source="база", axes=CallAxes(),
        created_at=created_at,
    )


def _setup(tmp_path: Path, provider: str = "asterisk_mobile") -> SimpleNamespace:
    store, bus = JsonStore(tmp_path / "rt"), EventBus()
    campaigns = CampaignsService(CampaignRepository(store), bus)
    contacts = ContactsService(ContactsRepository(store))
    refusals = RefusalsRepository(store)
    calls = CallsService(
        CallsRepository(store), refusals, contacts,
        SettingsManager(env_path=tmp_path / ".env", load_process_env=False),
    )
    repo = DialerRepository(store)
    service = DialerService(repo, campaigns, contacts, calls, bus)
    campaign = campaigns.get_campaign("agro-procurement-default")
    campaign.delivery.provider = provider
    campaign.delivery.timezone = "Europe/Moscow"
    campaign.delivery.work_window_start = "09:00"
    campaign.delivery.work_window_end = "20:00"
    campaign.delivery.max_retries = 3
    campaigns.create_campaign(campaign)
    return SimpleNamespace(
        store=store, campaigns=campaigns, contacts=contacts, calls=calls,
        refusals=refusals, repo=repo, service=service, campaign=campaign,
    )


async def test_mobile_concurrency_one_queue(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    port = ScriptedDialPort()
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m1", "+79990000001", created_at="2026-01-01T00:00:01Z"))
    env.contacts.save_contact(_contact("m2", "+79990000002", created_at="2026-01-01T00:00:02Z"))
    state = env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=20)
    assert state["concurrency"] == 1
    assert env.service.get_campaign_state(env.campaign.id)["concurrency"] == 1

    first = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert first["skipped_reason"] is None and first["dialed_count"] == 1
    assert [c["to"] for c in first["dialed"]] == ["+79990000001"]
    assert port.calls[0]["attempt_id"] == "att_d_m1_t1"
    status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
    assert status["concurrency"] == 1 and status["active_dialing_count"] == 1
    assert status["queued_count"] == 1

    blocked = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert blocked["skipped_reason"] == "concurrency_limit_reached"
    assert len(port.calls) == 1

    done = env.contacts.find_by_phone("+79990000001", env.campaign.id)
    assert done is not None
    done.axes.tech_status = "answered"  # type: ignore[assignment]
    done.axes.next_action = "complete"
    env.contacts.save_contact(done)
    second = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert second["dialed_count"] == 1
    assert [c["to"] for c in second["dialed"]] == ["+79990000002"]
    assert port.calls[1]["attempt_id"] == "att_d_m2_t1"


async def test_mobile_deferred_busy_offline_and_recovery(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    port = ScriptedDialPort([
        {"ok": False, "deferred": True, "reason": "mobile_busy", "message": "Линия занята"},
        {"ok": False, "deferred": True, "reason": "mobile_offline", "message": "Телефон offline"},
        {"ok": True},
    ])
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m1", "+79990000001"))
    env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=20)

    for reason in ("mobile_busy", "mobile_offline"):
        res = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
        assert res["skipped_reason"] == reason
        assert res["dialed"] == [] and res["dialed_count"] == 0
        assert res.get("message")
        status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
        assert status["total_dialed"] == 0 and status["last_error"] == reason
        contact = env.contacts.find_by_phone("+79990000001", env.campaign.id)
        assert contact is not None
        assert contact.axes.tech_status == "queued"
        assert contact.last_attempt_id is None and contact.touch_count == 0
        assert contact.retry_count == 0 and contact.next_call_at is None
        assert all(call["attempt_id"] == "att_d_m1_t1" for call in port.calls)

    recovered = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert recovered["skipped_reason"] is None and recovered["dialed_count"] == 1
    status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
    assert status["total_dialed"] == 1 and status["last_error"] is None
    contact = env.contacts.find_by_phone("+79990000001", env.campaign.id)
    assert contact is not None and contact.last_attempt_id == "att_d_m1_t1"
    assert contact.axes.tech_status == "dialing"


async def test_mobile_connection_error_defers_with_unique_attempt_ids(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    port = ScriptedDialPort([RuntimeError("connection reset"), {"ok": True}])
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m1", "+79990000001"))
    env.service.set_campaign_enabled(env.campaign.id, enabled=True)

    failed = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert failed["skipped_reason"] == "mobile_unavailable"
    assert failed["dialed"] == [] and failed["dialed_count"] == 0
    assert "connection reset" in failed["message"]
    status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
    assert status["total_dialed"] == 0 and "connection reset" in status["last_error"]
    contact = env.contacts.find_by_phone("+79990000001", env.campaign.id)
    assert contact is not None
    assert contact.axes.tech_status == "queued" and contact.last_attempt_id is None
    assert contact.touch_count == 0 and contact.retry_count == 0

    retried = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert retried["dialed_count"] == 1
    assert len(port.calls) == 2
    assert port.calls[0]["attempt_id"] != port.calls[1]["attempt_id"]
    status = env.service.get_campaign_status(env.campaign, now_utc=NOW_IN)
    assert status["total_dialed"] == 1 and status["last_error"] is None


async def test_mobile_ticks_serialized(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    entered, gate = asyncio.Event(), asyncio.Event()
    port = ScriptedDialPort(entered=entered, gate=gate)
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m1", "+79990000001"))
    env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=20)

    first_task = asyncio.create_task(env.service.tick_campaign(env.campaign, now_utc=NOW_IN))
    await entered.wait()
    second_task = asyncio.create_task(env.service.tick_campaign(env.campaign, now_utc=NOW_IN))
    await asyncio.sleep(0.02)
    assert port.max_active == 1 and len(port.calls) == 1
    gate.set()
    first, second = await asyncio.gather(first_task, second_task)
    assert port.max_active == 1 and len(port.calls) == 1
    assert first["dialed_count"] == 1
    assert second["skipped_reason"] == "concurrency_limit_reached"


async def test_mobile_manual_pause_wins_over_old_tick(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    entered, gate = asyncio.Event(), asyncio.Event()
    port = ScriptedDialPort(entered=entered, gate=gate)
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m1", "+79990000001"))
    env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=20)

    tick_task = asyncio.create_task(env.service.tick_campaign(env.campaign, now_utc=NOW_IN))
    await entered.wait()
    paused = env.service.set_campaign_enabled(env.campaign.id, enabled=False)
    assert paused["enabled"] is False
    gate.set()
    await tick_task
    state = env.service.get_campaign_state(env.campaign.id)
    assert state["enabled"] is False
    assert state["total_dialed"] == 1
    assert len(port.calls) == 1


async def test_mobile_stop_list_skipped(tmp_path: Path) -> None:
    env = _setup(tmp_path)
    port = ScriptedDialPort()
    env.service.bind_dial_port(port)
    env.contacts.save_contact(_contact("m0", "+79990000001", created_at="2026-01-01T00:00:01Z"))
    env.contacts.save_contact(_contact("m1", "+79990000002", created_at="2026-01-01T00:00:02Z"))
    env.refusals.save(RefusalRecord(
        id="ref_m", attempt_id="att_ref", campaign_id=env.campaign.id,
        phone="+79990000001", refusal_status="refused_do_not_call",
        refusal_category="Не звоните", refusal_reason="Не звоните",
        created_at="2026-01-01T00:00:00Z",
    ))
    env.service.set_campaign_enabled(env.campaign.id, enabled=True, concurrency=20)
    res = await env.service.tick_campaign(env.campaign, now_utc=NOW_IN)
    assert res["dialed_count"] == 1
    assert [c["to"] for c in port.calls] == ["+79990000002"]
