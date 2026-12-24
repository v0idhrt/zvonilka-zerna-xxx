from __future__ import annotations

import time
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.kernel.clock import utc_now_iso
from app.kernel.http import HttpClientFactory
from app.kernel.idempotency import IdempotencyStore
from app.modules.calls.public import CallRecord, CallsService, ProvenanceEntry, ToolCallLog
from app.modules.campaigns.public import CampaignConfig, CampaignsService
from app.modules.knowledge.public import search_kb_documents
from app.modules.messaging.public import (
    CHANNEL_LABELS_RU,
    FollowupChannelType,
    MessagingService,
    SendFollowupRequest,
)
from app.modules.tools.contracts import HTTPToolTest, ToolExecuteRequest, ToolExecuteResponse
from app.modules.tools.domain.callback_schedule import apply_schedule_callback
from app.modules.tools.domain.offer_upsert import apply_upsert_offer_item, compute_idempotency_key
from app.modules.tools.external_http import execute_external_rest_action
from app.modules.tools.http_tester import test_http_tool

_CHANNEL_ALIASES = {
    "tg": "telegram", "телеграм": "telegram", "тг": "telegram",
    "wa": "whatsapp", "вотсап": "whatsapp", "вацап": "whatsapp",
    "mail": "email", "почта": "email", "мейл": "email",
}


def _next_tool_call_id(call: CallRecord | None) -> str:
    if call is not None:
        return f"tc_{len(call.tool_calls) + 1:02d}"
    return f"tc_{uuid4().hex[:6]}"


def _latency_ms(started_at: float) -> int:
    return max(1, int((time.perf_counter() - started_at) * 1000))


def _normalize_channel(raw: str) -> FollowupChannelType:
    cleaned = _CHANNEL_ALIASES.get(raw.strip().lower(), raw.strip().lower())
    return cleaned if cleaned in {"telegram", "whatsapp", "email"} else "whatsapp"  # type: ignore[return-value]


def _parse_followup_args(campaign: CampaignConfig, parameters: dict[str, Any]) -> tuple[FollowupChannelType, str, str, str]:
    dkb = campaign.dialog_kb
    channel = _normalize_channel(str(parameters.get("channel") or "whatsapp"))
    raw_recipient = str(parameters.get("recipient") or "").strip()
    default_msg = (
        f"Добрый день. Меня зовут {dkb.agent_name}, "
        f"{dkb.role.lower()} компании «{dkb.company_name}». "
        "Напишите, пожалуйста, какие культуры, объём и цена с места у вас сейчас есть на продажу."
    )
    msg_body = str(parameters.get("message") or default_msg).strip()
    subject = str(parameters.get("subject") or f"Закупка сельхозпродукции — «{dkb.company_name}»").strip()
    return channel, raw_recipient, msg_body, subject


