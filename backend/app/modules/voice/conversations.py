from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from fastapi import HTTPException

from app.modules.voice.client import get_subscription_quota, parse_elevenlabs_json
from app.modules.voice.contracts import (
    ELEVENLABS_API_BASE,
    MIN_QUOTA_CREDITS_FOR_CALL,
    WebRTCCredentialsResult,
)


def _quota_preflight_error(quota: dict[str, Any] | None) -> str | None:
    if not quota:
        return None
    limit = int(quota.get("character_limit") or 0)
    remaining = int(quota.get("remaining_credits") or 0)
    can_extend = bool(quota.get("can_extend"))
    if not quota.get("exhausted") and not (limit > 0 and not can_extend and remaining <= MIN_QUOTA_CREDITS_FOR_CALL):
        return None
    used_fmt = f"{int(quota.get('character_count') or 0):,}".replace(",", " ")
    lim_fmt = f"{limit:,}".replace(",", " ")
    rem_fmt = f"{remaining:,}".replace(",", " ")
    return (
        f"Лимит кредитов ElevenLabs исчерпан: израсходовано {used_fmt} из {lim_fmt} "
        f"(осталось {rem_fmt} кредитов, тариф {quota.get('tier', 'unknown')}) — поэтому ElevenLabs сразу обрывает звонок (code 3000). "
        "Вставьте новый API-ключ ElevenLabs в верхней панели «Ключ ElevenLabs / Настройки» "
        "или включите доп. лимит в кабинете ElevenLabs."
    )


