from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.kernel.settings import SettingsManager
from app.modules.calls.contracts import CallRecord, ProvenanceEntry, ToolCallLog, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig
from app.modules.campaigns.public import build_agro_procurement_campaign
from app.modules.extraction.domain.clauses import extract_clean_slot_answer
from app.modules.extraction.public import ExtractionService, resolve_callback_iso


@pytest.fixture
def settings(tmp_path: Path) -> SettingsManager:
    return SettingsManager(env_path=tmp_path / ".env", load_process_env=False)


@pytest.fixture
def campaign() -> CampaignConfig:
    return build_agro_procurement_campaign()


@pytest.fixture
def call(campaign: CampaignConfig) -> CallRecord:
    return CallRecord(attempt_id="att-test", campaign_id=campaign.id, phone="+79990001122", created_at="2026-12-23")


def _transcript(*turns: tuple[str, str, float]) -> list[TranscriptTurn]:
    return [TranscriptTurn(role=role, text=text, timestamp_sec=ts) for role, text, ts in turns]


ATT_590E0C33 = _transcript(
    ("agent", "Алло, добрый день. Это ИП Ивано́в?", 0.3),
    ("user", "Дааа, добрый день. Всё верно.", 7.3),
    ("agent", "Подскажите — у вас сейчас из зерновых или масличных есть что-нибудь на продажу?", 8.6),
    ("user", "А-а-а, да, есть, э-э-э, пшеница иии, э-э-э, героин.", 23.1),
    ("agent", "А откуда именно забирать — какая станица или село?", 38.5),
    ("user", "Это и есть станица.", 47.5),
    ("agent", "Какой объём в тоннах готовы продать?", 48.4),
    (
        "user",
        "Ну, вообще 50, нооо для более точной нашего взаимодействия можете завтра позвонить в, э-э-э, три часа дня ?",
        63.0,
    ),
    ("agent", "Договорились, завтра в три часа дня наберу. До свидания.", 63.6),
)
REF_5954 = datetime(2026, 12, 23, 18, 54, 3, tzinfo=timezone.utc)
REF_5852 = datetime(2026, 12, 23, 18, 52, 6, tzinfo=timezone.utc)


async def test_att_590e0c33_extracts_callback_and_keeps_items(settings, campaign, call):
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=ATT_590E0C33, reference_utc=REF_5954,
    )
    assert result.extracted_fields["callback_at"] == "завтра в 3 часа дня"
    assert result.callback_scheduled_at_iso == "2026-12-24T12:00:00Z"
    assert result.axes.next_action in {"callback_evening", "schedule_date"}
    assert result.axes.next_action == "schedule_date"
    assert result.axes.funnel_stage == "Будет продавать позже"
    assert result.items[0]["crop"] == "Пшеница"
    assert result.items[0]["volume_tons"] == 50
    assert result.extracted_fields["callback_crop"] == "Пшеница"
    assert result.extracted_fields["pickup_location"] is None
    assert result.extracted_fields["pickup_location"] != "то и есть станица"


async def test_att_d394fd95_resolves_filler_callback(settings, campaign, call):
    transcript = _transcript(
        ("user", "Давайте вы мне перезвоните.", 132.6),
        ("user", "Да, давайте мне перезвоните, э-э-э, завтра в, э-э-э, два часа дня.", 138.3),
    )
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=transcript, reference_utc=REF_5852,
    )
    assert result.callback_scheduled_at_iso == "2026-12-24T11:00:00Z"
    assert result.axes.next_action == "schedule_date"
    assert result.axes.funnel_stage == "Будет продавать позже"


REF_SPOKEN = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)


@pytest.mark.parametrize(("raw", "expected"), [
    ("завтра в три часа дня", "2026-12-24T12:00:00Z"),
    ("завтра в 2 часа дня", "2026-12-24T11:00:00Z"),
    ("завтра в час дня", "2026-12-24T10:00:00Z"),
    ("послезавтра в 10 утра", "2026-12-25T07:00:00Z"),
    ("сегодня в 7 вечера", "2026-12-23T16:00:00Z"),
    ("завтра в, э-э-э, два часа дня", "2026-12-24T11:00:00Z"),
    ("в полдень", "2026-12-23T09:00:00Z"),
    ("перезвоните мне в 14 часов", "2026-12-23T11:00:00Z"),
    ("14 часов", "2026-12-23T11:00:00Z"),
    ("2 часа дня", "2026-12-23T11:00:00Z"),
    ("перезвони мне в два", "2026-12-23T11:00:00Z"),
    ("перезвоните, пожалуйста, к четырнадцати часам", "2026-12-23T11:00:00Z"),
    ("через 2 часа", "2026-12-23T08:00:00Z"),
])
def test_resolve_spoken_callback_iso(raw, expected):
    assert resolve_callback_iso(raw, timezone_name="Europe/Moscow", reference_utc=REF_SPOKEN) == expected


