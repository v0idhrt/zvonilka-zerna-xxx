from __future__ import annotations

import json
from typing import Any, Callable

import httpx

from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallRecord
from app.modules.campaigns.public import CampaignConfig
from app.modules.speech.public import normalize_phone_e164
from app.modules.telephony.contracts import VOXIMPLANT_API_BASE


class VoximplantClient:
    """Russian SIP/PSTN REST client for Voximplant RU with injectable HTTP transport."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        http_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self._settings_manager = settings_manager
        self._http_client_factory = http_client_factory

    async def connect(self) -> dict[str, Any]:
        s = self._settings_manager.settings
        if not (s.voximplant_account_id and s.voximplant_api_key):
            return {
                "connected": False,
                "mode": "dry_run",
                "provider": "voximplant_ru",
                "message": "VOXIMPLANT_ACCOUNT_ID / VOXIMPLANT_API_KEY не заданы (работа в dry-run режиме).",
            }
        async with self._http_client_factory(timeout=10.0) as client:
            resp = await client.post(
                f"{VOXIMPLANT_API_BASE}/GetAccountInfo/",
                data={
                    "account_id": s.voximplant_account_id,
                    "api_key": s.voximplant_api_key,
                },
            )
            resp.raise_for_status()
            data = resp.json()
        if "error" in data:
            return {
                "connected": False,
                "mode": "live",
                "provider": "voximplant_ru",
                "error": data["error"],
            }
        return {
            "connected": True,
            "mode": "live",
            "provider": "voximplant_ru",
            "account_id": s.voximplant_account_id,
        }

    async def list_caller_ids(
        self,
        extra_caller_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        s = self._settings_manager.settings
        default_cid = s.voximplant_caller_id or "+74950000000"
        caller_ids: list[str] = [default_cid]
        for cid in extra_caller_ids or []:
            if cid and cid not in caller_ids:
                caller_ids.append(cid)

        configured = bool(s.voximplant_account_id and s.voximplant_api_key)
        if configured:
            try:
                async with self._http_client_factory(timeout=10.0) as client:
                    resp = await client.post(
                        f"{VOXIMPLANT_API_BASE}/GetPhoneNumbers/",
                        data={
                            "account_id": s.voximplant_account_id,
                            "api_key": s.voximplant_api_key,
                            "count": 50,
                        },
                    )
                    if resp.status_code == 200:
                        for item in resp.json().get("result") or []:
                            num = item.get("phone_number")
                            if num:
                                e164 = (
                                    normalize_phone_e164(str(num))
                                    or f"+{str(num).lstrip('+')}"
                                )
                                if e164 not in caller_ids:
                                    caller_ids.append(e164)
            except Exception:
                # Listing caller IDs must stay available even when the PBX API is unreachable.
                pass

        return {
            "provider": "voximplant_ru",
            "configured": configured,
            "default_caller_id": default_cid,
            "caller_ids": caller_ids,
        }

    def _build_voximplant_custom_data(
        self,
        *,
        call: CallRecord,
        campaign: CampaignConfig,
        ctx: dict[str, str],
        normalized_to: str,
        caller_id: str,
    ) -> dict[str, Any]:
        s = self._settings_manager.settings
        base_url = (
            s.public_webhook_base_url or f"http://127.0.0.1:{s.backend_port}"
        ).rstrip("/")
        return {
            "attempt_id": call.attempt_id,
            "campaign_id": campaign.id,
            "to": normalized_to,
            "caller_id": caller_id,
            "supplier_name": ctx["supplier_name"],
            "supplier_name_tts": ctx.get("supplier_name_tts", ctx["supplier_name"]),
            "supplier_greeting_tts": ctx.get(
                "supplier_greeting_tts",
                "Удобно сейчас говорить? Я по закупке зерновых.",
            ),
            "lead_source": ctx["lead_source"],
            "callback_crop": ctx["callback_crop"],
            "callback_crop_spoken": ctx.get("callback_crop_spoken", ""),
            "previous_touches_summary": ctx["previous_touches_summary"],
            "elevenlabs_agent_id": campaign.elevenlabs_agent_id,
            "silence_hangup_seconds": campaign.delivery.silence_hangup_seconds,
            "webhook_url": f"{base_url}/api/webhooks/voximplant/call-event",
            "tool_proxy_url": f"{base_url}/api/tools/execute",
        }

    async def execute_start_scenarios(self, custom_data: dict[str, Any]) -> dict[str, Any]:
        s = self._settings_manager.settings
        async with self._http_client_factory(timeout=10.0) as client:
            resp = await client.post(
                f"{VOXIMPLANT_API_BASE}/StartScenarios/",
                data={
                    "account_id": s.voximplant_account_id,
                    "api_key": s.voximplant_api_key,
                    "rule_id": s.voximplant_rule_id,
                    "script_custom_data": json.dumps(custom_data, ensure_ascii=False),
                },
            )
            resp.raise_for_status()
            return resp.json()
