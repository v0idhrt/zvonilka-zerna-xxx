from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from app.modules.mock_external.public import MockExternalService, router


def _make_app() -> tuple[FastAPI, MockExternalService]:
    service = MockExternalService()
    app = FastAPI()
    app.state.container = SimpleNamespace(mock_external=service)
    app.include_router(router)
    return app, service


@pytest.fixture()
def service() -> MockExternalService:
    return MockExternalService()


async def test_quotations_known_crop_returns_price_and_basis() -> None:
    app, _ = _make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        res = await client.get("/mock-external/quotations", params={"crop": "Пшеница"})

    assert res.status_code == 200
    body = res.json()
    assert body["requested_crop"] == "Пшеница"
    assert body["class_clarification_required"] is True
    assert body["max_price_with_vat_cpt_rub"] == 15800
    assert body["intake_quota_tons"] == 2400
    assert body["gost"].startswith("ГОСТ 9353-2016")
    assert body["updated_at"].endswith("Z")


async def test_quotations_unknown_crop_returns_fallback() -> None:
    app, _ = _make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        res = await client.get("/mock-external/quotations", params={"crop": "Гречиха"})

    assert res.status_code == 200
    body = res.json()
    assert body["requested_crop"] == "Гречиха"
    assert body["crop"] == "Гречиха"
    assert body["max_price_with_vat_cpt_rub"] == 15000
    assert body["elevator"] == "Элеватор «Южный Колос» (ст. Павловская)"


async def test_reserve_prebooked_slot_returns_409() -> None:
    app, _ = _make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        res = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Пшеница 3 класс", "slot_time": "10:00"},
        )

    assert res.status_code == 409
    body = res.json()
    assert body["error"] == "Слот 10:00 уже занят другим поставщиком"
    assert body["requested_slot"] == "10:00"
    assert body["available_slots"] == ["14:00", "16:30", "18:00"]


async def test_reserve_free_slot_then_duplicate_returns_409_and_reset() -> None:
    app, app_service = _make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        first = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Ячмень", "slot_time": "14:00", "volume_tons": 120.5},
        )
        assert first.status_code == 200
        first_body = first.json()
        assert first_body["booking_id"].startswith("BK-")
        assert first_body["status"] == "confirmed"
        assert first_body["confirmed_slot"] == "14:00"
        assert first_body["supplier_name"] == "Поставщик"
        assert first_body["volume_tons"] == 120.5
        assert first_body["idempotent_replay"] is False

        duplicate = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Ячмень", "slot_time": "14:00"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["requested_slot"] == "14:00"
        assert "14:00" not in duplicate.json()["available_slots"]

        app_service.reset()
        after_reset = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Ячмень", "slot_time": "14:00"},
        )
        assert after_reset.status_code == 200

        busy_again = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Ячмень", "slot_time": "10:00"},
        )
        assert busy_again.status_code == 409


async def test_reserve_simulate_conflict_and_idempotent_replay() -> None:
    app, _ = _make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        conflict = await client.post(
            "/mock-external/elevator-slots/reserve",
            json={"crop": "Кукуруза", "slot_time": "16:30", "simulate_conflict": True},
        )
        assert conflict.status_code == 409

        headers = {"Idempotency-Key": "key-1"}
        payload = {"crop": "Кукуруза", "slot_time": "18:00", "supplier_name": "Агро-1"}
        first = await client.post(
            "/mock-external/elevator-slots/reserve", json=payload, headers=headers
        )
        replay = await client.post(
            "/mock-external/elevator-slots/reserve", json=payload, headers=headers
        )

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["booking_id"] == first.json()["booking_id"]
    assert replay.json()["supplier_name"] == "Агро-1"


async def test_service_instances_do_not_share_state(service: MockExternalService) -> None:
    other = MockExternalService()
    res_a = await service.get_quotations("Подсолнечник")
    res_b = await other.get_quotations("Подсолнечник")
    assert res_a["crop"] == res_b["crop"] == "Подсолнечник масличный"
    assert "updated_at" in res_a and "updated_at" in res_b
