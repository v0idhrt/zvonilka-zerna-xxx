from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.calls.contracts import TranscriptTurn

from .callback_parser import normalize_callback_text, resolve_callback_iso
from .clauses import extract_clean_slot_answer
from .patterns import (
    _CALLBACK_PHRASE_RE,
    _DAY_PART_CALLBACK_RE,
    _EVENING_CALLBACK_PATTERNS,
    _FUTURE_DATE_PATTERNS,
    _LOGISTICS_DATE_ONLY_RE,
    _MESSENGER_REQUEST_RE,
    _OUTBOUND_CALLBACK_REQUEST_RE,
    _SPECIFIC_DATE_RE,
    _SPOKEN_TIME_AFTER_PREP_RE,
    _SUPPLIER_WILL_CALL_BACK_RE,
    _TIME_HHMM_RE,
    _UNSAFE_DRIVING_RE,
    _VAGUE_FUTURE_DATE_RE,
)


def is_inbound_callback(text: str) -> bool:
    norm = normalize_callback_text(text)
    return bool(_SUPPLIER_WILL_CALL_BACK_RE.search(norm) and not _OUTBOUND_CALLBACK_REQUEST_RE.search(norm))


def _callback_scope(text: str) -> str | None:
    """Classifies normalized text as 'future', 'evening' or None."""
    phrase = _CALLBACK_PHRASE_RE.search(text)
    day_part = _DAY_PART_CALLBACK_RE.search(text)
    day_match = phrase or day_part
    if day_match:
        day = day_match.group("day").lower()
        return "evening" if day == "сегодня" else "future"
    if _SPECIFIC_DATE_RE.search(text) or any(p.search(text) for p in _FUTURE_DATE_PATTERNS):
        return "future"
    if any(p.search(text) for p in _EVENING_CALLBACK_PATTERNS):
        return "evening"
    return None


def extract_callback_text(text: str, agent_intent: str | None) -> str | None:
    norm = normalize_callback_text(text)
    if not norm:
        return None
    outbound_req = bool(_OUTBOUND_CALLBACK_REQUEST_RE.search(norm))
    if _MESSENGER_REQUEST_RE.search(norm) and not outbound_req:
        return None
    if _LOGISTICS_DATE_ONLY_RE.search(norm) and not outbound_req:
        return None

    is_callback_turn = (
        agent_intent == "callback_time"
        or outbound_req
        or _CALLBACK_PHRASE_RE.search(norm) is not None
        or _DAY_PART_CALLBACK_RE.search(norm) is not None
        or any(p.search(norm) for p in _EVENING_CALLBACK_PATTERNS)
        or bool(re.search(r"свяжемся|позже\s+созвон", norm, re.IGNORECASE))
    )
    crop_words = bool(re.search(r"\b(?:тонн|протеин|влажност|клейковин)\b", norm, re.IGNORECASE))

    if phrase := _CALLBACK_PHRASE_RE.search(norm):
        day = phrase.group("day").lower()
        time_part = phrase.group("time").strip(" .,").lower()
        return f"{day} в {time_part}"
    if day_part := _DAY_PART_CALLBACK_RE.search(norm):
        day = day_part.group("day").lower()
        time_part = re.sub(r"\s+", " ", day_part.group("time")).strip().lower()
        return f"{day} {time_part}"
    if specific := _SPECIFIC_DATE_RE.search(norm):
        if is_callback_turn or not crop_words:
            if time_hit := _SPOKEN_TIME_AFTER_PREP_RE.search(norm):
                time_part = time_hit.group("time").strip(" .,").lower()
                return f"{specific.group(1).strip()} в {time_part}"
            return specific.group(1).strip()
    if vague := _VAGUE_FUTURE_DATE_RE.search(norm):
        if is_callback_turn or not crop_words:
            return vague.group(1).strip(" .!?,")
    if outbound_req or agent_intent == "callback_time":
        if day_only := re.search(r"\b(завтра|послезавтра)\b", norm, re.IGNORECASE):
            return day_only.group(1).lower()
    if time_m := _TIME_HHMM_RE.search(norm):
        if is_callback_turn:
            return time_m.group(0)
    if is_callback_turn and (spoken := _SPOKEN_TIME_AFTER_PREP_RE.search(norm)):
        return f"в {spoken.group('time').strip(' .,').lower()}"
    if agent_intent == "callback_time":
        return extract_clean_slot_answer(norm, "callback_time")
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
        text = normalize_callback_text(turn.text.strip())
        if not text:
            continue
        if is_inbound_callback(text):
            signals.inbound_promise = True
            signals.outbound_evening = False
            signals.outbound_future = False
            continue
        outbound_req = bool(_OUTBOUND_CALLBACK_REQUEST_RE.search(text))
        if _MESSENGER_REQUEST_RE.search(text) and not outbound_req:
            continue
        if _LOGISTICS_DATE_ONLY_RE.search(text) and not outbound_req:
            continue
        scope = _callback_scope(text)
        if scope == "future":
            signals.outbound_future = True
            signals.outbound_evening = False
            signals.inbound_promise = False
        elif scope == "evening":
            signals.outbound_evening = True
            signals.outbound_future = False
            signals.inbound_promise = False
        elif _UNSAFE_DRIVING_RE.search(text):
            signals.unsafe_driving = True
    return signals
