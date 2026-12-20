from __future__ import annotations

from typing import Any

from app.modules.calls.public import CallRecord, CallsService, TranscriptTurn
from app.modules.campaigns.public import CampaignConfig
from app.modules.tools.public import ToolExecuteRequest, ToolsService


async def _execute_tool(
    tools: ToolsService, call: CallRecord, name: str, parameters: dict[str, Any],
) -> None:
    await tools.execute_tool(ToolExecuteRequest(
        attempt_id=call.attempt_id, campaign_id=call.campaign_id,
        tool_name=name, parameters=parameters,
    ))


async def agro_multi_item_correction(
    campaign: CampaignConfig, calls: CallsService, tools: ToolsService,
) -> tuple[CallRecord, list[TranscriptTurn]]:
    call = calls.create_call_session(campaign, "+79991112233", "ООО «Агро-Юг»", tech_status="answered")
    await _execute_tool(tools, call, "search_knowledge_base", {"query": "пшеница 3 класс ячмень закупочная цена НДС"})
    await _execute_tool(tools, call, "check_market_quotations", {"crop": "Пшеница 3 класс"})
    await _execute_tool(tools, call, "upsert_offer_item", {
        "crop": "Пшеница 3 класс",
        "volume_tons": 40,
        "price_rub_per_ton": 15000,
        "vat_mode": "Включён",
        "delivery_terms": "Самовывоз",
    })
    await _execute_tool(tools, call, "upsert_offer_item", {
        "crop": "Ячмень",
        "volume_tons": 12,
        "price_rub_per_ton": 12500,
        "vat_mode": "Без НДС",
        "delivery_terms": "Доставка",
    })
    await _execute_tool(tools, call, "upsert_offer_item", {
        "crop": "Пшеница 3 класс", "price_rub_per_ton": 15400,
    })
    transcript = [
        TranscriptTurn(
            role="agent", timestamp_sec=0.5,
            text=("Алло, добрый день! Это ООО «Агро-Юг»? Меня зовут Александр, отдел закупок «ЮгАгро». "
                  "Подскажите, у вас сейчас есть что-нибудь на продажу?"),
        ),
        TranscriptTurn(
            role="user", timestamp_sec=5.2,
            text=("Добрый день, это ООО «Агро-Юг», меня зовут Сергей Иванович. "
                  "Есть пшеница 3 класс 40 тонн по 15 000 рублей с НДС, самовывоз. "
                  "И ячмень 12 тонн по 12 500 рублей без НДС, доставка. "
                  "Ещё подсолнечник 25 тонн по 30 000 рублей, самовывоз."),
        ),
        TranscriptTurn(
            role="agent", timestamp_sec=12.0,
            text=("Сверяем: пшеница 3 класс — 40 тонн по 15 000 с НДС самовывоз, "
                  "ячмень — 12 тонн по 12 500 без НДС доставка, подсолнечник — 25 тонн по 30 000 самовывоз. Всё верно?"),
        ),
        TranscriptTurn(
            role="user", timestamp_sec=18.4,
            text="Подождите, по пшенице ошибся — цена 15 400 рублей за тонну, а не 15 000. Остальное всё верно.",
        ),
        TranscriptTurn(
            role="agent", timestamp_sec=23.1,
            text=("Записал: пшеница 3 класс по 15 400 за тонну, ячмень и подсолнечник без изменений. "
                  "Всё просчитаем и перезвоним вам. Спасибо!"),
        ),
    ]
    return calls.get_call(call.attempt_id) or call, transcript


async def slot_conflict_409(
    campaign: CampaignConfig, calls: CallsService, tools: ToolsService,
) -> tuple[CallRecord, list[TranscriptTurn]]:
    supplier = "КФХ «Кубань-Зерно»"
    call = calls.create_call_session(campaign, "+79992223344", supplier, tech_status="answered")
    for slot_time in ("10:00", "14:00"):
        await _execute_tool(tools, call, "reserve_elevator_slot", {
            "supplier_name": supplier, "crop": "Пшеница 3 класс", "volume_tons": 45, "slot_time": slot_time,
        })
    refreshed = calls.get_call(call.attempt_id) or call
    booking_id = refreshed.extracted_fields.get("elevator_booking_id") or "BK-CONFIRMED"
    transcript = [
        TranscriptTurn(
            role="agent", timestamp_sec=0.5,
            text="Алло, добрый день! Это КФХ «Кубань-Зерно»? Александр, отдел закупок «ЮгАгро».",
        ),
        TranscriptTurn(
            role="user", timestamp_sec=4.8,
            text=("Здравствуйте, КФХ «Кубань-Зерно». Везу пшеницу 3 класс 45 тонн по 15 600 рублей "
                  "без НДС, доставка на элеватор. Забронируйте нам выгрузку на 10:00."),
        ),
        TranscriptTurn(
            role="agent", timestamp_sec=9.3,
            text=("Секунду, уточню информацию. Окно на 10:00 уже занято. "
                  "Свободно сегодня в 14:00, 16:30 и 18:00. Какое время подойдёт?"),
        ),
        TranscriptTurn(role="user", timestamp_sec=14.1, text="Давайте тогда на 14:00 запишемся."),
        TranscriptTurn(
            role="agent", timestamp_sec=17.6,
            text=f"Записал на 14:00, номер брони {booking_id}. Ждём машину на элеваторе, до свидания!",
        ),
    ]
    return refreshed, transcript


def refusal_do_not_call(campaign: CampaignConfig, calls: CallsService) -> tuple[CallRecord, list[TranscriptTurn]]:
    call = calls.create_call_session(campaign, "+79993334455", "ООО «АвтоМастер»", tech_status="answered")
    return call, [
        TranscriptTurn(
            role="agent", timestamp_sec=0.5,
            text="Алло, добрый день! Это ООО «АвтоМастер»? Александр, отдел закупок «ЮгАгро».",
        ),
        TranscriptTurn(
            role="user", timestamp_sec=4.1,
            text="У нас автосервис, мы зерном не занимаемся! Удалите этот номер из базы и больше сюда не звоните.",
        ),
        TranscriptTurn(
            role="agent", timestamp_sec=8.5,
            text="Понял вас. Больше беспокоить не будем. До свидания!",
        ),
    ]


def callback_evening(campaign: CampaignConfig, calls: CallsService) -> tuple[CallRecord, list[TranscriptTurn]]:
    call = calls.create_call_session(campaign, "+79994445566", "ООО «Нива»", tech_status="answered")
    return call, [
        TranscriptTurn(
            role="agent", timestamp_sec=0.5,
            text="Алло, добрый день! Это ООО «Нива»? Александр, отдел закупок «ЮгАгро».",
        ),
        TranscriptTurn(
            role="user", timestamp_sec=4.6,
            text=("Здравствуйте, ООО «Нива». Я сейчас в поле на комбайне, неудобно говорить — "
                  "перезвоните сегодня вечером в 18:30."),
        ),
        TranscriptTurn(
            role="agent", timestamp_sec=8.2,
            text="Хорошо, сегодня вечером в 18:30 наберу. До свидания!",
        ),
    ]
