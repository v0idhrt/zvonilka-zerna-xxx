from __future__ import annotations

import re
from typing import Any

from .clauses import extract_clean_slot_answer
from .ru_numbers import (
    _RU_ORDINAL_GRADES,
    normalize_russian_number_words,
    parse_ru_number,
    strip_negated_corrections,
)


def extract_agro_clause_fields(
    clause: str,
    agent_intent: str | None = None,
) -> dict[str, Any]:
    norm_clause = normalize_russian_number_words(clause)
    clean = strip_negated_corrections(norm_clause)
    extracted: dict[str, Any] = {}

    is_non_metric_meta_clause = bool(
        re.search(
            r"(?:перезвон\w*|наберу|наберите|\b\d{1,2}:\d{2}\b|вотсап|вацап|whatsapp|телеграм|telegram|\+7\d{10})",
            clean,
            re.IGNORECASE,
        )
    )
    is_buyer_question = bool("?" in clause and re.search(r"\bвы\b", clean, re.IGNORECASE))
    # 0. Check seller refusing to name price ("сначала назовите свою цену" / "цену пока не назову")
    if re.search(
        r"(?:сначала\s+назовите\s+свою\s+цену|цену\s+(?:пока\s+)?не\s+назов|сами\s+назовите\s+цену)",
        clean,
        re.IGNORECASE,
    ):
        extracted["price_status"] = "Ждёт наш расчёт"

    volume_match = _extract_volume(
        clean, agent_intent, is_non_metric_meta_clause or is_buyer_question, extracted,
    )
    price_text = clean
    if volume_match:
        price_text = clean[:volume_match.start()] + " " + clean[volume_match.end():]
    _extract_prices(clean, price_text, agent_intent, extracted)
    _extract_delivery_and_vat(clause, clean, agent_intent, is_buyer_question, extracted)
    _extract_quality(clause, clean, agent_intent, is_non_metric_meta_clause, is_buyer_question, extracted)
    return extracted


def _extract_volume(
    clean: str, agent_intent: str | None, skip_bare_number: bool, extracted: dict[str, Any],
) -> re.Match[str] | None:
    vol_match = re.search(
        r"(?:объ[её]м[а-яё]*\s*(?:—|:|-)?\s*)?(\d{1,3}(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*(?:т\b|т\.|тонн[а-яё]*)",
        clean,
        re.IGNORECASE,
    )
    if not vol_match:
        vol_match = re.search(
            r"\bтонн[а-яё]*\s+(\d{1,3}(?:[\s\u00a0]\d{3})*(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\b",
            clean,
            re.IGNORECASE,
        )
    if vol_match:
        vol_num = parse_ru_number(vol_match.group(1))
        if vol_num is not None:
            extracted["volume_tons"] = vol_num
    elif agent_intent == "volume" and not skip_bare_number:
        bare_v = re.search(r"\b(\d+(?:[.,]\d+)?)\b", clean)
        if bare_v:
            vol_num = parse_ru_number(bare_v.group(1))
            if vol_num is not None and vol_num > 0:
                extracted["volume_tons"] = vol_num
    return vol_match


def _extract_prices(
    clean: str, price_search_text: str, agent_intent: str | None, extracted: dict[str, Any],
) -> None:
    is_competitor_ctx = (
        agent_intent == "competitor_offer"
        or bool(re.search(r"\b(?:давали|предлагали)\b", clean, re.IGNORECASE))
    )
    kg_match = re.search(
        r"(\d+(?:[.,]\d+)?)\s*(?:руб[а-яё.]*\s*)?(?:за\s+кило\w*|за\s+кг\b|р/кг|₽/кг)",
        price_search_text,
        re.IGNORECASE,
    )
    if kg_match:
        kg_val = parse_ru_number(kg_match.group(1))
        if kg_val is not None:
            per_ton = int(round(kg_val * 1000))
            if is_competitor_ctx:
                extracted["competitor_offer_rub_per_ton"] = per_ton
            elif agent_intent != "price_gap" and per_ton >= 1000:
                extracted["price_rub_per_ton"] = per_ton

    # 3. Price in RUB/ton (full numbers, shorthand "по 15", negotiation floor "ниже 14800")
    if not is_competitor_ctx and agent_intent != "price_gap" and "price_rub_per_ton" not in extracted:
        _extract_ton_price(clean, price_search_text, agent_intent, extracted)
    elif is_competitor_ctx and "competitor_offer_rub_per_ton" not in extracted:
        cm = re.search(r"(\d{4,6}|\d{2}(?:[.,]\d+)?)", price_search_text)
        if cm:
            cval = parse_ru_number(cm.group(1))
            if cval is not None:
                if 5 <= cval <= 90:
                    cval = int(round(cval * 1000))
                if cval >= 1000:
                    extracted["competitor_offer_rub_per_ton"] = cval


