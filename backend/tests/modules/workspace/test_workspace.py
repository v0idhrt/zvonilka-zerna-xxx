from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

from app.kernel.outcomes import CallAxes
from app.modules.calls.public import CallRecord, ProvenanceEntry, ToolCallLog, TranscriptTurn
from app.modules.contacts.public import ContactRecord
from app.modules.workspace.public import AGRO, PROFILE
from tests.modules.workspace.conftest import FakeAgentSync, build_workspace_env, by_id


async def test_workspace_hydrate_poll_and_save(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    camp = env.campaigns.get_campaign(AGRO)
    camp.elevenlabs_agent_id = "agro-existing-agent"
    env.campaigns.create_campaign(camp)
    script = list(camp.dialog_kb.script_guidelines)
    objections = dict(camp.dialog_kb.objection_handlers)
    env.settings.settings.voximplant_caller_id = "+74951234567"
    env.contacts.save_contact(ContactRecord(
        id="persisted-contact", phone="+79991112233", raw_phone="8 (999) 111-22-33",
        created_at="2026-03-04T08:13:00Z", supplier_name="ООО «Агро-Юг»",
        contact_name="Иван", region="Краснодарский край", retry_count=2, touch_count=4,
    ))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        initial = (await client.get("/api/workspace")).json()
        assert initial["initialized"] is False and initial["db"] is None
        assert by_id(initial["overlay"]["campaigns"], AGRO)["activeVersion"]
        assert not (env.store.runtime_dir / "ui_workspace.json").exists()

        env.calls.save_call(CallRecord(
            attempt_id="att-multi", campaign_id=AGRO, phone="+79991112233",
            elevenlabs_conversation_id="recorded-conversation",
            created_at="2026-03-04T09:13:07Z", completed_at="2026-03-04T09:15:07Z",
            axes=CallAxes(tech_status="answered", funnel_stage="Есть товар — узнаём цены", next_action="manager_review"),
            transcript=[
                TranscriptTurn(role="agent", text="Что предлагаете?", timestamp_sec=5),
                TranscriptTurn(role="user", text="Пшеница 300 тонн и ячмень 150 тонн", timestamp_sec=20),
            ],
            tool_calls=[ToolCallLog(
                tool_call_id="tc_1", tool_name="search_knowledge_base", ok=True, http_status=200,
                latency_ms=12, timestamp="2026-03-04T09:13:17Z", parameters={"query": "цена"}, result={"matches": []},
            )],
            extracted_fields={"supplier_name": "ООО «Агро-Юг»"},
            items=[{"item_id": "i1", "crop": "Пшеница", "volume_tons": 300}, {"item_id": "i2", "crop": "Ячмень", "volume_tons": 150}],
            provenance={"items[0].volume_tons": ProvenanceEntry(source_type="transcript_quote", quote="300", timestamp_sec=20)},
        ))
        ref_call = CallRecord(
            attempt_id="att-ref", campaign_id=AGRO, phone="+79990001122",
            created_at="2026-03-04T09:14:00Z", completed_at="2026-03-04T09:14:30Z",
            axes=CallAxes(tech_status="answered", refusal_status="refused_do_not_call"),
            refusal_reason="Больше не звоните",
            transcript=[TranscriptTurn(role="user", text="Больше не звоните", timestamp_sec=10)],
        )
        env.calls.save_call(ref_call)
        env.calls.upsert_refusal_from_call(ref_call)

        hyd = await client.post("/api/workspace/hydrate", json={
            "db": {"contacts": [{"id": "frontend-contact", "name": "Импорт", "phone": "8 (999) 111-22-33"}],
                   "settings": [{"id": "kept", "name": "Настройки клиента"}]},
        })
        assert hyd.status_code == 200
        db = hyd.json()["db"]
        voice = db["voice"]
        assert db["settings"][0]["id"] == "kept"
        assert json.loads((env.store.runtime_dir / "ui_workspace.json").read_text()) == db
        row = by_id(db["campaigns"], AGRO)
        version = by_id(voice["versions"], row["activeVersion"])
        assert version["phone"]["name"] == "+74951234567" and version["phone"]["mode"] == "dry_run"
        shown = by_id(db["calls"], "att-multi")
        assert shown["recordingUrl"] == "/api/calls/att-multi/audio"
        assert shown["created"] == "2026-03-04T12:13:07" and shown["contact"] == "frontend-contact"
        assert by_id(db["companies"], shown["company"])["name"] == "ООО «Агро-Юг»"
        result = next(r for r in voice["results"] if r["call"] == "att-multi")
        assert len(result["items"]) == 2 and result["sources"]["i1volume_tons"] == {"source": "0", "quote": "300"}
        refusal = next(ref for ref in voice["refusals"] if ref["call"] == "att-ref")
        assert refusal["decision"] == "refused_do_not_call" and refusal["quote"] == "Больше не звоните"

        assert (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]["settings"] == db["settings"]

        env.calls.save_call(CallRecord(
            attempt_id="live-backend", campaign_id=AGRO, phone="+79992223344",
            created_at="2026-03-04T09:16:00Z", axes=CallAxes(tech_status="ringing"),
        ))
        polled = (await client.get("/api/workspace")).json()
        assert polled["meta"] == {
            "elevenlabs_configured": False,
            "voximplant_configured": False,
            "asterisk_configured": False,
            "telephony_provider": "voximplant_ru",
            "active_calls": 1,
        }
        assert by_id(polled["db"]["calls"], "live-backend")["live"] == "1"
        assert polled["db"]["voice"]["attempts"]["live-backend"]["post"] == "pending"

        db = polled["db"]
        by_id(db["campaigns"], AGRO)["status"] = "Активна"
        ver = by_id(db["voice"]["versions"], row["activeVersion"])
        ver["config"]["parallel"] = 4
        ver["knowledge"][0]["name"] = "Обновлённое название справочника"
        ver["config"]["scenario"]["nodes"][0]["x"] += 12
        by_id(db["voice"]["refusals"], refusal["id"])["checked"] = "Проверено"
        saved = await client.put("/api/workspace", json={"db": db})
        assert saved.status_code == 200 and saved.json()["ok"]
        assert env.dialer.get_campaign_state(AGRO)["concurrency"] == 4 and env.dialer.get_campaign_state(AGRO)["enabled"]
        assert env.calls.list_refusals()[0].review_status == "confirmed_stop"
        updated_camp = env.campaigns.get_campaign(AGRO)
        assert updated_camp.elevenlabs_agent_id == "agro-existing-agent"
        assert updated_camp.dialog_kb.script_guidelines == script
        assert updated_camp.dialog_kb.objection_handlers == objections
        assert updated_camp.dialog_kb.kb_documents[0].title == "Обновлённое название справочника"

        db = saved.json()["db"]
        changed = by_id(db["voice"]["versions"], row["activeVersion"])
        changed["agent"]["intro"] = "Здравствуйте! Есть минута?"
        by_id(changed["config"]["scenario"]["nodes"], "collect")["text"] = "Уточните место отгрузки."
        assert (await client.put("/api/workspace", json={"db": db})).status_code == 200
        edited = env.campaigns.get_campaign(AGRO)
        assert edited.dialog_kb.first_message == "Здравствуйте. Есть минута?"
        assert any("Уточните место отгрузки." in step for step in edited.dialog_kb.script_guidelines)


async def test_put_compiles_custom_campaign_contacts_and_sync(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    sync_port = FakeAgentSync(fail_ids={AGRO})
    env.campaigns.bind_agent_sync(sync_port)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        cid = "wizard-campaign"
        agent = {"id": "agent-custom", "name": "Мария", "role": "Менеджер", "intro": "Добрый день! Мёд?", "speed": "1.01"}
        doc = {"id": "honey-kb", "name": "Условия", "type": "Markdown", "content": "От 50 кг."}
        tool = {"id": "my-quotes", "name": "Котировки", "method": "GET", "mode": "Чтение",
                "url": "/mock-external/quotations", "parameters": '{"crop":"string"}', "query": "crop=Пшеница+4+класс"}
        c = {
            "id": cid, "name": "Закупка мёда", "goal": "Собрать предложения", "agent": agent["id"],
            "contacts": ["w-contact"], "tools": [tool["id"]], "knowledge": [doc["id"]],
            "scenario": {"id": "honey-sc", "name": "Мёд", "nodes": [
                {"id": "end", "type": "Завершение", "data": {"label": "Финал", "text": "Спасибо!"}},
                {"id": "ask", "type": "Диалог", "data": {"label": "Начало", "text": "Подскажите: какой мёд?"}},
                {"id": "tool", "type": "API", "data": {"label": "Котировки", "resource": tool["id"]}},
            ], "edges": [{"id": "x", "source": "ask", "target": "tool", "label": "Есть товар"},
                         {"id": "y", "source": "tool", "target": "end", "label": ""}]},
            "schema": {"fields": [{"id": "owner", "name": "Контакт", "type": "string"}],
                       "groups": [{"id": "honey", "name": "Партии", "fields": [{"id": "kind", "name": "Культура", "type": "string"}]}]},
            "funnel": [{"id": "qualified", "name": "Подходит", "color": "#15803d"}],
            "rules": [{"id": "ready", "priority": 1, "join": "AND",
                       "conditions": [{"field": "intent", "op": "содержит", "value": "перезвон"}],
                       "actions": [{"kind": "Этап", "value": "qualified"}, {"kind": "Проверка", "value": ""}]}],
            "profile": PROFILE, "number": "+74951234567", "zone": "Europe/Moscow", "attempts": 2, "interval": 25, "parallel": 3,
        }
        db["campaigns"].append({"id": cid, "name": "Закупка мёда", "status": "Активна", "activeVersion": "v2"})
        db["agents"].append(agent)
        db["contacts"].append({"id": "w-contact", "name": "Кирилл", "phone": "8 903 111 22 33",
                               "company": "w-comp", "status": "Доступен", "consent": "Да"})
        db["companies"].append({"id": "w-comp", "name": "Пасека", "region": "Рязань"})
        db["voice"]["knowledge"].append(doc)
        db["voice"]["tools"].append(tool)
        db["voice"]["versions"].append({"id": "v2", "config": c, "agent": agent, "knowledge": [doc], "tools": [tool], "phone": db["telephony"][0]})
        by_id(db["campaigns"], AGRO)["status"] = "Активна"

        resp = await client.put("/api/workspace", json={"db": db, "sync_elevenlabs": True})
        assert resp.status_code == 200
        assert resp.json()["sync_errors"] == [AGRO] and sync_port.synced_ids == [cid]
        camp = env.campaigns.get_campaign(cid)
        assert camp.dialog_kb.first_message == "Добрый день. Мёд?"
        assert all(":" not in line and "!" not in line for line in camp.dialog_kb.script_guidelines)
        assert camp.actions[0].url.startswith("http://127.0.0.1:8000/mock-external/quotations?")
        assert camp.funnel_rules.rules[0].next_action == "manager_review"
        contact = env.contacts.find_by_phone("+79031112233", cid)
        assert contact is not None and contact.dialer_eligible

        contact.touch_count = 7
        env.contacts.save_contact(contact)
        db2 = resp.json()["db"]
        by_id(db2["campaigns"], cid)["status"] = "На паузе"
        by_id(db2["contacts"], "w-contact").update(name="Кирилл Сергеевич", consent="Нет")
        assert (await client.put("/api/workspace", json={"db": db2})).status_code == 200
        assert not env.dialer.get_campaign_state(cid)["enabled"]
        updated_contact = env.contacts.find_by_phone("+79031112233", cid)
        assert updated_contact is not None and updated_contact.touch_count == 7 and not updated_contact.dialer_eligible


async def test_aliases_adjacent_turns_and_malformed_422(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    env.calls.save_call(CallRecord(
        attempt_id="alias-call", campaign_id=AGRO, phone="+79037778899",
        axes=CallAxes(tech_status="answered", funnel_stage="Есть товар — узнаём цены"),
        created_at="2026-03-04T09:13:00Z", completed_at="2026-03-04T09:14:00Z",
        transcript=[
            TranscriptTurn(role="agent", text="Как называется компания?", timestamp_sec=1),
            TranscriptTurn(role="user", text="Компания Поле", timestamp_sec=2),
            TranscriptTurn(role="user", text="Объём 80 тонн", timestamp_sec=4),
            TranscriptTurn(role="agent", text="Спасибо", timestamp_sec=5),
        ],
        extracted_fields={"Компания": "Поле"},
        items=[{"Культура": "Пшеница", "volume": 80}],
        provenance={"items[0].volume": ProvenanceEntry(source_type="transcript_quote", quote="80", timestamp_sec=4)},
    ))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        bad_hyd = await client.post("/api/workspace/hydrate", json={"db": {"contacts": "bad"}})
        assert bad_hyd.status_code == 422 and bad_hyd.json()["detail"] == "Некорректная структура рабочей области"

        db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
        attempt = db["voice"]["attempts"]["alias-call"]
        assert [(p["question"], p["answer"]) for p in attempt["path"]] == [
            ("Как называется компания?", "Компания Поле"), ("", "Объём 80 тонн"), ("Спасибо", ""),
        ]
        assert attempt["values"]["supplier_name"] == "Поле"
        assert attempt["items"][0]["values"] == {"crop": "Пшеница", "volume_tons": 80}
        assert attempt["sources"]["item_1volume_tons"] == {"source": "1", "quote": "80"}
        assert by_id(db["calls"], "alias-call")["business"] == "agro4"
        assert re.fullmatch(r"\d+", attempt["sources"]["item_1volume_tons"]["quote"])

        bad_put = await client.put("/api/workspace", json={"db": {"voice": {"drafts": []}}})
        assert bad_put.status_code == 422 and bad_put.json()["detail"] == "Некорректная структура рабочей области"
        by_id(db["voice"]["versions"], by_id(db["campaigns"], AGRO)["activeVersion"])["config"]["zone"] = "Bad/Zone"
        bad_tz = await client.put("/api/workspace", json={"db": db})
        assert bad_tz.status_code == 422 and bad_tz.json()["detail"] == "Некорректная структура рабочей области"


async def test_archived_campaign_history_tool_provenance_and_port_binding(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    env.workspace.bind_telephony_port(env.workspace._telephony_port)
    env.workspace.bind_dialer_port(env.workspace._dialer_port)
    env.calls.save_call(CallRecord(
        attempt_id="arch-call", campaign_id="deleted-camp", phone="+79161234567",
        axes=CallAxes(tech_status="answered", next_action="schedule_date"),
        created_at="2026-03-04T09:13:00Z", completed_at="2026-03-04T09:14:00Z",
        tool_calls=[ToolCallLog(
            tool_call_id="tc_api", tool_name="check_market_quotations", ok=True, http_status=200,
            latency_ms=15, timestamp="2026-03-04T09:13:10Z", parameters={"crop": "Пшеница"}, result={"price": 15000},
            idempotency_key="idem-1",
        )],
        extracted_fields={"supplier_name": "КФХ Поле"},
        provenance={"extracted_fields.supplier_name": ProvenanceEntry(
            source_type="tool_call", tool_call_id="tc_api", quote="КФХ Поле",
        )},
    ))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        res = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()
        db = res["db"]
        assert by_id(db["campaigns"], "deleted-camp")["id"] == "deleted-camp"
        assert by_id(db["calls"], "arch-call")["status"] == "Перезвонить позже"
        attempt = db["voice"]["attempts"]["arch-call"]
        assert attempt["tools"][0]["key"] == "idem-1"


async def test_hydrate_does_not_autofill_new_contact_list_or_resurrect_archived(tmp_path: Path) -> None:
    env = build_workspace_env(tmp_path)
    camp = env.campaigns.get_campaign("agro-procurement-default")
    env.contacts.save_contact(ContactRecord(
        id="cnt-arch-test", campaign_id=camp.id, phone="+79185550011", raw_phone="+79185550011",
        supplier_name="КФХ Рассвет", contact_name="КФХ Рассвет", created_at="2026-12-23T19:00:00Z",
    ))
    seed_db = {
        "contacts": [{"id": "c-arch", "phone": "+79185550011", "name": "КФХ Рассвет", "archived": "1"}],
        "voice": {
            "lists": [
                {"id": "custom-test", "name": "test", "contacts": [], "updated": "2026-12-23T19:00:00"},
                {"id": "base", "name": "Поставщики", "contacts": [], "updated": "2026-12-23T19:00:00"},
            ]
        },
    }
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://test") as client:
        db = (await client.post("/api/workspace/hydrate", json={"db": seed_db})).json()["db"]
    lists = {lst["id"]: lst for lst in db["voice"]["lists"]}
    assert lists["custom-test"]["contacts"] == []
    assert "c-arch" not in lists["base"]["contacts"]
