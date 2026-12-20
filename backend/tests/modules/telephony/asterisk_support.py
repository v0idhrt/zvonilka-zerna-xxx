from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from app.kernel.events import EventBus
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import (
    CallsRepository,
    CallsService,
    RefusalsRepository,
    TranscriptTurn,
)
from app.modules.campaigns.public import CampaignRepository, CampaignsService
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.telephony.public import TelephonyService


class FakePostcallPort:
    def __init__(self) -> None:
        self.completed: list[dict[str, Any]] = []

    async def complete_from_telephony(
        self, call: Any, campaign: Any, *, elevenlabs_conversation_id: str | None,
        tech_status: str, recording_url: str | None, transcript: list[TranscriptTurn],
    ) -> Any:
        self.completed.append({
            "attempt_id": call.attempt_id, "tech_status": tech_status,
            "conversation_id": elevenlabs_conversation_id,
            "recording_url": recording_url, "transcript_turns": len(transcript),
        })
        call.axes = CallAxes(
            tech_status=tech_status, funnel_stage="Завершён",
            next_action="retry" if tech_status == "no_answer" else "complete",
        )
        return call


def ari_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if request.method == "GET" and path.endswith("/asterisk/info"):
        return httpx.Response(200, json={
            "system": {"version": "20.5.0"}, "build": {"os": "Linux"},
            "config": {"name": "asterisk-1"},
        })
    if request.method == "GET" and path.endswith("/endpoints"):
        return httpx.Response(200, json=[
            {"technology": "PJSIP", "resource": "100", "state": "online", "channel_ids": ["ch1"]},
            {"technology": "PJSIP", "resource": "+79181234567", "state": "online", "channel_ids": []},
            {"technology": "PJSIP", "resource": "trunk", "state": "online", "channel_ids": []},
        ])
    if request.method == "POST" and path.endswith("/channels"):
        return httpx.Response(200, json={"id": "ast-live", "name": "PJSIP/100"})
    if request.method == "DELETE" and "/channels/" in path:
        return httpx.Response(204)
    raise AssertionError(f"{request.method} {path}")


def make_service(
    tmp_path: Path,
    *,
    asterisk: bool = False,
    telephony_provider: str = "voximplant_ru",
    campaign_provider: str | None = None,
    handler: Any = None,
):
    store = JsonStore(tmp_path / "rt")
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    settings.settings.telephony_provider = telephony_provider
    if asterisk:
        settings.settings.asterisk_ari_url = "http://ari.local:8088/ari"
        settings.settings.asterisk_ari_username = "ari"
        settings.settings.asterisk_ari_password = "secret"
        settings.settings.asterisk_caller_id = "+74951112233"
    contacts = ContactsService(ContactsRepository(store))
    calls = CallsService(CallsRepository(store), RefusalsRepository(store), contacts, settings)
    campaigns = CampaignsService(CampaignRepository(store), EventBus())
    if campaign_provider:
        camp = campaigns.get_campaign("agro-procurement-default")
        camp.delivery.provider = campaign_provider
        campaigns.create_campaign(camp)
    port = FakePostcallPort()
    seen: list[httpx.Request] = []
    transport_handler = handler or ari_handler

    def transport(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return transport_handler(request)

    service = TelephonyService(
        settings, campaigns, contacts, calls, IdempotencyStore(store),
        postcall_port=port,
        http_client_factory=lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(transport), **kw
        ),
    )
    return service, calls, contacts, port, seen
