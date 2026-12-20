from __future__ import annotations

from typing import Any

import httpx

NOT_CONFIGURED_MESSAGE = (
    "ASTERISK_ARI_URL / ASTERISK_ARI_USERNAME / ASTERISK_ARI_PASSWORD не заданы "
    "(работа в dry-run режиме)."
)


def response_error(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except Exception:
        data = None
    if isinstance(data, dict):
        detail = str(data.get("message") or data.get("detail") or data)
    elif data is not None:
        detail = str(data)
    else:
        detail = resp.text[:200]
    return f"HTTP {resp.status_code}: {detail}" if detail else f"HTTP {resp.status_code}"


def connect_failure(error: str) -> dict[str, Any]:
    return {
        "connected": False,
        "mode": "live",
        "provider": "asterisk",
        "error": error,
        "message": f"Не удалось подключиться к Asterisk ARI: {error}",
    }


def is_dialable_resource(resource: str) -> bool:
    return bool(resource) and resource.lstrip("+").isdigit()
