from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.kernel.clock import utc_now_iso
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.contracts import CallRecord, RefusalRecord
from app.modules.calls.domain.context import compose_contact_call_context
from app.modules.calls.refusals_repo import RefusalsRepository
from app.modules.calls.repo import CallsRepository
from app.modules.campaigns.contracts import CampaignConfig
from app.modules.contacts.public import ContactsService


class CallsService:
    def __init__(
        self,
        calls_repo: CallsRepository,
        refusals_repo: RefusalsRepository,
        contacts: ContactsService,
        settings_manager: SettingsManager,
    ) -> None:
        self._calls_repo = calls_repo
        self._refusals_repo = refusals_repo
        self._contacts = contacts
        self._settings_manager = settings_manager

    def create_call_session(
        self,
        campaign: CampaignConfig,
        phone: str = "+79990000000",
        supplier_name: str | None = None,
        attempt_id: str | None = None,
        tech_status: str = "dialing",
    ) -> CallRecord:
        att_id = attempt_id or f"att_{uuid4().hex[:8]}"
        existing = self._calls_repo.get(att_id)
        if existing is not None:
            return existing

        extracted: dict[str, Any] = {f.name: None for f in campaign.schema_config.fields}
        if supplier_name and "supplier_name" in extracted:
            extracted["supplier_name"] = supplier_name
        elif supplier_name and campaign.schema_config.fields:
            # Populate first string field if custom campaign doesn't name it supplier_name
            extracted["supplier_name"] = supplier_name

        if tech_status in {"queued", "dialing", "ringing"}:
            initial_stage = "Ожидание дозвона"
        else:
            initial_stage = (
                campaign.funnel_rules.stages[0] if campaign.funnel_rules.stages else ""
            )
        record = CallRecord(
            attempt_id=att_id,
            campaign_id=campaign.id,
            phone=phone,
            created_at=utc_now_iso(),
            axes=CallAxes(
                tech_status=tech_status,  # type: ignore[arg-type]
                funnel_stage=initial_stage,
                next_action="complete",
                refusal_status="active",
            ),
            extracted_fields=extracted,
            items=[],
            provenance={},
            transcript=[],
            tool_calls=[],
        )
        return self._calls_repo.save(record)

    def get_call(self, attempt_id: str) -> CallRecord | None:
        return self._calls_repo.get(attempt_id)

    def save_call(self, record: CallRecord) -> CallRecord:
        return self._calls_repo.save(record)

    def list_calls(self, campaign_id: str | None = None) -> list[CallRecord]:
        return self._calls_repo.list_calls(campaign_id=campaign_id)

    def list_calls_for_phone(self, phone: str, campaign_id: str) -> list[CallRecord]:
        return self._calls_repo.list_completed_for_phone(phone, campaign_id)

    def build_contact_call_context(
        self,
        phone: str,
        campaign_id: str,
        fallback_supplier: str | None = None,
        fallback_lead_source: str | None = None,
        *,
        fresh_call: bool = False,
    ) -> dict[str, str]:
        """Builds dynamicVariables context from contact card + confirmed outbound callback history."""
        contact = None if fresh_call else self._contacts.find_by_phone(phone, campaign_id)
        history = [] if fresh_call else self._calls_repo.list_completed_for_phone(phone, campaign_id)
        return compose_contact_call_context(
            phone,
            contact,
            history,
            tts_model=self._settings_manager.settings.elevenlabs_tts_model,
            fallback_supplier=fallback_supplier,
            fallback_lead_source=fallback_lead_source,
        )

    def is_phone_in_stop_list(self, phone: str, campaign_id: str) -> RefusalRecord | None:
        return self._refusals_repo.find_active_stop(phone, campaign_id)

    def upsert_refusal_from_call(self, call: CallRecord) -> RefusalRecord | None:
        if call.axes.refusal_status == "active":
            return None

        # Deduplicate by (campaign_id, phone) so repeated refusals update the existing card instead of duplicating
        existing_ref = self._refusals_repo.find_by_phone(call.phone, call.campaign_id)
        ref_id = existing_ref.id if existing_ref else f"ref_{call.attempt_id}"
        category = (
            "Не звоните"
            if call.axes.refusal_status == "refused_do_not_call"
            else "Нецелевой"
        )
        supplier_name = call.extracted_fields.get("supplier_name") or (
            existing_ref.supplier_name if existing_ref else None
        )
        reason = call.refusal_reason or (
            "Абонент попросил больше не звонить"
            if call.axes.refusal_status == "refused_do_not_call"
            else "Предприятие не является целевым по профилю кампании"
        )
        now_iso = call.completed_at or call.created_at
        rec = RefusalRecord(
            id=ref_id,
            attempt_id=call.attempt_id,
            campaign_id=call.campaign_id,
            phone=call.phone,
            supplier_name=str(supplier_name) if supplier_name else None,
            refusal_status=call.axes.refusal_status,
            refusal_category=category,  # type: ignore[arg-type]
            refusal_reason=reason,
            reason=reason,
            axes=call.axes.model_copy(),
            extracted_fields=dict(call.extracted_fields),
            auto_dial_paused=True,
            review_status="pending",
            manager_note=existing_ref.manager_note if existing_ref else None,
            recording_url=call.recording_url,
            transcript=list(call.transcript),
            created_at=existing_ref.created_at if existing_ref else now_iso,
            updated_at=now_iso,
        )
        saved = self._refusals_repo.save(rec)

        # Also update matching contact in queue if present so auto-dial stops
        self._contacts.apply_refusal_pause(
            call.phone,
            call.campaign_id,
            call.axes,
            call.attempt_id,
        )
        return saved

    def update_refusal_review(
        self,
        refusal_id: str,
        review_status: str,
        manager_note: str | None = None,
    ) -> RefusalRecord | None:
        rec = self._refusals_repo.get(refusal_id)
        if rec is None:
            return None
        rec.review_status = review_status  # type: ignore[assignment]
        if manager_note is not None:
            rec.manager_note = manager_note
        rec.updated_at = utc_now_iso()
        if review_status == "returned_to_queue":
            rec.auto_dial_paused = False
            self._contacts.return_to_queue(rec.phone, rec.campaign_id)
        else:
            rec.auto_dial_paused = True
        return self._refusals_repo.save(rec)

    def list_refusals(self, campaign_id: str | None = None) -> list[RefusalRecord]:
        return self._refusals_repo.list_refusals(campaign_id=campaign_id)
