from __future__ import annotations

from typing import Any, Callable
from urllib.parse import quote

import httpx

from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallRecord
from app.modules.campaigns.public import CampaignConfig
from app.modules.telephony.ari_responses import (
    NOT_CONFIGURED_MESSAGE,
    connect_failure,
    is_dialable_resource,
    response_error,
)


class AsteriskClient:
    """Asterisk ARI REST client with injectable HTTP transport and dry-run fallback."""

    def __init__(
        self,
        settings_manager: SettingsManager,
        http_client_factory: Callable[..., httpx.AsyncClient] = httpx.AsyncClient,
    ) -> None:
        self._settings_manager = settings_manager
        self._http_client_factory = http_client_factory

    def is_configured(self) -> bool:
        s = self._settings_manager.settings
        return bool(
            (s.asterisk_ari_url or "").strip()
            and (s.asterisk_ari_username or "").strip()
            and (s.asterisk_ari_password or "").strip()
        )

    def _ari_url(self) -> str:
        return (self._settings_manager.settings.asterisk_ari_url or "").strip().rstrip("/")

    def _auth(self) -> tuple[str, str]:
        s = self._settings_manager.settings
        return (s.asterisk_ari_username, s.asterisk_ari_password)

    async def connect(self) -> dict[str, Any]:
        s = self._settings_manager.settings
        if not self.is_configured():
            return {
                "connected": False,
                "mode": "dry_run",
                "provider": "asterisk",
                "message": NOT_CONFIGURED_MESSAGE,
            }
        ari_url = self._ari_url()
        try:
            async with self._http_client_factory(timeout=10.0) as client:
                resp = await client.get(f"{ari_url}/asterisk/info", auth=self._auth())
        except Exception as exc:
            return connect_failure(str(exc))
        if not (200 <= resp.status_code < 300):
            return connect_failure(response_error(resp))
        try:
            data = resp.json()
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        system = data.get("system") if isinstance(data.get("system"), dict) else {}
        build = data.get("build") if isinstance(data.get("build"), dict) else {}
        config = data.get("config") if isinstance(data.get("config"), dict) else {}
        return {
            "connected": True,
            "mode": "live",
            "provider": "asterisk",
            "ari_url": ari_url,
            "stasis_app": s.asterisk_stasis_app or "zvonilka-ai",
            "sip_trunk": s.asterisk_sip_trunk,
            "asterisk_version": system.get("version") or build.get("os") or "",
            "system_name": config.get("name") or "",
            "message": f"Подключено к Asterisk ARI {ari_url}",
        }

    async def list_endpoints(self) -> dict[str, Any]:
        if not self.is_configured():
            return {
                "provider": "asterisk",
                "configured": False,
                "endpoints": [],
                "message": (
                    "ASTERISK_ARI_URL / ASTERISK_ARI_USERNAME / ASTERISK_ARI_PASSWORD "
                    "не заданы (список endpoint'ов недоступен)."
                ),
            }
        try:
            async with self._http_client_factory(timeout=10.0) as client:
                resp = await client.get(f"{self._ari_url()}/endpoints", auth=self._auth())
            if not (200 <= resp.status_code < 300):
                raise RuntimeError(response_error(resp))
            raw = resp.json()
        except Exception as exc:
            error = str(exc)
            return {
                "provider": "asterisk",
                "configured": True,
                "endpoints": [],
                "error": error,
                "message": f"Не удалось получить endpoints Asterisk ARI: {error}",
            }
        endpoints = [
            {
                "technology": str(item.get("technology") or ""),
                "resource": str(item.get("resource") or ""),
                "state": item.get("state"),
                "channel_ids": list(item.get("channel_ids") or []),
                "endpoint": (
                    f"{item.get('technology')}/{item.get('resource')}"
                    if item.get("technology") and item.get("resource")
                    else str(item.get("resource") or "")
                ),
            }
            for item in (raw if isinstance(raw, list) else [])
            if isinstance(item, dict)
        ]
        return {"provider": "asterisk", "configured": True, "endpoints": endpoints}

    async def list_caller_ids(
        self, extra_caller_ids: list[str] | None = None
    ) -> dict[str, Any]:
        s = self._settings_manager.settings
        configured = self.is_configured()
        default_cid = s.asterisk_caller_id or ""
        caller_ids: list[str] = [default_cid] if default_cid else []
        for cid in extra_caller_ids or []:
            if cid and cid not in caller_ids:
                caller_ids.append(cid)
        endpoints: list[dict[str, Any]] = []
        if configured:
            endpoints = (await self.list_endpoints()).get("endpoints") or []
            for ep in endpoints:
                resource = str(ep.get("resource") or "").strip()
                if is_dialable_resource(resource) and resource not in caller_ids:
                    caller_ids.append(resource)
        return {
            "provider": "asterisk",
            "configured": configured,
            "default_caller_id": default_cid or (caller_ids[0] if caller_ids else "+74950000000"),
            "caller_ids": caller_ids,
            "endpoints": endpoints,
        }

    def build_channel_endpoint(
        self,
        *,
        normalized_to: str,
        caller_id: str,
        endpoint_override: str | None = None,
    ) -> str:
        if endpoint_override and endpoint_override.strip():
            return endpoint_override.strip()
        s = self._settings_manager.settings
        template = (s.asterisk_endpoint_template or "").strip()
        if template:
            try:
                return template.format(
                    to=normalized_to,
                    digits=normalized_to.lstrip("+"),
                    trunk=s.asterisk_sip_trunk or "",
                    context=s.asterisk_context or "",
                    caller_id=caller_id,
                )
            except (KeyError, IndexError, ValueError):
                pass
        if (s.asterisk_sip_trunk or "").strip():
            return f"PJSIP/{normalized_to}@{s.asterisk_sip_trunk.strip()}"
        if (s.asterisk_context or "").strip():
            return f"Local/{normalized_to}@{s.asterisk_context.strip()}"
        return f"PJSIP/{normalized_to}"

    def build_originate_payload(
        self,
        *,
        call: CallRecord,
        campaign: CampaignConfig,
        ctx: dict[str, str],
        normalized_to: str,
        caller_id: str,
        endpoint_override: str | None = None,
    ) -> dict[str, Any]:
        s = self._settings_manager.settings
        base_url = (s.public_webhook_base_url or f"http://127.0.0.1:{s.backend_port}").rstrip("/")
        endpoint = self.build_channel_endpoint(
            normalized_to=normalized_to,
            caller_id=caller_id,
            endpoint_override=endpoint_override,
        )
        variables = {
            "ZVONILKA_ATTEMPT_ID": call.attempt_id,
            "ZVONILKA_CAMPAIGN_ID": campaign.id,
            "ZVONILKA_TO": normalized_to,
            "ZVONILKA_CALLER_ID": caller_id,
            "ZVONILKA_SUPPLIER_NAME": ctx["supplier_name"],
            "ZVONILKA_SUPPLIER_NAME_TTS": ctx.get("supplier_name_tts", ctx["supplier_name"]),
            "ZVONILKA_SUPPLIER_GREETING_TTS": ctx.get(
                "supplier_greeting_tts", "Удобно сейчас говорить? Я по закупке зерновых."
            ),
            "ZVONILKA_LEAD_SOURCE": ctx["lead_source"],
            "ZVONILKA_CALLBACK_CROP": ctx["callback_crop"],
            "ZVONILKA_CALLBACK_CROP_SPOKEN": ctx.get("callback_crop_spoken", ""),
            "ZVONILKA_PREVIOUS_TOUCHES_SUMMARY": ctx["previous_touches_summary"],
            "ZVONILKA_ELEVENLABS_AGENT_ID": campaign.elevenlabs_agent_id or "",
            "ZVONILKA_SILENCE_HANGUP_SECONDS": str(campaign.delivery.silence_hangup_seconds),
            "ZVONILKA_WEBHOOK_URL": f"{base_url}/api/webhooks/asterisk/call-event",
            "ZVONILKA_TOOL_PROXY_URL": f"{base_url}/api/tools/execute",
        }
        return {
            "channelId": f"ast-{call.attempt_id}",
            "endpoint": endpoint,
            "callerId": caller_id,
            "app": s.asterisk_stasis_app or "zvonilka-ai",
            "appArgs": f"{call.attempt_id},{campaign.id}",
            "timeout": 45,
            "variables": {k: str(v) for k, v in variables.items()},
        }

    async def originate_call(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.is_configured():
            return {"error": "Asterisk ARI не настроен", "mode": "dry_run"}
        try:
            async with self._http_client_factory(timeout=10.0) as client:
                resp = await client.post(
                    f"{self._ari_url()}/channels", auth=self._auth(), json=payload
                )
        except Exception as exc:
            return {"error": str(exc)}
        if not (200 <= resp.status_code < 300):
            return {"error": response_error(resp), "status_code": resp.status_code}
        if resp.status_code == 204 or not resp.content:
            return {"ok": True, "status_code": resp.status_code}
        try:
            data = resp.json()
        except Exception as exc:
            return {"error": str(exc), "status_code": resp.status_code}
        return data if isinstance(data, dict) else {"result": data}

    async def hangup_channel(self, channel_id: str, reason: str = "normal") -> dict[str, Any]:
        if not self.is_configured():
            return {"ok": True, "mode": "dry_run", "channel_id": channel_id}
        channel_path = quote(channel_id, safe="")
        try:
            async with self._http_client_factory(timeout=10.0) as client:
                resp = await client.delete(
                    f"{self._ari_url()}/channels/{channel_path}",
                    params={"reason": reason},
                    auth=self._auth(),
                )
        except Exception as exc:
            return {"ok": False, "mode": "live", "channel_id": channel_id, "error": str(exc)}
        base = {"mode": "live", "channel_id": channel_id, "reason": reason}
        if resp.status_code in (200, 204):
            return {"ok": True, **base, "status_code": resp.status_code}
        if resp.status_code == 404:
            return {"ok": True, **base, "already_gone": True, "status_code": 404}
        return {
            "ok": False,
            **base,
            "error": response_error(resp),
            "status_code": resp.status_code,
        }
