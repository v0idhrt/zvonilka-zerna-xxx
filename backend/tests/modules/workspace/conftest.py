from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI

from app.kernel.events import EventBus
from app.kernel.json_store import JsonStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository
from app.modules.campaigns.public import CampaignRepository, CampaignsService, SyncAgentResponse
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.workspace.public import PROFILE, WorkspaceRepository, WorkspaceService, router


class FakeTelephonyPort:
    def __init__(self, settings: SettingsManager, campaigns: CampaignsService) -> None:
        self._settings = settings
        self._campaigns = campaigns

    async def list_caller_ids(self) -> dict[str, Any]:
        default_cid = self._settings.settings.voximplant_caller_id or "+74950000000"
        ids = [default_cid]
        for camp in self._campaigns.list_campaigns():
            if camp.delivery.caller_id and camp.delivery.caller_id not in ids:
                ids.append(camp.delivery.caller_id)
        return {"provider": PROFILE, "configured": False, "default_caller_id": default_cid, "caller_ids": ids}


class FakeDialerPort:
    def __init__(self) -> None:
        self.states: dict[str, dict[str, Any]] = {}

    def get_campaign_state(self, campaign_id: str) -> dict[str, Any]:
        return dict(self.states.get(campaign_id, {
            "enabled": False, "concurrency": 1, "last_tick_at": None, "total_dialed": 0, "last_error": None,
        }))

    def set_campaign_enabled(
        self, campaign_id: str, enabled: bool | None = None, concurrency: int | None = None,
    ) -> dict[str, Any]:
        state = self.get_campaign_state(campaign_id)
        if enabled is not None:
            state["enabled"] = enabled
        if concurrency is not None:
            state["concurrency"] = max(1, min(20, concurrency))
        self.states[campaign_id] = state
        return dict(state)


class FakeAgentSync:
    def __init__(self, *, fail_ids: set[str] | None = None) -> None:
        self.synced_ids: list[str] = []
        self._fail_ids = fail_ids or set()

    async def sync_campaign_agent(self, campaign: Any) -> SyncAgentResponse:
        if campaign.id in self._fail_ids:
            raise RuntimeError("sync failed")
        self.synced_ids.append(campaign.id)
        return SyncAgentResponse(
            synced=True, mode="live", elevenlabs_agent_id=f"synced-{campaign.id}",
            compiled_system_prompt="ok", registered_tools=[], message="ok",
        )


def by_id(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    return next(row for row in rows if row["id"] == key)


def build_workspace_env(tmp_path: Path) -> SimpleNamespace:
    store = JsonStore(tmp_path / "rt")
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    campaigns = CampaignsService(CampaignRepository(store), EventBus())
    contacts = ContactsService(ContactsRepository(store))
    calls = CallsService(CallsRepository(store), RefusalsRepository(store), contacts, settings)
    telephony = FakeTelephonyPort(settings, campaigns)
    dialer = FakeDialerPort()
    workspace = WorkspaceService(
        WorkspaceRepository(store), settings, campaigns, contacts, calls,
        telephony_port=telephony, dialer_port=dialer,
    )
    app = FastAPI()
    app.state.container = SimpleNamespace(workspace=workspace)
    app.include_router(router)
    return SimpleNamespace(
        app=app, store=store, settings=settings, campaigns=campaigns,
        contacts=contacts, calls=calls, dialer=dialer, workspace=workspace,
    )
