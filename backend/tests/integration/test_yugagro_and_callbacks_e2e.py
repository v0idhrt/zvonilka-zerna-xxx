from __future__ import annotations

import httpx

from app.bootstrap.container import RuntimeContainer
from app.modules.campaigns.public import compile_elevenlabs_tools, compile_system_prompt
from app.modules.extraction.public import resolve_callback_iso
from app.modules.speech.public import format_crop_for_speech_prepositional
from app.modules.voice.public import build_elevenlabs_agent_payload


async def test_yugagro_pdf_script_extraction_and_regressions(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    campaign = container.campaigns.get_campaign("agro-procurement-default")
    assert campaign.dialog_kb.agent_name == "Александр" and campaign.dialog_kb.company_name == "ЮгАгро"
    payload = build_elevenlabs_agent_payload(
        campaign=campaign,
        compiled_prompt=compile_system_prompt(campaign),
        tools=compile_elevenlabs_tools(campaign),
        voice_id="h3BAqzEON9FukwNT9K05",
        llm_model="gemini-3.5-flash",
    )
    cc = payload["conversation_config"]
    assert any(t.get("type") == "system" and t.get("name") == "end_call" for t in cc["agent"]["prompt"]["tools"])
    assert cc["agent"]["prompt"]["reasoning_effort"] == "minimal"
    assert cc["turn"]["speculative_turn"] is True

    s1 = (await client.post("/api/webrtc/session", json={"phone": "+79181110001", "supplier_name": "ИП Иванов"})).json()
    assert (await client.get(f"/api/calls/{s1['attempt_id']}")).json()["axes"]["funnel_stage"] == "Ожидание дозвона"

    c1 = (
        await client.post(
            f"/api/calls/{s1['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "agent", "text": "Алло, добрый день! Это ИП Иванов?", "timestamp_sec": 0.5},
                    {"role": "user", "text": "Да, слушаю.", "timestamp_sec": 2.0},
                    {"role": "agent", "text": "Подскажите, у вас сейчас есть что-нибудь на продажу?", "timestamp_sec": 3.0},
                    {"role": "user", "text": "Есть пшеница. А вы почём берёте?", "timestamp_sec": 6.0},
                    {"role": "agent", "text": "В каком районе у вас зерно?", "timestamp_sec": 7.5},
                    {"role": "user", "text": "В Гиагинском.", "timestamp_sec": 10.0},
                    {"role": "agent", "text": "А откуда именно забирать?", "timestamp_sec": 11.0},
                    {"role": "user", "text": "Из станицы Гиагинской.", "timestamp_sec": 13.0},
                    {"role": "agent", "text": "Сколько тонн готовы продать?", "timestamp_sec": 14.0},
                    {"role": "user", "text": "Тонн четыреста.", "timestamp_sec": 16.0},
                    {"role": "agent", "text": "Пшеница какого класса?", "timestamp_sec": 17.0},
                    {"role": "user", "text": "Четвёртого.", "timestamp_sec": 19.0},
                    {"role": "agent", "text": "А протеин сколько показывает?", "timestamp_sec": 20.0},
                    {"role": "user", "text": "Двенадцать с половиной.", "timestamp_sec": 22.0},
                    {"role": "agent", "text": "По влажности сколько?", "timestamp_sec": 23.0},
                    {"role": "user", "text": "Тринадцать процентов.", "timestamp_sec": 25.0},
                    {"role": "agent", "text": "А по клейковине сколько?", "timestamp_sec": 26.0},
                    {"role": "user", "text": "Двадцать три.", "timestamp_sec": 28.0},
                    {"role": "agent", "text": "Сколько хотите за тонну с места?", "timestamp_sec": 29.0},
                    {"role": "user", "text": "Ну, по пятнадцать.", "timestamp_sec": 32.0},
                    {"role": "agent", "text": "Пятнадцать тысяч рублей за тонну, верно?", "timestamp_sec": 33.0},
                    {"role": "user", "text": "Да.", "timestamp_sec": 35.0},
                    {"role": "agent", "text": "Это с НДС или без?", "timestamp_sec": 36.0},
                    {"role": "user", "text": "Без НДС.", "timestamp_sec": 38.0},
                ],
            },
        )
    ).json()
    it1 = c1["items"][0]
    assert it1["crop"] == "Пшеница 4 класс" and it1["volume_tons"] == 400 and it1["protein_pct"] == 12.5
    assert it1["moisture_pct"] == 13 and it1["gluten_pct"] == 23 and it1["price_rub_per_ton"] == 15000
    assert it1["vat_mode"] == "Без НДС" and it1["delivery_terms"] == "Самовывоз"

    s_neg = (await client.post("/api/webrtc/session", json={"phone": "+79181110005", "supplier_name": "ООО «Агро-Юг»"})).json()
    c_neg = (
        await client.post(
            f"/api/calls/{s_neg['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "user", "text": "Пшеница есть, две тысячи сто тонн, третьего класса — 12 700 рублей за тонну с НДС.", "timestamp_sec": 10.0},
                    {"role": "user", "text": "Подсолнечника нет, пока нет пока.", "timestamp_sec": 20.0},
                ],
            },
        )
    ).json()
    assert len(c_neg["items"]) == 1 and c_neg["items"][0]["volume_tons"] == 2100
    assert "extracted_fields.supplier_name" not in c_neg["provenance"]

    s_empty = (await client.post("/api/webrtc/session", json={"phone": "+79181110007"})).json()
    c_empty = (
        await client.post(
            f"/api/calls/{s_empty['attempt_id']}/complete",
            json={"tech_status": "answered", "transcript": [{"role": "agent", "text": "Алло, добрый день!", "timestamp_sec": 0.6}]},
        )
    ).json()
    assert c_empty["axes"]["tech_status"] == "no_answer" and c_empty["axes"]["next_action"] == "retry"

    s_month = (await client.post("/api/webrtc/session", json={"phone": "+79181110009"})).json()
    c_month = (
        await client.post(
            f"/api/calls/{s_month['attempt_id']}/complete",
            json={"tech_status": "answered", "transcript": [{"role": "user", "text": "По пшенице пока не продаю. Наберите через месяц.", "timestamp_sec": 3.0}]},
        )
    ).json()
    assert c_month["axes"]["funnel_stage"] == "Будет продавать позже"
    assert c_month["extracted_fields"]["callback_crop"] == "Пшеница" and c_month["items"] == []