def _extract_ton_price(
    clean: str, price_search_text: str, agent_intent: str | None, extracted: dict[str, Any],
) -> None:
    is_floor = (
        agent_intent == "price_floor"
        or bool(re.search(r"(?:ниже\s+\d|разговаривать\s+не\s+буду|минимум\s+\d|от\s+\d+\s+интересно)", clean, re.IGNORECASE))
    )
    price_match = re.search(
        r"(?:(?:по|цен[а-яё]*|стоимост[а-яё]*|отдадим\s+за|просим|ниже|тогда)\s*(?:—|:|-)?\s*)"
        r"(\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d+)?|\d{1,6}(?:[.,]\d+)?)(\s*тыс[а-яё.]*)?"
        r"|(\d{1,3}(?:[\s\u00a0]\d{3})+(?:[.,]\d+)?|\d{4,6}(?:[.,]\d+)?)(\s*тыс[а-яё.]*)?\s*(?:руб[а-яё.]*|₽|р/т|р\b|за\s+тонн[а-яё]*)",
        price_search_text,
        re.IGNORECASE,
    )
    if not price_match and agent_intent in {"price_exw", "price_floor"}:
        price_match = re.search(r"\b(\d{4,6}|\d{2}(?:[.,]\d+)?)\b", price_search_text)

    if not price_match:
        # Standalone 4-5 digit grain price in a comma-separated list (e.g. "Пшеница — 1500 тонн, 14200, с НДС")
        standalone_p = re.search(r"(?:^|[,\s—-])(\d{4,5})(?=[,\s.]|$)", price_search_text)
        if standalone_p:
            cand = parse_ru_number(standalone_p.group(1))
            if cand is not None and 5000 <= cand <= 90000:
                extracted["price_rub_per_ton"] = cand

    if price_match:
        raw_p = price_match.group(1) or (price_match.group(3) if price_match.lastindex and price_match.lastindex >= 3 else None)
        raw_thou = bool(
            (price_match.lastindex and price_match.lastindex >= 2 and price_match.group(2))
            or (price_match.lastindex and price_match.lastindex >= 4 and price_match.group(4))
        )
        if raw_p:
            p_num = parse_ru_number(raw_p, has_thousand_word=raw_thou)
            if p_num is not None:
                # Shorthand grain price: "по 15" or "15, но это с доставкой" -> 15000 ₽/т
                if 5 <= p_num <= 90 and (
                    agent_intent in {"price_exw", "price_floor"}
                    or re.search(r"\bпо\s+\d{1,2}\b|с\s+доставкой|с\s+места|за\s+тонн", price_search_text, re.IGNORECASE)
                ):
                    p_num = int(round(p_num * 1000))
                if p_num >= 500:
                    extracted["price_rub_per_ton"] = p_num

    if "price_rub_per_ton" in extracted:
        if is_floor:
            extracted["price_status"] = "Порог переговоров"
        elif re.search(r"с\s+доставк", clean, re.IGNORECASE):
            extracted["price_status"] = "С доставкой"
        elif agent_intent == "price_exw" or re.search(r"с\s+места|со\s+склада|самовывоз", clean, re.IGNORECASE):
            extracted["price_status"] = "Подтверждена с места"


def _extract_delivery_and_vat(
    clause: str, clean: str, agent_intent: str | None, is_buyer_question: bool,
    extracted: dict[str, Any],
) -> None:
    # 4. VAT mode (STRICT: null unless explicitly stated by seller, not asked as a question to buyer!)
    if not is_buyer_question:
        if re.search(r"\bбез\s+ндс\b", clean, re.IGNORECASE):
            extracted["vat_mode"] = "Без НДС"
        elif re.search(r"(?:\bс\s+ндс\b|ндс\s+включ[её]н|включая\s+ндс)", clean, re.IGNORECASE):
            extracted["vat_mode"] = "Включён"

    # 5. Delivery terms & destination (STRICT: null unless explicitly mentioned or directly answered EXW question!)
    if not is_buyer_question:
        if re.search(r"(?:самовывоз[а-яё]*|с\s+хозяйства|с\s+места|со\s+склада|с\s+тока|\bexw\b)", clean, re.IGNORECASE):
            extracted["delivery_terms"] = "Самовывоз"
        elif re.search(r"(?:доставк[а-яё]*|привез[её]м|нашими\s+машинами|на\s+элеватор|\bcpt\b)", clean, re.IGNORECASE):
            extracted["delivery_terms"] = "Доставка"
        elif agent_intent == "price_exw" and "price_rub_per_ton" in extracted:
            extracted["delivery_terms"] = "Самовывоз"

    if agent_intent == "delivery_destination":
        dest = extract_clean_slot_answer(clause, "delivery_destination")
        if dest:
            extracted["delivery_destination"] = dest
    else:
        dest_m = re.search(r"до\s+(элеватор[а-яё]*[^.,;!\n?]{0,40})", clause, re.IGNORECASE)
        if dest_m:
            extracted["delivery_destination"] = dest_m.group(1).strip(" .!?,")


