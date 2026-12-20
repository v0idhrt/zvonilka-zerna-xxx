from __future__ import annotations

from pathlib import Path

import httpx

from app.kernel.outcomes import CallAxes
from app.modules.calls.public import CallRecord
from app.modules.workspace.public import (
    ASTERISK_MOBILE_PROFILE,
    ASTERISK_PROFILE,
    PROFILE,
)
from tests.modules.workspace.conftest import build_workspace_env, by_id


def _campaign(cid: str, *, profile: str, extra: dict | None = None) -> dict:
    return {
        "id": cid,
        "name": f"Кампания {cid}",
        "profile": profile,
        "telephonyProvider": profile,
        "number": "+74959990000",
        "zone": "Europe/Moscow",
        "attempts": 1,
        "interval": 15,
        "parallel": 4,
        "contacts": [],
        **(extra or {}),
    }


def _attach(db: dict, cid: str, config: dict, *, status: str = "Активна") -> None:
    db["campaigns"].append({"id": cid, "name": config["name"], "status": status, "activeVersion": f"v-{cid}"})
    db["voice"]["versions"].append({
        "id": f"v-{cid}",
        "config": config,
        "agent": {},
        "knowledge": [],
        "tools": [],
        "phone": by_id(db["telephony"], config.get("profile") or PROFILE),
    })


