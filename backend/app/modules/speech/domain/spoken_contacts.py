from __future__ import annotations

import re

from app.modules.speech.domain.phone import normalize_phone_e164
from app.modules.speech.domain.spoken_lexicon import (
    CHANNEL_LABELS_RU, CYR_TO_LAT, PHONE_WORD_MAP, SAME_PHONE_PATTERNS, SPOKEN_EMAIL_DOMAINS,
)


def spoken_words_to_phone_digits(raw: str) -> str:
    """Converts Russian spoken phone numbers ('восемь девятьсот восемнадцать сто двадцать три сорок пять шестьдесят семь') to digits."""
    tokens = re.findall(r"\+?\d+|[А-ЯЁа-яё]+", raw.lower())
    if not tokens:
        return raw

    # Collapse additive Russian numbers like [900, 18] -> 918, [100, 20, 3] -> 123, [40, 5] -> 45
    values: list[str | int] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "плюс" and i + 1 < len(tokens) and tokens[i + 1] in {"семь", "7"}:
            values.append("+7")
            i += 2
            continue
        matched_num: int | None = None
        for pat, rep in PHONE_WORD_MAP:
            if pat.fullmatch(tok) and rep.lstrip("+").isdigit():
                matched_num = int(rep)
                break
        if matched_num is not None:
            values.append(matched_num)
        elif re.fullmatch(r"\+?\d+", tok):
            if tok.startswith("+") or len(tok) >= 4:
                values.append(tok)
            else:
                values.append(int(tok))
        i += 1

    # Merge additive hundreds+tens+units sequences
    merged: list[str] = []
    idx = 0
    while idx < len(values):
        cur = values[idx]
        if isinstance(cur, str):
            merged.append(cur)
            idx += 1
            continue
        acc = cur
        if 100 <= acc <= 900 and idx + 1 < len(values) and isinstance(values[idx + 1], int):
            nxt = int(values[idx + 1])
            if 10 <= nxt <= 19:
                acc += nxt
                idx += 2
                merged.append(str(acc))
                continue
            if 20 <= nxt <= 90:
                acc += nxt
                idx += 1
                if idx + 1 < len(values) and isinstance(values[idx + 1], int) and 1 <= int(values[idx + 1]) <= 9:
                    acc += int(values[idx + 1])
                    idx += 1
                idx += 1
                merged.append(str(acc))
                continue
            if 1 <= nxt <= 9:
                acc += nxt
                idx += 2
                merged.append(str(acc))
                continue
        elif 20 <= acc <= 90 and idx + 1 < len(values) and isinstance(values[idx + 1], int):
            nxt = int(values[idx + 1])
            if 1 <= nxt <= 9:
                acc += nxt
                idx += 2
                merged.append(str(acc))
                continue
        merged.append(str(acc))
        idx += 1

    return "".join(merged) if merged else raw


def normalize_spoken_email(raw: str) -> str | None:
    """Normalizes spoken Russian/English email dictation ('иванов собака мейл точка ру' -> 'ivanov@mail.ru')."""
    s = raw.strip().lower()
    if not s:
        return None

    # Replace multi-word spoken punctuation first
    s = re.sub(r"\bнижн[еи][ея]\s+подч[её]ркивани[ея]\b", " _ ", s)
    s = re.sub(r"\bподч[её]ркивани[ея]\b", " _ ", s)
    s = re.sub(r"\b(?:собака|собачка|эт|at)\b", " @ ", s)
    s = re.sub(r"\b(?:точка|дот|dot)\b", " . ", s)
    s = re.sub(r"\b(?:дефис|тире|минус)\b", " - ", s)

    # Convert single spoken digit words inside email
    for pat, rep in PHONE_WORD_MAP:
        if rep.isdigit() and len(rep) <= 2:
            s = pat.sub(rep, s)

    parts = s.split()
    converted_tokens: list[str] = []
    for p in parts:
        if p in {"@", ".", "-", "_"}:
            converted_tokens.append(p)
            continue
        if p in SPOKEN_EMAIL_DOMAINS:
            converted_tokens.append(SPOKEN_EMAIL_DOMAINS[p])
            continue
        # Transliterate remaining Cyrillic letters if dictated phonetically
        out_chars: list[str] = []
        for ch in p:
            if ch in CYR_TO_LAT:
                out_chars.append(CYR_TO_LAT[ch])
            else:
                out_chars.append(ch)
        converted_tokens.append("".join(out_chars))

    candidate = "".join(converted_tokens).strip(".,;:<>\"'()[]{}")
    if re.fullmatch(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-ZрфРФ]{2,12}", candidate):
        return candidate
    return None


def normalize_spoken_recipient(
    channel: str,
    raw_recipient: str | None,
    fallback_call_phone: str | None = None,
) -> tuple[str | None, str | None]:
    """Normalizes spoken phone, @username, or email into a validated channel address. Returns (normalized, error)."""
    raw = (raw_recipient or "").strip()

    if channel == "email":
        norm_email = normalize_spoken_email(raw)
        if not norm_email:
            return None, f"Не удалось распознать email-адрес из «{raw or 'пусто'}»"
        return norm_email, None

    # WhatsApp & Telegram: check "на этот же номер" / empty fallback first
    if not raw or SAME_PHONE_PATTERNS.match(raw):
        if fallback_call_phone:
            e164_fb = normalize_phone_e164(fallback_call_phone)
            if e164_fb and e164_fb != "+79990000000":
                return e164_fb, None
            if e164_fb:
                return e164_fb, None
        return None, "Не указан номер телефона получателя"

    if channel == "telegram":
        # Check t.me link, @username, spoken "собака username", or numeric chat_id
        tme_m = re.search(r"(?:t\.me|telegram\.me)/([A-Za-z0-9_]{3,32})", raw, flags=re.IGNORECASE)
        if tme_m:
            return f"@{tme_m.group(1)}", None
        if raw.startswith("@") and re.fullmatch(r"@[A-Za-z0-9_]{3,32}", raw):
            return raw, None
        spoken_at = re.sub(r"^(?:собака|ник|юзернейм)\s+", "@", raw.strip(), flags=re.IGNORECASE)
        if spoken_at.startswith("@"):
            clean_handle = re.sub(r"\s+", "", spoken_at.replace("нижнееподчеркивание", "_").replace("нижнее подчёркивание", "_"))
            translit_h = "@" + "".join(CYR_TO_LAT.get(ch.lower(), ch) for ch in clean_handle[1:])
            if re.fullmatch(r"@[A-Za-z0-9_]{3,32}", translit_h):
                return translit_h, None
        if re.fullmatch(r"-?\d{6,15}", raw) and not raw.startswith(("79", "89", "+7")):
            # Explicit Telegram numeric chat_id (and not an 11-digit Russian mobile phone)
            if not (len(raw) == 11 and raw[0] in {"7", "8"}):
                return raw, None

    # Phone normalization (both typed and spoken Russian numerals)
    e164 = normalize_phone_e164(raw)
    if not e164:
        spoken_digits = spoken_words_to_phone_digits(raw)
        e164 = normalize_phone_e164(spoken_digits)

    if e164:
        return e164, None

    if channel == "telegram" and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{3,31}", raw):
        return f"@{raw}", None

    return None, f"Не удалось распознать номер/контакт «{raw}» для {CHANNEL_LABELS_RU.get(channel, channel)}"