async def test_postcall_counter_questions_inbound_callback_and_history_isolation(
    client: httpx.AsyncClient,
) -> None:
    assert format_crop_for_speech_prepositional("Пшеница 3 класс") == "пшенице третьего класса"
    assert format_crop_for_speech_prepositional("Подсолнечник") == "подсолнечнике"

    s1 = (await client.post("/api/webrtc/session", json={"phone": "+79187770011", "supplier_name": "ИП Иванов", "auto_sync": False})).json()
    c1 = (
        await client.post(
            f"/api/calls/{s1['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "agent", "text": "В каком районе у вас зерно?", "timestamp_sec": 6.0},
                    {"role": "user", "text": "М-м-м, в каком плане районе?", "timestamp_sec": 10.0},
                    {"role": "user", "text": "Я вам перезвоню. Я же сказал, я вам перезвоню.", "timestamp_sec": 20.0},
                ],
            },
        )
    ).json()
    assert c1["extracted_fields"]["region_district"] is None and c1["callback_scheduled_at"] is None
    assert c1["axes"]["next_action"] == "complete" and c1["axes"]["funnel_stage"] == "Требует проверки"

    s2 = (await client.post("/api/webrtc/session", json={"phone": "+79187770022", "supplier_name": "ИП Иванов", "auto_sync": False})).json()
    c2 = (
        await client.post(
            f"/api/calls/{s2['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "agent", "text": "А с кем я сейчас разговариваю?", "timestamp_sec": 1.0},
                    {"role": "user", "text": "Ну вообще это его сын, Эллиот.", "timestamp_sec": 4.0},
                    {"role": "agent", "text": "Когда лучше перезвонить?", "timestamp_sec": 8.0},
                    {"role": "user", "text": "М-м-м, не могу щас сказать.", "timestamp_sec": 12.0},
                ],
            },
        )
    ).json()
    assert c2["extracted_fields"]["callback_at"] is None and c2["axes"]["next_action"] == "manager_review"

    s3 = (await client.post("/api/webrtc/session", json={"phone": "+79187770033", "supplier_name": "КФХ Петров", "auto_sync": False})).json()
    c3 = (
        await client.post(
            f"/api/calls/{s3['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "user", "text": "А вы пшеницу покупаете? А вы с НДС работаете?", "timestamp_sec": 2.0},
                    {"role": "agent", "text": "То есть по 15000 рублей за тонну готовы отдать?", "timestamp_sec": 6.0},
                    {"role": "user", "text": "Да я не готов по такой цене. Не перезванивайте больше.", "timestamp_sec": 10.0},
                ],
            },
        )
    ).json()
    assert c3["items"] == [] and c3["axes"]["refusal_status"] == "refused_do_not_call"

    iso_aug = resolve_callback_iso("15 августа в 16:00", timezone_name="Europe/Moscow")
    assert iso_aug is not None and "T13:00:00Z" in iso_aug

    s_completed = (await client.post("/api/webrtc/session", json={"phone": "+79187770044", "supplier_name": "КФХ Волков", "auto_sync": False})).json()
    await client.post(
        f"/api/calls/{s_completed['attempt_id']}/complete",
        json={"tech_status": "answered", "transcript": [{"role": "user", "text": "Есть пшеница 3 класс 100 тонн по 15000 с НДС самовывоз.", "timestamp_sec": 2.0}]},
    )
    next_sess = (await client.post("/api/webrtc/session", json={"phone": "+79187770044", "supplier_name": "КФХ Волков", "auto_sync": False})).json()
    assert next_sess["dynamic_variables"]["callback_crop"] == ""

    fresh_sess = (
        await client.post("/api/webrtc/session", json={"phone": "+79187770044", "supplier_name": "КФХ Волков", "auto_sync": False, "fresh_call": True})
    ).json()
    assert fresh_sess["dynamic_variables"]["previous_touches_summary"] == "первый звонок"
