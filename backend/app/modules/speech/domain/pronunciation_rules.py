from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from app.modules.speech.contracts import ACUTE
from app.modules.speech.domain.stress_lexicon_agro import RAW_ALIAS_PAIRS
from app.modules.speech.domain.stress_lexicon_general import (
    KNOWN_SUPPLIER_TOKENS,
    LEGAL_ACRONYMS,
    PLACEHOLDER_SUPPLIERS,
)

PREPOSITIONAL_CROPS: dict[str, str] = {
    "пшеница": "пшенице",
    "ячмень": "ячмене",
    "кукуруза": "кукурузе",
    "подсолнечник": "подсолнечнике",
    "соя": "сое",
    "рапс": "рапсе",
    "овёс": "овсе",
    "овес": "овсе",
    "рожь": "ржи",
    "горох": "горохе",
    "нут": "нуте",
    "гречиха": "гречихе",
    "лён": "льне",
    "лен": "льне",
}

GENITIVE_GRADES: dict[str, str] = {
    "3": "третьего класса",
    "4": "четвёртого класса",
    "5": "пятого класса",
}


def supports_acute_stress_marks(tts_model: str | None) -> bool:
    """Returns True only for TTS model families empirically verified to obey U+0301 stress marks cleanly."""
    low = (tts_model or "").strip().lower()
    return low in {
        "eleven_v4",
        "eleven_v4_turbo",
        "eleven_v3",
        "eleven_v3_conversational",
    }


def format_crop_for_speech_prepositional(crop: str | None, *, with_stress: bool = True) -> str:
    """Formats canonical crop strings like 'Пшеница 3 класс' -> 'пшенице третьего класса' for 'по {{callback_crop_spoken}} говорили'."""
    _ = with_stress  # Prepositional crop forms are unambiguous without stress marks.
    cleaned = re.sub(r"\s+", " ", (crop or "")).strip()
    if not cleaned:
        return ""
    m = re.match(r"^([А-ЯЁа-яё]+)(?:\s+([345])\s*(?:-\s*(?:го|й)\s*)?класс[а-яё]*)?$", cleaned, flags=re.IGNORECASE)
    if m:
        base_low = m.group(1).lower()
        prep_base = PREPOSITIONAL_CROPS.get(base_low, base_low)
        grade_num = m.group(2)
        if grade_num and grade_num in GENITIVE_GRADES:
            return f"{prep_base} {GENITIVE_GRADES[grade_num]}"
        return prep_base
    return cleaned.lower()


def build_pronunciation_rules(*, use_stress_marks: bool = True) -> list[dict[str, Any]]:
    """Builds deduplicated ElevenLabs Pronunciation Dictionary alias rules tailored to the active TTS model."""
    use_acute = use_stress_marks
    rules: list[dict[str, Any]] = []
    seen: set[str] = set()

    for source, alias_with_acute, case_sensitive in RAW_ALIAS_PAIRS:
        dedup_key = source if case_sensitive else source.lower()
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        if use_acute:
            final_alias = alias_with_acute
        else:
            stripped = alias_with_acute.replace(ACUTE, "")
            if source == "ЮгАгро":
                stripped = "Юг-Агро"
            if stripped == source:
                continue
            final_alias = stripped

        rules.append(
            {
                "type": "alias",
                "string_to_replace": source,
                "alias": final_alias,
                "case_sensitive": case_sensitive,
                "word_boundaries": True,
            }
        )
    return rules


def rules_fingerprint(rules: list[dict[str, Any]]) -> str:
    serialized = json.dumps(rules, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]


def _stress_cyrillic_token(token: str, is_person_context: bool, use_acute: bool) -> str:
    if not token:
        return token
    # Preserve explicit stress or legal acronyms
    upper = token.upper()
    if upper in LEGAL_ACRONYMS:
        return upper
    if ACUTE in token:
        return token if use_acute else token.replace(ACUTE, "")

    # Normalize ALL-CAPS non-acronym words (e.g. ИВАНОВ -> Иванов)
    normalized = token.capitalize() if (len(token) > 2 and token.isupper()) else token
    low = normalized.lower().replace("ё", "е")
    low_exact = normalized.lower()

    stressed = KNOWN_SUPPLIER_TOKENS.get(low_exact) or KNOWN_SUPPLIER_TOKENS.get(low)
    if not stressed and is_person_context:
        # Ukrainian/Kuban -енко surnames: stress reliably falls on -е́нко
        if low.endswith("енко") and len(low) >= 5:
            stressed = normalized[:-4] + f"е{ACUTE}нко"
        # Armenian -ян / -янц surnames (>= 3 vowels): stress falls on final -я́н(ц)
        elif low.endswith("ян") and sum(1 for ch in low if ch in "аеёиоуыэюя") >= 3:
            stressed = normalized[:-2] + f"я{ACUTE}н"
        elif low.endswith("янц") and sum(1 for ch in low if ch in "аеёиоуыэюя") >= 3:
            stressed = normalized[:-3] + f"я{ACUTE}нц"

    if not stressed:
        return normalized

    if not use_acute:
        return stressed.replace(ACUTE, "")
    return stressed


