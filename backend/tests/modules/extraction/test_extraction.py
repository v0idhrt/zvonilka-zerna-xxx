from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.kernel.outcomes import TechStatusType
from app.kernel.settings import SettingsManager
from app.modules.calls.contracts import CallRecord, ProvenanceEntry, ToolCallLog, TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig, FunnelRule, SchemaConfig
from app.modules.campaigns.public import build_agro_procurement_campaign
from app.modules.extraction.public import ExtractionService, resolve_callback_iso

REFERENCE = datetime(2026, 6, 10, 10, tzinfo=timezone.utc)


@pytest.fixture
def settings(tmp_path: Path) -> SettingsManager:
    return SettingsManager(env_path=tmp_path / ".env", load_process_env=False)


@pytest.fixture
def campaign() -> CampaignConfig:
    return build_agro_procurement_campaign()


@pytest.fixture
def call(campaign: CampaignConfig) -> CallRecord:
    return CallRecord(attempt_id="att-test", campaign_id=campaign.id, phone="+79990001122", created_at="2026-06-10")


def tool(tool_call_id: str, tool_name: str, **kwargs: object) -> ToolCallLog:
    return ToolCallLog(
        tool_call_id=tool_call_id, tool_name=tool_name, ok=True, http_status=200,
        timestamp="2026-06-10T10:00:00Z", **kwargs,
    )


@pytest.mark.parametrize("correction", [
    "По пшенице поправлю — цена 15 400 рублей за тонну, а не 15 000.",
    "По пшенице всё же 15 400",
])
async def test_item_correction_and_provenance(settings, campaign, call, correction):
    call.tool_calls = [tool("reserve-1", "reserve_elevator_slot", result={"booking_id": "booking-1"})]
    call.extracted_fields = {"region_district": "Старый район", "supplier_name": "ИП Иванов"}
    call.provenance = {
        "extracted_fields.region_district": ProvenanceEntry(source_type="transcript_quote", quote="Старый район"),
    }
    before = call.model_dump()
    transcript = [
        TranscriptTurn(
            text="Пшеница 40 тонн по 15 000 рублей с НДС, самовывоз. Ячмень 12 тонн по 12 500 без НДС.",
            timestamp_sec=4.2,
        ),
        TranscriptTurn(text=correction, timestamp_sec=15.8),
    ]

    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=transcript,
    )

    wheat, barley = result.items
    assert (wheat["item_id"], wheat["crop"], wheat["price_rub_per_ton"]) == ("item_1", "Пшеница", 15400)
    assert (wheat["volume_tons"], wheat["vat_mode"], wheat["delivery_terms"]) == (40, "Включён", "Самовывоз")
    assert (barley["item_id"], barley["crop"], barley["price_rub_per_ton"]) == ("item_2", "Ячмень", 12500)
    assert (barley["volume_tons"], barley["vat_mode"]) == (12, "Без НДС")
    assert wheat["quality"] is barley["quality"] is barley["delivery_terms"] is None
    assert result.provenance["items[0].price_rub_per_ton"] == ProvenanceEntry(
        source_type="transcript_quote", quote=correction, timestamp_sec=15.8,
    )
    assert result.provenance["items[1].price_rub_per_ton"] == ProvenanceEntry(
        source_type="transcript_quote", quote="Ячмень 12 тонн по 12 500 без НДС", timestamp_sec=4.2,
    )
    assert result.extracted_fields["elevator_booking_id"] == "booking-1"
    assert result.provenance["extracted_fields.elevator_booking_id"] == ProvenanceEntry(
        source_type="tool_call", tool_call_id="reserve-1",
    )
    assert result.extracted_fields["region_district"] is None
    assert result.extracted_fields["supplier_name"] == "ИП Иванов"
    assert "extracted_fields.supplier_name" not in result.provenance
    assert "extracted_fields.region_district" not in result.provenance
    assert call.model_dump() == before


