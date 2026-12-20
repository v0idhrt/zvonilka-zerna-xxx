from __future__ import annotations

import json
from typing import Any

from httpx import AsyncClient

from app.kernel.settings_models import RuntimeSettings
from app.modules.calls.contracts import TranscriptTurn
from app.modules.campaigns.contracts import CampaignConfig


async def try_llm_postcall_extraction(
    campaign: CampaignConfig,
    transcript: list[TranscriptTurn],
    settings: RuntimeSettings,
    *,
    http_client: AsyncClient | None = None,
) -> dict[str, Any] | None:
    """Optionally extract JSON using the configured OpenAI-compatible endpoint."""
    if not settings.postcall_llm_api_key or not transcript:
        return None

    schema_desc = {
        "fields": [f.model_dump() for f in campaign.schema_config.fields],
        "items_table": campaign.schema_config.items_table.model_dump()
        if campaign.schema_config.items_table
        else None,
        "stages": campaign.funnel_rules.stages,
    }
    transcript_dump = [t.model_dump() for t in transcript]
    system_msg = (
        "Ты — Post-Call экстрактор Контура 2 голосовой платформы. "
        "Извлеки СТРОГО подтверждённые собеседником факты в JSON. "
        "Любое неупомянутое поле (например, НДС или качество) обязано быть null! "
        "Если собеседник сказал, что культуры НЕТ (например, «подсолнечника нет»), НЕ добавляй её в items! "
        "Если собеседник в ходе звонка исправил цену/объём одной позиции, обнови только её, не меняя остальные позиции. "
        "Верни JSON с ключами: extracted_fields (object), items (array of objects), "
        "funnel_stage (string), next_action (complete|retry|callback_evening|schedule_date|manager_review), "
        "refusal_status (active|refused_non_target|refused_do_not_call), refusal_reason (string|null)."
    )
    user_msg = (
        f"Схема кампании:\n{json.dumps(schema_desc, ensure_ascii=False)}\n\n"
        f"Транскрипт:\n{json.dumps(transcript_dump, ensure_ascii=False)}"
    )
    url = settings.postcall_llm_base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": settings.postcall_llm_model or "gpt-4o-mini",
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": system_msg},
            {"role": "user", "content": user_msg},
        ],
    }
    headers = {
        "Authorization": f"Bearer {settings.postcall_llm_api_key}",
        "Content-Type": "application/json",
    }
    try:
        if http_client is None:
            async with AsyncClient(timeout=12.0) as client:
                response = await client.post(url, headers=headers, json=payload)
        else:
            response = await http_client.post(url, headers=headers, json=payload)
        if response.status_code != 200:
            return None
        content = response.json()["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None
