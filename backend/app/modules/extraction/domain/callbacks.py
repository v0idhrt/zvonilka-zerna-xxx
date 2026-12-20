from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.modules.calls.contracts import TranscriptTurn

from .clauses import extract_clean_slot_answer
from .patterns import (
    _EVENING_CALLBACK_PATTERNS,
    _FUTURE_DATE_PATTERNS,
    _LOGISTICS_DATE_ONLY_RE,
    _MESSENGER_REQUEST_RE,
    _OUTBOUND_CALLBACK_REQUEST_RE,
    _SPECIFIC_DATE_RE,
    _SUPPLIER_WILL_CALL_BACK_RE,
    _TIME_HHMM_RE,
    _UNSAFE_DRIVING_RE,
    _VAGUE_FUTURE_DATE_RE,
)


_RU_MONTHS: dict[str, int] = {
    "январ": 1,
    "феврал": 2,
    "март": 3,
    "апрел": 4,
    "ма": 5,
    "июн": 6,
    "июл": 7,
    "август": 8,
    "сентябр": 9,
    "октябр": 10,
    "ноябр": 11,
    "декабр": 12,
}


def resolve_callback_iso(
    raw_text: str | None,
    *,
    timezone_name: str = "Europe/Moscow",
    reference_utc: datetime | None = None,
) -> str | None:
    """Resolve a Russian callback phrase in the campaign's timezone into UTC ISO 8601."""
    if not raw_text or not raw_text.strip():
        return None
    raw = raw_text.strip()
    # Already ISO 8601?
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", raw):
        return raw

    now = reference_utc or datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(timezone_name or "Europe/Moscow")
    except Exception:
        tz = ZoneInfo("UTC")
    local_now = now.astimezone(tz)
    low = raw.lower()

    explicit_hh, explicit_mm = _explicit_time(low)
    target_local = _relative_date(low, local_now) or _specific_date(low, local_now)
    if target_local is None:
        target_local = _time_of_day(low, local_now, explicit_hh, explicit_mm)
    elif explicit_hh is not None:
        target_local = target_local.replace(hour=explicit_hh, minute=explicit_mm, second=0, microsecond=0)

    if target_local is None:
        return None
    return target_local.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _explicit_time(low: str) -> tuple[int | None, int]:
    explicit_hh: int | None = None
    explicit_mm: int = 0
    if tm_any := _TIME_HHMM_RE.search(low):
        explicit_hh, explicit_mm = int(tm_any.group(1)), int(tm_any.group(2))
    elif m_at_h := re.search(r"\b(?:в|около|после)\s+([01]?\d|2[0-3])(?:\s*час[а-яё]*)?\b", low):
        cand_h = int(m_at_h.group(1))
        if 7 <= cand_h <= 22:
            explicit_hh = cand_h
    return explicit_hh, explicit_mm


def _relative_date(low: str, local_now: datetime) -> datetime | None:
    target_local = None
    if re.search(r"через\s+месяц", low):
        target_local = (local_now + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0)
    elif re.search(r"через\s+полтора\s+месяца", low):
        target_local = (local_now + timedelta(days=45)).replace(hour=10, minute=0, second=0, microsecond=0)
    elif re.search(r"через\s+пару\s+недель", low):
        target_local = (local_now + timedelta(days=14)).replace(hour=10, minute=0, second=0, microsecond=0)
    elif re.search(r"через\s+недел", low):
        target_local = (local_now + timedelta(days=7)).replace(hour=10, minute=0, second=0, microsecond=0)
    elif m_rel := re.search(r"через\s+(\d+)\s*(час|минут|дн|недел|месяц)", low):
        n_val = int(m_rel.group(1))
        unit = m_rel.group(2)
        if unit.startswith("час"):
            target_local = (local_now + timedelta(hours=n_val)).replace(second=0, microsecond=0)
        elif unit.startswith("минут"):
            target_local = (local_now + timedelta(minutes=n_val)).replace(second=0, microsecond=0)
        elif unit.startswith("дн"):
            target_local = (local_now + timedelta(days=n_val)).replace(hour=10, minute=0, second=0, microsecond=0)
        elif unit.startswith("недел"):
            target_local = (local_now + timedelta(days=7 * n_val)).replace(hour=10, minute=0, second=0, microsecond=0)
        else:
            target_local = (local_now + timedelta(days=30 * n_val)).replace(hour=10, minute=0, second=0, microsecond=0)
    return target_local


