from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from app.kernel.clock import SystemClock
from app.kernel.outcomes import CallAxes, TechStatusType
from app.kernel.settings import SettingsManager
from app.modules.calls.contracts import CallRecord, ProvenanceEntry, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig

from .contracts import PostCallAnalysisResult
from .domain.callbacks import resolve_callback_iso
from .domain.funnel_engine import classify_outcome
from .domain.item_merger import ItemMerger
from .domain.provenance import apply_llm_scalar_fallback, initialize_scalar_fields
from .domain.transcript_extractor import extract_transcript
from .llm_extractor import AsyncClient, try_llm_postcall_extraction


class ExtractionService:
    def __init__(self, settings_manager: SettingsManager) -> None:
        self._settings_manager = settings_manager
        self._clock = SystemClock()

    async def analyze_call(
        self,
        campaign: CampaignConfig,
        call: CallRecord,
        *,
        tech_status: TechStatusType,
        transcript: list[TranscriptTurn],
        reference_utc: datetime | None = None,
        http_client: AsyncClient | None = None,
    ) -> PostCallAnalysisResult:
        fields, provenance = initialize_scalar_fields(campaign.schema_config.fields, call)
        has_user_speech = any(turn.role == "user" and turn.text.strip() for turn in transcript)
        if tech_status == "answered" and not has_user_speech and not call.tool_calls:
            tech_status = "no_answer"
        if tech_status in {"busy", "no_answer", "failed"} or (tech_status == "rejected" and not has_user_speech):
            return self._retry(
                campaign, call, tech_status, fields, provenance, reference_utc or self._clock.now_utc(),
            )

        table = campaign.schema_config.items_table
        merger = ItemMerger(table.columns if table else [], provenance)
        context = extract_transcript(campaign.schema_config, transcript, fields, provenance, merger)
        merger.replay_upserts(call.tool_calls)
        llm_data = await try_llm_postcall_extraction(
            campaign, transcript, self._settings_manager.settings, http_client=http_client,
        )
        merger.apply_llm_fallback(llm_data, transcript)
        apply_llm_scalar_fallback(campaign.schema_config.fields, fields, provenance, llm_data, transcript)
        items = merger.finish()

        outcome = classify_outcome(
            campaign, tech_status, transcript, fields, items, provenance,
            context.callback_crop or context.agent_crop,
        )
        callback_iso = resolve_callback_iso(
            outcome.callback_scheduled_at,
            timezone_name=campaign.delivery.timezone,
            reference_utc=reference_utc or self._clock.now_utc(),
        )
        if callback_iso is None and outcome.callback_scheduled_at and call.callback_scheduled_at_iso:
            callback_iso = call.callback_scheduled_at_iso
        return PostCallAnalysisResult(
            axes=outcome.axes,
            refusal_reason=outcome.refusal_reason,
            callback_scheduled_at=outcome.callback_scheduled_at,
            callback_scheduled_at_iso=callback_iso,
            extracted_fields=fields,
            items=items,
            provenance=provenance,
        )

    @staticmethod
    def _retry(
        campaign: CampaignConfig,
        call: CallRecord,
        tech_status: TechStatusType,
        fields: dict[str, Any],
        provenance: dict[str, ProvenanceEntry],
        now: datetime,
    ) -> PostCallAnalysisResult:
        retry_at = (
            now.astimezone(timezone.utc) + timedelta(minutes=campaign.delivery.retry_interval_minutes)
        ).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        return PostCallAnalysisResult(
            axes=CallAxes(tech_status=tech_status, funnel_stage="Ожидание дозвона", next_action="retry"),
            refusal_reason=call.refusal_reason,
            callback_scheduled_at=retry_at,
            callback_scheduled_at_iso=retry_at,
            extracted_fields=fields,
            items=deepcopy(call.items),
            provenance=provenance,
        )
