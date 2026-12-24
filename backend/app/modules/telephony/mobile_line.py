"""One physical Bluetooth line shared between every campaign and manual call."""
from __future__ import annotations

import asyncio
import logging
import re
from time import monotonic
from typing import Any, Awaitable, Callable
from uuid import uuid4

import httpx

from app.modules.calls.public import CallsService
from app.modules.campaigns.public import CampaignConfig
from app.modules.speech.public import normalize_phone_e164
from app.modules.telephony.contracts import AsteriskCallEventRequest, AsteriskDialRequest
from app.modules.telephony.dial_responses import blocked_dial_response
from app.modules.telephony.mobile_host import MobileHost, MobileUnavailable

MOBILE = "asterisk_mobile"
PREFIX = "ast-mobile-"
HOST_ERRORS = (OSError, TimeoutError, MobileUnavailable, httpx.HTTPError, ValueError)


def deferred(reason: str, message: str) -> dict[str, Any]:
    return {"ok": False, "provider": MOBILE, "deferred": True, "reason": reason, "message": message}


class MobileLine:
    def __init__(
        self, host: MobileHost, calls: CallsService,
        event: Callable[[AsteriskCallEventRequest], Awaitable[dict[str, Any]]],
    ) -> None:
        self.host = host
        self.calls = calls
        self.event = event
        self.lock = asyncio.Lock()
        self.events = asyncio.Lock()
        self.enabled = False
        self.active: str | None = None
        self.missing_since: float | None = None
        self.worker: asyncio.Task[None] | None = None
        self.pause_queues: Callable[[], None] | None = None
        self.can_dial: Callable[[str, str], bool] | None = None
        self.state = "offline"
        self.detail = ""
        self.started_at = 0.0

    def status(self) -> dict[str, Any]:
        problem = self.host.problem()
        state = "unconfigured" if problem else "busy" if self.active else self.state
        messages = {
            "offline": "Подключите телефон по Bluetooth.",
            "connecting": "Ждём телефон. Проверьте Bluetooth и оставьте его рядом с ноутбуком.",
            "ready": "Линия свободна. Для исходящих используется SIM по умолчанию.",
            "busy": "Линия занята. Следующий звонок подождёт.",
        }
        return {
            "state": state, "enabled": self.enabled, "ready": state == "ready",
            "device": "Samsung Galaxy S21 Ultra", "message": problem or messages.get(state, self.detail),
        }

    async def _settle_initial(self) -> None:
        try:
            await self.host.ensure()
        except HOST_ERRORS:
            self.state = "error"
            self.detail = "Проверьте контейнер zvonilka-mobile, Docker и Node.js."
            return
        for attempt in range(14):
            await self._refresh()
            if self.state != "connecting":
                return
            if attempt >= 2 and not await self.host.is_bluez_connected():
                return
            await asyncio.sleep(0.25)

    async def connect(self) -> dict[str, Any]:
        async with self.lock:
            if self.host.problem():
                return self.status()
            if self.enabled:
                if self.state == "connecting":
                    await self._settle_initial()
                return self.status()
            self.enabled = True
            self.started_at = monotonic()
            self.state = "connecting"
            await self._settle_initial()
            self.worker = asyncio.create_task(self._supervise(initial_delay=True))
            return self.status()

    async def disconnect(self, *, shutdown: bool = False) -> dict[str, Any]:
        async with self.lock:
            if not shutdown and (self.active or self.state == "busy"):
                return self.status()
            if self.enabled and not shutdown and self.pause_queues:
                self.pause_queues()
            self.enabled = False
            if self.worker:
                self.worker.cancel()
                await asyncio.gather(self.worker, return_exceptions=True)
                self.worker = None
            self.state = "offline"
            try:
                await self.host.stop()
            except HOST_ERRORS:
                self.state = "error"
                self.detail = "Не удалось остановить локальную АТС. Проверьте Docker."
            return self.status()

    async def _refresh(self) -> None:
        ids = None
        try:
            self.state, ids = await self.host.probe()
        except HOST_ERRORS:
            self.state = "connecting" if monotonic() - self.started_at < 10 else "error"
            self.detail = "Нет связи с локальной АТС. Проверьте Docker, Node.js и настройки ARI."
        if self.active:
            call = self.calls.get_call(self.active)
            if call and call.completed_at:
                self.release(self.active)
            elif ids is None or PREFIX + self.active in ids:
                # A failed ARI probe isn't evidence that the remote party hung up.
                self.missing_since = None
            elif self.missing_since is None:
                self.missing_since = monotonic()

    async def _supervise(self, *, initial_delay: bool = False) -> None:
        if initial_delay and self.enabled:
            await asyncio.sleep(3 if self.state != "error" else 6)
        while self.enabled:
            try:
                async with self.lock:
                    try:
                        await self.host.ensure()
                    except HOST_ERRORS:
                        self.state = "error"
                        self.detail = "Проверьте контейнер zvonilka-mobile, Docker и Node.js."
                    await self._refresh()
                    lost = self.active if self.missing_since and monotonic() - self.missing_since > 12 else None
                if lost:
                    await self._finish_lost(lost)
            except Exception:
                logging.exception("Ошибка проверки мобильной линии")
            await asyncio.sleep(3 if self.state != "error" else 6)

    async def _finish_lost(self, attempt: str) -> None:
        call = self.calls.get_call(attempt)
        if not call or call.completed_at:
            self.release(attempt)
            return
        await self.event(AsteriskCallEventRequest(
            event_id=f"lost-{attempt}", attempt_id=attempt, campaign_id=call.campaign_id,
            event_type="failed" if call.axes.tech_status == "answered" or self.state != "ready" else "no_answer",
        ))

    def release(self, attempt: str) -> None:
        if self.active == attempt:
            self.active = None
            self.missing_since = None

    async def dial(self, req: AsteriskDialRequest, campaign: CampaignConfig) -> dict[str, Any]:
        phone = normalize_phone_e164(req.to)
        attempt = req.attempt_id or f"mob_{uuid4().hex}"
        if not phone or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,120}", attempt):
            return {"ok": False, "error": "Проверьте номер и идентификатор попытки."}
        if not campaign.elevenlabs_agent_id:
            return deferred("mobile_unavailable", "Сначала синхронизируйте голосового агента.")
        async with self.lock:
            if not self.enabled or self.host.problem():
                return deferred("mobile_offline", self.status()["message"])
            await self._refresh()
            if self.active or self.state != "ready":
                status = self.status()
                return deferred("mobile_busy" if status["state"] == "busy" else "mobile_offline", status["message"])
            if attempt.startswith("att_d_") and self.can_dial and not self.can_dial(campaign.id, phone):
                return deferred("mobile_unavailable", "Кампания приостановлена или контакт исключён.")
            if self.calls.get_call(attempt):
                return {"ok": False, "error": "Попытка с этим идентификатором уже существует."}
            ref = self.calls.is_phone_in_stop_list(phone, campaign.id)
            if ref:
                return blocked_dial_response(campaign.id, phone, ref, provider=MOBILE)
            ctx = self.calls.build_contact_call_context(
                phone=phone, campaign_id=campaign.id, fallback_supplier=req.supplier_name,
                fallback_lead_source=req.lead_source,
            )
            call = self.calls.create_call_session(
                campaign=campaign, phone=phone, supplier_name=req.supplier_name,
                attempt_id=attempt, tech_status="dialing",
            )
            payload = self.host.client.build_originate_payload(
                call=call, campaign=campaign, ctx=ctx, normalized_to=phone, caller_id="",
                endpoint_override=f"Mobile/galaxy/{phone}",
            )
            payload.update(channelId=PREFIX + attempt, formats="slin")
            payload["variables"].update(
                ZVONILKA_WEBHOOK_URL=self.host.backend + "/api/webhooks/asterisk/call-event",
                ZVONILKA_TOOL_PROXY_URL=self.host.backend + "/api/tools/execute",
            )
            self.active = attempt
            self.missing_since = None
            result = await self.host.client.originate_call(payload)
            ok = result.get("id") == PREFIX + attempt
            response = {
                "provider": MOBILE, "attempt_id": attempt, "campaign_id": campaign.id, "to": phone,
                "mode": "live", "channel_id": PREFIX + attempt, "ok": ok,
            }
            if not ok:
                # A timed-out POST may have dialled. Do not retry until ARI confirms release.
                response["error"] = "АТС не подтвердила набор. Проверяем состояние линии."
                self.missing_since = monotonic()
            return response

    async def hangup(self, attempt: str) -> dict[str, Any]:
        if not self.active or self.active != attempt:
            return {"ok": False, "error": "На телефоне нет такого активного вызова."}
        result = await self.host.client.hangup_channel(PREFIX + attempt)
        return {"ok": bool(result.get("ok")), "hung_up": bool(result.get("ok")), "attempt_id": attempt}
