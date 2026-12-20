from __future__ import annotations

import re

import phonenumbers

_DIGITS_RE = re.compile(r"\D")


def normalize_phone_e164(raw_phone: str, default_region: str = "RU") -> str | None:
    """Normalizes Russian ('8 (999)...', '7999...', '+7 999...') and international phones to E.164."""
    cleaned = raw_phone.strip()
    if not cleaned:
        return None

    digits_only = _DIGITS_RE.sub("", cleaned)
    candidate = cleaned

    if not cleaned.startswith("+"):
        if len(digits_only) == 11 and digits_only[0] in {"7", "8"}:
            candidate = "+7" + digits_only[1:]
        elif len(digits_only) == 10 and digits_only[0] in {"9", "4", "8", "3"}:
            candidate = "+7" + digits_only

    try:
        parsed = phonenumbers.parse(
            candidate,
            None if candidate.startswith("+") else default_region,
        )
        if not phonenumbers.is_valid_number(parsed):
            return None
        return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        return None
