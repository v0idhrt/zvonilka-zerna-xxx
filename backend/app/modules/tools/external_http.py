from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx

from app.kernel.http import HttpClientFactory
from app.kernel.idempotency import IdempotencyStore
from app.modules.calls.public import CallRecord, ProvenanceEntry
from app.modules.campaigns.public import ExternalActionConfig
from app.modules.tools.contracts import ToolExecuteRequest, ToolExecuteResponse
from app.modules.tools.domain.offer_upsert import compute_idempotency_key


def _latency_ms(started_at: float) -> int:
    return max(1, int((time.perf_counter() - started_at) * 1000))


def _make_response(
    tool_name: str, tc_id: str, *, ok: bool, status: int, latency: int, result: Any,
    agent_text: str, conflict: bool = False, idem_key: str | None = None,
    deduplicated: bool = False,
) -> ToolExecuteResponse:
    return ToolExecuteResponse(
        tool_call_id=tc_id, tool_name=tool_name, ok=ok, http_status=status,
        conflict=conflict, idempotency_key=idem_key, deduplicated=deduplicated,
        latency_ms=latency, result=result, agent_text=agent_text,
    )


def _compute_external_idem_key(action: ExternalActionConfig, req: ToolExecuteRequest) -> str | None:
    use_idem = bool(action.use_idempotency_key or action.kind == "write" or req.idempotency_key)
    if not use_idem:
        return None
    return compute_idempotency_key(req.attempt_id, action.name, req.parameters, req.idempotency_key)


def _cached_response(
    cached: dict[str, Any], action_name: str, tc_id: str, idem_key: str, started_at: float,
) -> ToolExecuteResponse:
    return _make_response(
        action_name, tc_id, ok=bool(cached["ok"]), status=int(cached["http_status"]),
        latency=_latency_ms(started_at), result=cached["result"],
        agent_text=str(cached["agent_text"]), conflict=bool(cached.get("conflict", False)),
        idem_key=idem_key, deduplicated=True,
    )


def _timeout_response(
    action: ExternalActionConfig, tc_id: str, idem_key: str | None,
    started_at: float, timeout_sec: float,
) -> ToolExecuteResponse:
    result = {
        "error": f"Внешний API {action.name} превысил лимит ожидания ({timeout_sec:.1f} с)",
        "timeout": True, "timeout_ms": int(timeout_sec * 1000),
    }
    return _make_response(
        action.name, tc_id, ok=False, status=504, latency=_latency_ms(started_at),
        result=result, idem_key=idem_key,
        agent_text=(
            f"TIMEOUT (504): Сервис {action.name} не ответил за {timeout_sec:.1f} с. "
            "Не выдумывайте данные и предложите уточнить вопрос через менеджера."
        ),
    )


def _network_error_response(
    action: ExternalActionConfig, tc_id: str, idem_key: str | None,
    started_at: float, exc: Exception,
) -> ToolExecuteResponse:
    return _make_response(
        action.name, tc_id, ok=False, status=502, latency=_latency_ms(started_at),
        result={"error": f"Ошибка сети при вызове {action.name}: {exc}"}, idem_key=idem_key,
        agent_text=f"ERROR (502): Внешний сервис {action.name} временно недоступен.",
    )


def _build_http_request(
    action: ExternalActionConfig, parameters: dict[str, Any], headers: dict[str, str],
) -> tuple[str, Any, dict[str, Any]]:
    method = action.method.upper()
    if method in {"GET", "DELETE"}:
        params = {k: v for k, v in parameters.items() if v is not None}
        return method, httpx.URL(action.url).copy_merge_params(params), {"headers": headers}
    return method, action.url, {"json": parameters, "headers": headers}


async def _send_external_request(
    action: ExternalActionConfig, parameters: dict[str, Any], headers: dict[str, str],
    timeout_sec: float, http_factory: HttpClientFactory,
) -> httpx.Response:
    method, url, kwargs = _build_http_request(action, parameters, headers)
    async with http_factory.create_client(action.url, timeout=timeout_sec) as client:
        coro = client.request(method, url, **kwargs)
        return await asyncio.wait_for(coro, timeout=timeout_sec)


def _parse_body(http_resp: httpx.Response) -> Any:
    try:
        return http_resp.json()
    except Exception:
        return {"raw_text": http_resp.text}


