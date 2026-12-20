from __future__ import annotations

from app.modules.speech.contracts import ACUTE
from app.modules.speech.domain.phone import normalize_phone_e164
from app.modules.speech.domain.pronunciation_rules import (
    build_pronunciation_rules,
    build_supplier_greeting_tts,
    format_crop_for_speech_prepositional,
    normalize_supplier_for_speech,
    rules_fingerprint,
    supports_acute_stress_marks,
)
from app.modules.speech.domain.spoken_contacts import (
    normalize_spoken_email,
    normalize_spoken_recipient,
    spoken_words_to_phone_digits,
)

__all__ = [
    "ACUTE",
    "normalize_phone_e164",
    "supports_acute_stress_marks",
    "format_crop_for_speech_prepositional",
    "build_pronunciation_rules",
    "rules_fingerprint",
    "normalize_supplier_for_speech",
    "build_supplier_greeting_tts",
    "spoken_words_to_phone_digits",
    "normalize_spoken_email",
    "normalize_spoken_recipient",
]