def _specific_date(low: str, local_now: datetime) -> datetime | None:
    target_local = None
    if m_dot := re.search(r"\b(\d{1,2})\.(\d{2})(?:\.(\d{2,4}))?\b", low):
        day, month = int(m_dot.group(1)), int(m_dot.group(2))
        year = int(m_dot.group(3)) if m_dot.group(3) else local_now.year
        if year < 100:
            year += 2000
        try:
            cand = local_now.replace(year=year, month=month, day=day, hour=10, minute=0, second=0, microsecond=0)
            if not m_dot.group(3) and cand <= local_now:
                cand = cand.replace(year=year + 1)
            target_local = cand
        except ValueError:
            pass
    elif m_mon := re.search(
        r"\b(\d{1,2})\s+(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)[а-яё]*\b",
        low,
    ):
        day = int(m_mon.group(1))
        mon_prefix = m_mon.group(2)[:2] if m_mon.group(2).startswith("ма") and not m_mon.group(2).startswith("мар") else m_mon.group(2)
        month = _RU_MONTHS.get(mon_prefix, 8)
        try:
            cand = local_now.replace(month=month, day=day, hour=10, minute=0, second=0, microsecond=0)
            if cand <= local_now:
                cand = cand.replace(year=local_now.year + 1)
            target_local = cand
        except ValueError:
            pass
    elif m_in_mon := re.search(
        r"(?:в|к)\s+(январ|феврал|март|апрел|ма[ею]|июн|июл|август|сентябр|октябр|ноябр|декабр)[а-яё]*",
        low,
    ):
        stem = m_in_mon.group(1)
        mon_key = "ма" if stem.startswith("ма") and not stem.startswith("мар") else stem
        month = _RU_MONTHS.get(mon_key, 8)
        cand = local_now.replace(month=month, day=1, hour=10, minute=0, second=0, microsecond=0)
        if cand <= local_now:
            cand = cand.replace(year=local_now.year + 1)
        target_local = cand
    return target_local


def _time_of_day(
    low: str, local_now: datetime, explicit_hh: int | None, explicit_mm: int,
) -> datetime | None:
    target_local = None
    base_day = local_now + timedelta(days=1) if "завтра" in low else local_now
    if explicit_hh is not None:
        cand = base_day.replace(hour=explicit_hh, minute=explicit_mm, second=0, microsecond=0)
        if "завтра" not in low and cand <= local_now:
            cand = cand + timedelta(days=1)
        target_local = cand
    elif "после обеда" in low:
        cand = base_day.replace(hour=14, minute=0, second=0, microsecond=0)
        if "завтра" not in low and cand <= local_now:
            cand = cand + timedelta(days=1)
        target_local = cand
    elif "утром" in low:
        cand = base_day.replace(hour=10, minute=0, second=0, microsecond=0)
        if "завтра" not in low and cand <= local_now:
            cand = cand + timedelta(days=1)
        target_local = cand
    elif "вечером" in low or "завтра" in low:
        cand = base_day.replace(hour=18, minute=30, second=0, microsecond=0)
        if "завтра" not in low and cand <= local_now:
            cand = cand + timedelta(days=1)
        target_local = cand
    elif "после уборки" in low:
        target_local = (local_now + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0)
    return target_local


def is_inbound_callback(text: str) -> bool:
    return bool(_SUPPLIER_WILL_CALL_BACK_RE.search(text) and not _OUTBOUND_CALLBACK_REQUEST_RE.search(text))


def extract_callback_text(text: str, agent_intent: str | None) -> str | None:
    if _MESSENGER_REQUEST_RE.search(text) or (
        _LOGISTICS_DATE_ONLY_RE.search(text) and not _OUTBOUND_CALLBACK_REQUEST_RE.search(text)
    ):
        return None

    time_m = _TIME_HHMM_RE.search(text)
    fdate_m = _SPECIFIC_DATE_RE.search(text) or _VAGUE_FUTURE_DATE_RE.search(text)
    is_callback_turn = (
        agent_intent == "callback_time"
        or any(p.search(text) for p in _EVENING_CALLBACK_PATTERNS)
        or _OUTBOUND_CALLBACK_REQUEST_RE.search(text) is not None
        or bool(re.search(r"свяжемся|позже\s+созвон", text, re.IGNORECASE))
    )
    if fdate_m and (is_callback_turn or not re.search(r"\b(?:тонн|протеин|влажност|клейковин)\b", text, re.IGNORECASE)):
        if time_m or re.search(r"\bв\s+\d{1,2}\b", text, re.IGNORECASE):
            return text.strip(" .!?")
        return fdate_m.group(1).strip()
    if time_m and is_callback_turn:
        return time_m.group(0)
    if agent_intent == "callback_time":
        return extract_clean_slot_answer(text, "callback_time")
    return None


@dataclass
class CallbackSignals:
    inbound_promise: bool = False
    outbound_evening: bool = False
    outbound_future: bool = False
    unsafe_driving: bool = False


def detect_callback_signals(user_turns: list[TranscriptTurn]) -> CallbackSignals:
    signals = CallbackSignals()
    for turn in user_turns:
        text = turn.text.strip()
        if is_inbound_callback(text):
            signals.inbound_promise = True
            signals.outbound_evening = False
            signals.outbound_future = False
            continue
        if _MESSENGER_REQUEST_RE.search(text) and not _OUTBOUND_CALLBACK_REQUEST_RE.search(text):
            continue
        if _LOGISTICS_DATE_ONLY_RE.search(text) and not _OUTBOUND_CALLBACK_REQUEST_RE.search(text):
            continue
        if any(p.search(text) for p in _FUTURE_DATE_PATTERNS) and not re.search(
            r"вечером|завтра\s+(?:утром|дн[её]м|после\s+обеда|вечером|в\s+\d{1,2})",
            text,
            re.IGNORECASE,
        ):
            signals.outbound_future = True
            signals.inbound_promise = False
        elif any(p.search(text) for p in _EVENING_CALLBACK_PATTERNS):
            signals.outbound_evening = True
            signals.inbound_promise = False
        elif _UNSAFE_DRIVING_RE.search(text):
            signals.unsafe_driving = True
    return signals
