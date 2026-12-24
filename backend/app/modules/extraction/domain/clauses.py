from __future__ import annotations

import re

from .address_parser import clean_address_stutters
from .patterns import (
    _CONTACT_NAME_RE,
    _CROP_NEGATION_RE,
    _CROP_PATTERNS,
    _ORG_RE,
    _SPECIFIC_DATE_RE,
    _TIME_HHMM_RE,
    _VAGUE_FUTURE_DATE_RE,
)
from .ru_numbers import normalize_russian_number_words, parse_ru_number


def find_crop_mentions(text: str) -> list[tuple[int, int, str]]:
    """Finds (start, end, canonical_crop_name) ordered by character offset."""
    spans: list[tuple[int, int, str]] = []
    for pattern, base_name in _CROP_PATTERNS:
        for m in pattern.finditer(text):
            cls_num = m.group(1) if m.lastindex and m.lastindex >= 1 else None
            canonical = f"{base_name} {cls_num} класс" if cls_num else base_name
            spans.append((m.start(), m.end(), canonical))

    spans.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    filtered: list[tuple[int, int, str]] = []
    last_end = -1
    for start, end, name in spans:
        if start < last_end:
            continue
        filtered.append((start, end, name))
        last_end = end
    return filtered


def is_negated_crop_clause(clause: str) -> bool:
    """Returns True when a clause mentions a crop only to say the seller does NOT have or sell it."""
    if not _CROP_NEGATION_RE.search(clause):
        return False
    # If there is an explicit affirmative volume or price alongside ("Нет, других нет, только пшеница 40 тонн")
    norm = normalize_russian_number_words(clause)
    if re.search(r"\b\d+(?:[.,]\d+)?\s*(?:т\b|тонн)", norm, re.IGNORECASE):
        return False
    if re.search(r"\bтолько\s+(?:пшениц|ячмен|кукуруз|подсолнеч|со[яи]|рапс|ов[её]с|рож|горох|нут|гречих|л[её]н)", clause, re.IGNORECASE):
        return False
    return True


def slice_turn_into_item_clauses(text: str) -> list[tuple[str | None, str]]:
    """Splits a user turn into `(crop_name, clause_text)` segments without bleeding attributes across items."""
    clauses: list[tuple[str | None, str]] = []
    sentences = re.split(r"(?<!\d)[.!?;\n]+(?!\d)", text)
    for sent in sentences:
        sent_clean = sent.strip()
        if not sent_clean:
            continue
        mentions = find_crop_mentions(sent_clean)
        if not mentions:
            clauses.append((None, sent_clean))
            continue
        if len(mentions) == 1:
            clauses.append((mentions[0][2], sent_clean))
            continue

        boundaries: list[int] = []
        for idx, (m_start, _, _) in enumerate(mentions):
            if idx == 0:
                boundaries.append(0)
            else:
                prefix_window = sent_clean[max(0, m_start - 18) : m_start]
                prep_match = re.search(r"(?:,\s*)?(?:и\s+|а\s+|ещ[её]\s+)?(?:по\s+)?$", prefix_window, re.IGNORECASE)
                cut = m_start - (len(prep_match.group(0)) if prep_match else 0)
                boundaries.append(max(boundaries[-1], cut))
        for idx, (_, _, crop_name) in enumerate(mentions):
            seg_start = boundaries[idx]
            seg_end = boundaries[idx + 1] if idx + 1 < len(boundaries) else len(sent_clean)
            seg_text = sent_clean[seg_start:seg_end].strip(" ,")
            clauses.append((crop_name, seg_text))
    return clauses


