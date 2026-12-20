from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock


from app.modules.telephony.public import AsteriskCallEventRequest

LOCAL = "http://127.0.0.1:8000"
CONTROL = {"X-Mobile-Control": "1"}
MOBILE = "asterisk_mobile"


async def publish(client, container, cid="phone", schedule=""):
    db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
    db["contacts"].extend([
        {"id": f"p{i}", "name": f"Контакт {i}", "phone": f"+7999111000{i}", "consent": consent}
        for i, consent in enumerate(["Да", "Да", "Нет"])
    ])
    db["campaigns"].append({"id": cid, "name": cid, "status": "На паузе", "activeVersion": "v1"})
    db["voice"]["versions"].append({
        "id": "v1", "config": {
            "id": cid, "name": cid, "profile": MOBILE, "telephonyProvider": MOBILE, "parallel": 10,
            "contacts": ["p0", "p1", "p2"], "zone": "Europe/Moscow", "start": "00:00", "end": "23:59",
            "attempts": 2, "interval": 15, "schedule": schedule,
        }, "agent": {}, "knowledge": [], "tools": [], "phone": {"id": MOBILE},
    })
    saved = await client.put("/api/workspace", json={"db": db})
    assert saved.status_code == 200, saved.text
    assert len(saved.json()["db"]["voice"]["queue"]) == 2
    campaign = container.campaigns.get_campaign(cid)
    campaign.elevenlabs_agent_id = "local-test-agent"
    container.campaigns.create_campaign(campaign)
    assert not container.dialer.get_campaign_state(cid)["enabled"]
    return campaign


def fake_phone(container, monkeypatch):
    line = container.telephony.mobile
    monkeypatch.setattr(line.host, "problem", lambda: None)
    monkeypatch.setattr(line.host, "ensure", AsyncMock())
    monkeypatch.setattr(line.host, "probe", AsyncMock(return_value=("ready", set())))
    monkeypatch.setattr(line.host, "stop", AsyncMock())
    monkeypatch.setattr(line.host.client, "originate_call", AsyncMock(
        side_effect=lambda payload: {"id": payload["channelId"]},
    ))
    return line


async def test_local_controls_require_confirmation_and_pause_on_disconnect(client, container, monkeypatch):
    line = fake_phone(container, monkeypatch)
    await publish(client, container)
    url = LOCAL + "/api/telephony/mobile/"
    start = LOCAL + "/api/dialer/phone/start"
    assert (await client.post(url + "connect")).status_code == 403
    assert (await client.post(url + "connect", headers={**CONTROL, "origin": "https://remote.test"})).status_code == 403
    assert (await client.post(start, headers=CONTROL)).status_code == 409
    assert (await client.post(url + "connect", headers=CONTROL)).json()["enabled"]
    try:
        for _ in range(10):
            if line.status()["ready"]:
                break
            await asyncio.sleep(0)
        assert (await client.get(url + "status")).json()["ready"]
        assert (await client.post(start)).status_code == 403
        assert (await client.post(start, headers=CONTROL, json={"concurrency": 20})).json()["concurrency"] == 1
        assert container.dialer.get_campaign_state("phone")["enabled"]
        assert not (await client.post(url + "disconnect", headers=CONTROL)).json()["enabled"]
        assert not container.dialer.get_campaign_state("phone")["enabled"]
        line.host.client.originate_call.assert_not_called()
    finally:
        await line.disconnect(shutdown=True)


async def outcome(container, attempt, kind):
    return await container.telephony.handle_asterisk_webhook_event(AsteriskCallEventRequest(
        attempt_id=attempt, event_id=f"{attempt}-{kind}", event_type=kind,
        transcript=[{"role":"user", "text":"Пшеница есть, сто тонн.", "timestamp_sec":2}] if kind == "completed" else [],
    ))


