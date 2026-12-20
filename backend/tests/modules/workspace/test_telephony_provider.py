from __future__ import annotations

from pathlib import Path

import httpx

from app.modules.workspace.public import ASTERISK_PROFILE, PROFILE
from tests.modules.workspace.conftest import build_workspace_env, by_id


def _campaign(cid: str, *, profile: str, extra: dict | None = None) -> dict:
    return {
        "id": cid,
        "name": f"Кампания {cid}",
        "profile": profile,
        "number": "+74959990000",
        "zone": "Europe/Moscow",
        "attempts": 1,
        "interval": 15,
        "parallel": 2,
        **(extra or {}),
    }


def _attach(db: dict, cid: str, config: dict) -> None:
    db["campaigns"].append({"id": cid, "name": config["name"], "status": "На паузе", "activeVersion": f"v-{cid}"})
    db["voice"]["versions"].append({
        "id": f"v-{cid}",
        "config": config,
        "agent": {},
        "knowledge": [],
        "tools": [],
        "phone": by_id(db["telephony"], config.get("profile") or PROFILE),
    })


async def test_telephony_profiles_and_meta_for_voximplant_and_asterisk(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    env.settings.settings.asterisk_caller_id = "+74959990000"
    env.settings.settings.asterisk_ari_url = "http://asterisk.local:8088/ari"
    env.settings.settings.asterisk_ari_username = "ari-user"
    env.settings.settings.asterisk_ari_password = "ari-secret"
    env.settings.settings.telephony_provider = "asterisk"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        res = (await client.post("/api/workspace/hydrate", json={
            "db": {"telephony": [{"id": "custom-sim", "provider": "Симуляция", "status": "Подключён"}]},
        })).json()
    telephony = res["db"]["telephony"]
    vox = by_id(telephony, PROFILE)
    asterisk = by_id(telephony, ASTERISK_PROFILE)
    assert [row["id"] for row in telephony[:2]] == [PROFILE, ASTERISK_PROFILE]
    assert telephony[-1]["id"] == "custom-sim"
    assert vox["provider"] == "Voximplant RU (ОАТС)" and vox["type"] == "API"
    assert vox["status"] == "Подключён" and vox["mode"] == "dry_run"
    assert asterisk["provider"] == "Asterisk (Своя АТС / SIP)" and asterisk["type"] == "SIP"
    assert asterisk["status"] == "Подключён" and asterisk["mode"] == "live"
    assert asterisk["name"] == "+74959990000"
    assert asterisk["host"] == "http://asterisk.local:8088/ari"
    assert res["meta"]["asterisk_configured"] is True
    assert res["meta"]["telephony_provider"] == "asterisk"
    assert res["meta"]["voximplant_configured"] is False


async def test_asterisk_campaign_compiles_persists_and_projects_provider(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    env.settings.settings.asterisk_caller_id = "+74959990000"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        hydrated = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        _attach(hydrated, "ast-profile", _campaign("ast-profile", profile=ASTERISK_PROFILE))
        _attach(hydrated, "ast-provider", _campaign(
            "ast-provider", profile=PROFILE, extra={"telephonyProvider": ASTERISK_PROFILE},
        ))
        saved = await client.put("/api/workspace", json={"db": hydrated})
        assert saved.status_code == 200, saved.text
        db = saved.json()["db"]

        for cid in ("ast-profile", "ast-provider"):
            camp = env.campaigns.get_campaign(cid)
            assert camp.delivery.provider == ASTERISK_PROFILE
            assert camp.delivery.caller_id == "+74959990000"
            version = by_id(db["voice"]["versions"], f"v-{cid}")
            assert version["config"]["profile"] == ASTERISK_PROFILE
            assert version["config"]["telephonyProvider"] == ASTERISK_PROFILE
            assert version["phone"]["id"] == ASTERISK_PROFILE

        inherited_cfg = by_id(db["voice"]["versions"], "v-ast-profile")["config"]
        inherited_cfg.pop("profile", None)
        inherited_cfg.pop("telephonyProvider", None)
        by_id(db["voice"]["versions"], "v-ast-profile")["config"] = inherited_cfg
        inherited = await client.put("/api/workspace", json={"db": db})
        assert inherited.status_code == 200, inherited.text
        assert env.campaigns.get_campaign("ast-profile").delivery.provider == ASTERISK_PROFILE
        projected = by_id(inherited.json()["db"]["voice"]["versions"], "v-ast-profile")["config"]
        assert projected["profile"] == ASTERISK_PROFILE and projected["telephonyProvider"] == ASTERISK_PROFILE

        switched_db = inherited.json()["db"]
        switched_cfg = by_id(switched_db["voice"]["versions"], "v-ast-profile")["config"]
        switched_cfg["profile"] = PROFILE
        switched_cfg["telephonyProvider"] = PROFILE
        switched = await client.put("/api/workspace", json={"db": switched_db})
        assert switched.status_code == 200, switched.text
        assert env.campaigns.get_campaign("ast-profile").delivery.provider == PROFILE
        switched_config = by_id(switched.json()["db"]["voice"]["versions"], "v-ast-profile")["config"]
        assert switched_config["profile"] == PROFILE and switched_config["telephonyProvider"] == PROFILE
