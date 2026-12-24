from __future__ import annotations

from typing import Any

from app.modules.campaigns.contracts import CampaignConfig, SchemaField


def _schema_field_to_json_prop(field: SchemaField) -> dict[str, Any]:
    type_map = {
        "string": "string",
        "datetime": "string",
        "enum": "string",
        "number": "number",
        "boolean": "boolean",
    }
    prop: dict[str, Any] = {
        "type": type_map.get(field.type, "string"),
        "description": field.description or field.label,
    }
    if field.type == "enum" and field.enum_values:
        prop["enum"] = list(field.enum_values)
        prop["description"] = f"{field.label}. Допустимые значения: {', '.join(field.enum_values)}"
    return prop


def _format_tool_spec(
    name: str,
    description: str,
    parameters_schema: dict[str, Any],
    campaign_id: str,
    public_webhook_base_url: str,
    expects_response: bool = True,
) -> dict[str, Any]:
    clean_schema = dict(parameters_schema) if parameters_schema else {"type": "object", "properties": {}}
    if "type" not in clean_schema:
        clean_schema["type"] = "object"
    if "properties" not in clean_schema:
        clean_schema["properties"] = {}

    base = public_webhook_base_url.strip().rstrip("/")
    if base:
        return {
            "type": "webhook",
            "name": name,
            "description": description,
            "api_schema": {
                "url": f"{base}/api/webhooks/elevenlabs/tool/{name}?campaign_id={campaign_id}",
                "method": "POST",
                "request_body_schema": clean_schema,
            },
        }
    return {
        "type": "client",
        "name": name,
        "description": description,
        "expects_response": expects_response,
        "parameters": clean_schema,
    }


def _build_kb_tool(campaign: CampaignConfig, base_url: str) -> dict[str, Any]:
    kb_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "Поисковый запрос по справочникам, прайсам, ГОСТам и адресам Базы знаний",
            }
        },
        "required": ["query"],
    }
    return _format_tool_spec(
        name="search_knowledge_base",
        description=(
            "Live-поиск по загруженным справочникам и документам Базы знаний кампании "
            "(цены, условия НДС, нормы качества ГОСТ, адреса элеваторов/складов)."
        ),
        parameters_schema=kb_schema,
        campaign_id=campaign.id,
        public_webhook_base_url=base_url,
    )


def _build_upsert_item_tool(campaign: CampaignConfig, base_url: str) -> dict[str, Any] | None:
    items_table = campaign.schema_config.items_table
    if not items_table or not items_table.columns:
        return None
    props: dict[str, Any] = {
        "item_id": {
            "type": "string",
            "description": "Опциональный ID позиции (например, item_1) для точечного обновления",
        }
    }
    required_cols: list[str] = []
    for idx, col in enumerate(items_table.columns):
        props[col.name] = _schema_field_to_json_prop(col)
        # First key column is required to identify the 1:N row
        if idx == 0 and col.required:
            required_cols.append(col.name)
    upsert_schema: dict[str, Any] = {"type": "object", "properties": props}
    if required_cols:
        upsert_schema["required"] = required_cols
    return _format_tool_spec(
        name="upsert_offer_item",
        description=(
            f"Асинхронно сохранить или обновить позицию в таблице «{items_table.label}» (1:N) "
            "без паузы в диалоге. Обновляет только указанную позицию."
        ),
        parameters_schema=upsert_schema,
        campaign_id=campaign.id,
        public_webhook_base_url=base_url,
        expects_response=False,
    )


def _build_followup_tool(campaign: CampaignConfig, base_url: str) -> dict[str, Any]:
    followup_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "channel": {
                "type": "string",
                "enum": ["whatsapp", "telegram", "email"],
                "description": "Канал связи: whatsapp, telegram или email",
            },
            "recipient": {
                "type": "string",
                "description": (
                    "Контакт получателя: «на этот номер» (если собеседник просит отправить на текущий телефон звонка), "
                    "продиктованный телефон (+7...), @username в Telegram или email-адрес (например, ivanov@mail.ru)"
                ),
            },
            "message": {
                "type": "string",
                "description": "Деловой текст сообщения для поставщика без восклицательных знаков",
            },
            "subject": {
                "type": "string",
                "description": "Тема письма (только для email)",
            },
        },
        "required": ["channel", "recipient", "message"],
    }
    return _format_tool_spec(
        name="send_followup_message",
        description=(
            "Отправить (или поставить в очередь отправки) сообщение поставщику в Telegram, WhatsApp или на Email. "
            "Вызывай после уточнения канала и контакта. Если статус QUEUED — скажи, что контакт записали и направим сообщение."
        ),
        parameters_schema=followup_schema,
        campaign_id=campaign.id,
        public_webhook_base_url=base_url,
        expects_response=True,
    )


def _build_schedule_callback_tool(campaign: CampaignConfig, base_url: str) -> dict[str, Any]:
    callback_schema: dict[str, Any] = {
        "type": "object",
        "properties": {
            "callback_at": {
                "type": "string",
                "description": (
                    "Дата и время перезвона (например, «завтра в 15:00», «сегодня в 18:30», "
                    "«15 августа», «через месяц» или ISO 8601)"
                ),
            },
            "callback_crop": {
                "type": "string",
                "description": "Культура, по которой договорились перезвонить (если обсуждали)",
            },
            "reason": {
                "type": "string",
                "description": "Краткая причина переноса разговора",
            },
        },
        "required": ["callback_at"],
    }
    return _format_tool_spec(
        name="schedule_callback",
        description=(
            "Сохранить договорённость о перезвоне на конкретную дату или время, когда собеседник просит "
            "перезвонить ему (например, «завтра в 15:00», «сегодня вечером», «15 августа», «через месяц»). "
            "НЕ вызывай, если собеседник сам говорит, что перезвонит."
        ),
        parameters_schema=callback_schema,
        campaign_id=campaign.id,
        public_webhook_base_url=base_url,
        expects_response=True,
    )


def _build_external_action_tools(campaign: CampaignConfig, base_url: str) -> list[dict[str, Any]]:
    return [
        _format_tool_spec(
            name=action.name,
            description=action.description,
            parameters_schema=action.parameters_schema,
            campaign_id=campaign.id,
            public_webhook_base_url=base_url,
        )
        for action in campaign.actions
    ]


def compile_elevenlabs_tools(
    campaign: CampaignConfig,
    webhook_base_url: str | None = None,
) -> list[dict[str, Any]]:
    """Builds ElevenLabs tool definitions (client tools by default, webhook tools if PUBLIC_WEBHOOK_BASE_URL is set)."""
    base_url = webhook_base_url or ""
    tools: list[dict[str, Any]] = [_build_kb_tool(campaign, base_url)]
    upsert_tool = _build_upsert_item_tool(campaign, base_url)
    if upsert_tool is not None:
        tools.append(upsert_tool)
    tools.append(_build_followup_tool(campaign, base_url))
    tools.append(_build_schedule_callback_tool(campaign, base_url))
    tools.extend(_build_external_action_tools(campaign, base_url))
    return tools
