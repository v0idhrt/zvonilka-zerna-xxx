from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.events import CredentialsRotated, EventBus
from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.campaigns.public import CampaignRepository
from app.modules.system.public import SystemService, router
from app.modules.voice.public import VoiceService


class _RecordingVoice(VoiceService):
    def __init__(self, settings_manager: SettingsManager) -> None:
        super().__init__(settings_manager)
        self.reset_calls = 0

    def reset_caches(self) -> None:
        self.reset_calls += 1
        super().reset_caches()


def _build(tmp_path: Path) -> tuple[FastAPI, SystemService, SettingsManager, CampaignRepository, EventBus, _RecordingVoice]:
    store = JsonStore(tmp_path / "rt")
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    campaigns = CampaignRepository(store)
    events = EventBus()
    voice = _RecordingVoice(settings)
    service = SystemService(settings, campaigns, events, voice)
    app = FastAPI()
    app.state.container = SimpleNamespace(system=service)
    app.include_router(router)
    return app, service, settings, campaigns, events, voice


async def test_health_and_credentials_persist_and_mask_secrets(tmp_path: Path) -> None:
    app, _, settings, campaigns, events, voice = _build(tmp_path)
    rotated: list[CredentialsRotated] = []
    events.credentials_rotated.subscribe(rotated.append)
    campaign = campaigns.list_all()[0]
    campaign.elevenlabs_agent_id = "agent_old"
    campaign.last_synced_at = "2026-01-01T00:00:00Z"
    campaigns.save(campaign)
    secret_key = "sk-elevenlabs-secret-1234567890"

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        health = await client.get("/api/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["elevenlabs_configured"] is False

        updated = await client.post(
            "/api/settings/credentials",
            json={"elevenlabs_api_key": secret_key},
        )
        assert updated.status_code == 200
        assert updated.json()["elevenlabs_configured"] is True
        assert settings.settings.elevenlabs_api_key == secret_key
        assert "ELEVENLABS_API_KEY" in (tmp_path / ".env").read_text(encoding="utf-8")
        assert campaign.elevenlabs_agent_id is None
        assert campaign.last_synced_at is None
        assert rotated == [CredentialsRotated(elevenlabs_key_changed=True)]
        assert voice.reset_calls == 1

        credentials = await client.get("/api/system/credentials")
        assert credentials.status_code == 200
        creds_body = credentials.json()
        assert creds_body["elevenlabs_api_key_configured"] is True
        assert creds_body["secret_masks"]["elevenlabs_api_key"] == "sk-e••••7890"
        assert secret_key not in credentials.text

        new_key = "sk-elevenlabs-secret-rotated-9876543210"
        campaign.elevenlabs_agent_id = "agent_synced"
        campaigns.save(campaign)
        put_res = await client.put(
            "/api/system/credentials",
            json={"elevenlabs_api_key": new_key, "smtp_password": "smtp-secret-password"},
        )
        assert put_res.status_code == 200
        put_body = put_res.json()
        assert put_body["ok"] is True
        assert put_body["status"] == "ok"
        assert put_body["elevenlabs_configured"] is True

        env_text = (tmp_path / ".env").read_text(encoding="utf-8")
        assert new_key in env_text
        assert "SMTP_PASSWORD" in env_text
        assert campaign.elevenlabs_agent_id is None
        assert rotated == [
            CredentialsRotated(elevenlabs_key_changed=True),
            CredentialsRotated(elevenlabs_key_changed=True),
        ]
        assert voice.reset_calls == 2

        creds_after = await client.get("/api/system/credentials")
        assert creds_after.json()["secret_masks"]["smtp_password"] == "smtp••••word"

        unchanged = await client.post(
            "/api/settings/credentials",
            json={"elevenlabs_api_key": new_key},
        )
        assert unchanged.status_code == 200
        assert len(rotated) == 2
        assert voice.reset_calls == 2


async def test_credentials_update_without_key_change_skips_invalidation(tmp_path: Path) -> None:
    app, _, _, campaigns, events, voice = _build(tmp_path)
    rotated: list[CredentialsRotated] = []
    events.credentials_rotated.subscribe(rotated.append)
    campaign = campaigns.list_all()[0]
    campaign.elevenlabs_agent_id = "agent_keep"
    campaigns.save(campaign)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.post(
            "/api/settings/credentials",
            json={"elevenlabs_llm_model": "gemini-2.0-flash"},
        )
        assert res.status_code == 200
        assert res.json()["elevenlabs_configured"] is False

    assert campaign.elevenlabs_agent_id == "agent_keep"
    assert rotated == []
    assert voice.reset_calls == 0


async def test_asterisk_credentials_persist_and_mask_password(tmp_path: Path) -> None:
    app, _, settings, _, _, _ = _build(tmp_path)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        res = await client.put(
            "/api/system/credentials",
            json={
                "telephony_provider": "asterisk",
                "asterisk_ari_url": "http://127.0.0.1:8088/ari",
                "asterisk_ari_username": "zvonilka",
                "asterisk_ari_password": "ari-super-secret-password",
                "asterisk_sip_trunk": "gsm-gateway",
                "asterisk_caller_id": "+79991234567",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["asterisk_configured"] is True
        assert body["telephony_provider"] == "asterisk"
        assert settings.settings.asterisk_sip_trunk == "gsm-gateway"

        creds = await client.get("/api/system/credentials")
        assert creds.status_code == 200
        creds_body = creds.json()
        assert creds_body["telephony_provider"] == "asterisk"
        assert creds_body["asterisk_configured"] is True
        assert creds_body["asterisk_ari_password_configured"] is True
        assert creds_body["secret_masks"]["asterisk_ari_password"] == "ari-••••word"
        assert "ari-super-secret-password" not in creds.text
