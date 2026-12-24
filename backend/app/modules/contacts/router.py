from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.modules.contacts.contracts import CancelCallbackRequest, ContactRecord, CSVImportResponse
from app.modules.contacts.service import ContactsService

router = APIRouter(prefix="/api/contacts", tags=["contacts"])


def _get_service(request: Request) -> ContactsService:
    return request.app.state.container.contacts


@router.get("", response_model=list[ContactRecord])
async def list_contacts(
    campaign_id: str | None = Query(None),
    service: ContactsService = Depends(_get_service),
) -> list[ContactRecord]:
    return service.list_contacts(campaign_id=campaign_id)


@router.post("/import-csv", response_model=CSVImportResponse)
async def import_contacts_csv(
    request: Request,
    campaign_id: str = Query("agro-procurement-default"),
    service: ContactsService = Depends(_get_service),
) -> CSVImportResponse:
    content_type = (request.headers.get("content-type") or "").lower()
    csv_text = ""
    effective_campaign_id = campaign_id

    if "multipart/form-data" in content_type:
        form = await request.form()
        if "campaign_id" in form and str(form["campaign_id"]).strip():
            effective_campaign_id = str(form["campaign_id"]).strip()
        upload = form.get("file")
        if upload is not None and hasattr(upload, "read"):
            raw_bytes = await upload.read()  # type: ignore[misc]
            try:
                csv_text = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                csv_text = raw_bytes.decode("cp1251", errors="replace")
        elif "csv_text" in form:
            csv_text = str(form["csv_text"])
        else:
            raise HTTPException(
                status_code=400,
                detail="Передайте CSV-файл в поле 'file' или текст 'csv_text'",
            )
    else:
        try:
            data = await request.json()
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Некорректный JSON или multipart запрос: {exc}",
            ) from exc
        if not isinstance(data, dict) or "csv_text" not in data:
            raise HTTPException(status_code=400, detail="Поле 'csv_text' обязательно")
        csv_text = str(data.get("csv_text") or "")
        if data.get("campaign_id"):
            effective_campaign_id = str(data["campaign_id"])

    return service.import_csv_text(
        csv_text=csv_text,
        campaign_id=effective_campaign_id,
    )


@router.post("/cancel-callback", include_in_schema=False)
async def cancel_contact_callback(
    payload: CancelCallbackRequest,
    service: ContactsService = Depends(_get_service),
) -> dict[str, Any]:
    updated = service.cancel_callback(payload.phone, payload.campaign_id)
    return {
        "ok": True,
        "cancelled": updated is not None,
        "contact": updated.model_dump() if updated else None,
    }