def _extract_quality(
    clause: str, clean: str, agent_intent: str | None, is_non_metric_meta_clause: bool,
    is_buyer_question: bool, extracted: dict[str, Any],
) -> None:
    grade_val: str | None = None
    if not is_buyer_question:
        gm = re.search(r"\b([1-5])\s*(?:-\s*(?:й|го)\s*)?класс", clean, re.IGNORECASE)
        has_fodder = bool(re.search(r"\bфураж(?:н[а-яё]*)?\b", clean, re.IGNORECASE))
        crop_ctx = bool(re.search(r"\b(?:пшениц|пшенич|ячмен)[а-яё]*\b", clause, re.IGNORECASE))
        if gm:
            grade_val = f"{gm.group(1)} класс"
        elif has_fodder and (agent_intent == "grade" or crop_ctx):
            grade_val = "фураж"
        else:
            for pat, num_str in _RU_ORDINAL_GRADES:
                if pat.search(clause) and (agent_intent == "grade" or re.search(r"класс", clause, re.IGNORECASE)):
                    grade_val = f"{num_str} класс"
                    break
            if grade_val is None and agent_intent == "grade" and not is_non_metric_meta_clause:
                bare_g = re.search(r"\b([1-5])\b", clean)
                if bare_g:
                    grade_val = f"{bare_g.group(1)} класс"
    if grade_val:
        extracted["grade"] = grade_val

    prot_m = re.search(r"протеин[а-яё]*\s*(?:—|:|-|показывает)?\s*(\d+(?:[.,]\d+)?)\s*%?", clean, re.IGNORECASE)
    if prot_m:
        extracted["protein_pct"] = parse_ru_number(prot_m.group(1))
    elif agent_intent == "protein" and not is_non_metric_meta_clause and not is_buyer_question:
        bare_p = re.search(r"\b(\d+(?:[.,]\d+)?)\b", clean)
        if bare_p:
            p_val = parse_ru_number(bare_p.group(1))
            if p_val is not None and 4 <= p_val <= 45:
                extracted["protein_pct"] = p_val

    moist_m = re.search(r"влажност[а-яё]*\s*(?:—|:|-)?\s*(\d+(?:[.,]\d+)?)\s*%?", clean, re.IGNORECASE)
    if moist_m:
        extracted["moisture_pct"] = parse_ru_number(moist_m.group(1))
    elif agent_intent == "moisture" and not is_non_metric_meta_clause and not is_buyer_question:
        bare_m = re.search(r"\b(\d+(?:[.,]\d+)?)\b", clean)
        if bare_m:
            m_val = parse_ru_number(bare_m.group(1))
            if m_val is not None and 3 <= m_val <= 45:
                extracted["moisture_pct"] = m_val

    glut_m = re.search(r"клейковин[а-яё]*\s*(?:—|:|-)?\s*(\d+(?:[.,]\d+)?)\s*%?", clean, re.IGNORECASE)
    if glut_m:
        extracted["gluten_pct"] = parse_ru_number(glut_m.group(1))
    elif agent_intent == "gluten" and not is_non_metric_meta_clause and not is_buyer_question:
        bare_gl = re.search(r"\b(\d+(?:[.,]\d+)?)\b", clean)
        if bare_gl:
            g_val = parse_ru_number(bare_gl.group(1))
            if g_val is not None and 5 <= g_val <= 50:
                extracted["gluten_pct"] = g_val

    # Summary quality string for backwards compatibility
    quality_parts: list[str] = []
    if grade_val:
        quality_parts.append(grade_val)
    if extracted.get("protein_pct") is not None:
        quality_parts.append(f"протеин {extracted['protein_pct']}%")
    if extracted.get("moisture_pct") is not None:
        quality_parts.append(f"влажность {extracted['moisture_pct']}%")
    if extracted.get("gluten_pct") is not None:
        quality_parts.append(f"клейковина {extracted['gluten_pct']}%")
    for q_pat in (
        r"масличност[а-яё]*\s*\d+(?:[.,]\d+)?\s*%?",
        r"натур[а-яё]*\s*\d{3,4}",
    ):
        qm = re.search(q_pat, clean, re.IGNORECASE)
        if qm:
            quality_parts.append(qm.group(0).strip())
    if re.search(r"гост[а-яё]*\b", clean, re.IGNORECASE):
        quality_parts.append("ГОСТ")
    if quality_parts:
        extracted["quality"] = ", ".join(quality_parts)


def rebuild_quality_summary(row: dict[str, Any]) -> None:
    """Keeps summary 'quality' field synchronized with structured quality columns if present."""
    if "quality" not in row:
        return
    parts: list[str] = []
    if row.get("grade"):
        parts.append(str(row["grade"]))
    if row.get("protein_pct") is not None:
        parts.append(f"протеин {row['protein_pct']}%")
    if row.get("moisture_pct") is not None:
        parts.append(f"влажность {row['moisture_pct']}%")
    if row.get("gluten_pct") is not None:
        parts.append(f"клейковина {row['gluten_pct']}%")
    if parts:
        existing_q = str(row.get("quality") or "").strip()
        if existing_q and "гост" in existing_q.lower() and not any("гост" in p.lower() for p in parts):
            parts.append("ГОСТ")
        row["quality"] = ", ".join(parts)
