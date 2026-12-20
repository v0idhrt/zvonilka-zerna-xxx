from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ToolExecuteRequest(BaseModel):
    attempt_id: str | None = None
    campaign_id: str = "agro-procurement-default"
    tool_name: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None


class ToolExecuteResponse(BaseModel):
    tool_call_id: str
    tool_name: str
    ok: bool
    http_status: int
    conflict: bool = False
    idempotency_key: str | None = None
    deduplicated: bool = False
    latency_ms: int
    result: Any
    agent_text: str


class HTTPToolTest(BaseModel):
    method: str = "GET"
    url: str
    mode: str = "Чтение"
    query: str = ""
    headers: dict[str, str] | str | None = None
    body: str | dict[str, Any] | None = None
    parameters: dict[str, Any] | None = None
    timeout_ms: int = 3000
    idempotency_key: str | None = None
    replacement: str | None = None
    mock_response: str | None = None
    mock_code: int | None = None