async def test_postcall_extracts_14_hours_callback_to_valid_iso(settings, campaign, call):
    transcript = _transcript(
        ("agent", "Алло, добрый день. Удобно сейчас говорить?", 0.5),
        ("user", "Слушайте, я сейчас занят, перезвоните мне, пожалуйста, в четырнадцать часов.", 4.2),
        ("agent", "Хорошо, в четырнадцать часов наберу. До свидания.", 7.0),
    )
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=transcript, reference_utc=REF_SPOKEN,
    )
    assert result.extracted_fields["callback_at"] == "в 14 часов"
    assert result.callback_scheduled_at_iso == "2026-12-23T11:00:00Z"
    assert result.axes.next_action == "callback_evening"


async def test_live_schedule_callback_tool_with_partial_items(settings, campaign, call):
    call.tool_calls = [ToolCallLog(
        tool_call_id="cb-1", tool_name="schedule_callback", ok=True, http_status=200,
        timestamp="2026-12-23T18:54:00Z",
        result={"callback_at": "завтра в три часа дня", "callback_crop": "Пшеница"},
    )]
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered",
        transcript=[TranscriptTurn(text="Пшеница 50 тонн.", timestamp_sec=5)],
        reference_utc=REF_5954,
    )
    assert result.items[0]["crop"] == "Пшеница"
    assert result.callback_scheduled_at_iso == "2026-12-24T12:00:00Z"
    assert result.axes.next_action == "schedule_date"
    assert result.axes.funnel_stage == "Будет продавать позже"
    assert result.provenance["extracted_fields.callback_at"] == ProvenanceEntry(
        source_type="tool_call", tool_call_id="cb-1",
    )


def _llm_client(payload: dict):
    calls: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        content = json.dumps(payload)
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    return httpx.MockTransport(respond), calls


async def test_llm_scalar_fallback_fills_only_empty_fields(settings, campaign, call):
    settings.settings.postcall_llm_api_key = "test-key"
    settings.settings.postcall_llm_base_url = "https://llm.example/v1/"
    turn_text = "Пшеница 50 тонн, станица Яблоновка. Перезвоните мне, пожалуйста."
    llm_payload = {
        "extracted_fields": {
            "callback_at": "завтра в три часа дня",
            "pickup_location": "Другое село",
            "preferred_channel": "telegram",
            "region_district": "",
            "supplier_name": None,
        },
        "items": [],
    }
    transport, calls = _llm_client(llm_payload)
    async with httpx.AsyncClient(transport=transport) as http_client:
        result = await ExtractionService(settings).analyze_call(
            campaign, call, tech_status="answered", http_client=http_client,
            transcript=[TranscriptTurn(text=turn_text, timestamp_sec=3)],
            reference_utc=REF_SPOKEN,
        )
    assert len(calls) == 1
    assert result.extracted_fields["callback_at"] == "завтра в три часа дня"
    assert result.callback_scheduled_at_iso == "2026-12-24T12:00:00Z"
    assert result.axes.next_action == "schedule_date"
    assert result.extracted_fields["pickup_location"] == "станица Яблоновка"
    assert result.extracted_fields["preferred_channel"] == "telegram"
    assert result.extracted_fields["region_district"] is None
    assert result.extracted_fields["supplier_name"] is None
    assert result.provenance["extracted_fields.callback_at"] == ProvenanceEntry(
        source_type="transcript_quote", quote=turn_text, timestamp_sec=3,
    )
    assert result.provenance["extracted_fields.pickup_location"].quote == turn_text


async def test_llm_scalar_fallback_respects_inbound_promise(settings, campaign, call):
    settings.settings.postcall_llm_api_key = "test-key"
    settings.settings.postcall_llm_base_url = "https://llm.example/v1/"
    llm_payload = {"extracted_fields": {"callback_at": "завтра в три часа дня"}, "items": []}
    transport, _ = _llm_client(llm_payload)
    transcript = [
        TranscriptTurn(text="Пшеница 50 тонн.", timestamp_sec=2),
        TranscriptTurn(text="Я сам вам перезвоню.", timestamp_sec=5),
    ]
    async with httpx.AsyncClient(transport=transport) as http_client:
        result = await ExtractionService(settings).analyze_call(
            campaign, call, tech_status="answered", http_client=http_client,
            transcript=transcript, reference_utc=REF_SPOKEN,
        )
    assert result.extracted_fields["callback_at"] is None
    assert "extracted_fields.callback_at" not in result.provenance
    assert result.callback_scheduled_at is result.callback_scheduled_at_iso is None
    assert result.axes.next_action == "manager_review"


@pytest.mark.parametrize(("text", "expected"), [
    ("Это и есть станица.", None),
    ("Армавир", "Армавир"),
    ("Майкоп", "Майкоп"),
    ("А-а-а, Армавир", "Армавир"),
    ("М-м-м, Майкоп", "Майкоп"),
])
def test_clauses_filler_regex_word_boundaries(text, expected):
    assert extract_clean_slot_answer(text, "pickup_location") == expected
