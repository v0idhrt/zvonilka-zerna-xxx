from __future__ import annotations

import re

# Russian number words -> values for spoken STT transcript normalization
_RU_UNITS: dict[str, int] = {
    "ноль": 0,
    "один": 1, "одна": 1, "одну": 1, "одного": 1, "одной": 1,
    "два": 2, "две": 2, "двух": 2,
    "три": 3, "трех": 3, "трёх": 3,
    "четыре": 4, "четырех": 4, "четырёх": 4,
    "пять": 5, "пяти": 5,
    "шесть": 6, "шести": 6,
    "семь": 7, "семи": 7,
    "восемь": 8, "восьми": 8,
    "девять": 9, "девяти": 9,
}
_RU_TEENS: dict[str, int] = {
    "десять": 10, "десяти": 10,
    "одиннадцать": 11, "одиннадцати": 11,
    "двенадцать": 12, "двенадцати": 12,
    "тринадцать": 13, "тринадцати": 13,
    "четырнадцать": 14, "четырнадцати": 14,
    "пятнадцать": 15, "пятнадцати": 15,
    "шестнадцать": 16, "шестнадцати": 16,
    "семнадцать": 17, "семнадцати": 17,
    "восемнадцать": 18, "восемнадцати": 18,
    "девятнадцать": 19, "девятнадцати": 19,
}
_RU_TENS: dict[str, int] = {
    "двадцать": 20, "двадцати": 20,
    "тридцать": 30, "тридцати": 30,
    "сорок": 40, "сорока": 40,
    "пятьдесят": 50, "пятидесяти": 50,
    "шестьдесят": 60, "шестидесяти": 60,
    "семьдесят": 70, "семидесяти": 70,
    "восемьдесят": 80, "восьмидесяти": 80,
    "девяносто": 90, "девяноста": 90,
}
_RU_HUNDREDS: dict[str, int] = {
    "сто": 100, "ста": 100,
    "двести": 200, "двухсот": 200,
    "триста": 300, "трехсот": 300, "трёхсот": 300,
    "четыреста": 400, "четырехсот": 400, "четырёхсот": 400,
    "пятьсот": 500, "пятисот": 500,
    "шестьсот": 600, "шестисот": 600,
    "семьсот": 700, "семисот": 700,
    "восемьсот": 800, "восьмисот": 800,
    "девятьсот": 900, "девятисот": 900,
}
_RU_THOUSAND_WORDS = {"тысяча", "тысячи", "тысяч", "тыс"}
_RU_ALL_NUM_WORDS = (
    set(_RU_UNITS)
    | set(_RU_TEENS)
    | set(_RU_TENS)
    | set(_RU_HUNDREDS)
    | _RU_THOUSAND_WORDS
)
_RU_ORDINAL_GRADES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bперв(?:ого|ый|ым|ому|ая|ой|ое|ую)\b", re.IGNORECASE), "1"),
    (re.compile(r"\bвтор(?:ого|ой|ым|ому|ая|ое|ую)\b", re.IGNORECASE), "2"),
    (re.compile(r"\bтреть(?:его|ий|им|ему|я|ей)\b", re.IGNORECASE), "3"),
    (re.compile(r"\bчетв[её]рт(?:ого|ый|ым|ому|ая|ой)\b", re.IGNORECASE), "4"),
    (re.compile(r"\bпят(?:ого|ый|ым|ому|ая|ой)\b", re.IGNORECASE), "5"),
    (re.compile(r"\bтройк[а-яё]*\b", re.IGNORECASE), "3"),
    (re.compile(r"\bчетв[её]рк[а-яё]*\b", re.IGNORECASE), "4"),
    (re.compile(r"\bпят[её]рк[а-яё]*\b", re.IGNORECASE), "5"),
]


def _parse_word_sequence(seq_words: list[str]) -> float:
    if (
        len(seq_words) == 2
        and (seq_words[0] in _RU_TEENS or seq_words[0] in _RU_TENS)
        and seq_words[1] in _RU_HUNDREDS
    ):
        hi = _RU_TEENS.get(seq_words[0], _RU_TENS.get(seq_words[0], 0))
        lo = _RU_HUNDREDS[seq_words[1]]
        total = float(hi * 1000 + lo)
    elif (
        len(seq_words) == 3
        and seq_words[0] in _RU_TENS
        and seq_words[1] in _RU_UNITS
        and seq_words[2] in _RU_HUNDREDS
    ):
        hi = _RU_TENS[seq_words[0]] + _RU_UNITS[seq_words[1]]
        lo = _RU_HUNDREDS[seq_words[2]]
        total = float(hi * 1000 + lo)
    else:
        total = 0.0
        current = 0.0
        for w in seq_words:
            if w in _RU_THOUSAND_WORDS:
                mult = current if current > 0 else 1.0
                total += mult * 1000.0
                current = 0.0
            elif w in _RU_HUNDREDS:
                current += _RU_HUNDREDS[w]
            elif w in _RU_TENS:
                current += _RU_TENS[w]
            elif w in _RU_TEENS:
                current += _RU_TEENS[w]
            elif w in _RU_UNITS:
                current += _RU_UNITS[w]
        total += current
    return total


