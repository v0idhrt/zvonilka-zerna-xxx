from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.modules.calls.contracts import RefusalRecord, RefusalReviewRequest
from app.modules.calls.service import CallsService

router = APIRouter(prefix="/api", tags=["calls"])


def _get_service(request: Request) -> CallsService:
    return request.app.state.container.calls


@router.get("/refusals", response_model=list[RefusalRecord])
async def list_refusals(
    campaign_id: str | None = Query(None),
    service: CallsService = Depends(_get_service),
) -> list[RefusalRecord]:
    return service.list_refusals(campaign_id=campaign_id)


@router.patch("/refusals/{refusal_id}", response_model=RefusalRecord)
async def review_refusal(
    refusal_id: str,
    payload: RefusalReviewRequest,
    service: CallsService = Depends(_get_service),
) -> RefusalRecord:
    updated = service.update_refusal_review(
        refusal_id=refusal_id,
        review_status=payload.review_status,
        manager_note=payload.manager_note,
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Карточка отказа '{refusal_id}' не найдена")
    return updated
