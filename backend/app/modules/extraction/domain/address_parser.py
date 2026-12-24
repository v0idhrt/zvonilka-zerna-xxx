from __future__ import annotations

import re

_STUTTER_TOKEN_RE = re.compile(
    r"\b([А-ЯЁа-яё]{2,25})\s*(?:--|—|–|-)\s*\1\b",
    re.IGNORECASE,
)
_EXPLICIT_STREET_RE = re.compile(
    r"(?:^|[\s,;.!])((?:улиц[аыеу]|ул\.|проспект[аеу]?|пр-т|шоссе|переул(?:ок|ка|ке)|пер\.|"
    r"проезд[аеу]?|трасс[аыеу]|бульвар[аеу]?)\s+[А-ЯЁ][а-яё\-]{2,30}"
    r"(?:\s*,?\s*(?:д(?:ом)?\.?\s*)?\d{1,4}[а-яёА-ЯЁ]?(?:/\d+)?)?)",
    re.IGNORECASE,
)
_ON_STREET_RE = re.compile(
    r"\b(на\s+[А-ЯЁ][а-яё\-]{2,30}(?:ской|цкой|овой|евой|ной|кой|вой)"
    r"(?:\s*,?\s*(?:(?:д(?:ом)?\.?\s*)?\d{1,4}[а-яёА-ЯЁ]?(?:/\d+)?|"
    r"(?:возле|около|рядом\s+с)\s+[А-ЯЁа-яё0-9\- ]{2,30}))?)",
    re.IGNORECASE,
)
_ADJ_STREET_WITH_NUM_RE = re.compile(
    r"\b([А-ЯЁ][а-яё\-]{3,30}(?:ская|цкая|овая|евая|ная))\s*,?\s+"
    r"(?:д(?:ом)?\.?\s*)?(\d{1,4}[а-яёА-ЯЁ]?(?:/\d+)?)\b",
)
_STANDALONE_HOUSE_RE = re.compile(
    r"^(?:(?:д(?:ом)?\.?|номер|№)\s*)?(\d{1,4}[а-яёА-ЯЁ]?(?:/\d+)?)$",
    re.IGNORECASE,
)
_STREET_LIKE_RE = re.compile(
    r"(?:\b(?:улиц[аыеу]|ул\.|проспект|пр-т|шоссе|переул|пер\.|проезд|трасс|бульвар)\b|"
    r"^на\s+[А-ЯЁ][а-яё\-]+(?:ской|цкой|овой|евой|ной|кой|вой)\b|"
    r"^[А-ЯЁ][а-яё\-]+(?:ская|цкая|овая|евая|ная)(?:\s*,\s*\d|\s*$))",
    re.IGNORECASE,
)
_FILLER_PREFIX_RE = re.compile(
    r"^(?:(?:м+(?:[\-–]*м+)*|э+(?:[\-–]*э+)*|а+(?:[\-–]*а+)*|ну+|да|так|дом)\b\s*[,.!—\-]*\s*)+",
    re.IGNORECASE,
)
_NON_HOUSE_UNITS_RE = re.compile(
    r"\b(?:тонн|т\b|руб|тысяч|тыс|процент|%|класс|час|мин|кг|кило)",
    re.IGNORECASE,
)


def clean_address_stutters(text: str) -> str:
    """Collapses repeated ASR stutter tokens like 'Галереи-- Галереи' into 'Галереи'."""
    cleaned = _STUTTER_TOKEN_RE.sub(r"\1", text or "")
    cleaned = re.sub(r"\s+([,.;])", r"\1", cleaned)
    return re.sub(r"\s{2,}", " ", cleaned).strip(" .!?,;—-")


def extract_street_or_address(text: str) -> str | None:
    """Extracts a street, urban landmark, or street+house address from noisy spoken turns."""
    if not text or "?" in text:
        return None
    normalized = clean_address_stutters(text)
    segments = [seg.strip() for seg in re.split(r"[!;\n]+|\.\s+", normalized) if seg.strip()]
    for seg in reversed(segments or [normalized]):
        if m_exp := _EXPLICIT_STREET_RE.search(seg):
            return clean_address_stutters(m_exp.group(1))
        if m_num := _ADJ_STREET_WITH_NUM_RE.search(seg):
            return f"{m_num.group(1)}, {m_num.group(2)}"
        if m_on := _ON_STREET_RE.search(seg):
            return clean_address_stutters(m_on.group(1))
    return None


def is_pure_street_turn(text: str) -> bool:
    """Returns True when a turn gives a street/house address without a district/krai/oblast name."""
    if re.search(r"\b(?:район[а-яё]*|кра[йяе]|област[ьи])\b", text or "", re.IGNORECASE):
        return False
    street = extract_street_or_address(text)
    if not street:
        return False
    idx = (text or "").lower().find(street[:8].lower())
    prefix = (text or "")[:idx] if idx > 0 else ""
    return not bool(re.search(r"\b[А-ЯЁ][а-яё\-]{3,20}\s*,", prefix))


def strip_trailing_street_from_region(region_text: str) -> str:
    """Strips a trailing street clause from a 'City, на Улице' answer so region_district stays clean."""
    street = extract_street_or_address(region_text)
    if not street:
        return region_text
    idx = region_text.lower().find(street.lower())
    if idx > 0:
        head = region_text[:idx].strip(" ,;—-")
        if len(head) >= 3:
            return head
    return region_text


def extract_standalone_house_number(text: str) -> str | None:
    """Extracts a bare house/building number spoken as a follow-up turn (e.g. '149.' or 'Ммм, 100.')."""
    if not text or "?" in text or _NON_HOUSE_UNITS_RE.search(text):
        return None
    candidate = clean_address_stutters(text)
    had_house_word = bool(re.match(r"^\s*(?:д(?:ом)?\.?|номер|№)\b", candidate, re.IGNORECASE))
    candidate = _FILLER_PREFIX_RE.sub("", candidate).strip(" .!?,;—-")
    m = _STANDALONE_HOUSE_RE.match(candidate)
    if not m:
        return None
    token = m.group(1)
    digits = re.match(r"^\d+", token)
    if digits and int(digits.group(0)) >= 1000 and not had_house_word:
        return None
    return token


def merge_house_number_into_address(current_address: str | None, house_number: str) -> str | None:
    """Appends or updates a house number on a previously extracted street address."""
    if not current_address or not _STREET_LIKE_RE.search(current_address):
        return None
    base = re.sub(r"\s*,?\s*(?:д(?:ом)?\.?\s*)?\d{1,4}[а-яёА-ЯЁ]?(?:/\d+)?$", "", current_address).strip(" ,")
    return f"{base}, {house_number}" if base else None
