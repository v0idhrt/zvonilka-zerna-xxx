from __future__ import annotations

from app.modules.campaigns.contracts import (
    CampaignConfig,
    DeliveryConfig,
    DialogKBConfig,
    ExternalActionConfig,
    FunnelRule,
    FunnelRulesConfig,
    ItemsTableSchema,
    KBDocument,
    SchemaConfig,
    SchemaField,
)
from app.modules.campaigns.domain.seed_kb_data import (
    AGRO_CHECK_QUOTATIONS_PARAMETERS,
    AGRO_ELEVATORS_CSV,
    AGRO_GOST_QUALITY_MD,
    AGRO_OBJECTION_HANDLERS,
    AGRO_PRICES_MD,
    AGRO_RESERVE_SLOT_PARAMETERS,
    AGRO_SCRIPT_GUIDELINES,
)


def _build_agro_dialog_kb() -> DialogKBConfig:
    return DialogKBConfig(
        agent_name="Александр",
        company_name="ЮгАгро",
        role="Менеджер отдела закупок",
        agent_gender="male",
        goal=(
            "Провести живой естественный первый звонок по закупкам «ЮгАгро»: подтвердить адресата, узнать что есть "
            "на продажу (1:N), гибко собрать локацию/адрес и параметры партии (объём, класс, качество или просто «по ГОСТу»), "
            "выяснить цену продавца с места и НДС (не называя нашу цену), "
            "пообещать расчёт и перезвон и самому завершить звонок."
        ),
        first_message="Алло, добрый день. {{supplier_greeting_tts}}",
        script_guidelines=list(AGRO_SCRIPT_GUIDELINES),
        objection_handlers=dict(AGRO_OBJECTION_HANDLERS),
        kb_documents=[
            KBDocument(id="kb-agro-prices", title="Закупочный прайс и базисы приёмки", format="markdown", content=AGRO_PRICES_MD),
            KBDocument(id="kb-agro-gost-quality", title="Нормы качества и влажности по ГОСТ", format="markdown", content=AGRO_GOST_QUALITY_MD),
            KBDocument(id="kb-agro-elevators", title="Справочник элеваторов и слотов выгрузки", format="csv", content=AGRO_ELEVATORS_CSV),
        ],
    )


def _build_agro_schema_fields() -> list[SchemaField]:
    return [
        SchemaField(name="supplier_name", label="Предприятие", type="string", required=False),
        SchemaField(name="contact_name", label="Контактное лицо", type="string", required=False),
        SchemaField(name="region_district", label="Район", type="string", required=False),
        SchemaField(name="pickup_location", label="Откуда забирать", type="string", required=False),
        SchemaField(name="callback_at", label="Дата/время перезвона", type="datetime", required=False),
        SchemaField(name="callback_crop", label="Культура перезвона", type="string", required=False),
        SchemaField(name="lead_source", label="Источник номера", type="string", required=False),
        SchemaField(name="preferred_channel", label="Канал связи", type="enum", enum_values=["whatsapp", "telegram", "email"], required=False),
        SchemaField(name="followup_contact", label="Контакт для мессенджера/почты", type="string", required=False),
        SchemaField(name="elevator_booking_id", label="ID брони слота элеватора", type="string", required=False),
    ]


def _build_agro_items_table() -> ItemsTableSchema:
    return ItemsTableSchema(
        name="offers",
        label="Товарные позиции (1:N)",
        columns=[
            SchemaField(name="crop", label="Продукция", type="string", required=True),
            SchemaField(name="grade", label="Класс", type="string", required=False),
            SchemaField(name="volume_tons", label="Объём (т)", type="number", required=True),
            SchemaField(name="protein_pct", label="Протеин (%)", type="number", required=False),
            SchemaField(name="moisture_pct", label="Влажность (%)", type="number", required=False),
            SchemaField(name="gluten_pct", label="Клейковина (%)", type="number", required=False),
            SchemaField(name="price_rub_per_ton", label="Цена, ₽/т", type="number", required=True),
            SchemaField(name="price_status", label="Статус цены", type="enum", enum_values=["Подтверждена с места", "Порог переговоров", "С доставкой", "Ждёт наш расчёт"], required=False),
            SchemaField(name="competitor_offer_rub_per_ton", label="Оффер конкурента, ₽/т", type="number", required=False),
            SchemaField(name="vat_mode", label="НДС", type="enum", enum_values=["Включён", "Без НДС"], required=False),
            SchemaField(name="quality", label="Качество", type="string", required=False),
            SchemaField(name="delivery_terms", label="Отгрузка", type="enum", enum_values=["Самовывоз", "Доставка"], required=False),
            SchemaField(name="delivery_destination", label="Пункт доставки", type="string", required=False),
        ],
    )


def _build_agro_schema() -> SchemaConfig:
    return SchemaConfig(fields=_build_agro_schema_fields(), items_table=_build_agro_items_table())


def _build_agro_funnel_rules() -> FunnelRulesConfig:
    return FunnelRulesConfig(
        stages=[
            "Нецелевой",
            "Целевой без товара",
            "Будет продавать позже",
            "Перезвонить вечером",
            "Есть товар — узнаём цены",
            "Требует проверки",
        ],
        rules=[
            FunnelRule(
                id="rule-missing-price",
                description="Если есть позиции, но по любой позиции пустая цена или объём → Требует проверки / на расчёт",
                condition="any_item_missing_required",
                target_stage="Требует проверки",
                next_action="manager_review",
            ),
        ],
    )


def _build_agro_actions() -> list[ExternalActionConfig]:
    return [
        ExternalActionConfig(
            name="check_market_quotations",
            description="Внутренний запрос ориентиров и квот элеватора (НЕ озвучивать максимальную цену в первом звонке!).",
            kind="read",
            method="GET",
            url="http://127.0.0.1:8000/mock-external/quotations",
            timeout_ms=3000,
            use_idempotency_key=False,
            parameters_schema=dict(AGRO_CHECK_QUOTATIONS_PARAMETERS),
        ),
        ExternalActionConfig(
            name="reserve_elevator_slot",
            description=(
                "Транзакционная бронь окна выгрузки на элеваторе (с idempotency_key и "
                "обработкой 409 Conflict). Устно подтверждать только после получения booking_id!"
            ),
            kind="write",
            method="POST",
            url="http://127.0.0.1:8000/mock-external/elevator-slots/reserve",
            timeout_ms=3000,
            use_idempotency_key=True,
            parameters_schema=dict(AGRO_RESERVE_SLOT_PARAMETERS),
        ),
    ]


def build_agro_procurement_campaign() -> CampaignConfig:
    """Builds the default Zero-Code campaign profile aligned 100% with the 'ЮгАгро' call script."""
    return CampaignConfig(
        id="agro-procurement-default",
        name="Менеджер по закупкам сельхозпродукции",
        elevenlabs_agent_id=None,
        last_synced_at=None,
        dialog_kb=_build_agro_dialog_kb(),
        schema_config=_build_agro_schema(),
        funnel_rules=_build_agro_funnel_rules(),
        actions=_build_agro_actions(),
        delivery=DeliveryConfig(
            provider="voximplant_ru",
            caller_id="+74950000000",
            timezone="Europe/Moscow",
            work_window_start="09:00",
            work_window_end="20:00",
            max_retries=3,
            retry_interval_minutes=30,
            silence_hangup_seconds=8,
        ),
    )
