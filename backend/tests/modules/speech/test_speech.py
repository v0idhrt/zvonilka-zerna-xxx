from __future__ import annotations

from app.modules.speech import public
from app.modules.speech.public import (
    ACUTE,
    build_pronunciation_rules,
    build_supplier_greeting_tts,
    format_crop_for_speech_prepositional,
    normalize_phone_e164,
    normalize_spoken_email,
    normalize_spoken_recipient,
    normalize_supplier_for_speech,
    rules_fingerprint,
    spoken_words_to_phone_digits,
    supports_acute_stress_marks,
)


def test_public_all_exports_speech_contract() -> None:
    expected = {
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
    }
    assert set(public.__all__) == expected
    for name in expected:
        assert hasattr(public, name)


def test_normalize_phone_e164() -> None:
    assert normalize_phone_e164("8 (999) 111-22-33") == "+79991112233"
    assert normalize_phone_e164("+79991234567") == "+79991234567"
    assert normalize_phone_e164("79991234567") == "+79991234567"
    assert normalize_phone_e164("9991234567") == "+79991234567"
    assert normalize_phone_e164("   ") is None
    assert normalize_phone_e164("not a phone") is None
    assert normalize_phone_e164("+7 999 111") is None


def test_supports_acute_stress_marks() -> None:
    assert supports_acute_stress_marks("eleven_v4_turbo") is True
    assert supports_acute_stress_marks("eleven_v4") is True
    assert supports_acute_stress_marks("eleven_v3") is True
    assert supports_acute_stress_marks("eleven_v3_conversational") is True
    assert supports_acute_stress_marks("eleven_flash_v2_5") is False
    assert supports_acute_stress_marks("eleven_multilingual_v2") is False
    assert supports_acute_stress_marks(None) is False
    assert supports_acute_stress_marks("") is False


def test_normalize_supplier_for_speech_and_greeting() -> None:
    assert normalize_supplier_for_speech("ИП Иванов") == f"ИП Ивано{ACUTE}в"
    assert normalize_supplier_for_speech("КФХ Волков") == f"КФХ Во{ACUTE}лков"
    assert normalize_supplier_for_speech("ИП Павлов") == f"ИП Па{ACUTE}влов"
    assert normalize_supplier_for_speech("ИП ИВАНОВ ИВАН ИВАНОВИЧ") == (
        f"ИП Ивано{ACUTE}в Ива{ACUTE}н Ива{ACUTE}нович"
    )
    assert normalize_supplier_for_speech("КФХ Ткаченко") == f"КФХ Ткаче{ACUTE}нко"
    assert normalize_supplier_for_speech("ИП Петросян") == f"ИП Петрося{ACUTE}н"
    assert normalize_supplier_for_speech("ООО «Колос»") == f"компания «Ко{ACUTE}лос»"
    assert normalize_supplier_for_speech("СПК Рассвет") == f"кооператив «Рассве{ACUTE}т»"
    assert normalize_supplier_for_speech("сельхозпредприятие") == ""
    assert normalize_supplier_for_speech("") == ""

    # Stress override for an explicit stressed surname in the raw supplier string.
    assert normalize_supplier_for_speech("ИП Шилов", stress_override=f"Ши{ACUTE}лов") == (
        f"ИП Ши{ACUTE}лов"
    )
    # Flash fallback strips combining acute marks cleanly.
    assert normalize_supplier_for_speech("ИП Иванов", with_stress=False) == "ИП Иванов"

    assert build_supplier_greeting_tts("") == "Удобно сейчас говорить? Я по закупке зерновых."
    assert (
        build_supplier_greeting_tts("сельхозпредприятие")
        == "Удобно сейчас говорить? Я по закупке зерновых."
    )
    assert build_supplier_greeting_tts("ИП Иванов") == f"Это ИП Ивано{ACUTE}в?"
    assert build_supplier_greeting_tts("ИП Иванов", with_stress=False) == "Это ИП Иванов?"


def test_format_crop_for_speech_prepositional() -> None:
    assert format_crop_for_speech_prepositional("Пшеница 3 класс") == "пшенице третьего класса"
    assert format_crop_for_speech_prepositional("Пшеница 4 класс") == "пшенице четвёртого класса"
    assert format_crop_for_speech_prepositional("Подсолнечник") == "подсолнечнике"
    assert format_crop_for_speech_prepositional("Овёс 5 класс") == "овсе пятого класса"
    assert format_crop_for_speech_prepositional("Кукуруза") == "кукурузе"
    assert format_crop_for_speech_prepositional("Неизвестная культура") == "неизвестная культура"
    assert format_crop_for_speech_prepositional("") == ""
    assert format_crop_for_speech_prepositional(None) == ""
    assert format_crop_for_speech_prepositional("Пшеница", with_stress=False) == "пшенице"


