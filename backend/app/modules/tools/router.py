from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request

from app.modules.tools.contracts import HTTPToolTest, ToolExecuteRequest, ToolExecuteResponse
from app.modules.tools.service import ToolsService

router = APIRouter(prefix="/api", tags=["tools"])


def _get_service(request: Request) -> ToolsService:
    return request.app.state.container.tools


@router.post("/tools/execute", response_model=ToolExecuteResponse)
async def execute_tool_endpoint(
    payload: ToolExecuteRequest,
    service: ToolsService = Depends(_get_service),
) -> ToolExecuteResponse:
    return await service.execute_tool(payload)


@router.post("/webhooks/elevenlabs/tool/{tool_name}", response_model=ToolExecuteResponse)
async def elevenlabs_server_tool_webhook(
    tool_name: str,
    campaign_id: str = Query("agro-procurement-default"),
    attempt_id: str | None = Query(None),
    idempotency_key: str | None = Query(None),
    idempotency_key_header: str | None = Header(
        default=None, alias="Idempotency-Key", include_in_schema=False
    ),
    body: dict[str, Any] = Body(default_factory=dict),
    service: ToolsService = Depends(_get_service),
) -> ToolExecuteResponse:
    idempotency_key = idempotency_key or idempotency_key_header
    if (
        "parameters" in body
        and isinstance(body["parameters"], dict)
        and set(body.keys()) <= {"parameters", "attempt_id", "campaign_id", "idempotency_key"}
    ):
        params = body["parameters"]
        attempt_id = attempt_id or body.get("attempt_id")
        campaign_id = body.get("campaign_id") or campaign_id
        idempotency_key = idempotency_key or body.get("idempotency_key")
    else:
        params = dict(body)
    req = ToolExecuteRequest(
        attempt_id=attempt_id,
        campaign_id=campaign_id,
        tool_name=tool_name,
        parameters=params,
        idempotency_key=idempotency_key,
    )
    return await service.execute_tool(req)


@router.post("/tools/test-http")
async def test_http(
    payload: HTTPToolTest,
    service: ToolsService = Depends(_get_service),
) -> dict[str, Any]:
    try:
        return await service.test_http(payload)
    except ValueError:
        raise HTTPException(422, "Укажите HTTP-метод и корректный HTTP(S) URL") from None
