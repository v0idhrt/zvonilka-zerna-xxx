from __future__ import annotations

import httpx

from app.bootstrap.container import RuntimeContainer


async def test_kb_search_external_tools_idempotency_409_conflict_and_timeout(
    client: httpx.AsyncClient,
) -> None:
    sess_res = await client.post(
        "/api/webrtc/session",
        json={"campaign_id": "agro-procurement-default", "supplier_name": "ООО «Донское Зерно»", "phone": "+79995554433"},
    )
    assert sess_res.status_code == 200
    attempt_id = sess_res.json()["attempt_id"]

    kb_price = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": attempt_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "search_knowledge_base",
                "parameters": {"query": "подсолнечник масличность ГОСТ влажность"},
            },
        )
    ).json()
    assert kb_price["ok"] is True and len(kb_price["result"]["matches"]) >= 1 and "46%" in kb_price["agent_text"]

    kb_csv_res = await client.post(
        f"/api/webhooks/elevenlabs/tool/search_knowledge_base?campaign_id=agro-procurement-default&attempt_id={attempt_id}",
        json={"query": "Павловская Южный Колос слоты"},
    )
    assert kb_csv_res.status_code == 200 and "Павловская" in kb_csv_res.json()["agent_text"]

    c_data = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": attempt_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "reserve_elevator_slot",
                "parameters": {
                    "supplier_name": "ООО «Донское Зерно»",
                    "crop": "Пшеница 3 класс",
                    "volume_tons": 40,
                    "slot_time": "10:00",
                },
            },
        )
    ).json()
    assert c_data["ok"] is False and c_data["http_status"] == 409 and c_data["conflict"] is True
    assert c_data["result"]["available_slots"] == ["14:00", "16:30", "18:00"]

    b1 = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": attempt_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "reserve_elevator_slot",
                "parameters": {
                    "supplier_name": "ООО «Донское Зерно»",
                    "crop": "Пшеница 3 класс",
                    "volume_tons": 40,
                    "slot_time": "16:30",
                },
                "idempotency_key": "idem-explicit-slot-1630",
            },
        )
    ).json()
    assert b1["ok"] is True and b1["deduplicated"] is False
    booking_id = b1["result"]["booking_id"]

    b2 = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": attempt_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "reserve_elevator_slot",
                "parameters": {
                    "supplier_name": "ООО «Донское Зерно»",
                    "crop": "Пшеница 3 класс",
                    "volume_tons": 40,
                    "slot_time": "16:30",
                },
                "idempotency_key": "idem-explicit-slot-1630",
            },
        )
    ).json()
    assert b2["ok"] is True and b2["deduplicated"] is True and b2["result"]["booking_id"] == booking_id

    t_data = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": attempt_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "check_market_quotations",
                "parameters": {"crop": "Ячмень", "simulate_slow_ms": 3600},
            },
        )
    ).json()
    assert t_data["ok"] is False and t_data["http_status"] == 504 and t_data["result"]["timeout"] is True
    assert t_data["latency_ms"] < 3400

    call_detail = (await client.get(f"/api/calls/{attempt_id}")).json()
    assert len(call_detail["tool_calls"]) == 6 and call_detail["tool_calls"][0]["tool_call_id"] == "tc_01"


