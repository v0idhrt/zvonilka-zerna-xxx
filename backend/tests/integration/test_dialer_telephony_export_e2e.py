from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx

from app.bootstrap.container import RuntimeContainer


async def test_csv_e164_dedup_and_voximplant_idempotent_webhooks(
    client: httpx.AsyncClient,
) -> None:
    csv_text = (
        "phone,supplier_name,contact_name,region\n"
        "8 (999) 123-45-67,ООО «Агро-Юг»,Сергей,Краснодарский край\n"
        "79991234567,ООО «Агро-Юг Дубль 1»,Сергей,Краснодарский край\n"
        "+7 999 123-45-67,ООО «Агро-Юг Дубль 2»,Сергей,Краснодарский край\n"
        "8-861-200-33-44,КФХ «Колос»,Пётр,Ростовская область\n"
        "не-телефон,ООО «Брак»,—,Воронеж\n"
    )
    imp = (await client.post("/api/contacts/import-csv", json={"csv_text": csv_text})).json()
    assert len(imp["imported"]) == 2
    assert imp["imported"][0]["phone"] == "+79991234567" and imp["imported"][1]["phone"] == "+78612003344"
    assert imp["duplicates_skipped"] == 2 and imp["invalid_skipped"] == 1

    multipart_csv = "телефон;предприятие\n+7 (999) 123-45-67;Повтор\n8 (918) 777-88-99;СПК «Заря»\n"
    mp_data = (
        await client.post(
            "/api/contacts/import-csv",
            files={"file": ("contacts.csv", multipart_csv.encode("utf-8"), "text/csv")},
        )
    ).json()
    assert len(mp_data["imported"]) == 1 and mp_data["imported"][0]["phone"] == "+79187778899"
    assert mp_data["duplicates_skipped"] == 1

    assert "+74950000000" in (await client.get("/api/telephony/caller-ids")).json()["caller_ids"]

    dial_data = (
        await client.post(
            "/api/telephony/voximplant/dial",
            json={"campaign_id": "agro-procurement-default", "to": "8 (918) 777-88-99", "supplier_name": "СПК «Заря»"},
        )
    ).json()
    assert dial_data["ok"] is True and dial_data["mode"] == "dry_run" and dial_data["to"] == "+79187778899"
    vox_attempt_id = dial_data["attempt_id"]

    event_payload = {
        "event_id": f"evt_{vox_attempt_id}_completed",
        "attempt_id": vox_attempt_id,
        "campaign_id": "agro-procurement-default",
        "event_type": "completed",
        "phone": "+79187778899",
        "recording_url": "https://storage.voximplant.ru/records/rec_001.mp3",
        "transcript": [
            {"role": "user", "text": "СПК «Заря». Есть ячмень 60 тонн по 12 400 рублей без НДС, самовывоз.", "timestamp_sec": 5.0}
        ],
    }
    wh_1 = (await client.post("/api/webhooks/voximplant/call-event", json=event_payload)).json()
    assert wh_1["deduplicated"] is False and wh_1["axes"]["funnel_stage"] == "Есть товар — узнаём цены"
    calls_count_after_first = len((await client.get("/api/calls")).json())

    wh_2 = (await client.post("/api/webhooks/voximplant/call-event", json=event_payload)).json()
    assert wh_2["deduplicated"] is True
    assert len((await client.get("/api/calls")).json()) == calls_count_after_first


