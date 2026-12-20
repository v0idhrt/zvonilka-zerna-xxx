from __future__ import annotations

from typing import Any

from app.kernel.outcomes import CallAxes
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig
from app.modules.contacts.public import ContactRecord, ContactsService
from app.modules.dialer.contracts import OutboundDialPort
from app.modules.dialer.domain.mobile_policy import (
    deferred_message,
    deferred_reason,
    is_deferred_result,
    is_mobile_campaign,
)


class DialAttemptRunner:
    """Executes a single dial attempt over a contact without clobbering fast webhooks."""

    def __init__(self, contacts: ContactsService, calls: CallsService) -> None:
        self._contacts = contacts
        self._calls = calls
        self._issued: set[str] = set()

    def _next_attempt_id(self, contact: ContactRecord) -> str:
        base = f"att_d_{contact.id}_t{contact.touch_count + 1}"
        candidate = base
        suffix = 1
        while candidate in self._issued or self._calls.get_call(candidate) is not None:
            suffix += 1
            candidate = f"{base}_{suffix}"
        return candidate

    def _fresh(self, contact: ContactRecord) -> ContactRecord:
        return self._contacts.find_by_phone(contact.phone, contact.campaign_id) or contact

    @staticmethod
    def _untouched(
        current: ContactRecord,
        original_attempt: str | None,
        original_touch: int,
    ) -> bool:
        return (
            current.last_attempt_id == original_attempt
            and current.touch_count == original_touch
            and current.axes.tech_status == "dialing"
        )

    def _restore_if_untouched(
        self,
        contact: ContactRecord,
        original_axes: CallAxes,
        original_attempt: str | None,
        original_touch: int,
    ) -> None:
        current = self._fresh(contact)
        if self._untouched(current, original_attempt, original_touch):
            current.axes = original_axes.model_copy()
            self._contacts.save_contact(current)

    def _mark_failed_if_untouched(
        self,
        contact: ContactRecord,
        original_attempt: str | None,
        original_touch: int,
    ) -> None:
        current = self._fresh(contact)
        if self._untouched(current, original_attempt, original_touch):
            current.axes.tech_status = "failed"
            self._contacts.save_contact(current)

    def _save_dialed(
        self,
        contact: ContactRecord,
        dial_res: dict[str, Any],
        attempt_id: str,
        original_attempt: str | None,
        original_touch: int,
    ) -> None:
        current = self._fresh(contact)
        if not self._untouched(current, original_attempt, original_touch):
            return
        current.last_attempt_id = dial_res.get("attempt_id", attempt_id)
        if not dial_res.get("ok"):
            current.axes.tech_status = "failed"
        self._contacts.save_contact(current)

    async def dial(
        self,
        campaign: CampaignConfig,
        contact: ContactRecord,
        port: OutboundDialPort | None,
    ) -> dict[str, Any]:
        current = self._fresh(contact)
        original_axes = current.axes.model_copy()
        original_attempt = current.last_attempt_id
        original_touch = current.touch_count
        attempt_id = self._next_attempt_id(current)
        current.axes.tech_status = "dialing"
        self._contacts.save_contact(current)
        try:
            if port is None:
                raise RuntimeError("OutboundDialPort не настроен")
            dial_res = await port.dial_contact(
                campaign=campaign,
                to=current.phone,
                caller_id=campaign.delivery.caller_id,
                supplier_name=current.supplier_name,
                lead_source=current.lead_source,
                attempt_id=attempt_id,
            )
        except Exception as exc:
            self._issued.add(attempt_id)
            if is_mobile_campaign(campaign):
                self._restore_if_untouched(
                    current, original_axes, original_attempt, original_touch
                )
                return {
                    "kind": "error",
                    "reason": "mobile_unavailable",
                    "error": str(exc),
                }
            self._mark_failed_if_untouched(current, original_attempt, original_touch)
            return {"kind": "error", "reason": "dial_error", "error": str(exc)}
        if is_deferred_result(dial_res):
            self._restore_if_untouched(
                current, original_axes, original_attempt, original_touch
            )
            return {
                "kind": "deferred",
                "reason": deferred_reason(dial_res),
                "message": deferred_message(dial_res),
            }
        self._issued.add(attempt_id)
        returned_id = dial_res.get("attempt_id")
        if returned_id:
            self._issued.add(str(returned_id))
        self._save_dialed(
            current, dial_res, attempt_id, original_attempt, original_touch
        )
        return {
            "kind": "dialed",
            "result": dial_res,
            "ok": bool(dial_res.get("ok")),
        }
