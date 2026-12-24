from __future__ import annotations

from typing import Any, Callable

import httpx
from fastapi import HTTPException

from app.kernel.idempotency import IdempotencyStore
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig, CampaignsService
from app.modules.contacts.public import ContactsService
from app.modules.speech.public import normalize_phone_e164
from app.modules.telephony.adapter import VoximplantClient
from app.modules.telephony.asterisk_adapter import AsteriskClient
from app.modules.telephony.asterisk_operations import AsteriskOperations
from app.modules.telephony.contracts import (
    AsteriskCallEventRequest,
    AsteriskDialRequest,
    AsteriskHangupRequest,
    PostcallCompletePort,
    UnifiedDialRequest,
    UnifiedHangupRequest,
    VoximplantCallEventRequest,
    VoximplantDialRequest,
    VoximplantHangupRequest,
)
from app.modules.telephony.dial_responses import blocked_dial_response
from app.modules.telephony.event_handler import mark_call_hung_up, process_call_event, run_provider_dial
from app.modules.telephony.mobile_host import MobileHost
from app.modules.telephony.mobile_line import MOBILE, MobileLine


class TelephonyService:
    """Use-cases of Russian SIP telephony: dial, hangup, and idempotent PBX webhooks."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        campaigns: CampaignsService,
        contacts: ContactsService,
        calls: CallsService,
        idempotency: IdempotencyStore,
        *,
        postcall_port: PostcallCompletePort | None = None,
        http_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self._settings_manager = settings_manager
        self._campaigns = campaigns
        self._contacts = contacts
        self._calls = calls
        self._idempotency = idempotency
        self._postcall_port = postcall_port
        self.mobile = MobileLine(MobileHost(settings_manager), calls, self.handle_asterisk_webhook_event)
        self._client = VoximplantClient(settings_manager, http_client_factory)
        self._asterisk_client = AsteriskClient(settings_manager, http_client_factory)
        self._asterisk_ops = AsteriskOperations(settings_manager, calls, contacts, self._asterisk_client)

    def bind_postcall_port(self, port: PostcallCompletePort) -> None:
        self._postcall_port = port

    def get_campaign(self, campaign_id: str) -> CampaignConfig:
        return self._campaigns.get_campaign(campaign_id)

    def resolve_provider(
        self,
        explicit: str | None = None,
        campaign: CampaignConfig | None = None,
    ) -> str:
        if explicit in {"voximplant_ru", "asterisk"}:
            return str(explicit)
        if campaign is not None and campaign.delivery.provider == "asterisk":
            return "asterisk"
        if self._settings_manager.settings.telephony_provider == "asterisk":
            return "asterisk"
        return "voximplant_ru"

    async def connect(self, provider: str | None = None) -> dict[str, Any]:
        if self.resolve_provider(provider) == "asterisk":
            return await self._asterisk_client.connect()
        return await self._client.connect()

    async def list_caller_ids(self, provider: str | None = None) -> dict[str, Any]:
        extra = [
            c.delivery.caller_id
            for c in self._campaigns.list_campaigns()
            if c.delivery.caller_id
        ]
        if self.resolve_provider(provider) == "asterisk":
            return await self._asterisk_client.list_caller_ids(extra)
        return await self._client.list_caller_ids(extra)

    async def list_asterisk_endpoints(self) -> dict[str, Any]:
        return await self._asterisk_client.list_endpoints()

    async def dial(self, req: VoximplantDialRequest, campaign: CampaignConfig) -> dict[str, Any]:
        s = self._settings_manager.settings
        normalized_to = normalize_phone_e164(req.to) or req.to.strip()
        caller_id = (
            req.caller_id
            or campaign.delivery.caller_id
            or s.voximplant_caller_id
            or "+74950000000"
        )
        if not req.allow_stop_list_override:
            blocked_ref = self._calls.is_phone_in_stop_list(normalized_to, campaign.id)
            if blocked_ref is not None:
                return blocked_dial_response(campaign.id, normalized_to, blocked_ref)

        ctx = self._calls.build_contact_call_context(
            phone=normalized_to,
            campaign_id=campaign.id,
            fallback_supplier=req.supplier_name,
            fallback_lead_source=req.lead_source,
        )
        supplier_name = req.supplier_name or (
            ctx["supplier_name"] if ctx["supplier_name"] != "сельхозпредприятие" else None
        )
        call = self._calls.create_call_session(
            campaign=campaign,
            phone=normalized_to,
            supplier_name=supplier_name,
            attempt_id=req.attempt_id,
            tech_status="dialing",
        )
        custom_data = self._client._build_voximplant_custom_data(
            call=call, campaign=campaign, ctx=ctx, normalized_to=normalized_to, caller_id=caller_id
        )
        if not (s.voximplant_account_id and s.voximplant_api_key and s.voximplant_rule_id):
            return {
                "ok": True,
                "mode": "dry_run",
                "provider": "voximplant_ru",
                "attempt_id": call.attempt_id,
                "campaign_id": campaign.id,
                "to": normalized_to,
                "caller_id": caller_id,
                "script_custom_data": custom_data,
                "message": (
                    "Исходящий SIP-вызов подготовлен в dry-run режиме "
                    "(задайте VOXIMPLANT_ACCOUNT_ID, VOXIMPLANT_API_KEY и VOXIMPLANT_RULE_ID "
                    "для боевого вызова StartScenarios)."
                ),
            }
        vox_json = await run_provider_dial(
            call, self._client.execute_start_scenarios(custom_data), calls=self._calls, contacts=self._contacts,
        )
        return {
            "ok": "error" not in vox_json,
            "mode": "live",
            "provider": "voximplant_ru",
            "attempt_id": call.attempt_id,
            "campaign_id": campaign.id,
            "to": normalized_to,
            "caller_id": caller_id,
            "script_custom_data": custom_data,
            "voximplant_response": vox_json,
        }

    async def dial_asterisk(
        self, req: AsteriskDialRequest, campaign: CampaignConfig
    ) -> dict[str, Any]:
        return await self._asterisk_ops.dial(req, campaign)

    async def dial_unified(
        self, req: UnifiedDialRequest, campaign: CampaignConfig
    ) -> dict[str, Any]:
        if campaign.delivery.provider == MOBILE:
            return await self.mobile.dial(req, campaign)
        if self.resolve_provider(req.provider, campaign) == "asterisk":
            return await self.dial_asterisk(req, campaign)
        vox_req = VoximplantDialRequest(
            campaign_id=req.campaign_id,
            to=req.to,
            caller_id=req.caller_id,
            supplier_name=req.supplier_name,
            lead_source=req.lead_source,
            attempt_id=req.attempt_id,
            allow_stop_list_override=req.allow_stop_list_override,
        )
        return await self.dial(vox_req, campaign)

    async def dial_contact(
        self,
        *,
        campaign: CampaignConfig,
        to: str,
        caller_id: str | None,
        supplier_name: str | None,
        lead_source: str | None,
        attempt_id: str,
    ) -> dict[str, Any]:
        if campaign.delivery.provider == MOBILE or self.resolve_provider(None, campaign) == "asterisk":
            dial = self.mobile.dial if campaign.delivery.provider == MOBILE else self.dial_asterisk
            return await dial(
                AsteriskDialRequest(
                    campaign_id=campaign.id,
                    to=to,
                    caller_id=caller_id,
                    supplier_name=supplier_name,
                    lead_source=lead_source,
                    attempt_id=attempt_id,
                ),
                campaign,
            )
        req = VoximplantDialRequest(
            campaign_id=campaign.id,
            to=to,
            caller_id=caller_id,
            supplier_name=supplier_name,
            lead_source=lead_source,
            attempt_id=attempt_id,
        )
        return await self.dial(req, campaign)

    async def hangup(self, req: VoximplantHangupRequest) -> dict[str, Any]:
        call = self._calls.get_call(req.attempt_id)
        if call is None:
            return {"ok": False, "attempt_id": req.attempt_id, "error": "Сессия звонка не найдена"}
        mark_call_hung_up(call, calls=self._calls, contacts=self._contacts)
        return {
            "ok": True,
            "hung_up": True,
            "attempt_id": call.attempt_id,
            "call_id": call.attempt_id,
            "tech_status": call.axes.tech_status,
            "reason": req.reason,
        }

    async def hangup_asterisk(self, req: AsteriskHangupRequest) -> dict[str, Any]:
        return await self._asterisk_ops.hangup(req)

    async def hangup_unified(self, req: UnifiedHangupRequest) -> dict[str, Any]:
        if req.attempt_id == self.mobile.active:
            return await self.mobile.hangup(req.attempt_id)
        if self.resolve_provider(req.provider) == "asterisk":
            return await self.hangup_asterisk(req)
        vox_req = VoximplantHangupRequest(
            attempt_id=req.attempt_id, call_id=req.call_id, reason=req.reason
        )
        return await self.hangup(vox_req)

    async def handle_webhook_event(self, payload: VoximplantCallEventRequest) -> dict[str, Any]:
        campaign = self._resolve_campaign_for_event(payload.campaign_id, payload.attempt_id)
        return await self.on_call_event(payload, campaign)

    async def handle_asterisk_webhook_event(
        self, payload: AsteriskCallEventRequest
    ) -> dict[str, Any]:
        async with self.mobile.events:
            return await self._process_asterisk_event(payload)

    async def _process_asterisk_event(self, payload: AsteriskCallEventRequest) -> dict[str, Any]:
        existing = self._calls.get_call(payload.attempt_id)
        campaign = self._resolve_campaign_for_event(payload.campaign_id, payload.attempt_id)
        if existing and existing.completed_at and campaign.delivery.provider == MOBILE:
            return {"ok": True, "deduplicated": True, "attempt_id": payload.attempt_id,
                    "event_id": payload.event_id, "event_type": payload.event_type, "axes": existing.axes.model_dump()}
        result = await process_call_event(
            payload,
            campaign,
            calls=self._calls,
            contacts=self._contacts,
            idempotency=self._idempotency,
            postcall_port=self._postcall_port,
            provider="asterisk",
        )
        if payload.event_type not in {"dialing", "ringing", "answered"}:
            self.mobile.release(payload.attempt_id)
        return result

    def _resolve_campaign_for_event(self, campaign_id: str, attempt_id: str) -> CampaignConfig:
        existing_call = self._calls.get_call(attempt_id)
        campaign = self._find_campaign(existing_call.campaign_id if existing_call else campaign_id)
        if campaign is None:
            campaign = self._find_campaign("agro-procurement-default")
        if campaign is None:
            raise HTTPException(404, detail=f"Кампания '{campaign_id}' не найдена")
        return campaign

    def _find_campaign(self, campaign_id: str) -> CampaignConfig | None:
        return next((c for c in self._campaigns.list_campaigns() if c.id == campaign_id), None)

    async def on_call_event(
        self,
        event: VoximplantCallEventRequest,
        campaign: CampaignConfig,
    ) -> dict[str, Any]:
        return await process_call_event(
            event,
            campaign,
            calls=self._calls,
            contacts=self._contacts,
            idempotency=self._idempotency,
            postcall_port=self._postcall_port,
            provider="voximplant_ru",
        )
