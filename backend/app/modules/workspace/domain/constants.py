from __future__ import annotations

import re
from typing import Any

AGRO = "agro-procurement-default"
AGRO_ANNA = "agro-procurement-anna"
AGRO_CAMPAIGN_IDS = frozenset({AGRO, AGRO_ANNA})
PROFILE = "voximplant_ru"
ASTERISK_PROFILE = "asterisk"
ASTERISK_MOBILE_PROFILE = "asterisk_mobile"
MOBILE_PROFILE = ASTERISK_MOBILE_PROFILE
ACTIVE_STATUSES = {"Активна", "Ожидает перезвонов"}
INACTIVE_STATUSES = {"На паузе", "Остановлена", "Черновик", "Завершена", "Запланирована"}
COLORS = ("#71717a", "#b45309", "#2563eb", "#0d9488", "#15803d", "#a1a1aa")
NEXT_ACTIONS = {
    "Перезвон": "schedule_date",
    "Повтор": "retry",
    "Проверка": "manager_review",
    "Завершить": "complete",
}
ALLOWED_NEXT = {*NEXT_ACTIONS.values(), "callback_evening"}
METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
DB_ROWS = (
    "companies",
    "contacts",
    "opportunities",
    "tasks",
    "campaigns",
    "calls",
    "agents",
    "notifications",
    "assistant",
    "settings",
    "telephony",
    "history",
    "insights",
    "versions",
    "consents",
)
VOICE_ROWS = (
    "lists",
    "scenarios",
    "published",
    "knowledge",
    "tools",
    "versions",
    "queue",
    "results",
    "refusals",
)
KB_FORMAT_TO_UI = {
    "markdown": "Markdown",
    "csv": "CSV",
    "json": "JSON",
    "text": "Текст",
}
UI_TYPE_TO_KB_FORMAT = {
    "csv": "csv",
    "json": "json",
    "markdown": "markdown",
}
BUILTIN_TOOL_NAMES = {
    "search_knowledge_base",
    "upsert_offer_item",
    "send_followup_message",
    "end_call",
}
SCENARIO_NODE_FIELDS = (
    "type",
    "name",
    "label",
    "goal",
    "text",
    "questions",
    "answers",
    "example",
    "ending",
    "field",
    "resource",
    "limit",
)
DEFAULT_DIALER_STATE: dict[str, Any] = {
    "enabled": False,
    "concurrency": 1,
    "last_tick_at": None,
    "total_dialed": 0,
    "last_error": None,
}

Row = dict[str, Any]


def normalize_label(value: str) -> str:
    return re.sub(r"[\W_]+", "", value.lower().replace("ё", "е"))


ALIAS_GROUPS = (
    "supplier_name|Предприятие|Компания|Поставщик",
    "contact_name|Имя|Контакт|Контактное лицо",
    "region|location|region_district|Регион|Район",
    "callback_time|callback_date|callback_at|Срок контакта|Дата/время перезвона",
    "readiness|Готовность продавать",
    "profile|Профиль",
    "crop|Культура|Продукция",
    "volume_tons|volume|Объём|Объём (т)",
    "price|price_rub_per_ton|Цена|Цена, ₽/т",
    "currency|Валюта",
    "vat|vat_mode|НДС",
    "quality|Качество",
    "delivery_terms|logistics|Отгрузка",
)
ALIASES = [frozenset(map(normalize_label, group.split("|"))) for group in ALIAS_GROUPS]
