from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from app.modules.calls.public import CallRecord

from .contracts import CallCompleteRequest, CallSimulateRequest, WebRTCSessionRequest, WebRTCSessionResponse
from .service import PostcallService

router = APIRouter(prefix="/api", tags=["calls"])


def _get_service(request: Request) -> PostcallService:
    return request.app.state.container.postcall


PostcallDependency = Annotated[PostcallService, Depends(_get_service)]


@router.post("/webrtc/session", response_model=WebRTCSessionResponse)
@router.post("/calls/webrtc-session", response_model=WebRTCSessionResponse)
async def start_webrtc_session(payload: WebRTCSessionRequest, service: PostcallDependency) -> WebRTCSessionResponse:
    return await service.start_webrtc_session(payload)


@router.post("/calls/simulate", response_model=CallRecord)
async def simulate_call(payload: CallSimulateRequest, service: PostcallDependency) -> CallRecord:
    return await service.simulate_call(payload)


@router.get("/calls", response_model=list[CallRecord])
async def list_calls(service: PostcallDependency, campaign_id: str | None = Query(None)) -> list[CallRecord]:
    return service.list_calls(campaign_id=campaign_id)


@router.get("/calls/{attempt_id}", response_model=CallRecord)
async def get_call_detail(attempt_id: str, service: PostcallDependency) -> CallRecord:
    return service.get_call_detail(attempt_id)


@router.get("/calls/{attempt_id}/audio")
async def get_call_audio(attempt_id: str, service: PostcallDependency) -> Response:
    audio, media_type = await service.get_call_audio(attempt_id)
    return Response(content=audio, media_type=media_type)


@router.post("/calls/{attempt_id}/complete", response_model=CallRecord)
async def complete_call_endpoint(attempt_id: str, payload: CallCompleteRequest, service: PostcallDependency) -> CallRecord:
    return await service.complete_call_by_id(attempt_id, payload)
