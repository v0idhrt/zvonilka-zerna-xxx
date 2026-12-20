from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from app.modules.export.service import ExportService

router = APIRouter(prefix="/api", tags=["export-funnel"])


def _get_service(request: Request) -> ExportService:
    return request.app.state.container.export


@router.get("/funnel/summary")
async def get_funnel_summary(
    campaign_id: str | None = Query(None),
    service: ExportService = Depends(_get_service),
) -> dict[str, Any]:
    """Returns Kanban-grouped funnel stages + flattened 1:N offers matrix across all calls."""
    return service.funnel_summary(campaign_id=campaign_id)


@router.get("/export/offers.csv")
async def export_offers_csv(
    campaign_id: str | None = Query(None),
    service: ExportService = Depends(_get_service),
) -> Response:
    data = service.offers_csv(campaign_id=campaign_id)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="offers_1n_export.csv"'},
    )


@router.get("/export/offers.json")
async def export_offers_json(
    campaign_id: str | None = Query(None),
    service: ExportService = Depends(_get_service),
) -> JSONResponse:
    return JSONResponse(
        content=service.offers_payload(campaign_id=campaign_id),
        headers={"Content-Disposition": 'attachment; filename="offers_1n_export.json"'},
    )


@router.get("/export/refusals.csv")
async def export_refusals_csv(
    campaign_id: str | None = Query(None),
    service: ExportService = Depends(_get_service),
) -> Response:
    data = service.refusals_csv(campaign_id=campaign_id)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="refusals_export.csv"'},
    )


@router.get("/export/refusals.json")
async def export_refusals_json(
    campaign_id: str | None = Query(None),
    service: ExportService = Depends(_get_service),
) -> JSONResponse:
    return JSONResponse(
        content=service.refusals_payload(campaign_id=campaign_id),
        headers={"Content-Disposition": 'attachment; filename="refusals_export.json"'},
    )