def detect_agent_question_intent(agent_text: str) -> tuple[str | None, int | float | None]:
    """Detects what specific single question the agent just asked (critical for 1-question-per-turn script)."""
    low = agent_text.lower()
    norm = normalize_russian_number_words(agent_text)

    # Check confirmation of a specific price in agent's turn: "Пятнадцать тысяч рублей за тонну, верно?" / "готовы отдать?"
    if re.search(r"(?:верно|правильно|готовы\s+отдать)\s*\?", low):
        pm = re.search(r"(\d{4,6})\s*(?:руб[а-яё.]*|₽|за\s+тонн)", norm, re.IGNORECASE)
        if not pm:
            pm = re.search(r"по\s+(\d{4,6})\b", norm, re.IGNORECASE)
        if pm:
            return "price_confirm", parse_ru_number(pm.group(1))

    if re.search(r"в\s+каком\s+районе|какой\s+район|территориально\s+где", low):
        return "district", None
    if re.search(
        r"откуда\s+(?:именно\s+)?забирать|какой\s+насел[её]нн|какая\s+станиц|откуда\s+вывоз|"
        r"это\s+улица\s+или|какой\s+адрес",
        low,
    ):
        return "pickup_location", None
    if re.search(r"сколько\s+тонн|какой\s+(?:у\s+вас\s+)?объ[её]м|в\s+каком\s+количестве", low):
        return "volume", None
    if re.search(r"какого\s+класса|какой\s+класс", low):
        return "grade", None
    if re.search(r"протеин", low) and "?" in agent_text:
        return "protein", None
    if re.search(r"влажност", low) and "?" in agent_text:
        return "moisture", None
    if re.search(r"клейковин", low) and "?" in agent_text:
        return "gluten", None
    if re.search(r"уже\s+что-нибудь\s+предлагали|сколько\s+.*(?:предлагали|давали)", low):
        return "competitor_offer", None
    if re.search(r"сколько\s+до\s+вашей\s+цены\s+не\s+хватило|сколько\s+не\s+хватило", low):
        return "price_gap", None
    if re.search(r"с\s+какой\s+цены.*интересно", low):
        return "price_floor", None
    if re.search(r"куда\s+вы.*доставляете|куда.*доставка|до\s+какого\s+элеватора", low):
        return "delivery_destination", None
    if re.search(r"сколько\s+(?:хотите|будет)\s+за\s+тонну|какая\s+цена\s+за\s+тонну|со\s+склада,\s*сколько", low):
        return "price_exw", None
    if re.search(r"с\s+ндс\s+или\s+без|работаете.*с\s+ндс", low):
        return "vat", None
    if re.search(r"когда\s+вам\s+лучше\s+перезвонить|когда.*перезвонить|во\s+сколько.*набрать", low):
        return "callback_time", None
    if re.search(r"как\s+к\s+вам\s+(?:можно\s+)?обращаться|как\s+вас\s+зовут", low):
        return "contact_name", None
    return None, None


