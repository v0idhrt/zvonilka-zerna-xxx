from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from fastapi import HTTPException

from app.kernel.settings_models import DEFAULT_FALLBACK_VOICE_ID
from app.modules.voice.contracts import ELEVENLABS_API_BASE


def parse_elevenlabs_json(
    resp: httpx.Response,
    action_label: str,
    *,
    allow_empty: bool = False,
) -> dict[str, Any]:
    """Validates 2xx status, detects geo-restriction/3xx redirects, and parses JSON safely."""
    location = resp.headers.get("location", "")
    body_preview = resp.text[:400].strip()

    if "geo-restriction" in location.lower() or "geo-restriction.elevenlabs.io" in body_preview.lower():
        raise HTTPException(
            status_code=502,
            detail=(
                "ElevenLabs API отклонил запрос по геолокации IP сервера "
                f"(HTTP {resp.status_code} -> {location or 'geo-restriction.elevenlabs.io'}). "
                "Для реальных звонков ElevenLabs направьте трафик через поддерживаемый регион "
                "(системный VPN в TUN-режиме или переменная HTTPS_PROXY перед запуском ./dev.sh, "
                "плюс VPN в браузере для WebRTC)."
            ),
        )

    if resp.status_code < 200 or resp.status_code >= 300:
        loc_hint = f" -> {location}" if location else ""
        mapped_status = 400 if resp.status_code in {400, 401, 403, 422} else 502
        raise HTTPException(
            status_code=mapped_status,
            detail=f"Ошибка ElevenLabs API при {action_label} (HTTP {resp.status_code}{loc_hint}): {body_preview}",
        )

    if not resp.content or not resp.content.strip():
        if allow_empty:
            return {}
        raise HTTPException(
            status_code=502,
            detail=f"ElevenLabs API вернул пустой ответ при {action_label} (HTTP {resp.status_code}).",
        )

    try:
        parsed = resp.json()
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"ElevenLabs API вернул не-JSON ответ при {action_label} (HTTP {resp.status_code}): {body_preview[:240]}",
        ) from exc

    return parsed if isinstance(parsed, dict) else {"data": parsed}


async def get_subscription_quota(
    api_key: str,
    *,
    client: httpx.AsyncClient | None = None,
    async_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> dict[str, Any] | None:
    """Fetches ElevenLabs credit quota status (/v1/user/subscription) to catch 0-credit accounts pre-flight."""
    if not api_key.strip():
        return None
    owns_client = client is None
    http = client or async_client_factory(timeout=10.0)
    try:
        resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/user/subscription", headers={"xi-api-key": api_key})
        if resp.status_code != 200 or not resp.content:
            return None
        sub = resp.json()
        if not isinstance(sub, dict):
            return None
        used = int(sub.get("character_count") or 0)
        limit = int(sub.get("character_limit") or 0)
        can_extend = bool(sub.get("can_extend_character_limit"))
        remaining = max(0, limit - used) if limit > 0 else 0
        return {
            "tier": str(sub.get("tier") or "unknown"),
            "character_count": used,
            "character_limit": limit,
            "remaining_credits": remaining,
            "remaining_characters": remaining,
            "can_extend": can_extend,
            "exhausted": bool(limit > 0 and used >= limit and not can_extend),
        }
    except Exception:
        return None
    finally:
        if owns_client:
            await http.aclose()


async def list_voices(
    api_key: str,
    *,
    client: httpx.AsyncClient | None = None,
    async_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> list[dict[str, Any]]:
    """Lists workspace voices from ElevenLabs (/v1/voices), sorting Russian voices first."""
    if not api_key.strip():
        return []
    owns_client = client is None
    http = client or async_client_factory(timeout=15.0)
    try:
        resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/voices", headers={"xi-api-key": api_key})
        if resp.status_code != 200 or not resp.content:
            return []
        items: list[dict[str, Any]] = []
        for voice in resp.json().get("voices") or []:
            if not isinstance(voice, dict) or not voice.get("voice_id"):
                continue
            labels = voice.get("labels") if isinstance(voice.get("labels"), dict) else {}
            lang = str(labels.get("language") or "").lower()
            items.append(
                {
                    "voice_id": str(voice["voice_id"]),
                    "name": str(voice.get("name") or voice["voice_id"]),
                    "category": str(voice.get("category") or "premade"),
                    "language": lang or "multi",
                    "gender": str(labels.get("gender") or ""),
                }
            )
        items.sort(key=lambda item: (0 if item["language"] == "ru" else 1, item["name"]))
        return items
    except Exception:
        return []
    finally:
        if owns_client:
            await http.aclose()


async def _try_add_shared_voice(api_key: str, target_id: str, client: httpx.AsyncClient) -> str | None:
    headers = {"xi-api-key": api_key}
    try:
        shared_resp = await client.get(
            f"{ELEVENLABS_API_BASE}/v1/shared-voices",
            params={"search": target_id},
            headers=headers,
        )
        if shared_resp.status_code != 200 or not shared_resp.content:
            return None
        match = next(
            (sv for sv in (shared_resp.json().get("voices") or []) if isinstance(sv, dict) and str(sv.get("voice_id")) == target_id),
            None,
        )
        if not match or not match.get("public_owner_id"):
            return None
        add_resp = await client.post(
            f"{ELEVENLABS_API_BASE}/v1/voices/add/{match['public_owner_id']}/{target_id}",
            headers={**headers, "Content-Type": "application/json"},
            json={"new_name": str(match.get("name") or f"Russian Voice {target_id[:6]}")},
        )
        if 200 <= add_resp.status_code < 300 and add_resp.content:
            added_id = add_resp.json().get("voice_id")
            if added_id:
                return str(added_id)
    except Exception:
        return None
    return None


async def resolve_voice_id(api_key: str, configured_voice_id: str, client: httpx.AsyncClient) -> str:
    """Resolves a voice ID from workspace, auto-adds from shared library if needed, or falls back."""
    target_id = configured_voice_id.strip()
    if target_id:
        try:
            check_resp = await client.get(f"{ELEVENLABS_API_BASE}/v1/voices/{target_id}", headers={"xi-api-key": api_key})
            if check_resp.status_code == 200:
                return target_id
        except Exception:
            return target_id
        return (await _try_add_shared_voice(api_key, target_id, client)) or target_id

    voices = await list_voices(api_key, client=client)
    return str(voices[0]["voice_id"]) if voices else DEFAULT_FALLBACK_VOICE_ID
