from __future__ import annotations

from app.kernel.clock import utc_now_iso
from app.kernel.http import HttpClientFactory
from app.modules.calls.public import CallRecord, CallsService, TranscriptTurn
from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactCallOutcomeUpdate, ContactsService
from app.modules.extraction.public import ExtractionService
from app.modules.voice.public import VoiceService

from .contracts import CallCompleteRequest
from .webhook import WebhookDispatcher


async def complete_call(
    call: CallRecord,
    campaign: CampaignConfig,
    req: CallCompleteRequest,
    *,
    calls: CallsService,
    contacts: ContactsService,
    extraction: ExtractionService,
    voice: VoiceService,
    http_factory: HttpClientFactory,
    webhook_dispatcher: WebhookDispatcher,
) -> CallRecord:
    call.completed_at = utc_now_iso()
    if req.elevenlabs_conversation_id:
        call.elevenlabs_conversation_id = req.elevenlabs_conversation_id
    if req.recording_url:
        call.recording_url = req.recording_url

    transcript = list(req.transcript)
    if not transcript and call.elevenlabs_conversation_id:
        fetched = await voice.fetch_transcript(call.elevenlabs_conversation_id)
        transcript = [TranscriptTurn.model_validate(turn) for turn in fetched]
    call.transcript = transcript or list(call.transcript)
    if not call.recording_url and call.elevenlabs_conversation_id and call.transcript:
        call.recording_url = f"/api/calls/{call.attempt_id}/audio"

    analysis = await extraction.analyze_call(
        campaign, call, tech_status=req.tech_status, transcript=call.transcript,
    )
    call.axes = analysis.axes
    call.refusal_reason = analysis.refusal_reason
    call.callback_scheduled_at = analysis.callback_scheduled_at
    call.callback_scheduled_at_iso = analysis.callback_scheduled_at_iso
    call.extracted_fields = analysis.extracted_fields
    call.items = analysis.items
    call.provenance = analysis.provenance
    call.post_call_webhook_status = await webhook_dispatcher(call, campaign, http_factory)
    calls.save_call(call)

    supplier_name = call.extracted_fields.get("supplier_name")
    callback_crop = call.extracted_fields.get("callback_crop")
    if not callback_crop and call.items:
        callback_crop = call.items[0].get("crop")
    contacts.apply_call_outcome(
        ContactCallOutcomeUpdate(
            attempt_id=call.attempt_id,
            campaign_id=call.campaign_id,
            phone=call.phone,
            axes=call.axes,
            callback_scheduled_at=call.callback_scheduled_at,
            callback_scheduled_at_iso=call.callback_scheduled_at_iso,
            supplier_name=str(supplier_name) if supplier_name else None,
            callback_crop=str(callback_crop) if callback_crop else None,
        ),
    )
    if call.axes.refusal_status != "active":
        calls.upsert_refusal_from_call(call)
    return call
