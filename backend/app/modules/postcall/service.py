from __future__ import annotations

from fastapi import HTTPException

from app.kernel.http import HttpClientFactory
from app.kernel.outcomes import TechStatusType
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallRecord, CallsService, TranscriptTurn
from app.modules.campaigns.public import CampaignConfig, CampaignsService
from app.modules.contacts.public import ContactsService
from app.modules.extraction.public import ExtractionService
from app.modules.tools.public import ToolsService
from app.modules.voice.public import VoiceService

from .complete import complete_call
from .contracts import CallCompleteRequest, CallSimulateRequest, WebRTCSessionRequest, WebRTCSessionResponse
from .sessions import create_webrtc_session
from .simulations.runner import simulate_call_scenario
from .webhook import WebhookDispatcher, dispatch_post_call_webhook


class PostcallService:
    def __init__(
        self,
        campaigns: CampaignsService,
        contacts: ContactsService,
        calls: CallsService,
        extraction: ExtractionService,
        voice: VoiceService,
        tools: ToolsService,
        settings_manager: SettingsManager,
        http_factory: HttpClientFactory,
        *,
        webhook_dispatcher: WebhookDispatcher = dispatch_post_call_webhook,
    ) -> None:
        self._campaigns = campaigns
        self._contacts = contacts
        self._calls = calls
        self._extraction = extraction
        self._voice = voice
        self._tools = tools
        self._settings_manager = settings_manager
        self._http_factory = http_factory
        self._webhook_dispatcher = webhook_dispatcher

    async def start_webrtc_session(self, req: WebRTCSessionRequest) -> WebRTCSessionResponse:
        return await create_webrtc_session(
            req, self._campaigns.get_campaign(req.campaign_id),
            campaigns=self._campaigns, calls=self._calls, voice=self._voice, settings_manager=self._settings_manager,
        )

    async def complete_call(self, call: CallRecord, campaign: CampaignConfig, req: CallCompleteRequest) -> CallRecord:
        return await complete_call(
            call, campaign, req, calls=self._calls, contacts=self._contacts, extraction=self._extraction,
            voice=self._voice, http_factory=self._http_factory, webhook_dispatcher=self._webhook_dispatcher,
        )

    async def complete_call_by_id(self, attempt_id: str, req: CallCompleteRequest) -> CallRecord:
        call = self.get_call_detail(attempt_id)
        campaign = self._campaigns.get_campaign(call.campaign_id)
        return await self.complete_call(call, campaign, req)

    async def complete_from_telephony(
        self,
        call: CallRecord,
        campaign: CampaignConfig,
        *,
        elevenlabs_conversation_id: str | None,
        tech_status: TechStatusType,
        recording_url: str | None,
        transcript: list[TranscriptTurn],
    ) -> CallRecord:
        return await self.complete_call(call, campaign, CallCompleteRequest(
            elevenlabs_conversation_id=elevenlabs_conversation_id,
            tech_status=tech_status,
            recording_url=recording_url,
            transcript=transcript,
        ))

    async def simulate_call(self, req: CallSimulateRequest) -> CallRecord:
        campaign = self._campaigns.get_campaign(req.campaign_id)
        return await simulate_call_scenario(req, campaign, self._calls, self._tools, self.complete_call)

    def list_calls(self, campaign_id: str | None = None) -> list[CallRecord]:
        return self._calls.list_calls(campaign_id=campaign_id)

    def get_call_detail(self, attempt_id: str) -> CallRecord:
        call = self._calls.get_call(attempt_id)
        if call is None:
            raise HTTPException(status_code=404, detail=f"Сессия звонка '{attempt_id}' не найдена")
        return call

    async def get_call_audio(self, attempt_id: str) -> tuple[bytes, str]:
        call = self.get_call_detail(attempt_id)
        if not call.elevenlabs_conversation_id:
            raise HTTPException(status_code=404, detail="Для этого звонка нет аудиозаписи ElevenLabs")
        return await self._voice.fetch_audio(call.elevenlabs_conversation_id)
