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
from app.modules.dialer.dial_attempt import DialAttemptRunner
from app.modules.dialer.domain.mobile_policy import (
    clamp_requested_concurrency,
    effective_concurrency,
    is_mobile_campaign,
)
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
        self._dial_port = dial_port
        self._bg_task: asyncio.Task[None] | None = None
        self._stop_event: asyncio.Event | None = None
        self._tick_locks: dict[str, asyncio.Lock] = {}
        self._runner = DialAttemptRunner(contacts, calls)
        events.campaign_deleted.subscribe(self._on_campaign_deleted)

    def _on_campaign_deleted(self, event: CampaignDeleted) -> None:
        self._repo.delete_campaign_state(event.campaign_id)

    def bind_dial_port(self, port: OutboundDialPort) -> None:
        self._dial_port = port

    def get_campaign(self, campaign_id: str) -> CampaignConfig:
        return self._campaigns.get_campaign(campaign_id)

    def get_campaign_state(self, campaign_id: str) -> dict[str, Any]:
        return self._repo.get_state(campaign_id)

    def _lookup_campaign(self, campaign_id: str) -> CampaignConfig | None:
        return next((c for c in self._campaigns.list_campaigns() if c.id == campaign_id), None)

    def set_campaign_enabled(
        self,
        campaign_id: str,
        enabled: bool | None = None, concurrency: int | None = None,
    ) -> dict[str, Any]:
        campaign = self._lookup_campaign(campaign_id)
        updates: dict[str, Any] = {}
        if enabled is not None:
            updates["enabled"] = bool(enabled)
        if concurrency is not None:
            updates["concurrency"] = clamp_requested_concurrency(campaign, concurrency)
        return self._repo.update_state(campaign_id, updates)

    def pause_mobile_campaigns(self) -> None:
        for campaign in self._campaigns.list_campaigns():
            if is_mobile_campaign(campaign) and self._repo.get_state(campaign.id).get("enabled"):
                self.set_campaign_enabled(campaign.id, False)

    def mobile_contact_enabled(self, campaign_id: str, phone: str) -> bool:
        campaign = self._lookup_campaign(campaign_id)
        contact = self._contacts.find_by_phone(phone, campaign_id)
        return bool(campaign and is_mobile_campaign(campaign) and contact and contact.dialer_eligible
                    and contact.axes.refusal_status == "active" and self._repo.get_state(campaign_id).get("enabled"))

    def _is_stopped(self, contact: ContactRecord, campaign_id: str) -> bool:
        return self._calls.is_phone_in_stop_list(contact.phone, campaign_id) is not None

    def get_campaign_status(
        self, campaign: CampaignConfig, now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        now = now_utc or datetime.now(timezone.utc)
        st = self._repo.get_state(campaign.id)
        contacts = self._contacts.list_contacts(campaign_id=campaign.id)
        in_window, local_time = is_within_work_window(campaign.delivery, now)
        max_retries = campaign.delivery.max_retries
        if is_mobile_campaign(campaign):
            contacts = [c for c in contacts if c.dialer_eligible and not self._is_stopped(c, campaign.id)]
        queued_cnt = sum(1 for c in contacts if c.axes.tech_status == "queued" and c.axes.refusal_status == "active")
        dialing_cnt = sum(1 for c in contacts if c.axes.tech_status in {"dialing", "ringing"})
        retry_cnt = sum(1 for c in contacts if c.axes.next_action == "retry" and c.axes.refusal_status == "active" and c.retry_count < max_retries + int(is_mobile_campaign(campaign)))
        callback_cnt = sum(1 for c in contacts if c.axes.next_action in {"callback_evening", "schedule_date"} and c.axes.refusal_status == "active")
        due_cnt = sum(1 for c in contacts if is_contact_due(c, campaign, now, is_stopped=self._is_stopped(c, campaign.id)))
        stop_cnt = len([r for r in self._calls.list_refusals(campaign_id=campaign.id) if r.auto_dial_paused])
        work_window = f"{campaign.delivery.work_window_start}-{campaign.delivery.work_window_end} ({campaign.delivery.timezone})"
        return {
            "campaign_id": campaign.id,
            "campaign_name": campaign.name,
            "enabled": bool(st.get("enabled", False)),
            "concurrency": effective_concurrency(campaign, int(st.get("concurrency", 1))),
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
        self, campaign: CampaignConfig, *,
        max_calls: int | None = None,
        force_ignore_window: bool = False,
        now_utc: datetime | None = None,
    ) -> dict[str, Any]:
        """Executes one scheduling pass; mobile campaigns are serialized per campaign."""
        if not is_mobile_campaign(campaign):
            return await self._tick_campaign(
                campaign, max_calls=max_calls,
                force_ignore_window=force_ignore_window, now_utc=now_utc,
            )
        lock = self._tick_locks.get(campaign.id)
        if lock is None:
            lock = asyncio.Lock()
            self._tick_locks[campaign.id] = lock
        enabled_before_wait = bool(self._repo.get_state(campaign.id).get("enabled"))
        async with lock:
            return await self._tick_campaign(
                campaign, max_calls=max_calls,
                force_ignore_window=force_ignore_window, now_utc=now_utc,
                require_enabled=enabled_before_wait,
            )

    async def _tick_campaign(
        self, campaign: CampaignConfig, *,
        max_calls: int | None,
        force_ignore_window: bool,
        now_utc: datetime | None,
        require_enabled: bool = False,
    ) -> dict[str, Any]:
        now = now_utc or datetime.now(timezone.utc)
        tick_at = utc_now_iso()
        st = self._repo.get_state(campaign.id)
        was_enabled = require_enabled or bool(st.get("enabled"))
        in_window, local_time = is_within_work_window(campaign.delivery, now)
        if not in_window and not force_ignore_window:
            self._repo.update_state(campaign.id, {"last_tick_at": tick_at})
            return {
                "campaign_id": campaign.id,
                "skipped_reason": "outside_work_window",
                "local_time": local_time,
                "work_window": f"{campaign.delivery.work_window_start}-{campaign.delivery.work_window_end}",
                "dialed": [],
            }
        contacts = self._contacts.list_contacts(campaign_id=campaign.id)
        active_dialing = sum(1 for c in contacts if c.axes.tech_status in {"dialing", "ringing"})
        concurrency = effective_concurrency(campaign, int(st.get("concurrency", 1)))
        available_slots = max(0, concurrency - active_dialing)
        limit = min(available_slots, max_calls) if max_calls is not None else available_slots
        if limit <= 0:
            self._repo.update_state(campaign.id, {"last_tick_at": tick_at})
            return {"campaign_id": campaign.id, "skipped_reason": "concurrency_limit_reached",
                    "active_dialing_count": active_dialing, "dialed": []}
        due_contacts = [
            c for c in contacts
            if is_contact_due(c, campaign, now, is_stopped=self._is_stopped(c, campaign.id))
        ]
        if was_enabled and is_mobile_campaign(campaign) and not due_contacts and not any(
            is_contact_due(c, campaign, datetime.max.replace(tzinfo=timezone.utc), is_stopped=self._is_stopped(c, campaign.id))
            for c in contacts
        ):
            self.set_campaign_enabled(campaign.id, False)
        due_contacts.sort(key=lambda c: (c.next_call_at or "", c.created_at))
        batch = await self._dial_batch(campaign, due_contacts[:limit], was_enabled=was_enabled)
        updates: dict[str, Any] = {"last_tick_at": tick_at}
        if batch["last_error_changed"]:
            updates["last_error"] = batch["last_error"]
        self._repo.update_state(campaign.id, updates, increments={"total_dialed": batch["dialed_delta"]})
        result: dict[str, Any] = {
            "campaign_id": campaign.id,
            "skipped_reason": None,
            "local_time": local_time,
            "dialed_count": len(batch["dialed"]),
            "dialed": batch["dialed"],
        }
        if batch["skipped_reason"] and not batch["dialed"]:
            result["skipped_reason"] = batch["skipped_reason"]
            if batch["message"]:
                result["message"] = batch["message"]
        return result

    async def _dial_batch(
        self, campaign: CampaignConfig, contacts: list[ContactRecord],
        *,
        was_enabled: bool = False,
    ) -> dict[str, Any]:
        dialed: list[dict[str, Any]] = []
        dialed_delta = 0
        skipped_reason: str | None = None
        message = ""
        last_error: Any = None
        last_error_changed = False
        mobile = is_mobile_campaign(campaign)
        for contact in contacts:
            if was_enabled and not self._repo.get_state(campaign.id).get("enabled"):
                break
            outcome = await self._runner.dial(campaign, contact, self._dial_port)
            kind = outcome["kind"]
            if kind == "deferred":
                if skipped_reason is None:
                    skipped_reason = outcome["reason"]
                    message = outcome.get("message", "")
                last_error = outcome["reason"]
                last_error_changed = True
                if mobile:
                    break
                continue
            if kind == "error":
                last_error = outcome["error"]
                last_error_changed = True
                if mobile:
                    if skipped_reason is None:
                        skipped_reason = outcome["reason"]
                        message = outcome["error"]
                    break
                continue
            dial_res = outcome["result"]
            dialed.append(dial_res)
            last_error = None
            last_error_changed = True
            if outcome["ok"]:
                dialed_delta += 1
        return {
            "dialed": dialed,
            "dialed_delta": dialed_delta,
            "skipped_reason": skipped_reason,
            "message": message,
            "last_error": last_error,
            "last_error_changed": last_error_changed,
        }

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