async def fetch_webrtc_credentials(
    api_key: str,
    agent_id: str | None,
    *,
    client: httpx.AsyncClient | None = None,
    async_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> WebRTCCredentialsResult:
    """Runs quota preflight and fetches ElevenLabs WebRTC token and optional signed URL."""
    if not api_key.strip():
        return WebRTCCredentialsResult(
            mode="dry_run",
            error="ELEVENLABS_API_KEY не задан. Укажите ключ ElevenLabs для live WebRTC или запустите 1-клик симуляцию сценария.",
        )
    clean_agent_id = (agent_id or "").strip()
    if not clean_agent_id:
        return WebRTCCredentialsResult(mode="error", error="Агент ещё не синхронизирован с ElevenLabs (отсутствует agent_id).")

    owns_client = client is None
    http = client or async_client_factory(timeout=15.0)
    try:
        try:
            quota_error = _quota_preflight_error(await get_subscription_quota(api_key, client=http))
            if quota_error:
                return WebRTCCredentialsResult(mode="error", error=quota_error)

            headers = {"xi-api-key": api_key}
            token_resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/convai/conversation/token", params={"agent_id": clean_agent_id}, headers=headers)
            token_data = parse_elevenlabs_json(token_resp, "получении WebRTC токена")
            conversation_token = token_data.get("token") or token_data.get("conversation_token")
            raw_conv_id = token_data.get("conversation_id")

            signed_url: str | None = None
            signed_resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/convai/conversation/get-signed-url", params={"agent_id": clean_agent_id}, headers=headers)
            if 200 <= signed_resp.status_code < 300 and signed_resp.content:
                try:
                    signed_url = signed_resp.json().get("signed_url")
                except ValueError:
                    signed_url = None

            return WebRTCCredentialsResult(
                mode="live",
                conversation_token=str(conversation_token) if conversation_token else None,
                signed_url=str(signed_url) if signed_url else None,
                conversation_id=str(raw_conv_id) if raw_conv_id else None,
            )
        except (HTTPException, httpx.HTTPError) as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            return WebRTCCredentialsResult(mode="error", error=f"Не удалось создать live-сессию ElevenLabs: {detail}")
    finally:
        if owns_client:
            await http.aclose()


def _extract_duration_secs(meta: dict[str, Any]) -> float | None:
    nested = meta.get("metadata") if isinstance(meta.get("metadata"), dict) else {}
    for container in (nested, meta):
        for key in ("call_duration_secs", "duration_secs"):
            if container.get(key) is not None:
                try:
                    return float(container[key])
                except (TypeError, ValueError):
                    continue
    return None


async def _guard_zero_duration_audio(api_key: str, conversation_id: str, http: httpx.AsyncClient) -> None:
    try:
        meta_resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/convai/conversations/{conversation_id}", headers={"xi-api-key": api_key})
    except httpx.HTTPError:
        return
    if meta_resp.status_code != 200 or not meta_resp.content:
        return
    try:
        meta = meta_resp.json()
    except ValueError:
        return
    if not isinstance(meta, dict):
        return
    duration_secs = _extract_duration_secs(meta)
    if duration_secs is not None and duration_secs <= 0:
        raise HTTPException(status_code=404, detail="Аудиозапись недоступна: длительность разговора в ElevenLabs равна 0 сек.")
    if meta.get("has_audio") is False:
        raise HTTPException(status_code=404, detail="Аудиозапись разговора в ElevenLabs отсутствует (has_audio=false)")


async def fetch_audio(
    api_key: str,
    conversation_id: str,
    *,
    client: httpx.AsyncClient | None = None,
    async_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> tuple[bytes, str]:
    """Fetches call audio recording from ElevenLabs ConvAI API with 0-second conversation guard."""
    if not api_key.strip():
        raise HTTPException(status_code=503, detail="ELEVENLABS_API_KEY не задан")
    if not conversation_id.strip():
        raise HTTPException(status_code=404, detail="У звонка отсутствует elevenlabs_conversation_id")

    owns_client = client is None
    http = client or async_client_factory(timeout=30.0)
    try:
        await _guard_zero_duration_audio(api_key, conversation_id, http)
        resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/convai/conversations/{conversation_id}/audio", headers={"xi-api-key": api_key})
        if "geo-restriction" in resp.headers.get("location", "").lower():
            parse_elevenlabs_json(resp, "получении аудио")
        if resp.status_code == 404:
            raise HTTPException(status_code=404, detail="Аудиозапись разговора в ElevenLabs ещё не готова или не найдена")
        if resp.status_code < 200 or resp.status_code >= 300:
            raise HTTPException(status_code=502, detail=f"Ошибка получения аудио из ElevenLabs (HTTP {resp.status_code})")
        if not resp.content:
            raise HTTPException(status_code=404, detail="Аудиозапись разговора в ElevenLabs пуста")
        media_type = resp.headers.get("content-type") or "audio/mpeg"
        return resp.content, media_type.split(";")[0].strip()
    finally:
        if owns_client:
            await http.aclose()


async def fetch_transcript(
    api_key: str,
    conversation_id: str,
    *,
    client: httpx.AsyncClient | None = None,
    async_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
) -> list[dict[str, Any]]:
    """Fetches post-call conversation transcript from ElevenLabs ConvAI API."""
    if not api_key.strip() or not conversation_id.strip():
        return []
    owns_client = client is None
    http = client or async_client_factory(timeout=15.0)
    try:
        resp = await http.get(f"{ELEVENLABS_API_BASE}/v1/convai/conversations/{conversation_id}", headers={"xi-api-key": api_key})
        if resp.status_code != 200 or not resp.content:
            return []
        turns: list[dict[str, Any]] = []
        for entry in resp.json().get("transcript") or []:
            if not isinstance(entry, dict):
                continue
            text = str(entry.get("message") or entry.get("text") or "").strip()
            if not text:
                continue
            ts = entry.get("time_in_call_secs")
            if ts is None:
                ts = entry.get("timestamp_sec", 0.0)
            turns.append({"role": entry.get("role", "user"), "text": text, "timestamp_sec": float(ts or 0.0)})
        return turns
    except Exception:
        return []
    finally:
        if owns_client:
            await http.aclose()
