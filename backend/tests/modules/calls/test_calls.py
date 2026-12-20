from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
from fastapi import FastAPI

from app.kernel.json_store import JsonStore
from app.kernel.outcomes import CallAxes
from app.kernel.settings import SettingsManager
from app.modules.calls.public import (
    CallsRepository,
    CallsService,
    RefusalsRepository,
    TranscriptTurn,
    router,
)
from app.modules.campaigns.public import build_agro_procurement_campaign
from app.modules.contacts.public import ContactsRepository, ContactsService, ContactRecord


def _make_service(
    tmp_path: Path,
) -> tuple[CallsService, CallsRepository, RefusalsRepository, ContactsService]:
    store = JsonStore(tmp_path / "rt")
    calls_repo = CallsRepository(store)
    refusals_repo = RefusalsRepository(store)
    contacts = ContactsService(ContactsRepository(store))
    settings = SettingsManager(env_path=tmp_path / ".env", load_process_env=False)
    service = CallsService(calls_repo, refusals_repo, contacts, settings)
    return service, calls_repo, refusals_repo, contacts


def test_create_call_session_idempotent_live_identity_and_initial_stage(
    tmp_path: Path,
) -> None:
    service, calls_repo, _, _ = _make_service(tmp_path)
    campaign = build_agro_procurement_campaign()

    call = service.create_call_session(
        campaign, phone="+79991234567", supplier_name="ООО Ромашка", attempt_id="att_fixed"
    )
    assert call.axes.tech_status == "dialing"
    assert call.axes.funnel_stage == "Ожидание дозвона"
    assert call.axes.next_action == "complete" and call.axes.refusal_status == "active"
    assert call.extracted_fields["supplier_name"] == "ООО Ромашка"
    assert set(call.extracted_fields) == {field.name for field in campaign.schema_config.fields}
    assert service.get_call("att_fixed") is call

    again = service.create_call_session(
        campaign, phone="+79990000000", supplier_name="Другое", attempt_id="att_fixed"
    )
    assert again is call and again.phone == "+79991234567"

    answered = service.create_call_session(
        campaign, phone="+79990000001", attempt_id="att_answered", tech_status="answered"
    )
    assert answered.axes.funnel_stage == campaign.funnel_rules.stages[0]
    assert answered.extracted_fields["supplier_name"] is None

    call.axes.funnel_stage = "Есть товар — узнаём цены"
    assert service.save_call(call) is call
    reloaded = CallsRepository(JsonStore(tmp_path / "rt")).get("att_fixed")
    assert reloaded is not None
    assert reloaded.axes.funnel_stage == "Есть товар — узнаём цены"
    listed = service.list_calls(campaign_id=campaign.id)
    assert {item.attempt_id for item in listed} == {"att_fixed", "att_answered"}
    assert len(service.list_calls(campaign_id="other-campaign")) == 0


def test_build_contact_call_context_first_call_callback_and_fresh_isolation(
    tmp_path: Path,
) -> None:
    service, calls_repo, _, contacts = _make_service(tmp_path)
    campaign = build_agro_procurement_campaign()
    phone = "+79991112233"
    contact = ContactRecord(
        id="cnt_1",
        campaign_id=campaign.id,
        phone=phone,
        raw_phone=phone,
        supplier_name="ООО Ромашка",
        supplier_name_stress="Рома́шка",
        lead_source="база",
        callback_crop="Пшеница 3 класс",
        axes=CallAxes(
            tech_status="answered",
            funnel_stage="Перезвонить вечером",
            next_action="callback_evening",
        ),
        created_at="2026-01-01T00:00:00Z",
    )
    contacts.save_contact(contact)

    first = service.build_contact_call_context(phone, campaign.id)
    assert first["caller_phone"] == phone
    assert first["supplier_name"] == "ООО Ромашка"
    assert "Рома́шка" in first["supplier_name_tts"]
    assert first["supplier_greeting_tts"] == "Это компания «Рома́шка»?"
    assert first["lead_source"] == "база"
    assert first["callback_crop"] == "Пшеница 3 класс"
    assert first["callback_crop_spoken"] == "пшенице третьего класса"
    assert first["previous_touches_summary"] == "первый звонок"

    call = service.create_call_session(campaign, phone=phone, attempt_id="att_cb")
    call.completed_at = "2026-01-02T18:05:00Z"
    call.axes = CallAxes(
        tech_status="answered",
        funnel_stage="Перезвонить вечером",
        next_action="callback_evening",
        refusal_status="active",
    )
    call.callback_scheduled_at = "2026-01-03T18:00:00Z"
    call.extracted_fields["callback_crop"] = "Пшеница 3 класс"
    call.extracted_fields["supplier_name"] = "ООО Ромашка"
    call.items = [{"crop": "Пшеница 3 класс"}]
    calls_repo.save(call)

    again = service.build_contact_call_context(phone, campaign.id)
    assert again["previous_touches_summary"] == (
        "касаний ранее: 1; последний этап: Перезвонить вечером; "
        "просили перезвонить: 2026-01-03T18:00:00Z; обсуждали: Пшеница 3 класс"
    )
    assert again["callback_crop"] == "Пшеница 3 класс"

    override = service.build_contact_call_context(
        phone, campaign.id, fallback_supplier="Колхоз Заря", fallback_lead_source="сайт"
    )
    assert override["supplier_name"] == "Колхоз Заря"
    assert override["lead_source"] == "сайт"
    assert "Рома́шка" not in override["supplier_name_tts"]

    fresh = service.build_contact_call_context(
        phone, campaign.id, fallback_supplier="ИП Шилов", fresh_call=True
    )
    assert fresh["supplier_name"] == "ИП Шилов"
    assert fresh["lead_source"] == "неизвестен"
    assert fresh["callback_crop"] == "" and fresh["callback_crop_spoken"] == ""
    assert fresh["previous_touches_summary"] == "первый звонок"
    assert service.list_calls_for_phone(phone, campaign.id) == [call]


