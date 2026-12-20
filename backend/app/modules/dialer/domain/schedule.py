from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.kernel.clock import parse_iso_utc
from app.modules.campaigns.public import CampaignConfig, DeliveryConfig
from app.modules.contacts.public import ContactRecord


def _parse_hhmm(raw: str, default_h: int, default_m: int) -> tuple[int, int]:
    try:
        parts = raw.strip().split(":")
        h = max(0, min(23, int(parts[0])))
        m = max(0, min(59, int(parts[1]))) if len(parts) > 1 else 0
        return h, m
    except Exception:
        return default_h, default_m


def is_within_work_window(
    delivery: DeliveryConfig,
    now_utc: datetime,
) -> tuple[bool, str]:
    """Evaluates whether time in campaign timezone is inside [work_window_start, work_window_end]."""
    now = now_utc
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    try:
        tz = ZoneInfo(delivery.timezone or "Europe/Moscow")
    except Exception:
        tz = ZoneInfo("UTC")

    local_now = now.astimezone(tz)
    sh, sm = _parse_hhmm(delivery.work_window_start, 9, 0)
    eh, em = _parse_hhmm(delivery.work_window_end, 20, 0)
    cur_mins = local_now.hour * 60 + local_now.minute
    start_mins = sh * 60 + sm
    end_mins = eh * 60 + em

    if start_mins <= end_mins:
        in_window = start_mins <= cur_mins <= end_mins
    else:
        in_window = cur_mins >= start_mins or cur_mins <= end_mins

    return in_window, local_now.strftime("%H:%M %Z")


def is_contact_due(
    contact: ContactRecord,
    campaign: CampaignConfig,
    now_utc: datetime,
    *,
    is_stopped: bool = False,
) -> bool:
    """Checks whether a contact should be dialed now (stop-list, retries, and callbacks)."""
    if is_stopped or not contact.dialer_eligible or contact.axes.refusal_status != "active":
        return False
    if contact.axes.tech_status in {"dialing", "ringing"}:
        return False

    next_dt = parse_iso_utc(contact.next_call_at)

    # 1. Fresh queued contact
    if contact.axes.tech_status == "queued":
        return next_dt is None or next_dt <= now_utc

    # 2. Scheduled technical retry (busy / no_answer / failed) within max_retries
    if contact.axes.next_action == "retry":
        # The outcome store increments retry_count when scheduling the retry.
        if contact.retry_count >= campaign.delivery.max_retries + int(campaign.delivery.provider == "asterisk_mobile"):
            return False
        return next_dt is None or next_dt <= now_utc

    # 3. Scheduled business callback (evening or future date)
    if contact.axes.next_action in {"callback_evening", "schedule_date"}:
        return next_dt is not None and next_dt <= now_utc

    return False
