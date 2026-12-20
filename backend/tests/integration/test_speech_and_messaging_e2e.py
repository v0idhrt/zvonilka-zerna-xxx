from __future__ import annotations

import httpx

from app.bootstrap.container import RuntimeContainer
from app.modules.messaging.public import SendFollowupRequest
from app.modules.speech.public import (
    ACUTE,
    build_pronunciation_rules,
    build_supplier_greeting_tts,
    normalize_spoken_email,
    normalize_spoken_recipient,
    normalize_supplier_for_speech,
    supports_acute_stress_marks,
)


async def test_russian_stress_normalization_and_supplier_greeting_tts(
    client: httpx.AsyncClient,
) -> None:
    assert normalize_supplier_for_speech("ИП Иванов") == f"ИП Ивано{ACUTE}в"
    assert normalize_supplier_for_speech("КФХ Волков") == f"КФХ Во{ACUTE}лков"
    assert normalize_supplier_for_speech("ИП Павлов") == f"ИП Па{ACUTE}влов"
    assert normalize_supplier_for_speech("ИП ИВАНОВ ИВАН ИВАНОВИЧ") == f"ИП Ивано{ACUTE}в Ива{ACUTE}н Ива{ACUTE}нович"
    assert normalize_supplier_for_speech("КФХ Ткаченко") == f"КФХ Ткаче{ACUTE}нко"
    assert normalize_supplier_for_speech("ИП Петросян") == f"ИП Петрося{ACUTE}н"
    assert normalize_supplier_for_speech("ООО «Колос»") == f"компания «Ко{ACUTE}лос»"
    assert normalize_supplier_for_speech("СПК Рассвет") == f"кооператив «Рассве{ACUTE}т»"

    assert build_supplier_greeting_tts("") == "Удобно сейчас говорить? Я по закупке зерновых."
    assert build_supplier_greeting_tts("сельхозпредприятие") == "Удобно сейчас говорить? Я по закупке зерновых."
    assert build_supplier_greeting_tts("ИП Иванов") == f"Это ИП Ивано{ACUTE}в?"

    assert normalize_supplier_for_speech("ИП Иванов", tts_model="eleven_flash_v2_5") == "ИП Иванов"
    flash_rules = build_pronunciation_rules(use_stress_marks=supports_acute_stress_marks("eleven_flash_v2_5"))
    assert all(ACUTE not in r["alias"] for r in flash_rules)
    assert any(r["string_to_replace"] == "ЮгАгро" and r["alias"] == "Юг-Агро" for r in flash_rules)

    v4_rules = build_pronunciation_rules(use_stress_marks=supports_acute_stress_marks("eleven_v4_turbo"))
    rule_sources = {r["string_to_replace"].lower() for r in v4_rules}
    for homograph in ("зерна", "стоит", "цены", "все", "мука"):
        assert homograph not in rule_sources

    csv_res = await client.post(
        "/api/contacts/import-csv",
        json={
            "campaign_id": "agro-procurement-default",
            "csv_text": "phone;supplier_name;supplier_name_stress\n+79185554433;ИП Шилов;Ши\u0301лов\n",
        },
    )
    assert csv_res.status_code == 200
    sess = (
        await client.post(
            "/api/webrtc/session",
            json={"campaign_id": "agro-procurement-default", "phone": "+79185554433", "auto_sync": False},
        )
    ).json()
    assert sess["dynamic_variables"]["supplier_name"] == "ИП Шилов"
    assert ACUTE not in sess["dynamic_variables"]["supplier_name"]
    assert sess["dynamic_variables"]["supplier_greeting_tts"] == f"Это ИП Ши{ACUTE}лов?"