def _conflict_response(
    action: ExternalActionConfig, raw_body: Any, tc_id: str, idem_key: str | None,
    started_at: float, idempotency: IdempotencyStore,
) -> ToolExecuteResponse:
    body_dict = raw_body if isinstance(raw_body, dict) else {"error": str(raw_body)}
    err_msg = str(body_dict.get("error") or "Ресурс занят (409 Conflict)")
    available_slots = body_dict.get("available_slots") or []
    enriched_result = {
        **body_dict,
        "instruction_for_agent": (
            "Предложи собеседнику один из свободных слотов и повтори вызов после согласия. "
            "НЕ подтверждай бронь без booking_id."
        ),
    }
    slots_txt = ", ".join(str(s) for s in available_slots)
    agent_text = (
        f"CONFLICT (409): {err_msg}. "
        + (f"Свободные окна: {slots_txt}. " if slots_txt else "")
        + "Согласуйте замену с собеседником."
    )
    resp = _make_response(
        action.name, tc_id, ok=False, status=409, latency=_latency_ms(started_at),
        result=enriched_result, agent_text=agent_text, conflict=True, idem_key=idem_key,
    )
    if idem_key:
        idempotency.set_tool(idem_key, {
            "ok": False, "http_status": 409, "conflict": True,
            "result": enriched_result, "agent_text": agent_text,
        })
    return resp


def _apply_booking_provenance(call: CallRecord, tc_id: str, booking_id: str) -> None:
    if "elevator_booking_id" in call.extracted_fields:
        call.extracted_fields["elevator_booking_id"] = booking_id
        call.provenance["extracted_fields.elevator_booking_id"] = ProvenanceEntry(
            source_type="tool_call", quote=None, timestamp_sec=None, tool_call_id=tc_id,
        )


def _status_response(
    action: ExternalActionConfig, raw_body: Any, status_code: int, call: CallRecord | None,
    req: ToolExecuteRequest, tc_id: str, idem_key: str | None, started_at: float,
    idempotency: IdempotencyStore,
) -> ToolExecuteResponse:
    ok = 200 <= status_code < 300
    if ok and isinstance(raw_body, dict):
        if "booking_id" in raw_body:
            booking_id = str(raw_body["booking_id"])
            slot_val = raw_body.get("confirmed_slot") or req.parameters.get("slot_time") or ""
            agent_text = (
                f"OK ({status_code}): Бронь подтверждена! booking_id={booking_id}"
                + (f", слот {slot_val}." if slot_val else ".")
                + " Теперь можно устно подтвердить бронь собеседнику."
            )
            if call is not None:
                _apply_booking_provenance(call, tc_id, booking_id)
        else:
            agent_text = f"OK ({status_code}): " + json.dumps(raw_body, ensure_ascii=False)
    else:
        agent_text = f"HTTP {status_code}: " + json.dumps(raw_body, ensure_ascii=False)
    resp = _make_response(
        action.name, tc_id, ok=ok, status=status_code, latency=_latency_ms(started_at),
        result=raw_body, agent_text=agent_text, idem_key=idem_key,
    )
    if idem_key and ok:
        idempotency.set_tool(idem_key, {
            "ok": ok, "http_status": status_code, "conflict": False,
            "result": raw_body, "agent_text": agent_text,
        })
    return resp


async def execute_external_rest_action(
    action: ExternalActionConfig, call: CallRecord | None, req: ToolExecuteRequest,
    tc_id: str, started_at: float, *, idempotency: IdempotencyStore,
    http_factory: HttpClientFactory,
) -> ToolExecuteResponse:
    idem_key = _compute_external_idem_key(action, req)
    if idem_key:
        cached = idempotency.get_tool(idem_key)
        if cached is not None:
            return _cached_response(cached, action.name, tc_id, idem_key, started_at)
    timeout_sec = min(max(action.timeout_ms / 1000.0, 0.1), 3.0)
    headers: dict[str, str] = dict(action.headers)
    if idem_key:
        headers["Idempotency-Key"] = idem_key
    try:
        http_resp = await _send_external_request(
            action, req.parameters, headers, timeout_sec, http_factory,
        )
    except (httpx.TimeoutException, asyncio.TimeoutError):
        return _timeout_response(action, tc_id, idem_key, started_at, timeout_sec)
    except httpx.HTTPError as exc:
        return _network_error_response(action, tc_id, idem_key, started_at, exc)

    raw_body = _parse_body(http_resp)
    if http_resp.status_code == 409:
        return _conflict_response(action, raw_body, tc_id, idem_key, started_at, idempotency)
    return _status_response(
        action, raw_body, http_resp.status_code, call, req, tc_id, idem_key,
        started_at, idempotency,
    )