def normalize_supplier_for_speech(
    raw_name: str | None,
    *,
    with_stress: bool = True,
    tts_model: str | None = None,
    stress_override: str | None = None,
) -> str:
    """Formats a canonical CRM supplier_name into natural spoken Russian with stress hints for TTS."""
    use_acute = supports_acute_stress_marks(tts_model) if tts_model is not None else with_stress
    source = (stress_override or "").strip() or (raw_name or "").strip()
    cleaned = re.sub(r"\s+", " ", source).strip()
    if cleaned.lower().strip("«»\"' ") in PLACEHOLDER_SUPPLIERS:
        return ""

    # If stress_override is just the stressed surname (e.g. "Ши́лов") while raw_name is "ИП Шилов"
    if stress_override and raw_name:
        ov_clean = stress_override.strip()
        raw_clean = re.sub(r"\s+", " ", raw_name).strip()
        if " " not in ov_clean and " " in raw_clean:
            ov_plain = ov_clean.replace(ACUTE, "").lower()
            parts = raw_clean.split(" ")
            replaced = [
                ov_clean if p.strip("«»\"'").lower() == ov_plain else p
                for p in parts
            ]
            cleaned = " ".join(replaced)

    prefix_spoken = ""
    rest = cleaned
    is_person_context = False
    wrap_quotes = False

    # Legal entity expansion so TTS never stretches "ОООО" or stumbles over corporate prefixes
    m_person = re.match(
        r"^(?:ИП\s+ГКФХ|Глава\s+КФХ|ГКФХ)\b\.?\s*(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    m_ip = re.match(r"^(ИП|КФХ)\b\.?\s*(.+)$", cleaned, flags=re.IGNORECASE)
    m_corp = re.match(
        r"^(?:ООО|ОАО|ЗАО|ПАО|АО)\b\.?\s*(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )
    m_coop = re.match(
        r"^(?:СПК|СХПК)\b\.?\s*(.+)$",
        cleaned,
        flags=re.IGNORECASE,
    )

    if m_person:
        prefix_spoken = "КФХ"
        rest = m_person.group(1).strip(" «»\"'")
        is_person_context = True
    elif m_ip:
        prefix_spoken = m_ip.group(1).upper()
        rest = m_ip.group(2).strip(" «»\"'")
        is_person_context = True
    elif m_corp:
        prefix_spoken = "компания"
        rest = m_corp.group(1).strip(" «»\"'")
        wrap_quotes = True
    elif m_coop:
        prefix_spoken = "кооператив"
        rest = m_coop.group(1).strip(" «»\"'")
        wrap_quotes = True
    else:
        # Bare surname or farm title
        rest = cleaned.strip(" «»\"'")
        is_person_context = True

    def _replace_word(match: re.Match[str]) -> str:
        return _stress_cyrillic_token(match.group(0), is_person_context=is_person_context, use_acute=use_acute)

    spoken_rest = re.sub(r"[А-Яа-яЁё]+\u0301?[А-Яа-яЁё]*", _replace_word, rest)

    if prefix_spoken:
        if wrap_quotes:
            return f"{prefix_spoken} «{spoken_rest}»"
        return f"{prefix_spoken} {spoken_rest}"
    return spoken_rest


def build_supplier_greeting_tts(
    raw_name: str | None,
    *,
    with_stress: bool = True,
    tts_model: str | None = None,
    stress_override: str | None = None,
) -> str:
    """Builds the opening verification question for `first_message` without risking 'Это сельхозпредприятие?'."""
    spoken = normalize_supplier_for_speech(
        raw_name,
        with_stress=with_stress,
        tts_model=tts_model,
        stress_override=stress_override,
    )
    if not spoken:
        return "Удобно сейчас говорить? Я по закупке зерновых."
    return f"Это {spoken}?"
