from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from app.kernel.clock import utc_now_iso
from app.kernel.events import CampaignDeleted, EventBus
from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig, CampaignsService
from app.modules.contacts.public import ContactRecord, ContactsService
from app.modules.dialer.contracts import OutboundDialPort
from app.modules.dialer.domain.schedule import is_contact_due, is_within_work_window
from app.modules.dialer.repo import DialerRepository


class DialerService:
    """Multi-campaign autonomous outbound dialer with work windows, retries, and persistence."""

    def __init__(
        self,
        repo: DialerRepository,
        campaigns: CampaignsService,
        contacts: ContactsService,
        calls: CallsService,
        events: EventBus,
        *,
        dial_port: OutboundDialPort | None = None,
    ) -> None:
        self._repo = repo
        self._campaigns = campaigns
        self._contacts = contacts
        self._calls = calls
        self._events = events
        self._dial_port = dial_port
        self._bg_task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        events.campaign_deleted.subscribe(self._on_campaign_deleted)

    def _on_campaign_deleted(self, event: CampaignDeleted) -> None:
        self._repo.delete_campaign_state(event.campaign_id)

    def bind_dial_port(self, port: OutboundDialPort) -> None:
        self._dial_port = port

    def get_campaign(self, campaign_id: str) -> CampaignConfig:
        return self._campaigns.get_campaign(campaign_id)

    def get_campaign_state(self, campaign_id: str) -> dict[str, Any]:
        return self._repo.get_state(campaign_id)

    def set_campaign_enabled(
        self,
        campaign_id: str,
        enabled: bool | None = None,
        concurrency: int | None = None,
    ) -> dict[str, Any]:
        st = self._repo.get_state(campaign_id)
        if enabled is not None:
            st["enabled"] = bool(enabled)
        if concurrency is not None:
            st["concurrency"] = max(1, min(20, int(concurrency)))
        return self._repo.save_state(campaign_id, st)

    def _is_stopped(self, contact: ContactRecord, campaign_id: str) -> bool:
        return self._calls.is_phone_in_stop_list(contact.phone, campaign_id) is not None

    def get_campaign_status(
        self,
        campaign: CampaignConfig,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        now = now_utc or datetime.now(timezone.utc)
        st = self._repo.get_state(campaign.id)
        contacts = self._contacts.list_contacts(campaign_id=campaign.id)
        in_window, local_time = is_within_work_window(campaign.delivery, now)
        max_retries = campaign.delivery.max_retries
        queued_cnt = sum(1 for c in contacts if c.axes.tech_status == "queued" and c.axes.refusal_status == "active")
        dialing_cnt = sum(1 for c in contacts if c.axes.tech_status in {"dialing", "ringing"})
        retry_cnt = sum(1 for c in contacts if c.axes.next_action == "retry" and c.axes.refusal_status == "active" and c.retry_count < max_retries)
        callback_cnt = sum(1 for c in contacts if c.axes.next_action in {"callback_evening", "schedule_date"} and c.axes.refusal_status == "active")
        due_cnt = sum(1 for c in contacts if is_contact_due(c, campaign, now, is_stopped=self._is_stopped(c, campaign.id)))
        stop_cnt = len([r for r in self._calls.list_refusals(campaign_id=campaign.id) if r.auto_dial_paused])
        work_window = f"{campaign.delivery.work_window_start}-{campaign.delivery.work_window_end} ({campaign.delivery.timezone})"
        return {
            "campaign_id": campaign.id,
            "campaign_name": campaign.name,
            "enabled": bool(st.get("enabled", False)),
            "concurrency": int(st.get("concurrency", 1)),
            "in_work_window": in_window,
            "local_time": local_time,
            "work_window": work_window,
            "max_retries": max_retries,
            "total_contacts": len(contacts),
            "queued_count": queued_cnt,
            "active_dialing_count": dialing_cnt,
            "retry_pending_count": retry_cnt,
            "scheduled_callbacks_count": callback_cnt,
            "due_now_count": due_cnt,
            "stop_list_count": stop_cnt,
            "total_dialed": int(st.get("total_dialed", 0)),
            "last_tick_at": st.get("last_tick_at"),
            "last_error": st.get("last_error"),
        }

    def get_all_status(self, now_utc: datetime | None = None) -> list[dict[str, Any]]:
        return [self.get_campaign_status(c, now_utc=now_utc) for c in self._campaigns.list_campaigns()]

    async def tick_campaign(
        self,
        campaign: CampaignConfig,
        *,
        max_calls: int | None = None,
        force_ignore_window: bool = False,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Executes one scheduling pass for a campaign."""
        now = now_utc or datetime.now(timezone.utc)
        st = self._repo.get_state(campaign.id)
        st["last_tick_at"] = utc_now_iso()
        in_window, local_time = is_within_work_window(campaign.delivery, now)
        if not in_window and not force_ignore_window:
            self._repo.save_state(campaign.id, st)
            return {
                "campaign_id": campaign.id,
                "skipped_reason": "outside_work_window",
                "local_time": local_time,
                "work_window": f"{campaign.delivery.work_window_start}-{campaign.delivery.work_window_end}",
                "dialed": [],
            }
        contacts = self._contacts.list_contacts(campaign_id=campaign.id)
        active_dialing = sum(1 for c in contacts if c.axes.tech_status in {"dialing", "ringing"})
        concurrency = int(st.get("concurrency", 1))
        available_slots = max(0, concurrency - active_dialing)
        limit = min(available_slots, max_calls) if max_calls is not None else available_slots
        if limit <= 0:
            self._repo.save_state(campaign.id, st)
            return {
                "campaign_id": campaign.id,
                "skipped_reason": "concurrency_limit_reached",
                "active_dialing_count": active_dialing,
                "dialed": [],
            }
        due_contacts = [c for c in contacts if is_contact_due(c, campaign, now, is_stopped=self._is_stopped(c, campaign.id))]
        due_contacts.sort(key=lambda c: (c.next_call_at or "", c.created_at))
        dialed_results = await self._dial_batch(campaign, due_contacts[:limit], st)
        self._repo.save_state(campaign.id, st)
        return {
            "campaign_id": campaign.id,
            "skipped_reason": None,
            "local_time": local_time,
            "dialed_count": len(dialed_results),
            "dialed": dialed_results,
        }

    async def _dial_batch(
        self,
        campaign: CampaignConfig,
        contacts: list[ContactRecord],
        st: dict[str, Any],
    ) -> list[dict[str, Any]]:
        dialed_results: list[dict[str, Any]] = []
        for contact in contacts:
            contact.axes.tech_status = "dialing"
            self._contacts.save_contact(contact)
            attempt_id = f"att_d_{contact.id}_t{contact.touch_count + 1}"
            try:
                if self._dial_port is None:
                    raise RuntimeError("OutboundDialPort не настроен")
                dial_res = await self._dial_port.dial_contact(
                    campaign=campaign,
                    to=contact.phone,
                    caller_id=campaign.delivery.caller_id,
                    supplier_name=contact.supplier_name,
                    lead_source=contact.lead_source,
                    attempt_id=attempt_id,
                )
                contact.last_attempt_id = dial_res.get("attempt_id", attempt_id)
                if not dial_res.get("ok"):
                    contact.axes.tech_status = "failed"
                self._contacts.save_contact(contact)
                dialed_results.append(dial_res)
                if dial_res.get("ok"):
                    st["total_dialed"] = int(st.get("total_dialed", 0)) + 1
                st["last_error"] = None
            except Exception as exc:
                contact.axes.tech_status = "failed"
                self._contacts.save_contact(contact)
                st["last_error"] = str(exc)
        return dialed_results

    async def tick_all_enabled(self, now_utc: datetime | None = None) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for campaign in self._campaigns.list_campaigns():
            if self._repo.get_state(campaign.id).get("enabled"):
                results.append(await self.tick_campaign(campaign, now_utc=now_utc))
        return results

    def start_background_loop(self, interval_seconds: float = 15.0) -> None:
        if self._bg_task is not None and not self._bg_task.done():
            return
        self._stop_event = asyncio.Event()
        self._bg_task = asyncio.create_task(self._loop(interval_seconds))

    async def stop_background_loop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._bg_task is not None:
            self._bg_task.cancel()
            try:
                await self._bg_task
            except asyncio.CancelledError:
                pass
            self._bg_task = None
        self._stop_event = None

    async def _loop(self, interval_seconds: float) -> None:
        stop_event = self._stop_event
        if stop_event is None:
            return
        while not stop_event.is_set():
            try:
                await self.tick_all_enabled()
            except Exception:
                pass
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                continue
