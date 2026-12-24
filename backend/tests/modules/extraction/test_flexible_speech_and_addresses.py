from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.kernel.settings import SettingsManager
from app.modules.calls.contracts import CallRecord, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig
from app.modules.campaigns.public import build_agro_procurement_campaign
from app.modules.extraction.public import ExtractionService

REFERENCE = datetime(2026, 6, 10, 10, tzinfo=timezone.utc)


@pytest.fixture
def settings(tmp_path: Path) -> SettingsManager:
    return SettingsManager(env_path=tmp_path / ".env", load_process_env=False)


@pytest.fixture
def campaign() -> CampaignConfig:
    return build_agro_procurement_campaign()


@pytest.fixture
def call(campaign: CampaignConfig) -> CallRecord:
    return CallRecord(
        attempt_id="att-flex", campaign_id=campaign.id,
        phone="+79990001122", created_at="2026-06-10",
    )


def _turn(role: str, text: str, timestamp_sec: float = 0.0) -> TranscriptTurn:
    return TranscriptTurn(role=role, text=text, timestamp_sec=timestamp_sec)


async def _analyze(settings, campaign, call, transcript):
    return await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=transcript,
        reference_utc=REFERENCE,
    )


@pytest.mark.parametrize(("text", "expected_crop"), [
    ("Есть пшеничная и мефедрон.", "Пшеница"),
    ("Есть пшеничка и героин.", "Пшеница"),
    ("Пшеничка есть и мефедрон.", "Пшеница"),
])
async def test_colloquial_wheat_variants_and_joke_words_ignored(
    settings, campaign, call, text, expected_crop,
):
    result = await _analyze(settings, campaign, call, [_turn("user", text, 4.0)])
    assert len(result.items) == 1
    assert result.items[0]["crop"] == expected_crop
    rendered = " ".join(str(v) for item in result.items for v in item.values()).lower()
    assert "мефедрон" not in rendered and "героин" not in rendered


