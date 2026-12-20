from __future__ import annotations

import csv
import io
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.events import EventBus
from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import CallsRepository, CallsService, RefusalsRepository
from app.modules.campaigns.public import CampaignRepository, CampaignsService
from app.modules.contacts.public import ContactsRepository, ContactsService
from app.modules.export.public import REFUSAL_EXPORT_COLUMNS, ExportService, router


def _build_app(tmp_path: Path) -> tuple[FastAPI, CampaignsService, CallsService]:
    store = JsonStore(tmp_path / "rt")
    campaigns = CampaignsService(CampaignRepository(store), EventBus())
    contacts = ContactsService(ContactsRepository(store))
    calls = CallsService(
        CallsRepository(store),
        RefusalsRepository(store),
        contacts,
        SettingsManager(env_path=tmp_path / ".env", load_process_env=False),
    )
    service = ExportService(campaigns, calls)
    app = FastAPI()
    app.state.container = SimpleNamespace(export=service)
    app.include_router(router)
    return app, campaigns, calls


async def test_offers_flatten_1n_and_empty_items_across_exports(tmp_path: Path) -> None:
    app, campaigns, calls = _build_app(tmp_path)
    campaign = campaigns.list_campaigns()[0]

    multi = calls.create_call_session(
        campaign,
        phone="+79990000001",
        supplier_name="ООО Ромашка",
        attempt_id="att_multi",
        tech_status="answered",
    )
    multi.items = [
        {"item_id": "itm_1", "crop": "Пшеница 3 класс", "volume_tons": 120, "price_rub_per_ton": 15000},
        {"item_id": "itm_2", "crop": "Ячмень", "volume_tons": 80, "price_rub_per_ton": 12000},
    ]
    calls.save_call(multi)
    empty = calls.create_call_session(
        campaign,
        phone="+79990000002",
        supplier_name="КФХ Заря",
        attempt_id="att_empty",
        tech_status="dialing",
    )
    assert empty.items == []

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        summary = await client.get(
            "/api/funnel/summary", params={"campaign_id": campaign.id}
        )
        assert summary.status_code == 200
        body = summary.json()
        assert body["campaign_id"] == campaign.id
        assert body["total_calls"] == 2
        assert body["total_offers"] == 2
        assert body["total_refusals"] == 0
        assert body["stages"][0]["stage"] == "Ожидание дозвона"
        assert [stage["stage"] for stage in body["stages"][1:]] == campaign.funnel_rules.stages
        assert "item_id" in body["table_columns"]
        assert "crop" in body["table_columns"]

        rows = body["table_rows"]
        assert len(rows) == 3
        by_attempt: dict[str, list[dict[str, object]]] = {}
        for row in rows:
            by_attempt.setdefault(str(row["attempt_id"]), []).append(row)
        multi_rows = by_attempt["att_multi"]
        assert [row["item_id"] for row in multi_rows] == ["itm_1", "itm_2"]
        assert [row["crop"] for row in multi_rows] == ["Пшеница 3 класс", "Ячмень"]
        empty_rows = by_attempt["att_empty"]
        assert len(empty_rows) == 1
        assert empty_rows[0]["item_id"] is None
        assert empty_rows[0]["crop"] is None

        offers_json = await client.get(
            "/api/export/offers.json", params={"campaign_id": campaign.id}
        )
        assert offers_json.status_code == 200
        assert (
            offers_json.headers["content-disposition"]
            == 'attachment; filename="offers_1n_export.json"'
        )
        payload = offers_json.json()
        assert payload["campaign_id"] == campaign.id
        assert payload["columns"] == body["table_columns"]
        assert payload["count"] == 3
        assert payload["rows"] == rows

        offers_csv = await client.get(
            "/api/export/offers.csv", params={"campaign_id": campaign.id}
        )
        assert offers_csv.status_code == 200
        assert offers_csv.headers["content-type"] == "text/csv; charset=utf-8"
        assert (
            offers_csv.headers["content-disposition"]
            == 'attachment; filename="offers_1n_export.csv"'
        )
        raw = offers_csv.content
        assert raw.startswith(b"\xef\xbb\xbf")
        parsed = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        assert list(parsed[0].keys()) == body["table_columns"]
        assert len(parsed) == 3
        csv_by_attempt: dict[str, list[dict[str, str]]] = {}
        for row in parsed:
            csv_by_attempt.setdefault(row["attempt_id"], []).append(row)
        assert [row["item_id"] for row in csv_by_attempt["att_multi"]] == ["itm_1", "itm_2"]
        empty_csv_row = csv_by_attempt["att_empty"][0]
        assert empty_csv_row["item_id"] == ""
        assert empty_csv_row["crop"] == ""


async def test_refusal_exports_json_and_csv_with_bom_headers(tmp_path: Path) -> None:
    app, campaigns, calls = _build_app(tmp_path)
    campaign = campaigns.list_campaigns()[0]

    call = calls.create_call_session(
        campaign,
        phone="+79995556677",
        supplier_name="ООО Ромашка",
        attempt_id="att_ref",
        tech_status="rejected",
    )
    call.completed_at = "2026-01-01T00:05:00Z"
    call.recording_url = "https://example.test/rec.mp3"
    call.axes = CallAxes(
        tech_status="rejected",
        funnel_stage="Отказ",
        next_action="complete",
        refusal_status="refused_do_not_call",
    )
    call.refusal_reason = "Абонент попросил больше не звонить"
    calls.save_call(call)
    refusal = calls.upsert_refusal_from_call(call)
    assert refusal is not None

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        refusals_json = await client.get(
            "/api/export/refusals.json", params={"campaign_id": campaign.id}
        )
        assert refusals_json.status_code == 200
        assert (
            refusals_json.headers["content-disposition"]
            == 'attachment; filename="refusals_export.json"'
        )
        payload = refusals_json.json()
        assert payload["campaign_id"] == campaign.id
        assert payload["count"] == 1
        assert payload["refusals"][0]["id"] == refusal.id
        assert payload["refusals"][0]["refusal_category"] == "Не звоните"
        assert payload["refusals"][0]["auto_dial_paused"] is True

        refusals_csv = await client.get(
            "/api/export/refusals.csv", params={"campaign_id": campaign.id}
        )
        assert refusals_csv.status_code == 200
        assert refusals_csv.headers["content-type"] == "text/csv; charset=utf-8"
        assert (
            refusals_csv.headers["content-disposition"]
            == 'attachment; filename="refusals_export.csv"'
        )
        raw = refusals_csv.content
        assert raw.startswith(b"\xef\xbb\xbf")
        parsed = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
        assert list(parsed[0].keys()) == REFUSAL_EXPORT_COLUMNS
        assert len(parsed) == 1
        assert parsed[0]["id"] == refusal.id
        assert parsed[0]["refusal_status"] == "refused_do_not_call"
        assert parsed[0]["manager_note"] == ""

        summary = await client.get(
            "/api/funnel/summary", params={"campaign_id": campaign.id}
        )
        assert summary.status_code == 200
        assert summary.json()["total_refusals"] == 1
