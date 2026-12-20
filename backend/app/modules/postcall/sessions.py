from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig, CampaignsService, compile_elevenlabs_tools
from app.modules.voice.public import VoiceService

from .contracts import WebRTCSessionRequest, WebRTCSessionResponse


async def create_webrtc_session(
    req: WebRTCSessionRequest,
    campaign: CampaignConfig,
    *,
    campaigns: CampaignsService,
    calls: CallsService,
    voice: VoiceService,
    settings_manager: SettingsManager,
) -> WebRTCSessionResponse:
    tools = compile_elevenlabs_tools(campaign, settings_manager.settings.public_webhook_base_url)
    context = calls.build_contact_call_context(
        phone=req.phone,
        campaign_id=campaign.id,
        fallback_supplier=req.supplier_name,
        fallback_lead_source=req.lead_source,
        fresh_call=req.fresh_call,
    )
    call = calls.create_call_session(
        campaign=campaign, phone=req.phone, supplier_name=req.supplier_name, tech_status="dialing",
    )
    existing_agent_id = campaign.elevenlabs_agent_id
    response = WebRTCSessionResponse(
        attempt_id=call.attempt_id,
        campaign_id=campaign.id,
        mode="mock_no_key",
        elevenlabs_agent_id=existing_agent_id,
        client_tools=[str(tool["name"]) for tool in tools],
        dynamic_variables=context,
    )

    try:
        if req.auto_sync and not existing_agent_id and voice.is_configured():
            response.elevenlabs_agent_id = (await campaigns.sync_agent(campaign.id)).elevenlabs_agent_id

        credentials = await voice.fetch_webrtc_credentials(response.elevenlabs_agent_id)
        if req.auto_sync and existing_agent_id and credentials.mode != "live" and "404" in (credentials.error or ""):
            latest = campaigns.get_campaign(campaign.id)
            if latest.elevenlabs_agent_id == existing_agent_id:
                # The public update method preserves the previous ID when given None.
                campaigns.create_campaign(latest.model_copy(update={"elevenlabs_agent_id": None}))
                latest = campaigns.get_campaign(campaign.id)
            response.elevenlabs_agent_id = latest.elevenlabs_agent_id
            if not response.elevenlabs_agent_id:
                response.elevenlabs_agent_id = (await campaigns.sync_agent(campaign.id)).elevenlabs_agent_id
            credentials = await voice.fetch_webrtc_credentials(response.elevenlabs_agent_id)
    except (HTTPException, httpx.HTTPError) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        response.error = f"Не удалось создать live-сессию ElevenLabs: {detail}"
        return response

    if credentials.conversation_id:
        call.elevenlabs_conversation_id = credentials.conversation_id
        calls.save_call(call)
    if credentials.mode == "live":
        response.mode = "live"
        response.conversation_token = credentials.conversation_token
        response.signed_url = credentials.signed_url
    response.error = credentials.error
    return response
