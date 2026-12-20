from __future__ import annotations

import asyncio
import hashlib
import json
import time
from typing import Any
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

import httpx

from app.kernel.http import HttpClientFactory
from app.modules.tools.contracts import HTTPToolTest

METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}
Row = dict[str, Any]


def _parsed(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except ValueError:
        return None


def _mock_absolute(url: str) -> str:
    return "http://127.0.0.1:8000" + url if url.startswith("/mock-external/") else url


def _stable_id(prefix: str, value: str) -> str:
    return f"{prefix}-{hashlib.sha256(value.encode()).hexdigest()[:20]}"


def _headers(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        decoded = _parsed(value)
        if isinstance(decoded, dict):
            value = decoded
        else:
            value = dict(
                (name.strip(), entry.strip()) for line in value.splitlines() if ":" in line
                for name, entry in [line.split(":", 1)]
            )
    return {str(k): str(v) for k, v in (value or {}).items()}


def _query(value: str) -> dict[str, Any]:
    decoded = _parsed(value)
    if isinstance(decoded, dict):
        return decoded
    return dict(parse_qsl(value.lstrip("?"), keep_blank_values=True))


def _prepare_request(req: HTTPToolTest, method: str, parsed: Any) -> tuple[float, dict[str, Any]]:
    timeout = min(max(req.timeout_ms, 200), 4000) / 1000
    query = {**dict(parse_qsl(parsed.query, keep_blank_values=True)), **_query(req.query)}
    headers = _headers(req.headers)
    key = req.idempotency_key or (uuid4().hex if req.mode == "Запись" else "")
    parameters = req.parameters or {}
    body = _parsed(req.body)
    data = (body if body is not None else req.body) if req.body is not None else None
    if method in {"GET", "DELETE"}:
        query.update(parameters)
        data = None
    elif isinstance(data, dict) or data is None:
        data = {**parameters, **(data or {})}
    if req.replacement:
        replacement = {"slot": req.replacement, "option": req.replacement, "replacement": req.replacement}
        target = data if isinstance(data, dict) else query
        for entry in (target, query):
            for key_name in ("slot", "slot_time", "requested_slot", "option", "replacement"):
                if key_name in entry:
                    entry[key_name] = req.replacement
        target.update(replacement)
        if "simulate_conflict" in target:
            target["simulate_conflict"] = False
        if key:
            key = _stable_id("replacement", key + "\n" + req.replacement)
    if key:
        headers = {k: v for k, v in headers.items() if k.lower() != "idempotency-key"}
        headers["Idempotency-Key"] = key
    request_args: Row = {"params": query, "headers": headers}
    if data is not None:
        if isinstance(data, str):
            request_args["content"] = data
        else:
            request_args["json"] = data
    return timeout, request_args


async def _send_request(
    http_factory: HttpClientFactory, method: str, url: str, timeout: float,
    request_args: dict[str, Any],
) -> tuple[int, str]:
    try:
        async with http_factory.create_client(url, timeout=timeout) as client:
            response = await asyncio.wait_for(
                client.request(method, url, **request_args), timeout=timeout
            )
        return response.status_code, response.text
    except (httpx.TimeoutException, TimeoutError):
        return 504, "Внешний API превысил лимит ожидания"
    except (httpx.HTTPError, UnicodeError):
        return 502, "Внешний API недоступен"


def _result_payload(
    started: float, simulated: bool, status: int, response_text: str,
) -> dict[str, Any]:
    response_json = _parsed(response_text)
    fields = response_json if isinstance(response_json, dict) else {}
    operation = next(
        (fields[k] for k in ("booking_id", "operation_id", "order_id", "id", "request_id")
         if isinstance(fields.get(k), (str, int)) and fields[k] != ""), None,
    )
    options = next(
        (fields[k] for k in ("available_slots", "options", "slots", "alternatives")
         if isinstance(fields.get(k), list)), [],
    )
    return {
        "ok": 200 <= status < 300, "simulated": simulated, "status": status,
        "latency_ms": max(1, int((time.perf_counter() - started) * 1000)),
        "conflict": status == 409,
        "operation_id": str(operation) if operation is not None else None,
        "options": options, "response_text": response_text, "response_json": response_json,
    }


async def test_http_tool(req: HTTPToolTest, http_factory: HttpClientFactory) -> dict[str, Any]:
    started = time.perf_counter()
    method = req.method.upper()
    url = _mock_absolute(req.url.strip())
    parsed = urlsplit(url)
    if method not in METHODS or parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("Укажите HTTP-метод и корректный HTTP(S) URL")
    hostname = parsed.hostname.lower()
    simulated = any(
        hostname == domain or hostname.endswith("." + domain)
        for domain in ("demo.invalid", "example.invalid")
    )
    if simulated:
        status = req.mock_code or 200
        response_text = req.mock_response if req.mock_response is not None else "{}"
    else:
        timeout, request_args = _prepare_request(req, method, parsed)
        status, response_text = await _send_request(http_factory, method, url, timeout, request_args)
    return _result_payload(started, simulated, status, response_text)
