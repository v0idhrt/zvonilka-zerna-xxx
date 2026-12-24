from __future__ import annotations

from typing import Any

from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactsService
from app.modules.speech.public import normalize_phone_e164
from app.modules.telephony.asterisk_adapter import AsteriskClient
from app.modules.telephony.contracts import AsteriskDialRequest, AsteriskHangupRequest
from app.modules.telephony.dial_responses import blocked_dial_response
from app.modules.telephony.event_handler import mark_call_hung_up, run_provider_dial


class AsteriskOperations:
    """Orchestration of Asterisk ARI dial and hangup use-cases over shared call storage."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        calls: CallsService,
        contacts: ContactsService,
        client: AsteriskClient,
    ) -> None:
        self._settings_manager = settings_manager
        self._calls = calls
        self._contacts = contacts
        self._client = client

    async def dial(
        self, req: AsteriskDialRequest, campaign: CampaignConfig
    ) -> dict[str, Any]:
        s = self._settings_manager.settings
        normalized_to = normalize_phone_e164(req.to) or req.to.strip()
        caller_id = (
            req.caller_id
            or s.asterisk_caller_id
            or campaign.delivery.caller_id
            or "+74950000000"
        )
        if not req.allow_stop_list_override:
            blocked_ref = self._calls.is_phone_in_stop_list(normalized_to, campaign.id)
            if blocked_ref is not None:
                return blocked_dial_response(
                    campaign.id, normalized_to, blocked_ref, provider="asterisk"
                )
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
        payload = self._client.build_originate_payload(
            call=call,
            campaign=campaign,
            ctx=ctx,
            normalized_to=normalized_to,
            caller_id=caller_id,
            endpoint_override=req.endpoint_override,
        )
        base = {
            "provider": "asterisk",
            "attempt_id": call.attempt_id,
            "campaign_id": campaign.id,
            "to": normalized_to,
            "caller_id": caller_id,
            "channel_id": payload["channelId"],
            "endpoint": payload["endpoint"],
            "ari_originate_payload": payload,
        }
        if not self._client.is_configured():
            return {
                "ok": True,
                "mode": "dry_run",
                **base,
                "message": (
                    "Исходящий вызов Asterisk подготовлен в dry-run режиме "
                    "(задайте ASTERISK_ARI_URL, ASTERISK_ARI_USERNAME и "
                    "ASTERISK_ARI_PASSWORD для боевого вызова ARI)."
                ),
            }
        asterisk_response = await run_provider_dial(
            call, self._client.originate_call(payload), calls=self._calls, contacts=self._contacts,
        )
        return {
            "ok": "error" not in asterisk_response,
            "mode": "live",
            **base,
            "asterisk_response": asterisk_response,
        }

    async def hangup(self, req: AsteriskHangupRequest) -> dict[str, Any]:
        call = self._calls.get_call(req.attempt_id)
        if call is None:
            return {
                "ok": False,
                "provider": "asterisk",
                "attempt_id": req.attempt_id,
                "error": "Сессия звонка не найдена",
            }
        mark_call_hung_up(call, calls=self._calls, contacts=self._contacts)
        channel_id = req.channel_id or f"ast-{call.attempt_id}"
        asterisk_response = await self._client.hangup_channel(
            channel_id, reason=req.reason
        )
        return {
            "ok": True,
            "hung_up": True,
            "provider": "asterisk",
            "attempt_id": call.attempt_id,
            "call_id": call.attempt_id,
            "channel_id": channel_id,
            "tech_status": call.axes.tech_status,
            "reason": req.reason,
            "asterisk_response": asterisk_response,
        }