def test_build_pronunciation_rules_and_fingerprint() -> None:
    rules = build_pronunciation_rules()
    assert rules
    by_source = {r["string_to_replace"]: r for r in rules}
    assert by_source["ЮгАгро"]["alias"] == f"Юг А{ACUTE}гро"
    assert by_source["пшеница"]["alias"] == f"пшени{ACUTE}ца"
    assert by_source["ООО"]["case_sensitive"] is True
    assert all(r["type"] == "alias" and r["word_boundaries"] is True for r in rules)
    assert all(r["case_sensitive"] is False for r in rules if r["string_to_replace"] == "пшеница")

    for homograph in ("зерна", "стоит", "цены", "все", "мука"):
        assert homograph not in {r["string_to_replace"].lower() for r in rules}

    flash_rules = build_pronunciation_rules(use_stress_marks=False)
    assert all(ACUTE not in r["alias"] for r in flash_rules)
    flash_by_source = {r["string_to_replace"]: r for r in flash_rules}
    assert flash_by_source["ЮгАгро"]["alias"] == "Юг-Агро"
    assert flash_by_source["ООО"]["alias"] == "о-о-о"

    fp = rules_fingerprint(rules)
    assert len(fp) == 16
    assert fp == rules_fingerprint(build_pronunciation_rules())
    assert fp != rules_fingerprint(flash_rules)


def test_spoken_words_to_phone_digits() -> None:
    spoken = "восемь девятьсот восемнадцать сто двадцать три сорок пять шестьдесят семь"
    assert spoken_words_to_phone_digits(spoken) == "89181234567"
    assert spoken_words_to_phone_digits("плюс семь девятьсот восемнадцать сто двадцать три") == "+7918123"
    assert spoken_words_to_phone_digits("+79181234567") == "+79181234567"
    assert spoken_words_to_phone_digits("") == ""


def test_normalize_spoken_email() -> None:
    assert normalize_spoken_email("агро дефис юг собака яндекс точка ру") == "agro-yug@yandex.ru"
    assert normalize_spoken_email("иванов собака мейл точка ру") == "ivanov@mail.ru"
    assert normalize_spoken_email("иван собака джимейл точка ком") == "ivan@gmail.com"
    assert normalize_spoken_email("пользователь собачка рамблер точка орг") == "polzovatel@rambler.org"
    assert normalize_spoken_email("ivanov@mail.ru") == "ivanov@mail.ru"
    assert normalize_spoken_email("") is None
    assert normalize_spoken_email("просто текст без собаки") is None
    assert normalize_spoken_email("собака") is None


def test_normalize_spoken_recipient() -> None:
    spoken_phone = "восемь девятьсот восемнадцать сто двадцать три сорок пять шестьдесят семь"
    assert normalize_spoken_recipient("whatsapp", spoken_phone) == ("+79181234567", None)
    assert normalize_spoken_recipient("whatsapp", "на этот же номер", fallback_call_phone="+79189998877") == (
        "+79189998877",
        None,
    )
    assert normalize_spoken_recipient("telegram", "", fallback_call_phone="8 (918) 999-88-77") == (
        "+79189998877",
        None,
    )
    assert normalize_spoken_recipient("telegram", "собака ivanov нижнее подчёркивание agro") == (
        "@ivanov_agro",
        None,
    )
    assert normalize_spoken_recipient("telegram", "https://t.me/ivanov_agro") == ("@ivanov_agro", None)
    assert normalize_spoken_recipient("email", "агро дефис юг собака яндекс точка ру") == (
        "agro-yug@yandex.ru",
        None,
    )
    assert normalize_spoken_recipient("whatsapp", "мусор") == (
        None,
        "Не удалось распознать номер/контакт «мусор» для WhatsApp",
    )
    assert normalize_spoken_recipient("whatsapp", "") == (None, "Не указан номер телефона получателя")
    assert normalize_spoken_recipient("email", "") == (
        None,
        "Не удалось распознать email-адрес из «пусто»",
    )