def normalize_russian_number_words(text: str) -> str:
    """Converts Russian spoken numerals into digits for robust extraction without altering original quotes."""
    if not text:
        return text

    out = text
    # Special spoken idioms first
    out = re.sub(r"\bполтор[ыа]\s+тысяч[аи]?\b", "1500", out, flags=re.IGNORECASE)
    out = re.sub(r"\bполрубля\b", "0.5 рубля", out, flags=re.IGNORECASE)
    out = re.sub(r"\bполтонны\b", "0.5 тонны", out, flags=re.IGNORECASE)
    out = re.sub(r"\bполтинник[а-яё]*\b", "50", out, flags=re.IGNORECASE)
    out = re.sub(r"\bполсотн[а-яё]*\b", "50", out, flags=re.IGNORECASE)
    out = re.sub(r"\bсот(?:к[а-яё]*|н[а-яё]*)\b", "100", out, flags=re.IGNORECASE)
    out = re.sub(r"\b(\d+)\s+тысяч[аи]?\b", lambda m: str(int(m.group(1)) * 1000), out, flags=re.IGNORECASE)

    # Tokenize keeping separators so we can rebuild cleanly
    tokens = re.findall(r"[А-ЯЁа-яё]+|\d+(?:[.,]\d+)?|[^А-ЯЁа-яё\d]+", out)
    res: list[str] = []
    i = 0
    n = len(tokens)

    while i < n:
        low = tokens[i].lower()
        is_num_word = low in _RU_ALL_NUM_WORDS
        if not is_num_word:
            res.append(tokens[i])
            i += 1
            continue

        # Collect a sequence of number words separated only by single whitespace
        seq_words: list[str] = []
        j = i
        while j < n:
            w_low = tokens[j].lower()
            if w_low in _RU_ALL_NUM_WORDS:
                seq_words.append(w_low)
                j += 1
                if j < n and tokens[j].isspace() and j + 1 < n and tokens[j + 1].lower() in _RU_ALL_NUM_WORDS:
                    j += 1
                    continue
                break
            break

        # Check trailing "с половиной"
        has_half = False
        k = j
        if (
            k + 3 < n
            and tokens[k].isspace()
            and tokens[k + 1].lower() == "с"
            and tokens[k + 2].isspace()
            and tokens[k + 3].lower().startswith("половин")
        ):
            has_half = True
            j = k + 4

        total = _parse_word_sequence(seq_words)

        if has_half:
            # e.g. "четырнадцать с половиной" -> 14.5; "четырнадцать тысяч с половиной" -> 14500
            if total >= 1000 and total % 1000 == 0:
                total += 500.0
            else:
                total += 0.5

        if abs(total - round(total)) < 1e-6:
            res.append(str(int(round(total))))
        else:
            res.append(str(round(total, 2)))
        i = j

    joined = "".join(res)
    # Also handle "<digits> с половиной" (e.g. "14 с половиной")
    joined = re.sub(
        r"\b(\d+)\s+с\s+половин[а-яё]*\b",
        lambda m: str(int(m.group(1)) + 0.5),
        joined,
        flags=re.IGNORECASE,
    )
    return joined


def clean_org_name(raw: str) -> str:
    cleaned = raw.strip(" ,.;:!")
    stop_words = (" есть", " у нас", " занимаемся", " продаем", " продаём", " слушаю", " на связи")
    low = cleaned.lower()
    for sw in stop_words:
        idx = low.find(sw)
        if idx > 3:
            cleaned = cleaned[:idx].strip(" ,.;:!")
            low = cleaned.lower()
    return cleaned


def strip_negated_corrections(clause: str) -> str:
    """Removes negated old numbers in '15 400, а не 15 000' and 'не 15 000, а 15 400'."""
    out = re.sub(
        r",?\s*а\s+не\s+\d[\d\s\u00a0.,]*(?:тыс[а-яё.]*)?\s*(?:руб[а-яё.]*|₽|р/т|т\b|тонн[а-яё]*)?",
        " ",
        clause,
        flags=re.IGNORECASE,
    )
    out = re.sub(
        r"\bне\s+(?:по\s+)?\d[\d\s\u00a0.,]*(?:тыс[а-яё.]*)?\s*(?:руб[а-яё.]*|₽|р/т|т\b|тонн[а-яё]*)?\s*,?\s*а\s+",
        " ",
        out,
        flags=re.IGNORECASE,
    )
    return out


def parse_ru_number(raw_num: str, has_thousand_word: bool = False) -> int | float | None:
    cleaned = raw_num.replace("\u00a0", "").replace(" ", "").replace(",", ".").strip(".")
    if not cleaned:
        return None
    try:
        val = float(cleaned)
    except ValueError:
        return None
    if has_thousand_word:
        val *= 1000.0
    if abs(val - round(val)) < 1e-6:
        return int(round(val))
    return round(val, 2)