async def test_phone_queue_recovery_exclusivity_and_late_events(client, container, monkeypatch):
    line = fake_phone(container, monkeypatch)
    campaign = await publish(client, container)
    dialer = container.dialer
    dialer.set_campaign_enabled("phone", True)
    tick = dialer.tick_campaign
    assert (await tick(campaign))["skipped_reason"] == "mobile_offline"
    line.enabled = True
    line.host.probe.return_value = ("connecting", set())
    assert (await tick(campaign))["skipped_reason"] == "mobile_offline"
    assert not container.calls.list_calls()
    line.host.probe.return_value = ("ready", set())
    first = (await tick(campaign))["dialed"][0]
    attempt = first["attempt_id"]
    assert first["ok"] and first["provider"] == MOBILE
    payload = line.host.client.originate_call.call_args.args[0]
    assert payload["channelId"] == "ast-mobile-" + attempt
    assert payload["endpoint"] == "Mobile/galaxy/+79991110000" and payload["formats"] == "slin"
    assert payload["variables"]["ZVONILKA_ELEVENLABS_AGENT_ID"] == "local-test-agent"
    assert payload["variables"]["ZVONILKA_WEBHOOK_URL"] == LOCAL + "/api/webhooks/asterisk/call-event"
    assert (await tick(campaign))["dialed"] == []
    other = campaign.model_copy(deep=True, update={"id": "other"})
    container.campaigns.create_campaign(other)
    contact = container.contacts.list_contacts("phone")[1]
    container.contacts.save_contact(contact.model_copy(deep=True, update={"id": "other-p1", "campaign_id": "other"}))
    dialer.set_campaign_enabled("other", True)
    assert (await tick(other))["skipped_reason"] == "mobile_busy"
    line.host.client.originate_call.assert_called_once()
    assert (await outcome(container, attempt, "busy"))["ok"]
    assert (await outcome(container, attempt, "failed"))["deduplicated"]
    assert not line.active
    first_contact = container.contacts.list_contacts("phone")[0]
    assert first_contact.touch_count == first_contact.retry_count == 1
    assert first_contact.next_call_at
    db = (await client.get("/api/workspace")).json()["db"]
    assert {q["type"] for q in db["voice"]["queue"]} == {"Первичный", "Повтор"}
    second = (await tick(campaign))["dialed"][0]
    assert second["to"] == "+79991110001"
    await outcome(container, second["attempt_id"], "answered")
    db = (await client.get("/api/workspace")).json()["db"]
    assert next(c for c in db["calls"] if c["id"] == second["attempt_id"])["live"]
    await outcome(container, second["attempt_id"], "completed")
    assert not (await tick(campaign))["dialed"]
    later = datetime.now(timezone.utc) + timedelta(minutes=20)
    retry = (await tick(campaign, now_utc=later))["dialed"][0]
    assert retry["to"] == first["to"] and retry["attempt_id"] != attempt
    await outcome(container, retry["attempt_id"], "no_answer")
    assert not (await tick(campaign, now_utc=later + timedelta(hours=1)))["dialed"]
    assert line.host.client.originate_call.call_count == 3
    db = (await client.get("/api/workspace")).json()["db"]
    assert not db["voice"]["queue"]


async def test_future_start_and_pause_during_probe(client, container, monkeypatch):
    line = fake_phone(container, monkeypatch)
    campaign = await publish(client, container, schedule="2037-01-19T13:00")
    line.enabled = True
    container.dialer.set_campaign_enabled("phone", True)
    assert not (await container.dialer.tick_campaign(campaign))["dialed"]
    assert container.contacts.list_contacts("phone")[0].next_call_at == "2037-01-19T10:00:00Z"

    async def pause_before_dial():
        container.dialer.set_campaign_enabled("phone", False)
        return "ready", set()

    line.host.probe.side_effect = pause_before_dial
    later = datetime(2037, 1, 19, 10, tzinfo=timezone.utc)
    assert not (await container.dialer.tick_campaign(campaign, now_utc=later))["dialed"]
    line.host.client.originate_call.assert_not_called()
    assert container.contacts.list_contacts("phone")[0].axes.tech_status == "queued"