async def test_mobile_profile_roundtrip_projection_and_caller_id(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        hydrated = await client.post("/api/workspace/hydrate", json={
            "db": {"telephony": [{"id": "custom-sim", "provider": "Симуляция", "status": "Подключён"}]},
        })
        assert hydrated.status_code == 200
        db = hydrated.json()["db"]
        telephony = db["telephony"]
        assert [row["id"] for row in telephony[:3]] == [PROFILE, ASTERISK_PROFILE, ASTERISK_MOBILE_PROFILE]
        assert telephony[-1]["id"] == "custom-sim"
        mobile = by_id(telephony, ASTERISK_MOBILE_PROFILE)
        assert mobile["name"] == "Мой телефон" and mobile["lines"] == "1"
        assert mobile["numbers"] == "" and mobile["status"] == "Не подключён"
        assert mobile["mode"] == "dry_run"
        assert hydrated.json()["meta"] == {
            "elevenlabs_configured": False,
            "voximplant_configured": False,
            "asterisk_configured": False,
            "telephony_provider": "voximplant_ru",
            "active_calls": 0,
        }

        cfg = _campaign("mobile-roundtrip", profile=ASTERISK_MOBILE_PROFILE)
        _attach(db, "mobile-roundtrip", cfg)
        saved = await client.put("/api/workspace", json={"db": db})
        assert saved.status_code == 200, saved.text
        saved_db = saved.json()["db"]

        camp = env.campaigns.get_campaign("mobile-roundtrip")
        assert camp.delivery.provider == ASTERISK_MOBILE_PROFILE
        assert camp.delivery.caller_id == ""
        version = by_id(saved_db["voice"]["versions"], "v-mobile-roundtrip")
        assert version["phone"]["id"] == ASTERISK_MOBILE_PROFILE
        assert version["phone"]["name"] == "Мой телефон"
        assert version["config"]["profile"] == ASTERISK_MOBILE_PROFILE
        assert version["config"]["telephonyProvider"] == ASTERISK_MOBILE_PROFILE
        assert version["config"]["number"] == ""
        assert version["config"]["parallel"] == 1
        assert env.dialer.get_campaign_state("mobile-roundtrip")["concurrency"] == 1
        assert env.dialer.get_campaign_state("mobile-roundtrip")["enabled"] is False

        inherited_cfg = by_id(saved_db["voice"]["versions"], "v-mobile-roundtrip")["config"]
        inherited_cfg.pop("profile", None)
        inherited_cfg.pop("telephonyProvider", None)
        inherited = await client.put("/api/workspace", json={"db": saved_db})
        assert inherited.status_code == 200, inherited.text
        assert env.campaigns.get_campaign("mobile-roundtrip").delivery.provider == ASTERISK_MOBILE_PROFILE
        assert env.campaigns.get_campaign("mobile-roundtrip").delivery.caller_id == ""
        projected = by_id(inherited.json()["db"]["voice"]["versions"], "v-mobile-roundtrip")["config"]
        assert projected["profile"] == ASTERISK_MOBILE_PROFILE
        assert projected["telephonyProvider"] == ASTERISK_MOBILE_PROFILE
        assert projected["number"] == ""


async def test_switch_to_mobile_disables_old_dialer_and_keeps_results(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    env.calls.save_call(CallRecord(
        attempt_id="mobile-result", campaign_id="switch-camp", phone="+79991112233",
        created_at="2026-03-04T09:13:00Z", completed_at="2026-03-04T09:14:00Z",
        axes=CallAxes(tech_status="answered", next_action="schedule_date"),
        extracted_fields={"supplier_name": "ООО «Поле»"},
    ))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        db["contacts"].append({"id": "c-switch", "name": "Иван", "phone": "+79991112233", "consent": "Да"})
        cfg = _campaign("switch-camp", profile=ASTERISK_PROFILE, extra={"contacts": ["c-switch"], "parallel": 3})
        _attach(db, "switch-camp", cfg)
        first = await client.put("/api/workspace", json={"db": db})
        assert first.status_code == 200, first.text
        first_db = first.json()["db"]
        assert env.campaigns.get_campaign("switch-camp").delivery.provider == ASTERISK_PROFILE
        assert env.dialer.get_campaign_state("switch-camp")["enabled"] is True
        assert env.dialer.get_campaign_state("switch-camp")["concurrency"] == 3
        results_before = first_db["voice"]["results"]
        assert any(r["call"] == "mobile-result" for r in results_before)

        switched_cfg = by_id(first_db["voice"]["versions"], "v-switch-camp")["config"]
        switched_cfg["profile"] = ASTERISK_MOBILE_PROFILE
        switched_cfg["telephonyProvider"] = ASTERISK_MOBILE_PROFILE
        switched_cfg["parallel"] = 5
        switched = await client.put("/api/workspace", json={"db": first_db})
        assert switched.status_code == 200, switched.text
        assert env.campaigns.get_campaign("switch-camp").delivery.provider == ASTERISK_MOBILE_PROFILE
        assert env.campaigns.get_campaign("switch-camp").delivery.caller_id == ""
        assert env.dialer.get_campaign_state("switch-camp")["enabled"] is False
        assert env.dialer.get_campaign_state("switch-camp")["concurrency"] == 1
        assert switched.json()["db"]["voice"]["results"] == results_before

        env.dialer.set_campaign_enabled("switch-camp", enabled=True, concurrency=1)
        active = (await client.get("/api/workspace")).json()["db"]
        by_id(active["campaigns"], "switch-camp")["status"] = "Активна"
        resumed = await client.put("/api/workspace", json={"db": active})
        assert resumed.status_code == 200, resumed.text
        assert env.dialer.get_campaign_state("switch-camp")["enabled"] is True
        assert env.dialer.get_campaign_state("switch-camp")["concurrency"] == 1
        assert resumed.json()["db"]["voice"]["results"] == results_before

        env.dialer.set_campaign_enabled("switch-camp", enabled=False)
        paused = (await client.get("/api/workspace")).json()["db"]
        paused_save = await client.put("/api/workspace", json={"db": paused})
        assert paused_save.status_code == 200, paused_save.text
        assert env.dialer.get_campaign_state("switch-camp")["enabled"] is False


async def test_audience_only_selected_unique_contacts_are_eligible(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        db["contacts"].extend([
            {"id": "c1", "name": "Первый", "phone": "+79991112233", "consent": "Да"},
            {"id": "c2", "name": "Второй", "phone": "+79992223344", "consent": "Да"},
            {"id": "c3-dup", "name": "Дубль", "phone": "8 (999) 111-22-33", "consent": "Да"},
        ])
        cfg = _campaign(
            "audience-mobile", profile=ASTERISK_MOBILE_PROFILE,
            extra={"contacts": ["c1", "c2"]},
        )
        _attach(db, "audience-mobile", cfg, status="На паузе")
        first = await client.put("/api/workspace", json={"db": db})
        assert first.status_code == 200, first.text
        eligible = [c for c in env.contacts.list_contacts("audience-mobile") if c.dialer_eligible]
        assert {c.phone for c in eligible} == {"+79991112233", "+79992223344"}

        env.calls.save_call(CallRecord(
            attempt_id="history-mobile", campaign_id="audience-mobile", phone="+79995556677",
            created_at="2026-03-04T09:13:00Z", completed_at="2026-03-04T09:14:00Z",
            axes=CallAxes(tech_status="answered"),
        ))
        selected = env.contacts.find_by_phone("+79991112233", "audience-mobile")
        assert selected is not None
        selected.touch_count = 3
        env.contacts.save_contact(selected)

        db2 = first.json()["db"]
        cfg2 = by_id(db2["voice"]["versions"], "v-audience-mobile")["config"]
        cfg2["contacts"] = ["c1", "c3-dup"]
        second = await client.put("/api/workspace", json={"db": db2})
        assert second.status_code == 200, second.text
        contacts = env.contacts.list_contacts("audience-mobile")
        eligible = [c for c in contacts if c.dialer_eligible]
        assert [c.phone for c in eligible] == ["+79991112233"]
        assert eligible[0].touch_count == 3
        assert all(not c.dialer_eligible for c in contacts if c.phone != "+79991112233")
        db3 = second.json()["db"]
        cfg3 = by_id(db3["voice"]["versions"], "v-audience-mobile")["config"]
        assert cfg3["contacts"] == ["c1", "c3-dup"]
        assert "c2" not in cfg3["contacts"]
        assert "+79995556677" not in by_id(db3["campaigns"], "audience-mobile")["audience"]

        again = await client.put("/api/workspace", json={"db": db3})
        assert again.status_code == 200, again.text
        eligible = [c for c in env.contacts.list_contacts("audience-mobile") if c.dialer_eligible]
        assert [c.phone for c in eligible] == ["+79991112233"]
        assert by_id(again.json()["db"]["voice"]["versions"], "v-audience-mobile")["config"]["contacts"] == [
            "c1", "c3-dup",
        ]


async def test_draft_mobile_save_does_not_start_dialer(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        db["campaigns"].append({
            "id": "draft-new", "name": "Черновик", "status": "Черновик", "activeVersion": "v-draft-new",
        })
        cfg = _campaign("draft-new", profile=ASTERISK_MOBILE_PROFILE)
        db["voice"]["versions"].append({
            "id": "v-draft-new", "config": cfg, "agent": {}, "knowledge": [], "tools": [],
            "phone": by_id(db["telephony"], ASTERISK_MOBILE_PROFILE),
        })
        saved = await client.put("/api/workspace", json={"db": db})
        assert saved.status_code == 200, saved.text
        assert env.dialer.get_campaign_state("draft-new")["enabled"] is False
        assert env.dialer.get_campaign_state("draft-new")["concurrency"] == 1

        empty_db = saved.json()["db"]
        empty_db["campaigns"].append({
            "id": "draft-skip", "name": "Пустой черновик", "status": "Черновик",
        })
        empty_db["voice"]["drafts"]["draft-skip"] = _campaign("draft-skip", profile=ASTERISK_MOBILE_PROFILE)
        skipped = await client.put("/api/workspace", json={"db": empty_db})
        assert skipped.status_code == 200, skipped.text
        assert all(c.id != "draft-skip" for c in env.campaigns.list_campaigns())
        assert env.dialer.get_campaign_state("draft-skip")["enabled"] is False
