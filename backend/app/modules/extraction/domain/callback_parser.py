from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .patterns import _STT_FILLER_RE, _TIME_HHMM_RE
from .ru_numbers import normalize_russian_number_words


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


def strip_stt_fillers(text: str) -> str:
    """Removes spoken hesitation fillers like 'э-э-э', 'а-а-а', 'м-м-м'."""
    if not text:
        return text
    out = _STT_FILLER_RE.sub(" ", text)
    out = re.sub(r"\s+([,.!?])", r"\1", out)
    out = re.sub(r",\s*,+", ",", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def normalize_callback_text(text: str) -> str:
    """Normalizes STT fillers and spoken Russian numerals for callback parsing."""
    if not text:
        return ""
    return normalize_russian_number_words(strip_stt_fillers(text)).strip()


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
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", raw):
        return raw

    cleaned = normalize_callback_text(raw)
    if not cleaned:
        return None
    now = reference_utc or datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(timezone_name or "Europe/Moscow")
    except Exception:
        tz = ZoneInfo("UTC")
    local_now = now.astimezone(tz)
    low = cleaned.lower()

    explicit_hh, explicit_mm = _explicit_time(low)
    target_local = _relative_date(low, local_now) or _specific_date(low, local_now)
    if target_local is None:
        target_local = _time_of_day(low, local_now, explicit_hh, explicit_mm)
    elif explicit_hh is not None:
        target_local = target_local.replace(hour=explicit_hh, minute=explicit_mm, second=0, microsecond=0)
    if target_local is None:
        return None
    return target_local.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _interpret_hour(cand_h: int, modifier: str | None, *, allow_afternoon_shift: bool) -> tuple[int | None, int]:
    if modifier in {"дня", "вечера"} and 1 <= cand_h <= 11:
        return cand_h + 12, 0
    if modifier == "утра" and 1 <= cand_h <= 12:
        return cand_h % 24, 0
    if modifier == "ночи":
        if 1 <= cand_h <= 5:
            return cand_h, 0
        if 8 <= cand_h <= 11:
            return cand_h + 12, 0
        return None, 0
    if 1 <= cand_h <= 6 and allow_afternoon_shift:
        return cand_h + 12, 0
    if 7 <= cand_h <= 23:
        return cand_h, 0
    return None, 0


def _resolve_digit_time(low: str) -> tuple[int | None, int]:
    prep_match = re.search(
        r"\b(?:в|к|около|после)\s*,?\s*(\d{1,2})(?:\s*час[а-яё]*)?(?:\s+(утра|дня|вечера|ночи))?\b"
        r"(?!\s*(?:недел|месяц|дн|тонн|класс|раз|\.\d))",
        low,
    )
    if prep_match:
        return _interpret_hour(int(prep_match.group(1)), prep_match.group(2), allow_afternoon_shift=True)

    bare_match = re.search(
        r"(?<!через\s)(?<!через\s\s)\b(\d{1,2})\s*(?:(час[а-яё]*)(?:\s+(утра|дня|вечера|ночи))?|(утра|дня|вечера|ночи))\b",
        low,
    )
    if bare_match:
        cand_h = int(bare_match.group(1))
        has_hour_word = bool(bare_match.group(2))
        modifier = bare_match.group(3) or bare_match.group(4)
        return _interpret_hour(cand_h, modifier, allow_afternoon_shift=has_hour_word)
    return None, 0


def _explicit_time(low: str) -> tuple[int | None, int]:
    if tm_any := _TIME_HHMM_RE.search(low):
        return int(tm_any.group(1)), int(tm_any.group(2))
    if re.search(r"\b(?:в\s+)?полдень\b", low):
        return 12, 0
    if re.search(r"\b(?:в\s*,?\s*)?час\s+дня\b", low):
        return 13, 0
    if re.search(r"\b(?:сегодня|завтра|послезавтра|перезвонит[еь]|наберит[еь]|позвонит[еь])\b", low) and re.search(
        r"\b(?:в|к)\s*,?\s*час\b", low
    ):
        return 13, 0
    return _resolve_digit_time(low)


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


def _day_offset(low: str) -> int:
    if "послезавтра" in low:
        return 2
    if "завтра" in low:
        return 1
    return 0


def _time_of_day(
    low: str, local_now: datetime, explicit_hh: int | None, explicit_mm: int,
) -> datetime | None:
    offset = _day_offset(low)
    base_day = local_now + timedelta(days=offset)

    def settle(cand: datetime) -> datetime:
        if offset == 0 and cand <= local_now:
            return cand + timedelta(days=1)
        return cand

    if explicit_hh is not None:
        return settle(base_day.replace(hour=explicit_hh, minute=explicit_mm, second=0, microsecond=0))
    if "после обеда" in low:
        return settle(base_day.replace(hour=14, minute=0, second=0, microsecond=0))
    if "утром" in low:
        return settle(base_day.replace(hour=10, minute=0, second=0, microsecond=0))
    if "вечером" in low or offset > 0 or "завтра" in low:
        return settle(base_day.replace(hour=18, minute=30, second=0, microsecond=0))
    if "после уборки" in low:
        return (local_now + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0)
    return None