async def test_postcall_1_to_n_correction_strict_null_provenance_axes_and_refusals(
    client: httpx.AsyncClient,
) -> None:
    att_id = (
        await client.post("/api/webrtc/session", json={"campaign_id": "agro-procurement-default", "phone": "+79991234567"})
    ).json()["attempt_id"]

    reserve_res = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": att_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "reserve_elevator_slot",
                "parameters": {"supplier_name": "ООО «Агро-Юг»", "crop": "Пшеница", "volume_tons": 40, "slot_time": "14:00"},
            },
        )
    ).json()

    record = (
        await client.post(
            f"/api/calls/{att_id}/complete",
            json={
                "tech_status": "answered",
                "transcript": [
                    {"role": "agent", "text": "Здравствуйте! Это Елена, отдел закупок.", "timestamp_sec": 0.5},
                    {
                        "role": "user",
                        "text": (
                            "Добрый день, ООО «Агро-Юг», меня зовут Андрей Викторович. "
                            "Есть пшеница 40 тонн по 15 000 рублей с НДС, самовывоз. "
                            "И ячмень 12 тонн по 12 500 без НДС, доставка. "
                            "Ещё кукуруза 30 тонн по 13 200 рублей, доставка."
                        ),
                        "timestamp_sec": 4.2,
                    },
                    {
                        "role": "user",
                        "text": "Ой, подождите, по пшенице поправлю — цена 15 400 рублей за тонну, а не 15 000.",
                        "timestamp_sec": 15.8,
                    },
                ],
            },
        )
    ).json()

    assert record["axes"] == {
        "tech_status": "answered",
        "funnel_stage": "Есть товар — узнаём цены",
        "next_action": "complete",
        "refusal_status": "active",
    }
    assert record["extracted_fields"]["supplier_name"] == "ООО «Агро-Юг»"
    assert record["extracted_fields"]["contact_name"] == "Андрей Викторович"
    assert record["extracted_fields"]["elevator_booking_id"] == reserve_res["result"]["booking_id"]

    wheat = next(i for i in record["items"] if i["crop"].startswith("Пшеница"))
    barley = next(i for i in record["items"] if i["crop"] == "Ячмень")
    corn = next(i for i in record["items"] if i["crop"] == "Кукуруза")
    assert wheat["price_rub_per_ton"] == 15400 and wheat["volume_tons"] == 40 and wheat["vat_mode"] == "Включён"
    assert barley["price_rub_per_ton"] == 12500 and barley["vat_mode"] == "Без НДС"
    assert corn["price_rub_per_ton"] == 13200 and corn["vat_mode"] is None and corn["quality"] is None

    prov = record["provenance"]
    assert prov["items[0].price_rub_per_ton"]["timestamp_sec"] == 15.8
    assert prov["extracted_fields.elevator_booking_id"]["tool_call_id"] == reserve_res["tool_call_id"]

    busy_sess = (await client.post("/api/webrtc/session", json={"phone": "+79990001122"})).json()
    busy_rec = (
        await client.post(f"/api/calls/{busy_sess['attempt_id']}/complete", json={"tech_status": "busy", "transcript": []})
    ).json()
    assert busy_rec["axes"]["next_action"] == "retry" and busy_rec["axes"]["refusal_status"] == "active"

    later_sess = (await client.post("/api/webrtc/session", json={"phone": "+79990002233"})).json()
    later_rec = (
        await client.post(
            f"/api/calls/{later_sess['attempt_id']}/complete",
            json={
                "tech_status": "answered",
                "transcript": [{"role": "user", "text": "КФХ «Рассвет». Зерно в поле, наберите после уборки 15 августа.", "timestamp_sec": 3.5}],
            },
        )
    ).json()
    assert later_rec["axes"]["funnel_stage"] == "Будет продавать позже" and later_rec["axes"]["next_action"] == "schedule_date"

    missing_sess = (await client.post("/api/webrtc/session", json={"phone": "+79990004455"})).json()
    missing_rec = (
        await client.post(
            f"/api/calls/{missing_sess['attempt_id']}/complete",
            json={"tech_status": "answered", "transcript": [{"role": "user", "text": "Есть пшеница 80 тонн, но цену пока не назову.", "timestamp_sec": 3.2}]},
        )
    ).json()
    assert missing_rec["items"][0]["price_rub_per_ton"] is None and missing_rec["axes"]["next_action"] == "manager_review"

    non_target_sess = (await client.post("/api/webrtc/session", json={"phone": "+79990005566"})).json()
    await client.post(
        f"/api/calls/{non_target_sess['attempt_id']}/complete",
        json={"tech_status": "answered", "transcript": [{"role": "user", "text": "У нас шиномонтаж, мы не сельхоз предприятие.", "timestamp_sec": 2.9}]},
    )

    for scenario in ("agro_multi_item_correction", "slot_conflict_409", "refusal_do_not_call", "callback_evening"):
        assert (await client.post("/api/calls/simulate", json={"scenario": scenario})).status_code == 200

    refusals = (await client.get("/api/refusals")).json()
    assert {r["refusal_status"] for r in refusals} == {"refused_non_target", "refused_do_not_call"}
    assert all(r["phone"] != "+79990001122" for r in refusals)


async def test_cors_live_upsert_merge_and_elevenlabs_transcript_fetch(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    cors_res = await client.options(
        "/api/campaigns",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "Content-Type",
        },
    )
    assert cors_res.status_code == 200
    assert cors_res.headers.get("access-control-allow-origin") in {"*", "http://localhost:5173"}

    await client.post("/api/settings/credentials", json={"elevenlabs_api_key": "xi-conv-key"})
    container.voice._http_client_factory = lambda **kw: httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda req: httpx.Response(
                200,
                json={
                    "transcript": [
                        {
                            "role": "user",
                            "message": "ООО «ЮгАгро». Есть пшеница 40 тонн по 15 000 с НДС и ячмень 20 тонн по 12 600 без НДС.",
                            "time_in_call_secs": 3.0,
                        },
                        {"role": "user", "message": "Хотя эту партию давайте по 15 350 отдадим.", "time_in_call_secs": 11.0},
                    ]
                },
            )
        ),
        **kw,
    )

    att_id = (await client.post("/api/webrtc/session", json={"phone": "+79997776655", "auto_sync": False})).json()["attempt_id"]
    await client.post(
        "/api/tools/execute",
        json={
            "attempt_id": att_id,
            "campaign_id": "agro-procurement-default",
            "tool_name": "upsert_offer_item",
            "parameters": {"crop": "Пшеница", "volume_tons": 40, "price_rub_per_ton": 15000, "vat_mode": "Включён"},
        },
    )
    upsert_2 = (
        await client.post(
            "/api/tools/execute",
            json={
                "attempt_id": att_id,
                "campaign_id": "agro-procurement-default",
                "tool_name": "upsert_offer_item",
                "parameters": {"crop": "Пшеница", "price_rub_per_ton": 15350},
            },
        )
    ).json()

    done = (
        await client.post(
            f"/api/calls/{att_id}/complete",
            json={"elevenlabs_conversation_id": "conv_el_999", "tech_status": "answered", "transcript": []},
        )
    ).json()
    assert len(done["items"]) == 2
    assert done["items"][0]["price_rub_per_ton"] == 15350 and done["items"][1]["price_rub_per_ton"] == 12600
    assert done["provenance"]["items[0].price_rub_per_ton"]["tool_call_id"] == upsert_2["tool_call_id"]