async def test_omnichannel_messaging_spoken_contacts_tool_idempotency_and_retry(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    assert (
        normalize_spoken_recipient(
            "whatsapp",
            "восемь девятьсот восемнадцать сто двадцать три сорок пять шестьдесят семь",
        )[0]
        == "+79181234567"
    )
    assert normalize_spoken_recipient("whatsapp", "на этот же номер", "+79189998877")[0] == "+79189998877"
    assert normalize_spoken_recipient("telegram", "собака ivanov нижнее подчёркивание agro")[0] == "@ivanov_agro"
    assert normalize_spoken_email("агро дефис юг собака яндекс точка ру") == "agro-yug@yandex.ru"

    att_id = (
        await client.post("/api/webrtc/session", json={"phone": "+79182223344", "supplier_name": "ИП Иванов", "auto_sync": False})
    ).json()["attempt_id"]

    b1 = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": att_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "send_followup_message",
                "parameters": {
                    "channel": "whatsapp",
                    "recipient": "на этот номер",
                    "message": "Добрый день. Отдел закупок ЮгАгро. Пришлите объёмы и цены.",
                },
            },
        )
    ).json()
    assert b1["ok"] is True and b1["result"]["status"] == "queued_no_credentials"
    assert b1["result"]["normalized_recipient"] == "+79182223344"
    msg_id = b1["result"]["id"]

    t2 = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": att_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "send_followup_message",
                "parameters": {
                    "channel": "whatsapp",
                    "recipient": "на этот номер",
                    "message": "Добрый день. Отдел закупок ЮгАгро. Пришлите объёмы и цены.",
                },
            },
        )
    ).json()
    assert t2["deduplicated"] is True

    call_card = (await client.get(f"/api/calls/{att_id}")).json()
    assert call_card["extracted_fields"]["preferred_channel"] == "whatsapp"
    assert call_card["extracted_fields"]["followup_contact"] == "+79182223344"
    assert call_card["provenance"]["extracted_fields.followup_contact"]["source_type"] == "tool_call"

    cred_res = await client.post(
        "/api/settings/credentials",
        json={"whatsapp_provider": "green_api", "whatsapp_instance_id": "7103000111", "whatsapp_api_token": "wa-token-secret"},
    )
    assert cred_res.json()["whatsapp_configured"] is True

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda _req: httpx.Response(200, json={"idMessage": "BAE5F4A2001"}))
    ) as mock_wa_http:
        retried = await container.messaging.retry_message(msg_id, http_client=mock_wa_http)
    assert retried.status == "sent" and retried.provider == "green_api" and retried.provider_message_id == "BAE5F4A2001"
    assert (await client.get("/api/messaging/status")).json()["stats"]["sent"] == 1

    prof_pub = (
        await client.post(
            "/api/messaging/profiles",
            json={"name": "Менеджер 2 — Персональный ТГ", "agent_id": "agent_manager_2", "telegram_session_string": "pyrogram_dummy_session_v2"},
        )
    ).json()
    assert prof_pub["telegram_configured"] is True and prof_pub["telegram_mode"] == "pyrogram_mtproto"
    assert "telegram_session_string" not in prof_pub

    captured_pyrogram: list[tuple[str, str, str]] = []

    async def fake_pyrogram_deliver(
        session_string: str,
        recipient: str,
        message: str,
        api_id: str = "",
        api_hash: str = "",
        contact_label: str = "Поставщик",
    ) -> tuple[str, str, str | None, str | None]:
        _ = (api_id, api_hash, contact_label)
        captured_pyrogram.append((session_string, recipient, message))
        return "sent", "pyrogram_mtproto", "tg_msg_777", None

    container.messaging._pyrogram_sender = fake_pyrogram_deliver
    tg_rec = await container.messaging.send_followup(
        SendFollowupRequest(
            campaign_id="agro-procurement-default",
            messaging_profile_id=prof_pub["id"],
            channel="telegram",
            recipient="восемь девятьсот восемнадцать двести двадцать два тридцать три сорок четыре",
            message="Здравствуйте, это персональный менеджер ЮгАгро.",
        )
    )
    assert tg_rec.status == "sent" and tg_rec.provider == "pyrogram_mtproto"
    assert captured_pyrogram == [("pyrogram_dummy_session_v2", "+79182223344", "Здравствуйте, это персональный менеджер ЮгАгро.")]