@pytest.mark.parametrize(("answer", "expected_grade"), [
    ("А вас какой интересует? Ну у нас первого. Всё по ГОСТу.", "1 класс"),
    ("Первый класс.", "1 класс"),
    ("1 класс.", "1 класс"),
    ("Второго.", "2 класс"),
    ("Второй класс.", "2 класс"),
    ("2 класс.", "2 класс"),
    ("Тройка.", "3 класс"),
    ("Четвёрка.", "4 класс"),
    ("Пятёрка.", "5 класс"),
])
async def test_wheat_grade_variants(settings, campaign, call, answer, expected_grade):
    transcript = [
        _turn("user", "Есть пшеничная.", 3.0),
        _turn("agent", "Пшеница какого класса?", 4.0),
        _turn("user", answer, 6.0),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    item = result.items[0]
    assert item["crop"] == f"Пшеница {expected_grade}"
    assert item["grade"] == expected_grade
    if "ГОСТ" in answer:
        assert "1 класс" in item["quality"]
        assert "ГОСТ" in item["quality"]


async def test_grade_from_answer_without_prior_crop_turn(settings, campaign, call):
    transcript = [
        _turn("agent", "Пшеница какого класса?", 4.0),
        _turn("user", "А вас какой интересует? Ну у нас первого. Всё по ГОСТу.", 6.0),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    item = result.items[0]
    assert item["crop"] == "Пшеница 1 класс"
    assert item["grade"] == "1 класс"
    assert "1 класс" in item["quality"] and "ГОСТ" in item["quality"]


@pytest.mark.parametrize(("transcript", "expected_grade"), [
    ([_turn("user", "Есть пшеница фуражная.", 3.0)], "фураж"),
    ([
        _turn("user", "Есть пшеница.", 3.0),
        _turn("agent", "Пшеница какого класса?", 4.0),
        _turn("user", "Фураж.", 6.0),
    ], "фураж"),
    ([_turn("user", "Есть ячмень фуражный.", 3.0)], "фураж"),
])
async def test_fodder_grade(settings, campaign, call, transcript, expected_grade):
    result = await _analyze(settings, campaign, call, transcript)
    item = result.items[0]
    assert item["grade"] == expected_grade
    assert "фураж" in item["quality"]


@pytest.mark.parametrize(("text", "expected_volume"), [
    ("Есть пшеница. Около полтинника тонн.", 50),
    ("Есть пшеница. Полсотни тонн.", 50),
    ("Есть пшеница. Сотня тонн.", 100),
    ("Есть пшеница. Около сотки тонн.", 100),
])
async def test_colloquial_quantity_words_in_volume_phrase(
    settings, campaign, call, text, expected_volume,
):
    result = await _analyze(settings, campaign, call, [_turn("user", text, 5.0)])
    assert result.items[0]["volume_tons"] == expected_volume


@pytest.mark.parametrize(("answer", "expected_volume"), [
    ("Полтинник.", 50),
    ("Полсотни.", 50),
    ("Сотку.", 100),
    ("Сотню.", 100),
])
async def test_colloquial_quantity_answer_to_volume_question(
    settings, campaign, call, answer, expected_volume,
):
    transcript = [
        _turn("user", "Есть пшеница.", 3.0),
        _turn("agent", "Сколько тонн готовы продать?", 4.0),
        _turn("user", answer, 6.0),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    assert result.items[0]["volume_tons"] == expected_volume


@pytest.mark.parametrize("text", [
    "Не-не, нихуя нету. Нихуя нету! Сегодня голяк.",
    "Ничего нету.",
    "Вообще пусто.",
    "Всё уже ушло.",
    "Зерна нету.",
])
async def test_colloquial_no_stock_classified_as_target_without_goods(
    settings, campaign, call, text,
):
    result = await _analyze(settings, campaign, call, [_turn("user", text, 5.0)])
    assert result.items == []
    assert result.axes.funnel_stage == "Целевой без товара"
    assert result.axes.next_action == "complete"


async def test_noisy_street_and_house_number_sequence(settings, campaign, call):
    transcript = [
        _turn("agent", "А в каком районе у вас зерно?", 1.0),
        _turn("user", "На Ставропольской.", 2.0),
        _turn("user", "149.", 3.0),
        _turn("user", "Ставропольская, 149.", 4.0),
        _turn("user", "Да, Став-- бляяяй, блядь, ай! Улица Ставропольская.", 5.0),
        _turn("user", "Ммм, 100.", 6.0),
        _turn("user", "149.", 7.0),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    pickup = result.extracted_fields["pickup_location"]
    assert pickup == "Улица Ставропольская, 149"
    assert "бля" not in pickup.lower() and "став--" not in pickup.lower()
    assert result.extracted_fields["region_district"] is None


async def test_city_and_landmark_address_with_asr_stutter(settings, campaign, call):
    transcript = [
        _turn("agent", "В каком районе у вас зерно?", 1.0),
        _turn("user", "Краснодар, на Красной.", 2.0),
        _turn("agent", "А откуда именно забирать — какая станица или село?", 3.0),
        _turn("user", "Прям в центре.", 4.0),
        _turn("user", "На Красной, возле Галереи-- Галереи .", 5.0),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    assert result.extracted_fields["region_district"] == "Краснодар"
    assert result.extracted_fields["pickup_location"] == "На Красной, возле Галереи"
    assert "--" not in result.extracted_fields["pickup_location"]


async def test_yablonovka_district_kept_and_generic_stanitsa_not_pickup(
    settings, campaign, call,
):
    transcript = [
        _turn("agent", "Территориально в каком районе у вас пшеница лежит?", 23.1),
        _turn("user", "А-а-а, да, есть, э-э-э, пшеница.", 24.0),
        _turn("user", "А-а-а, Яблоновка, Краснодарский край.", 37.5),
        _turn("agent", "А откуда именно забирать — какая станица или село?", 38.5),
        _turn("user", "Это и есть станица.", 47.5),
    ]
    result = await _analyze(settings, campaign, call, transcript)
    assert result.extracted_fields["region_district"] == "Яблоновка, Краснодарский край"
    assert result.extracted_fields["pickup_location"] is None