async def test_upserts_overlay_only_explicit_values(settings, campaign, call):
    call.tool_calls = [
        tool("upsert-1", "upsert_offer_item", parameters={
            "item_id": "live-1", "crop": "Пшеница", "price_rub_per_ton": 15300,
        }),
        tool("upsert-2", "upsert_offer_item", parameters={
            "item_id": "live-1", "price_rub_per_ton": 15500, "volume_tons": None,
        }),
    ]
    text = "Пшеница 40 тонн по 15 000 рублей. Ячмень 12 тонн по 12 500 рублей."
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=[TranscriptTurn(text=text)],
    )
    wheat, barley = result.items
    assert (wheat["price_rub_per_ton"], wheat["volume_tons"], barley["price_rub_per_ton"]) == (15500, 40, 12500)
    assert result.provenance["items[0].price_rub_per_ton"].tool_call_id == "upsert-2"
    assert result.provenance["items[0].crop"].source_type == "transcript_quote"
    assert result.provenance["items[1].price_rub_per_ton"].source_type == "transcript_quote"


async def test_custom_schema_and_required_item_rule(settings, campaign, call):
    campaign.schema_config = SchemaConfig.model_validate({
        "fields": [{"name": "customer_id", "label": "Номер клиента"}],
        "items_table": {"columns": [
            {"name": "device", "label": "Устройство", "required": True},
            {"name": "storage", "label": "Память", "type": "number", "required": True},
            {"name": "warranty", "label": "Гарантия", "type": "boolean"},
        ]},
    })
    campaign.funnel_rules.rules = [FunnelRule(
        id="missing", description="Проверить поля", condition="any_item_missing_required",
        target_stage="Требует проверки", next_action="manager_review",
    )]
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered",
        transcript=[
            TranscriptTurn(text="Номер клиента 12345."),
            TranscriptTurn(text="Устройство: Принтер, без гарантии."),
        ],
    )
    assert result.extracted_fields == {"customer_id": "12345"}
    assert result.items == [{"item_id": "item_1", "device": "Принтер", "storage": None, "warranty": False}]
    assert result.axes.funnel_stage == "Требует проверки"
    assert result.axes.next_action == "manager_review"


async def test_yugagro_quality_and_structured_rule(settings, campaign, call):
    campaign.funnel_rules.rules = [FunnelRule.model_validate({
        "id": "quality", "description": "Проверка качества", "condition": "",
        "target_stage": "Требует проверки", "decision": "refused_non_target",
        "conditions": [
            {"field": "technical", "op": "=", "value": "answered"},
            {"field": "protein_pct", "op": ">", "value": "12,4", "mode": "Все"},
        ],
    })]
    transcript = [
        TranscriptTurn(text="Есть пшеница."),
        TranscriptTurn(role="agent", text="Какого класса?"),
        TranscriptTurn(text="Четвёртого."),
        TranscriptTurn(role="agent", text="Сколько протеина показывает?"),
        TranscriptTurn(text="Двенадцать с половиной.", timestamp_sec=22),
        TranscriptTurn(role="agent", text="По влажности сколько?"),
        TranscriptTurn(text="Тринадцать процентов."),
    ]
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=transcript,
    )
    assert result.items[0]["crop"] == "Пшеница 4 класс"
    assert result.items[0]["quality"] == "4 класс, протеин 12.5%, влажность 13%"
    assert result.items[0]["vat_mode"] is None
    assert result.provenance["items[0].protein_pct"].timestamp_sec == 22
    assert result.axes.model_dump() == {
        "tech_status": "answered", "funnel_stage": "Требует проверки",
        "next_action": "complete", "refusal_status": "refused_non_target",
    }


@pytest.mark.parametrize(("text", "status", "reason"), [
    ("Не звоните больше", "refused_do_not_call", "Отказ «Не звоните»"),
    ("Мы автосервис, зерном не занимаемся", "refused_non_target", "Нецелевой контакт"),
])
async def test_refusals(settings, campaign, call, text, status, reason):
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", transcript=[TranscriptTurn(text=text)],
    )
    assert result.axes.tech_status == "answered"
    assert result.axes.refusal_status == status
    assert result.axes.next_action == "manager_review"
    assert result.refusal_reason == f"{reason}: «{text}»"
    assert result.callback_scheduled_at is result.callback_scheduled_at_iso is None