class ToolsService:
    """Unified live tool executor with <=3s external REST budget and idempotency."""

    def __init__(
        self, campaigns: CampaignsService, calls: CallsService, messaging: MessagingService,
        idempotency: IdempotencyStore, http_factory: HttpClientFactory,
    ) -> None:
        self._campaigns = campaigns
        self._calls = calls
        self._messaging = messaging
        self._idempotency = idempotency
        self._http_factory = http_factory

    def _resolve_campaign(self, req: ToolExecuteRequest) -> CampaignConfig:
        campaign = next((c for c in self._campaigns.list_campaigns() if c.id == req.campaign_id), None)
        if campaign is None and req.attempt_id:
            call = self._calls.get_call(req.attempt_id)
            if call is not None:
                campaign = next((c for c in self._campaigns.list_campaigns() if c.id == call.campaign_id), None)
        if campaign is None:
            raise HTTPException(status_code=404, detail=f"Кампания '{req.campaign_id}' не найдена")
        return campaign

    def _record_tool_log(self, call: CallRecord | None, resp: ToolExecuteResponse, parameters: dict[str, Any]) -> None:
        if call is None:
            return
        call.tool_calls.append(ToolCallLog(**resp.model_dump(), parameters=parameters, timestamp=utc_now_iso()))
        self._calls.save_call(call)

    def _run_kb_search(self, campaign: CampaignConfig, req: ToolExecuteRequest, tc_id: str, started_at: float) -> ToolExecuteResponse:
        query = str(req.parameters.get("query") or req.parameters.get("q") or "").strip()
        matches = search_kb_documents(campaign.dialog_kb.kb_documents, query=query, top_k=4)
        if matches:
            snippets_txt = "\n".join(f"• [{m['doc_title']}] {m['snippet']}" for m in matches)
            agent_text = f"Найдено в Базе знаний по запросу «{query}»:\n{snippets_txt}"
        else:
            agent_text = (
                f"По запросу «{query}» точных совпадений в Базе знаний не найдено. "
                "Не выдумывайте цифры — предложите уточнить информацию через менеджера."
            )
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="search_knowledge_base", ok=True, http_status=200,
            latency_ms=_latency_ms(started_at), result={"query": query, "matches": matches}, agent_text=agent_text,
        )

    def _run_offer_upsert(self, campaign: CampaignConfig, call: CallRecord | None, req: ToolExecuteRequest, tc_id: str, started_at: float) -> ToolExecuteResponse:
        outcome = apply_upsert_offer_item(call, campaign, req.parameters, tc_id)
        result = {k: outcome[k] for k in ("action", "item", "total_items")}
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="upsert_offer_item", ok=True, http_status=200,
            latency_ms=_latency_ms(started_at), result=result, agent_text=str(outcome["agent_text"]),
        )

    def _run_schedule_callback(
        self, campaign: CampaignConfig, call: CallRecord | None, req: ToolExecuteRequest, tc_id: str, started_at: float,
    ) -> ToolExecuteResponse:
        try:
            outcome = apply_schedule_callback(call, campaign, req.parameters, tc_id)
        except ValueError as exc:
            agent_text = (
                f"VALIDATION_ERROR (400): {exc} "
                "Спокойно переспроси у собеседника удобные дату и время перезвона."
            )
            return ToolExecuteResponse(
                tool_call_id=tc_id, tool_name="schedule_callback", ok=False, http_status=400,
                latency_ms=_latency_ms(started_at), result={"error": str(exc)}, agent_text=agent_text,
            )
        result = {k: outcome[k] for k in ("callback_at", "callback_scheduled_at_iso", "callback_crop", "reason")}
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="schedule_callback", ok=True, http_status=200,
            latency_ms=_latency_ms(started_at), result=result, agent_text=str(outcome["agent_text"]),
        )

    def _cached_followup_response(self, cached: dict[str, Any], tc_id: str, idem_key: str, started_at: float) -> ToolExecuteResponse:
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="send_followup_message", ok=bool(cached["ok"]),
            http_status=int(cached["http_status"]), idempotency_key=idem_key, deduplicated=True,
            latency_ms=_latency_ms(started_at), result=cached["result"], agent_text=str(cached["agent_text"]),
        )

    def _followup_validation_response(self, exc: ValueError, channel: str, ch_label: str, raw_recipient: str, tc_id: str, idem_key: str, started_at: float) -> ToolExecuteResponse:
        agent_text = (
            f"VALIDATION_ERROR (400): {exc}. Спокойно переспроси у собеседника "
            f"точный номер или адрес для отправки в {ch_label}."
        )
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="send_followup_message", ok=False, http_status=400,
            idempotency_key=idem_key, latency_ms=_latency_ms(started_at),
            result={"error": str(exc), "channel": channel, "raw_recipient": raw_recipient},
            agent_text=agent_text,
        )

    def _apply_followup_fields(self, call: CallRecord | None, channel: str, recipient: str, tc_id: str) -> None:
        if call is None:
            return
        for fname, fval in (("preferred_channel", channel), ("followup_contact", recipient)):
            if fname in call.extracted_fields:
                call.extracted_fields[fname] = fval
                call.provenance[f"extracted_fields.{fname}"] = ProvenanceEntry(
                    source_type="tool_call", timestamp_sec=None, tool_call_id=tc_id,
                )
        self._calls.save_call(call)

    def _followup_agent_text(self, status: str, ch_label: str, normalized: str, error: str | None) -> str:
        if status == "sent":
            return (
                f"OK (200): Сообщение отправлено в {ch_label} на контакт {normalized}. "
                "Можешь спокойно подтвердить собеседнику отправку."
            )
        if status == "queued_no_credentials":
            return (
                f"QUEUED (200): Контакт {normalized} сохранён, сообщение поставлено в очередь отправки в {ch_label} "
                "(аккаунт канала ожидает подключения в админке). Скажи собеседнику: "
                f"«Контакт записали, направим сообщение в {ch_label}.» — не утверждай, что оно уже пришло."
            )
        return (
            f"DELIVERY_ERROR (502): Не удалось отправить сообщение в {ch_label} ({error}). "
            "Скажи, что контакт записали и передадим менеджеру для отправки вручную."
        )

    async def _run_send_followup(self, campaign: CampaignConfig, call: CallRecord | None, req: ToolExecuteRequest, tc_id: str, started_at: float) -> ToolExecuteResponse:
        channel, raw_recipient, msg_body, subject = _parse_followup_args(campaign, req.parameters)
        idem_key = compute_idempotency_key(
            req.attempt_id, "send_followup_message",
            {"channel": channel, "recipient": raw_recipient, "message": msg_body}, req.idempotency_key,
        )
        cached = self._idempotency.get_tool(idem_key)
        if cached is not None:
            return self._cached_followup_response(cached, tc_id, idem_key, started_at)
        ch_label = CHANNEL_LABELS_RU.get(channel, channel)
        try:
            msg_rec = await self._messaging.send_followup(
                SendFollowupRequest(
                    campaign_id=campaign.id, attempt_id=req.attempt_id, channel=channel,
                    recipient=raw_recipient, subject=subject, message=msg_body,
                    fallback_phone=call.phone if call is not None else None,
                ),
                idempotency_key=idem_key,
            )
        except ValueError as exc:
            return self._followup_validation_response(
                exc, channel, ch_label, raw_recipient, tc_id, idem_key, started_at,
            )
        self._apply_followup_fields(call, channel, msg_rec.normalized_recipient, tc_id)
        ok = msg_rec.status in {"sent", "queued_no_credentials"}
        http_status = 200 if ok else 502
        agent_text = self._followup_agent_text(msg_rec.status, ch_label, msg_rec.normalized_recipient, msg_rec.error)
        res_payload = msg_rec.model_dump()
        resp = ToolExecuteResponse(
            tool_call_id=tc_id, tool_name="send_followup_message", ok=ok, http_status=http_status,
            idempotency_key=idem_key, latency_ms=_latency_ms(started_at), result=res_payload, agent_text=agent_text,
        )
        if ok:
            self._idempotency.set_tool(idem_key, {
                "ok": ok, "http_status": http_status, "conflict": False,
                "result": res_payload, "agent_text": agent_text,
            })
        return resp

    def _not_found_response(self, req: ToolExecuteRequest, campaign: CampaignConfig, tc_id: str, started_at: float) -> ToolExecuteResponse:
        return ToolExecuteResponse(
            tool_call_id=tc_id, tool_name=req.tool_name, ok=False, http_status=404,
            latency_ms=_latency_ms(started_at),
            result={"error": f"Инструмент '{req.tool_name}' не зарегистрирован в кампании '{campaign.id}'"},
            agent_text=f"ERROR (404): Инструмент {req.tool_name} не найден.",
        )

    async def _dispatch_tool(self, campaign: CampaignConfig, call: CallRecord | None, req: ToolExecuteRequest, tc_id: str, started_at: float) -> ToolExecuteResponse:
        if req.tool_name == "search_knowledge_base":
            return self._run_kb_search(campaign, req, tc_id, started_at)
        if req.tool_name == "upsert_offer_item":
            return self._run_offer_upsert(campaign, call, req, tc_id, started_at)
        if req.tool_name == "schedule_callback":
            return self._run_schedule_callback(campaign, call, req, tc_id, started_at)
        if req.tool_name == "send_followup_message":
            return await self._run_send_followup(campaign, call, req, tc_id, started_at)
        matched = next((act for act in campaign.actions if act.name == req.tool_name), None)
        if matched is None:
            return self._not_found_response(req, campaign, tc_id, started_at)
        return await execute_external_rest_action(
            matched, call, req, tc_id, started_at,
            idempotency=self._idempotency, http_factory=self._http_factory,
        )

    async def execute_tool(self, req: ToolExecuteRequest) -> ToolExecuteResponse:
        """Unified tool execution proxy for WebRTC clientTools, ElevenLabs webhooks, and Voximplant."""
        started_at = time.perf_counter()
        campaign = self._resolve_campaign(req)
        call = self._calls.get_call(req.attempt_id) if req.attempt_id else None
        tc_id = _next_tool_call_id(call)
        resp = await self._dispatch_tool(campaign, call, req, tc_id, started_at)
        self._record_tool_log(call, resp, req.parameters)
        return resp

    async def test_http(self, req: HTTPToolTest) -> dict[str, Any]:
        return await test_http_tool(req, self._http_factory)