async def test_upsert_refusal_dedup_pause_and_patch_return_to_queue(
    tmp_path: Path,
) -> None:
    service, calls_repo, refusals_repo, contacts = _make_service(tmp_path)
    campaign = build_agro_procurement_campaign()
    phone = "+79995556677"
    contact = ContactRecord(
        id="cnt_ref",
        campaign_id=campaign.id,
        phone=phone,
        raw_phone=phone,
        supplier_name="ООО Ромашка",
        created_at="2026-01-01T00:00:00Z",
    )
    contacts.save_contact(contact)

    call1 = service.create_call_session(campaign, phone=phone, attempt_id="att_ref1")
    call1.completed_at = "2026-01-01T00:05:00Z"
    call1.recording_url = "https://example.test/rec.mp3"
    call1.axes = CallAxes(
        tech_status="rejected",
        funnel_stage="Отказ",
        next_action="complete",
        refusal_status="refused_do_not_call",
    )
    call1.transcript = [
        TranscriptTurn(role="assistant", text="Хватит звонить!", timestamp_sec="2.5")
    ]
    calls_repo.save(call1)
    assert (call1.transcript[0].role, call1.transcript[0].timestamp_sec) == ("agent", 2.5)

    refusal = service.upsert_refusal_from_call(call1)
    assert refusal is not None
    assert refusal.id == "ref_att_ref1"
    assert refusal.refusal_category == "Не звоните"
    assert refusal.refusal_reason == "Абонент попросил больше не звонить"
    assert refusal.auto_dial_paused is True and refusal.review_status == "pending"
    assert service.is_phone_in_stop_list(phone, campaign.id) is refusal
    assert contact.axes.refusal_status == "refused_do_not_call"
    assert contact.last_attempt_id == "att_ref1" and contact.next_call_at is None

    call2 = service.create_call_session(campaign, phone=phone, attempt_id="att_ref2")
    call2.completed_at = "2026-01-01T01:05:00Z"
    call2.axes = CallAxes(
        tech_status="rejected",
        funnel_stage="Нецелевой",
        next_action="complete",
        refusal_status="refused_non_target",
    )
    calls_repo.save(call2)
    merged = service.upsert_refusal_from_call(call2)
    assert merged is not None and merged.id == refusal.id
    assert merged.refusal_category == "Нецелевой"
    assert merged.created_at == "2026-01-01T00:05:00Z"
    assert merged.updated_at == "2026-01-01T01:05:00Z"
    assert len(service.list_refusals(campaign_id=campaign.id)) == 1
    assert len(refusals_repo.list_refusals()) == 1
    persisted = json.loads((tmp_path / "rt" / "refusals.json").read_text(encoding="utf-8"))
    assert len(persisted) == 1

    app = FastAPI()
    app.state.container = SimpleNamespace(calls=service)
    app.include_router(router)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        listing = await client.get("/api/refusals", params={"campaign_id": campaign.id})
        assert listing.status_code == 200
        assert [r["id"] for r in listing.json()] == ["ref_att_ref1"]
        patched = await client.patch(
            f"/api/refusals/{refusal.id}",
            json={"review_status": "returned_to_queue", "manager_note": "Ошибочный отказ"},
        )
        assert patched.status_code == 200
        body = patched.json()
        assert body["auto_dial_paused"] is False
        assert body["review_status"] == "returned_to_queue"
        assert body["manager_note"] == "Ошибочный отказ"
        missing = await client.patch(
            "/api/refusals/nope", json={"review_status": "confirmed_stop"}
        )
        assert missing.status_code == 404
        assert missing.json()["detail"] == "Карточка отказа 'nope' не найдена"

    assert service.is_phone_in_stop_list(phone, campaign.id) is None
    assert contact.axes.refusal_status == "active"
    assert contact.axes.tech_status == "queued" and contact.axes.next_action == "retry"
    assert contact.next_call_at is not None and contact.next_call_at.endswith("Z")
    reloaded_contact = ContactsRepository(JsonStore(tmp_path / "rt")).find_by_phone(
        phone, campaign.id
    )
    assert reloaded_contact is not None
    assert reloaded_contact.axes.tech_status == "queued"
    assert reloaded_contact.axes.next_action == "retry"
