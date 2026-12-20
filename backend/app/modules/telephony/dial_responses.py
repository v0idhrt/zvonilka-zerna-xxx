from __future__ import annotations

from typing import Any


def blocked_dial_response(
    campaign_id: str,
    normalized_to: str,
    ref: Any,
    provider: str = "voximplant_ru",
) -> dict[str, Any]:
    return {
        "ok": False,
        "blocked_by_stop_list": True,
        "mode": "blocked",
        "provider": provider,
        "campaign_id": campaign_id,
        "to": normalized_to,
        "refusal_id": ref.id,
        "refusal_category": ref.refusal_category,
        "message": (
            f"Номер {normalized_to} находится в стоп-листе ({ref.refusal_category}). "
            "Автодозвон заблокирован до разбора менеджером."
        ),
    }