@pytest.mark.parametrize(("status", "effective"), [
    ("busy", "busy"), ("no_answer", "no_answer"), ("failed", "failed"),
    ("rejected", "rejected"), ("answered", "no_answer"),
])
async def test_technical_retry(settings, campaign, call, status: TechStatusType, effective):
    call.items = [{"item_id": "item_1", "crop": "Ячмень"}]
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status=status, transcript=[], reference_utc=REFERENCE,
    )
    assert result.axes.model_dump() == {
        "tech_status": effective, "funnel_stage": "Ожидание дозвона",
        "next_action": "retry", "refusal_status": "active",
    }
    assert result.callback_scheduled_at == result.callback_scheduled_at_iso == "2026-06-10T10:30:00Z"
    assert result.items == call.items


async def test_counter_questions_and_inbound_callback(settings, campaign, call):
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", reference_utc=REFERENCE,
        transcript=[
            TranscriptTurn(role="agent", text="В каком районе у вас зерно?"),
            TranscriptTurn(text="М-м-м, в каком плане районе?"),
            TranscriptTurn(text="А вы пшеницу покупаете?"),
            TranscriptTurn(text="Перезвоните сегодня в 18:30"),
            TranscriptTurn(text="Я сам вам перезвоню"),
        ],
    )
    assert result.extracted_fields["region_district"] is None
    assert result.extracted_fields["callback_at"] is None
    assert "extracted_fields.callback_at" not in result.provenance
    assert result.callback_scheduled_at is result.callback_scheduled_at_iso is None
    assert result.items == []
    assert result.axes.next_action == "complete"
    assert result.axes.funnel_stage == "Требует проверки"


@pytest.mark.parametrize(("raw", "expected"), [
    ("сегодня в 18:30", "2026-06-10T15:30:00Z"),
    ("15 августа", "2026-08-15T07:00:00Z"),
    ("15 августа в 16:00", "2026-08-15T13:00:00Z"),
    ("через пару недель", "2026-06-24T07:00:00Z"),
    ("через 45 минут", "2026-06-10T10:45:00Z"),
    ("завтра", "2026-06-11T15:30:00Z"),
    ("в июле", "2026-07-01T07:00:00Z"),
    ("15.08.26", "2026-08-15T07:00:00Z"),
    ("2026-06-24T07:00:00Z", "2026-06-24T07:00:00Z"),
    ("не могу сказать", None),
])
def test_callback_iso(raw, expected):
    assert resolve_callback_iso(raw, timezone_name="Europe/Moscow", reference_utc=REFERENCE) == expected


@pytest.mark.parametrize(("text", "action", "iso"), [
    ("Перезвоните сегодня в 18:30", "callback_evening", "2026-06-10T15:30:00Z"),
    ("Пока не продаю, перезвоните 15 августа", "schedule_date", "2026-08-15T07:00:00Z"),
    ("Скиньте в телеграм. Отгрузка 15 августа.", "complete", None),
])
async def test_callback_signals(settings, campaign, call, text, action, iso):
    result = await ExtractionService(settings).analyze_call(
        campaign, call, tech_status="answered", reference_utc=REFERENCE,
        transcript=[TranscriptTurn(text=text)],
    )
    assert result.axes.next_action == action
    assert result.callback_scheduled_at_iso == iso


async def test_llm_fallback_retains_schema_nulls_and_client_ownership(settings, campaign, call):
    settings.settings.postcall_llm_api_key = "test-key"
    settings.settings.postcall_llm_base_url = "https://llm.example/v1/"
    user_text = "Предлагаю вам зерно."
    calls = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        payload = json.loads(request.content)
        assert payload["response_format"] == {"type": "json_object"}
        assert user_text in payload["messages"][1]["content"]
        content = json.dumps({"items": [None, {"crop": "Зерно", "extra_column": 123}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http_client:
        result = await ExtractionService(settings).analyze_call(
            campaign, call, tech_status="answered", http_client=http_client,
            transcript=[TranscriptTurn(text=user_text, timestamp_sec=3)],
        )
        assert not http_client.is_closed
    assert len(calls) == 1
    assert str(calls[0].url) == "https://llm.example/v1/chat/completions"
    assert result.items[0]["crop"] == "Зерно"
    assert result.items[0]["quality"] is None
    assert "extra_column" not in result.items[0]
    assert result.provenance["items[0].crop"] == ProvenanceEntry(
        source_type="transcript_quote", quote=user_text, timestamp_sec=3,
    )