def extract_clean_slot_answer(text: str, slot_kind: str) -> str | None:
    """Extracts a genuine factual slot answer while rejecting counter-questions, ignorance, refusals, and deferrals."""
    if not text or not text.strip():
        return None

    # If turn has both an answer and a trailing counter-question ("В Гиагинском, а вы почём берёте?"), isolate the answer
    candidate = text.strip()
    split_q = re.split(r",\s*(?:а\s+вы\b|а\s+сколько\b|а\s+поч[её]м\b|подскажите\b|кстати\b)", candidate, maxsplit=1, flags=re.IGNORECASE)
    if len(split_q) > 1 and "?" not in split_q[0]:
        candidate = split_q[0].strip()

    # Reject direct questions
    if "?" in candidate:
        return None

    # Strip spoken hesitation fillers at the beginning (word-bounded to keep "Это", "Армавир", "Майкоп")
    candidate = re.sub(
        r"^(?:(?:м+(?:[\-–]*м+)*|э+(?:[\-–]*э+)*|а+(?:[\-–]*а+)*|ну+|слушайте|короче|значит|так|это)\b\s*[,.!—\-]*\s*)+",
        "",
        candidate,
        flags=re.IGNORECASE,
    ).strip(" .!?,;—-")
    if not candidate:
        return None

    low = candidate.lower().replace("ё", "е")

    # Reject counter-questions without '?', ignorance, refusals, or call-deferral meta intents
    reject_patterns = (
        r"\bв\s+каком\s+плане\b",
        r"^(?:какой|каком|какая|какие|зачем|почему|откуда|кто|что\s+за|почем|сколько\s+даете)\b",
        r"\b(?:не\s+знаю|не\s+могу(?:\s+сейчас|\s+щас)?\s+сказать|не\s+скажу|без\s+понятия|не\s+в\s+курсе|не\s+помню|трудно\s+сказать|сложно\s+сказать|пока\s+не\s+знаю)\b",
        r"\b(?:перезвон\w*|наберу|наберите|позвоню|занят\w*|за\s+рулем|неудобно|скиньт\w*|пришлит\w*|напишит\w*|вотсап|вацап|whatsapp|телеграм|telegram|не\s+звонит\w*|я\s+же\s+сказал)\b",
    )
    if any(re.search(p, low) for p in reject_patterns):
        return None

    if slot_kind in {"district", "pickup_location", "delivery_destination"}:
        if slot_kind == "pickup_location" and re.search(r"\b(?:и\s+есть|есть\s+станиц)\b", low):
            return None
        cleaned_geo = clean_address_stutters(
            re.sub(r"^(?:в|из|от|с|до|около|под)\s+", "", candidate, flags=re.IGNORECASE)
        )
        if not cleaned_geo or len(cleaned_geo) < 3:
            return None
        if re.search(r"\b(?:я|вы|вам|мне|мы|нас|сказал|говорю|плане|продаю|ничего|нет)\b", cleaned_geo, re.IGNORECASE):
            return None
        words = re.findall(r"[А-ЯЁа-яё\-]+", cleaned_geo)
        if not words or len(words) > 6:
            return None
        return cleaned_geo

    if slot_kind == "callback_time":
        has_time_anchor = bool(
            _TIME_HHMM_RE.search(candidate)
            or _SPECIFIC_DATE_RE.search(candidate)
            or _VAGUE_FUTURE_DATE_RE.search(candidate)
            or re.search(
                r"\b(?:завтра|сегодня|послезавтра|вечером|утром|днем|после\s+обеда|через\s+\w+|"
                r"понедельник|вторник|сред[ау]|четверг|пятниц[ау]|суббот[ау]|воскресень[ея]|"
                r"на\s+следующей\s+неделе|в\s+\d{1,2}(?:\s*час)?|после\s+\d{1,2})\b",
                low,
            )
        )
        return candidate if has_time_anchor else None

    return candidate


def extract_contact_name_from_text(text: str, agent_asked_name: bool = False) -> str | None:
    m = _CONTACT_NAME_RE.search(text)
    if m:
        cand = m.group(1).strip()
        if not re.search(r"^(?:Зачем|Почему|Какой|Кто|Что|Где|Когда|Откуда|Сколько)\b", cand, re.IGNORECASE):
            return cand

    # Handle natural spoken introductions like "ко мне, э-э-э, Никита Горностаев, и можно обращаться, Олегович"
    if (agent_asked_name and "?" not in text) or re.search(r"(?:ко\s+мне|обращаться|зовут)", text, re.IGNORECASE):
        if extract_clean_slot_answer(text, "contact_name") is None and not re.search(r"(?:ко\s+мне|обращаться|зовут)", text, re.IGNORECASE):
            return None
        cleaned = _ORG_RE.sub(" ", text)
        stop = {
            "Да", "Нет", "Вот", "Ну", "Ага", "Угу", "Алло", "Добрый", "Здравствуйте",
            "Хорошо", "Спасибо", "Пожалуйста", "Конечно", "Предприятие", "Компания",
            "Хозяйство", "Меня", "Можно", "Очень", "Приятно", "Зачем", "Почему",
            "Какой", "Каком", "Какая", "Кто", "Что", "Где", "Когда", "Откуда", "Сколько",
            "Пока", "Сейчас", "Перезвоню", "Наберу",
        }
        tokens = re.findall(r"\b[А-ЯЁ][а-яё]{2,20}\b", cleaned)
        name_parts = [t for t in tokens if t not in stop]
        if name_parts:
            uniq: list[str] = []
            for p in name_parts:
                if p not in uniq:
                    uniq.append(p)
            return " ".join(uniq[:3])
    return None