async def test_autonomous_dialer_stoplist_history_audio_export_webhook_and_parallel_campaigns(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    csv_text = (
        "phone,supplier_name,contact_name,region,lead_source\n"
        "+79180001111,ИП Иванов,Иван,Краснодарский край,справочник сельхозпроизводителей\n"
        "+79180002222,ООО АвтоСервис,Пётр,Краснодарский край,открытый каталог\n"
    )
    imp = (await client.post("/api/contacts/import-csv", json={"csv_text": csv_text})).json()
    assert len(imp["imported"]) == 2 and imp["imported"][0]["lead_source"] == "справочник сельхозпроизводителей"

    camp = container.campaigns.get_campaign("agro-procurement-default")
    out_of_win = await container.dialer.tick_campaign(camp, now_utc=datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc))
    assert out_of_win["skipped_reason"] == "outside_work_window" and out_of_win["dialed"] == []

    start_res = await client.post("/api/dialer/agro-procurement-default/start", json={"concurrency": 1})
    assert start_res.status_code == 200 and start_res.json()["enabled"] is True

    in_win = await container.dialer.tick_campaign(camp, now_utc=datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc))
    assert in_win["skipped_reason"] is None and in_win["dialed_count"] == 1
    first_dial = in_win["dialed"][0]
    assert first_dial["to"] == "+79180001111"
    assert first_dial["script_custom_data"]["previous_touches_summary"] == "первый звонок"

    blocked_tick = await container.dialer.tick_campaign(camp, now_utc=datetime(2026, 12, 18, 10, 1, tzinfo=timezone.utc))
    assert blocked_tick["skipped_reason"] == "concurrency_limit_reached"

    await client.post(
        "/api/webhooks/voximplant/call-event",
        json={
            "event_id": "evt_d_done_1",
            "attempt_id": first_dial["attempt_id"],
            "campaign_id": "agro-procurement-default",
            "event_type": "completed",
            "phone": "+79180001111",
            "elevenlabs_conversation_id": "conv_audio_test_01",
            "transcript": [{"role": "user", "text": "По пшенице пока не продаю. Наберите через месяц.", "timestamp_sec": 3.0}],
        },
    )
    call_1 = (await client.get(f"/api/calls/{first_dial['attempt_id']}")).json()
    assert call_1["recording_url"] == f"/api/calls/{first_dial['attempt_id']}/audio"

    rtc_2 = (
        await client.post(
            "/api/webrtc/session",
            json={"campaign_id": "agro-procurement-default", "phone": "+79180001111", "auto_sync": False},
        )
    ).json()
    assert rtc_2["dynamic_variables"]["callback_crop"] == "Пшеница"
    assert "касаний ранее: 1" in rtc_2["dynamic_variables"]["previous_touches_summary"]

    await client.post("/api/settings/credentials", json={"elevenlabs_api_key": "xi-audio-key"})
    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(200, json={"metadata": {"call_duration_secs": 15}})
            if req.url.path == "/v1/convai/conversations/conv_audio_test_01"
            else httpx.Response(200, headers={"content-type": "audio/mpeg"}, content=b"ID3FAKE_MP3_BYTES")
        ),
        **kw,
    )
    audio_res = await client.get(f"/api/calls/{first_dial['attempt_id']}/audio")
    assert audio_res.status_code == 200 and audio_res.content == b"ID3FAKE_MP3_BYTES"

    dial_2 = (await client.post("/api/telephony/voximplant/dial", json={"campaign_id": "agro-procurement-default", "to": "+79180002222"})).json()
    await client.post(
        f"/api/calls/{dial_2['attempt_id']}/complete",
        json={"tech_status": "answered", "transcript": [{"role": "user", "text": "У нас автосервис, больше не звоните!", "timestamp_sec": 2.0}]},
    )
    blocked_dial = (await client.post("/api/telephony/voximplant/dial", json={"campaign_id": "agro-procurement-default", "to": "+79180002222"})).json()
    assert blocked_dial["ok"] is False and blocked_dial["blocked_by_stop_list"] is True

    forced = (
        await client.post(
            "/api/telephony/voximplant/dial",
            json={"campaign_id": "agro-procurement-default", "to": "+79180002222", "allow_stop_list_override": True},
        )
    ).json()
    await client.post(
        f"/api/calls/{forced['attempt_id']}/complete",
        json={"tech_status": "answered", "transcript": [{"role": "user", "text": "Хватит звонить!", "timestamp_sec": 2.0}]},
    )
    matching_refs = [r for r in (await client.get("/api/refusals")).json() if r["phone"] == "+79180002222"]
    assert len(matching_refs) == 1

    rev_res = await client.patch(
        f"/api/refusals/{matching_refs[0]['id']}",
        json={"review_status": "returned_to_queue", "manager_note": "Ошибочный отказ, перезвонить"},
    )
    assert rev_res.status_code == 200 and rev_res.json()["auto_dial_paused"] is False
    unblocked_dial = (await client.post("/api/telephony/voximplant/dial", json={"campaign_id": "agro-procurement-default", "to": "+79180002222"})).json()
    assert unblocked_dial["ok"] is True

    assert (await client.post("/api/telephony/connect")).json()["provider"] == "voximplant_ru"
    assert (await client.post("/api/telephony/voximplant/hangup", json={"attempt_id": unblocked_dial["attempt_id"]})).json()["ok"] is True

    webhook_received: list[dict[str, Any]] = []

    async def fake_dispatch_webhook(call_rec: Any, camp_cfg: Any, _http_factory: Any = None) -> str:
        webhook_received.append({"attempt_id": call_rec.attempt_id, "url": camp_cfg.delivery.post_call_webhook_url})
        return "http_200"

    container.postcall._webhook_dispatcher = fake_dispatch_webhook
    camp_json = (await client.get("/api/campaigns/agro-procurement-default")).json()
    camp_json["delivery"]["post_call_webhook_url"] = "https://crm.example.com/webhooks/postcall"
    await client.put("/api/campaigns/agro-procurement-default", json=camp_json)

    sim_wh = (await client.post("/api/calls/simulate", json={"scenario": "agro_multi_item_correction"})).json()
    assert sim_wh["post_call_webhook_status"] == "http_200" and webhook_received[0]["url"] == "https://crm.example.com/webhooks/postcall"

    kb_up = await client.post(
        "/api/campaigns/agro-procurement-default/kb/upload",
        files={"file": ("tariffs.csv", "region,rate\nГиагинский,1200\n".encode("utf-8"), "text/csv")},
        data={"title": "Тарифы доставки"},
    )
    assert kb_up.status_code == 200

    second_camp = {**camp_json, "id": "logistics-demo", "name": "Диспетчер логистики"}
    assert (await client.post("/api/campaigns", json=second_camp)).status_code == 200
    await client.post("/api/dialer/logistics-demo/start")
    assert len((await client.get("/api/dialer/status")).json()["campaigns"]) == 2
    assert (await client.delete("/api/campaigns/logistics-demo")).status_code == 200

    summary = (await client.get("/api/funnel/summary?campaign_id=agro-procurement-default")).json()
    assert summary["total_calls"] >= 3 and summary["total_offers"] >= 3
    exp_csv = await client.get("/api/export/offers.csv?campaign_id=agro-procurement-default")
    assert exp_csv.content.startswith(b"\xef\xbb\xbf") and "Пшеница 3 класс" in exp_csv.text
    assert (await client.get("/api/export/offers.json?campaign_id=agro-procurement-default")).json()["count"] >= 3
    assert "+79180002222" in (await client.get("/api/export/refusals.csv")).text
    assert (await client.get("/api/export/refusals.json")).json()["count"] >= 1
