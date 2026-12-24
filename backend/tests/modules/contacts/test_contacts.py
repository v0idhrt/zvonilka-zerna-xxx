from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.modules.contacts.public import (
    ContactCallOutcomeUpdate,
    ContactsRepository,
    ContactsService,
    ContactRecord,
    router,
)


def _make_app(tmp_path: Path) -> tuple[FastAPI, ContactsService]:
    store = JsonStore(tmp_path / "rt")
    service = ContactsService(ContactsRepository(store))
    app = FastAPI()
    app.state.container = SimpleNamespace(contacts=service)
    app.include_router(router)
    return app, service


def _client(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")


def _find(tmp_path: Path, phone: str) -> ContactRecord:
    repo = ContactsRepository(JsonStore(tmp_path / "rt"))
    found = repo.find_by_phone(phone, "agro-procurement-default")
    assert found is not None
    return found


async def test_json_import_semicolon_russian_headers_normalization_dedup(
    tmp_path: Path,
) -> None:
    app, _ = _make_app(tmp_path)
    csv_text = (
        "Телефон;Предприятие;Контакт;Регион;Источник;Ударение;Комментарий\n"
        "8 (999) 111-22-33;ООО Ромашка;Иван Петров;Краснодарский край;база;Рома́шка;перезвонить\n"
        "+79991112233;Дубль;Пётр;Краснодар;сайт;Дубль;дубль\n"
        "8 999 222-33-44;Агро-2;Мария;Ростов;сайт;Агро́;заявка\n"
        "12345;Невалид;;;...;;\n"
    )
    async with _client(app) as client:
        res = await client.post("/api/contacts/import-csv", json={"csv_text": csv_text})

    assert res.status_code == 200
    body = res.json()
    assert (len(body["imported"]), body["duplicates_skipped"], body["invalid_skipped"]) == (2, 1, 1)

    first = body["imported"][0]
    assert first["phone"] == "+79991112233"
    assert first["raw_phone"] == "8 (999) 111-22-33"
    assert first["supplier_name"] == "ООО Ромашка"
    assert first["supplier_name_stress"] == "Рома́шка"
    assert first["contact_name"] == "Иван Петров"
    assert first["region"] == "Краснодарский край"
    assert first["lead_source"] == "база"
    assert first["notes"] == "перезвонить"
    assert first["campaign_id"] == "agro-procurement-default"
    assert first["axes"]["tech_status"] == "queued"
    assert first["axes"]["funnel_stage"] == "Ожидание дозвона"
    assert first["axes"]["next_action"] == "complete"
    assert first["axes"]["refusal_status"] == "active"

    csv_second = (
        "phone,supplier_name\n"
        "79991112233,Повтор из базы\n"
        "+79993334455,Новый поставщик\n"
    )
    async with _client(app) as client:
        res2 = await client.post("/api/contacts/import-csv", json={"csv_text": csv_second})
        listing = await client.get(
            "/api/contacts", params={"campaign_id": "agro-procurement-default"}
        )

    assert res2.status_code == 200
    assert res2.json()["duplicates_skipped"] == 1
    assert len(res2.json()["imported"]) == 1
    assert res2.json()["imported"][0]["phone"] == "+79993334455"
    assert listing.status_code == 200
    assert len(listing.json()) == 3

    persisted = json.loads((tmp_path / "rt" / "contacts.json").read_text(encoding="utf-8"))
    phones = {"+79991112233", "+79992223344", "+79993334455"}
    assert {c["phone"] for c in persisted} == phones


async def test_multipart_upload_comma_delimiter_and_form_campaign_id(
    tmp_path: Path,
) -> None:
    app, _ = _make_app(tmp_path)
    csv_bytes = (
        "\ufeffphone,supplier_name,contact_name,supplier_name_stress\n"
        "+79994445566,Колхоз Заря,Сергей,Заря́\n"
    ).encode("utf-8")
    async with _client(app) as client:
        res = await client.post(
            "/api/contacts/import-csv",
            data={"campaign_id": "camp-2"},
            files={"file": ("contacts.csv", csv_bytes, "text/csv")},
        )

    assert res.status_code == 200
    body = res.json()
    assert len(body["imported"]) == 1
    contact = body["imported"][0]
    assert (contact["phone"], contact["supplier_name"]) == ("+79994445566", "Колхоз Заря")
    assert (contact["supplier_name_stress"], contact["contact_name"]) == ("Заря́", "Сергей")
    assert contact["campaign_id"] == "camp-2"

    persisted = json.loads((tmp_path / "rt" / "contacts.json").read_text(encoding="utf-8"))
    assert len(persisted) == 1
    assert persisted[0]["campaign_id"] == "camp-2"


def test_call_outcome_refusal_pause_and_return_to_queue_persist(tmp_path: Path) -> None:
    store = JsonStore(tmp_path / "rt")
    service = ContactsService(ContactsRepository(store))
    contact = ContactRecord(
        id="cnt_test01",
        campaign_id="agro-procurement-default",
        phone="+79995556677",
        raw_phone="8 999 555-66-77",
        created_at="2026-01-01T00:00:00Z",
    )
    service.save_contact(contact)

    update = ContactCallOutcomeUpdate(
        attempt_id="att-1",
        campaign_id="agro-procurement-default",
        phone="+79995556677",
        axes=CallAxes(
            tech_status="answered",
            funnel_stage="Запрос цены",
            next_action="retry",
            refusal_status="active",
        ),
        supplier_name="ООО Новое",
        callback_crop="Пшеница",
    )
    service.apply_call_outcome(update)

    live = service.find_by_phone("+79995556677", "agro-procurement-default")
    assert live is contact
    assert (live.touch_count, live.retry_count, live.last_attempt_id) == (1, 1, "att-1")
    assert live.axes.tech_status == "answered"
    assert (live.supplier_name, live.callback_crop) == ("ООО Новое", "Пшеница")
    assert live.next_call_at is None

    reloaded = _find(tmp_path, "+79995556677")
    assert (reloaded.touch_count, reloaded.retry_count) == (1, 1)
    assert reloaded.axes.funnel_stage == "Запрос цены"
    assert (reloaded.supplier_name, reloaded.callback_crop) == ("ООО Новое", "Пшеница")

    refusal_axes = CallAxes(
        tech_status="rejected",
        funnel_stage="Отказ",
        next_action="complete",
        refusal_status="refused_do_not_call",
    )
    service.apply_refusal_pause("+79995556677", "agro-procurement-default", refusal_axes, "att-2")
    assert live.axes.refusal_status == "refused_do_not_call"
    assert live.next_call_at is None
    assert live.last_attempt_id == "att-2"

    paused = _find(tmp_path, "+79995556677")
    assert paused.axes.refusal_status == "refused_do_not_call"
    assert (paused.axes.tech_status, paused.last_attempt_id) == ("rejected", "att-2")

    service.return_to_queue("+79995556677", "agro-procurement-default")
    assert live.axes.refusal_status == "active"
    assert live.axes.tech_status == "queued"
    assert live.axes.next_action == "retry"
    assert live.next_call_at is not None
    assert live.next_call_at.endswith("Z")

    queued = _find(tmp_path, "+79995556677")
    assert (queued.axes.refusal_status, queued.axes.tech_status) == ("active", "queued")
    assert (queued.axes.next_action, queued.next_call_at) == ("retry", live.next_call_at)


def test_apply_call_outcome_callback_schedule_and_complete_clear(tmp_path: Path) -> None:
    store = JsonStore(tmp_path / "rt")
    service = ContactsService(ContactsRepository(store))
    service.save_contact(
        ContactRecord(
            id="cnt_test02",
            phone="+79997778899",
            raw_phone="+79997778899",
            created_at="2026-01-01T00:00:00Z",
            next_call_at="2026-01-01T10:00:00Z",
        )
    )
    service.apply_call_outcome(
        ContactCallOutcomeUpdate(
            attempt_id="att-3",
            campaign_id="agro-procurement-default",
            phone="+79997778899",
            axes=CallAxes(
                tech_status="answered",
                funnel_stage="Назначен звонок",
                next_action="callback_evening",
                refusal_status="active",
            ),
            callback_scheduled_at="2026-01-02T18:00:00Z",
        )
    )
    scheduled = service.find_by_phone("+79997778899", "agro-procurement-default")
    assert scheduled is not None
    assert scheduled.next_call_at == "2026-01-02T18:00:00Z"

    service.apply_call_outcome(
        ContactCallOutcomeUpdate(
            attempt_id="att-4",
            campaign_id="agro-procurement-default",
            phone="+79997778899",
            axes=CallAxes(
                tech_status="answered",
                funnel_stage="Завершено",
                next_action="complete",
                refusal_status="active",
            ),
        )
    )
    assert scheduled.next_call_at is None
    assert scheduled.touch_count == 2
    reloaded = _find(tmp_path, "+79997778899")
    assert reloaded.next_call_at is None
    assert reloaded.last_attempt_id == "att-4"


async def test_cancel_callback_endpoint_clears_retry_and_callback(tmp_path: Path) -> None:
    app, service = _make_app(tmp_path)
    service.save_contact(
        ContactRecord(
            id="cnt-cancel",
            campaign_id="agro-procurement-anna",
            phone="+79881825194",
            raw_phone="+79881825194",
            axes=CallAxes(tech_status="no_answer", funnel_stage="Ожидание дозвона", next_action="retry"),
            next_call_at="2026-12-24T16:57:02Z",
            created_at="2026-12-24T16:00:00Z",
        )
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        res = await client.post(
            "/api/contacts/cancel-callback",
            json={"campaign_id": "agro-procurement-anna", "phone": "+79881825194"},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["cancelled"] is True
    updated = service.find_by_phone("+79881825194", "agro-procurement-anna")
    assert updated is not None
    assert updated.next_call_at is None
    assert updated.axes.next_action == "complete"
