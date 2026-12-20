from __future__ import annotations

import hashlib
from typing import Any

import httpx

from app.modules.speech.public import (
    build_pronunciation_rules,
    rules_fingerprint,
    supports_acute_stress_marks,
)
from app.modules.voice.contracts import ELEVENLABS_API_BASE, PRONUNCIATION_DICT_NAME


class PronunciationDictionarySync:
    """Instance-scoped idempotent sync and cache for the ElevenLabs Russian stress dictionary."""

    def __init__(self) -> None:
        self._cache: dict[tuple[str, str], list[dict[str, str]]] = {}

    def reset(self) -> None:
        self._cache.clear()

    async def _sync_existing(
        self,
        existing: dict[str, Any],
        rules: list[dict[str, Any]],
        fp: str,
        desc: str,
        headers: dict[str, str],
        client: httpx.AsyncClient,
    ) -> list[dict[str, str]]:
        dict_id = str(existing["id"])
        latest_vid = str(existing.get("latest_version_id") or "")
        existing_desc = str(existing.get("description") or "")
        existing_num = int(existing.get("latest_version_rules_num") or 0)

        if f"sha256={fp}" in existing_desc and existing_num == len(rules) and latest_vid:
            return [{"pronunciation_dictionary_id": dict_id, "version_id": latest_vid}]

        set_resp = await client.post(
            f"{ELEVENLABS_API_BASE}/v1/pronunciation-dictionaries/{dict_id}/set-rules",
            headers=headers,
            json={"rules": rules},
        )
        if 200 <= set_resp.status_code < 300 and set_resp.content:
            new_vid = str(set_resp.json().get("version_id") or latest_vid)
            await client.patch(
                f"{ELEVENLABS_API_BASE}/v1/pronunciation-dictionaries/{dict_id}",
                headers=headers,
                json={"name": PRONUNCIATION_DICT_NAME, "description": desc},
            )
            if new_vid:
                return [{"pronunciation_dictionary_id": dict_id, "version_id": new_vid}]
        if latest_vid:
            return [{"pronunciation_dictionary_id": dict_id, "version_id": latest_vid}]
        return []

    async def _create_dictionary(
        self,
        rules: list[dict[str, Any]],
        desc: str,
        headers: dict[str, str],
        client: httpx.AsyncClient,
    ) -> list[dict[str, str]]:
        create_resp = await client.post(
            f"{ELEVENLABS_API_BASE}/v1/pronunciation-dictionaries/add-from-rules",
            headers=headers,
            json={
                "name": PRONUNCIATION_DICT_NAME,
                "description": desc,
                "rules": rules,
            },
        )
        if 200 <= create_resp.status_code < 300 and create_resp.content:
            created = create_resp.json()
            dict_id = str(created.get("id") or "")
            vid = str(created.get("version_id") or "")
            if dict_id and vid:
                return [{"pronunciation_dictionary_id": dict_id, "version_id": vid}]
        return []

    async def ensure_dictionary(
        self,
        api_key: str,
        client: httpx.AsyncClient,
        *,
        tts_model: str = "eleven_v4_turbo",
        use_cache: bool = True,
    ) -> list[dict[str, str]]:
        """Idempotently creates or updates the Russian stress dictionary and caches locators per key+rules."""
        if not api_key.strip():
            return []

        rules = build_pronunciation_rules(use_stress_marks=supports_acute_stress_marks(tts_model))
        if not rules:
            return []

        fp = rules_fingerprint(rules)
        cache_key = (hashlib.sha256(api_key.encode()).hexdigest(), fp)
        if use_cache and cache_key in self._cache:
            return [dict(item) for item in self._cache[cache_key]]

        desc = f"Russian voice procurement stress rules (sha256={fp})"
        headers = {"xi-api-key": api_key, "Content-Type": "application/json"}

        try:
            list_resp = await client.get(
                f"{ELEVENLABS_API_BASE}/v1/pronunciation-dictionaries",
                params={"page_size": 50},
                headers={"xi-api-key": api_key},
            )
            if list_resp.status_code != 200 or not list_resp.content:
                return []

            dicts = list_resp.json().get("pronunciation_dictionaries") or []
            existing = next(
                (
                    item
                    for item in dicts
                    if isinstance(item, dict)
                    and item.get("name") == PRONUNCIATION_DICT_NAME
                    and not item.get("archived_time_unix")
                ),
                None,
            )

            if existing and existing.get("id"):
                locators = await self._sync_existing(existing, rules, fp, desc, headers, client)
            else:
                locators = await self._create_dictionary(rules, desc, headers, client)

            if locators:
                self._cache[cache_key] = [dict(item) for item in locators]
            return locators
        except Exception:
            return []
