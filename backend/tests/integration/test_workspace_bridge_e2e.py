from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

import httpx

from app.bootstrap.container import RuntimeContainer
from app.modules.calls.public import CallRecord, ProvenanceEntry, TranscriptTurn
from app.modules.contacts.public import ContactRecord
from app.modules.workspace.public import AGRO, PROFILE


def by_id(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    return next(row for row in rows if row["id"] == key)


async def test_workspace_hydrate_poll_and_save(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
    tmp_path: Path,
) -> None:
    camp = container.campaigns.get_campaign(AGRO)
    camp.elevenlabs_agent_id = "agro-existing-agent"
    container.campaigns_repo.save(camp)
    script = camp.dialog_kb.script_guidelines[:]
    objections = dict(camp.dialog_kb.objection_handlers)
    container.settings_manager.settings.voximplant_caller_id = "+74951234567"
    container.contacts.save_contact(
        ContactRecord(
            id="persisted-contact",
            phone="+79991112233",
            raw_phone="8 (999) 111-22-33",
            created_at="2026-03-04T08:13:00Z",
            supplier_name="ООО «Агро-Юг»",
            contact_name="Иван",
            region="Краснодарский край",
            retry_count=2,
            touch_count=4,
        )
    )

    initial = (await client.get("/api/workspace")).json()
    assert initial["initialized"] is False and initial["db"] is None
    assert by_id(initial["overlay"]["campaigns"], AGRO)["activeVersion"]
    assert not (container.json_store.runtime_dir / "ui_workspace.json").exists()

    sim_res = await client.post("/api/calls/simulate", json={"scenario": "agro_multi_item_correction"})
    assert sim_res.status_code == 200
    attempt_id = sim_res.json()["attempt_id"]
    call = container.calls.get_call(attempt_id)
    assert call is not None
    call.elevenlabs_conversation_id = "recorded-conversation"
    call.created_at = "2026-03-04T09:13:07Z"
    call.completed_at = "2026-03-04T09:15:07Z"
    container.calls.save_call(call)
    refusal_call = (await client.post("/api/calls/simulate", json={"scenario": "refusal_do_not_call"})).json()

    hydrate_res = await client.post(
        "/api/workspace/hydrate",
        json={
            "db": {
                "contacts": [{"id": "frontend-contact", "name": "Импорт", "phone": "8 (999) 111-22-33"}],
                "settings": [{"id": "kept", "name": "Настройки клиента"}],
            }
        },
    )
    assert hydrate_res.status_code == 200, hydrate_res.text
    data = hydrate_res.json()
    assert data["ok"] and data["initialized"]
    db = data["db"]
    voice = db["voice"]
    assert db["settings"][0]["id"] == "kept"
    assert json.loads((container.json_store.runtime_dir / "ui_workspace.json").read_text()) == db
    row = by_id(db["campaigns"], AGRO)
    version = by_id(voice["versions"], row["activeVersion"])
    assert version["config"]["schema"]["groups"][0]["id"] == "offers"
    assert by_id(db["agents"], "agent-yugagro")["intro"] == camp.dialog_kb.first_message
    assert version["phone"] == by_id(db["telephony"], PROFILE)
    assert version["phone"]["name"] == "+74951234567"

    shown = by_id(db["calls"], attempt_id)
    assert shown["recordingUrl"] == f"/api/calls/{attempt_id}/audio"
    assert shown["created"] == "2026-03-04T12:13:07" and shown["updated"] == "2026-03-04T12:15:07"
    assert shown["contact"] == "frontend-contact"
    attempt = voice["attempts"][attempt_id]
    assert attempt["technical"] == "answered" and attempt["post"] == "done"
    result = next(r for r in voice["results"] if r["call"] == attempt_id)
    assert len(result["items"]) >= 2
    evidence = [src for src in result["sources"].values() if not src["source"].startswith("api-")]
    assert evidence
    for src in evidence:
        answer = attempt["path"][int(src["source"])]["answer"]
        assert src["quote"] in answer
        if src["quote"].strip().isdigit():
            assert src["quote"].strip() in re.findall(r"[0-9]+", answer)
    refusal = next(ref for ref in voice["refusals"] if ref["call"] == refusal_call["attempt_id"])
    assert refusal["decision"] == "refused_do_not_call"

    container.calls.save_call(
        CallRecord(
            attempt_id="live-backend",
            campaign_id=AGRO,
            phone="+79992223344",
            created_at="2026-03-04T09:16:00Z",
            axes={"tech_status": "ringing"},
        )
    )
    polled = (await client.get("/api/workspace")).json()
    assert polled["meta"] == {
        "elevenlabs_configured": False,
        "voximplant_configured": False,
        "asterisk_configured": False,
        "telephony_provider": "voximplant_ru",
        "active_calls": 1,
    }
    assert by_id(polled["db"]["calls"], "live-backend")["live"] == "1"

    db = polled["db"]
    by_id(db["campaigns"], AGRO)["status"] = "Активна"
    version = by_id(db["voice"]["versions"], row["activeVersion"])
    version["config"]["parallel"] = 4
    version["knowledge"][0]["name"] = "Обновлённое название справочника"
    by_id(db["voice"]["refusals"], refusal["id"])["checked"] = "Проверено"
    saved = await client.put("/api/workspace", json={"db": db})
    assert saved.status_code == 200 and saved.json()["ok"]
    assert container.dialer.get_campaign_state(AGRO)["concurrency"] == 4
    assert container.dialer.get_campaign_state(AGRO)["enabled"]
    assert container.calls.list_refusals()[0].review_status == "confirmed_stop"

    reloaded = RuntimeContainer(runtime_dir=tmp_path / "runtime", env_path=tmp_path / ".env", load_process_env=False)
    rcamp = reloaded.campaigns.get_campaign(AGRO)
    assert rcamp.elevenlabs_agent_id == "agro-existing-agent"
    assert rcamp.dialog_kb.script_guidelines == script and rcamp.dialog_kb.objection_handlers == objections
    assert rcamp.dialog_kb.kb_documents[0].title == "Обновлённое название справочника"

    db = saved.json()["db"]
    changed = by_id(db["voice"]["versions"], row["activeVersion"])
    changed["agent"]["intro"] = "Здравствуйте! Есть минута?"
    by_id(changed["config"]["scenario"]["nodes"], "collect")["text"] = "Уточните место отгрузки."
    assert (await client.put("/api/workspace", json={"db": db})).status_code == 200
    edited = container.campaigns.get_campaign(AGRO)
    assert edited.dialog_kb.first_message == "Здравствуйте. Есть минута?"
    assert any("Уточните место отгрузки." in step for step in edited.dialog_kb.script_guidelines)


async def test_put_compiles_frontend_campaign_and_executes_it(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
    campaign_id = "wizard-campaign"
    row = {"id": campaign_id, "name": "Закупка мёда", "status": "Активна", "activeVersion": "published-v2"}
    agent = {"id": "agent-custom", "name": "Мария", "role": "Менеджер", "intro": "Добрый день! Вы продаёте мёд?", "speed": "1.01"}
    doc = {"id": "honey-kb", "name": "Условия закупки", "type": "Markdown", "content": "Принимаем гречишный мёд от 50 кг."}
    tool = {
        "id": "my-quotations",
        "name": "Котировки",
        "method": "GET",
        "mode": "Чтение",
        "url": "/mock-external/quotations",
        "parameters": '{"crop":"string"}',
        "query": "crop=Пшеница+4+класс",
        "timeout": "2500",
    }
    nodes = [
        {"id": "end", "type": "Завершение", "position": {"x": 10, "y": 120}, "data": {"label": "Финал", "text": "Спасибо!"}},
        {"id": "ask", "type": "Диалог", "position": {"x": 10, "y": 30}, "data": {"label": "Начало", "text": "Подскажите: какой мёд продаёте?"}},
        {"id": "tool", "type": "API", "position": {"x": 10, "y": 70}, "data": {"label": "Котировки", "resource": tool["id"]}},
    ]
    c = {
        "id": campaign_id,
        "name": row["name"],
        "goal": "Собрать предложения и объёмы",
        "agent": agent["id"],
        "contacts": ["wizard-contact"],
        "tools": [tool["id"]],
        "knowledge": [doc["id"]],
        "scenario": {
            "id": "honey-scenario",
            "name": "Закупка мёда",
            "nodes": nodes,
            "edges": [{"id": "x", "source": "ask", "target": "tool", "label": "Есть товар"}, {"id": "y", "source": "tool", "target": "end", "label": ""}],
        },
        "schema": {
            "fields": [{"id": "owner", "name": "Контакт", "type": "string"}],
            "groups": [{"id": "honey", "name": "Партии", "fields": [{"id": "kind", "name": "Культура", "type": "string", "required": True}, {"id": "size", "name": "Объём", "type": "number"}]}],
        },
        "funnel": [{"id": "qualified", "name": "Подходит", "color": "#15803d"}],
        "rules": [
            {
                "id": "ready",
                "priority": 1,
                "join": "AND",
                "conditions": [{"field": "intent", "op": "содержит", "value": "перезвон"}],
                "actions": [{"kind": "Этап", "value": "qualified"}, {"kind": "Проверка", "value": ""}],
            }
        ],
        "profile": PROFILE,
        "number": "+74951234567",
        "zone": "Europe/Moscow",
        "start": "08:00",
        "end": "20:00",
        "attempts": 2,
        "interval": 25,
        "parallel": 3,
    }
    db["campaigns"].append(row)
    db["agents"].append(agent)
    db["contacts"].append({"id": "wizard-contact", "name": "Кирилл", "phone": "8 903 111 22 33", "company": "wizard-company", "status": "Доступен", "consent": "Да"})
    db["companies"].append({"id": "wizard-company", "name": "Пасека", "region": "Рязанская область"})
    db["voice"]["knowledge"].append(doc)
    db["voice"]["tools"].append(tool)
    db["voice"]["versions"].append({"id": row["activeVersion"], "config": c, "agent": agent, "knowledge": [doc], "tools": [tool], "phone": db["telephony"][0]})

    res = await client.put("/api/workspace", json={"db": db})
    assert res.status_code == 200, res.text
    camp = container.campaigns.get_campaign(campaign_id)
    assert camp.dialog_kb.agent_name == "Мария" and camp.schema_config.items_table.name == "honey"
    assert container.dialer.get_campaign_state(campaign_id)["enabled"]

    sim = await client.post("/api/calls/simulate", json={"scenario": "callback_evening", "campaign_id": campaign_id})
    assert sim.status_code == 200 and sim.json()["axes"]["next_action"] == "manager_review"
    exec_res = await client.post("/api/tools/execute", json={"campaign_id": campaign_id, "tool_name": camp.actions[0].name})
    assert exec_res.status_code == 200 and exec_res.json()["result"]["requested_crop"] == "Пшеница 4 класс"


async def test_workspace_aliases_and_adjacent_transcript_turns(
    client: httpx.AsyncClient,
    container: RuntimeContainer,
) -> None:
    container.calls.save_call(
        CallRecord(
            attempt_id="alias-call",
            campaign_id=AGRO,
            phone="+79037778899",
            axes={"tech_status": "answered", "funnel_stage": "Есть товар — узнаём цены"},
            created_at="2026-03-04T09:13:00Z",
            completed_at="2026-03-04T09:14:00Z",
            transcript=[
                TranscriptTurn(role="agent", text="Как называется компания?", timestamp_sec=1),
                TranscriptTurn(role="user", text="Компания Поле", timestamp_sec=2),
                TranscriptTurn(role="user", text="Объём 80 тонн", timestamp_sec=4),
                TranscriptTurn(role="agent", text="Спасибо", timestamp_sec=5),
            ],
            extracted_fields={"Компания": "Поле"},
            items=[{"Культура": "Пшеница", "volume": 80}],
            provenance={"items[0].volume": ProvenanceEntry(source_type="transcript_quote", quote="80", timestamp_sec=4)},
        )
    )
    db = (await client.post("/api/workspace/hydrate", json={"db": {}})).json()["db"]
    attempt = db["voice"]["attempts"]["alias-call"]
    assert [(p["question"], p["answer"]) for p in attempt["path"]] == [
        ("Как называется компания?", "Компания Поле"),
        ("", "Объём 80 тонн"),
        ("Спасибо", ""),
    ]
    assert attempt["values"]["supplier_name"] == "Поле"
    assert attempt["items"][0]["values"] == {"crop": "Пшеница", "volume_tons": 80}
