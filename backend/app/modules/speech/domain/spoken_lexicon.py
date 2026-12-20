from __future__ import annotations

import re

CHANNEL_LABELS_RU: dict[str, str] = {
    "whatsapp": "WhatsApp",
    "telegram": "Telegram",
    "email": "почту",
}

SAME_PHONE_PATTERNS = re.compile(
    r"^(?:этот\s*(?:же)?\s*номер|на\s+этот\s*(?:же)?\s*номер|сюда\s*(?:же)?|мой\s+номер|текущий\s+номер|тот\s+же\s+номер)$",
    re.IGNORECASE,
)

# Spoken Russian digit / hundred / ten / teen words for voice-dictated phone numbers
PHONE_WORD_MAP: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bплюс\s+семь\b", re.IGNORECASE), "+7"),
    (re.compile(r"\bдевятьсот\b", re.IGNORECASE), "900"),
    (re.compile(r"\bвосемьсот\b", re.IGNORECASE), "800"),
    (re.compile(r"\bсемьсот\b", re.IGNORECASE), "700"),
    (re.compile(r"\bшестьсот\b", re.IGNORECASE), "600"),
    (re.compile(r"\bпятьсот\b", re.IGNORECASE), "500"),
    (re.compile(r"\bчетыреста\b", re.IGNORECASE), "400"),
    (re.compile(r"\bтриста\b", re.IGNORECASE), "300"),
    (re.compile(r"\bдвести\b", re.IGNORECASE), "200"),
    (re.compile(r"\bсто\b", re.IGNORECASE), "100"),
    (re.compile(r"\bдевяносто\b", re.IGNORECASE), "90"),
    (re.compile(r"\bвосемьдесят\b", re.IGNORECASE), "80"),
    (re.compile(r"\bсемьдесят\b", re.IGNORECASE), "70"),
    (re.compile(r"\bшестьдесят\b", re.IGNORECASE), "60"),
    (re.compile(r"\bпятьдесят\b", re.IGNORECASE), "50"),
    (re.compile(r"\bсорок\b", re.IGNORECASE), "40"),
    (re.compile(r"\bтридцать\b", re.IGNORECASE), "30"),
    (re.compile(r"\bдвадцать\b", re.IGNORECASE), "20"),
    (re.compile(r"\bдевятнадцать\b", re.IGNORECASE), "19"),
    (re.compile(r"\bвосемнадцать\b", re.IGNORECASE), "18"),
    (re.compile(r"\bсемнадцать\b", re.IGNORECASE), "17"),
    (re.compile(r"\bшестнадцать\b", re.IGNORECASE), "16"),
    (re.compile(r"\bпятнадцать\b", re.IGNORECASE), "15"),
    (re.compile(r"\bчетырнадцать\b", re.IGNORECASE), "14"),
    (re.compile(r"\bтринадцать\b", re.IGNORECASE), "13"),
    (re.compile(r"\bдвенадцать\b", re.IGNORECASE), "12"),
    (re.compile(r"\bодиннадцать\b", re.IGNORECASE), "11"),
    (re.compile(r"\bдесять\b", re.IGNORECASE), "10"),
    (re.compile(r"\bдевять\b", re.IGNORECASE), "9"),
    (re.compile(r"\bвосемь\b", re.IGNORECASE), "8"),
    (re.compile(r"\bсемь\b", re.IGNORECASE), "7"),
    (re.compile(r"\bшесть\b", re.IGNORECASE), "6"),
    (re.compile(r"\bпять\b", re.IGNORECASE), "5"),
    (re.compile(r"\bчетыре\b", re.IGNORECASE), "4"),
    (re.compile(r"\bтри\b", re.IGNORECASE), "3"),
    (re.compile(r"\bдв[ае]\b", re.IGNORECASE), "2"),
    (re.compile(r"\bод(?:ин|на)\b", re.IGNORECASE), "1"),
    (re.compile(r"\bноль\b", re.IGNORECASE), "0"),
]

CYR_TO_LAT: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e",
    "ж": "zh", "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m",
    "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t", "у": "u",
    "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch",
    "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya",
}

SPOKEN_EMAIL_DOMAINS: dict[str, str] = {
    "яндекс": "yandex",
    "мейл": "mail",
    "мэйл": "mail",
    "маил": "mail",
    "майл": "mail",
    "джимейл": "gmail",
    "гмейл": "gmail",
    "гмайл": "gmail",
    "джимэйл": "gmail",
    "рамблер": "rambler",
    "инбокс": "inbox",
    "лист": "list",
    "бк": "bk",
    "айклауд": "icloud",
    "аутлук": "outlook",
    "ру": "ru",
    "ком": "com",
    "нет": "net",
    "орг": "org",
}
