from __future__ import annotations

from app.modules.campaigns.public import CampaignConfig, SchemaField
from app.modules.workspace.domain.constants import (
    ACTIVE_STATUSES,
    AGRO,
    AGRO_ANNA,
    AGRO_CAMPAIGN_IDS,
    ASTERISK_MOBILE_PROFILE,
    ASTERISK_PROFILE,
    COLORS,
    KB_FORMAT_TO_UI,
    PROFILE,
    Row,
)
from app.modules.workspace.domain.primitives import (
    index_rows,
    local_time,
    resource_id,
    select_resources,
    to_json,
    tool_backend_name,
)
from app.modules.workspace.domain.scenario_compiler import build_default_scenario


def project_field(field: SchemaField, existing: Row) -> Row:
    return {
        **existing, "id": field.name, "name": field.label, "type": field.type,
        "required": field.required, "options": ",".join(field.enum_values or []),
        "description": field.description or "",
    }


def project_fields(fields: list[SchemaField], existing: list[Row]) -> list[Row]:
    by_id = index_rows(existing)
    return [project_field(field, by_id.get(field.name, {})) for field in fields]


def _project_agent(
    camp: CampaignConfig, c: Row, old_version: Row, agent_rows: dict[str, Row],
    *, default_voice_id: str, default_tts_speed: float, now: str,
) -> tuple[str, Row]:
    dkb = camp.dialog_kb
    agent_id = (
        "agent-yugagro"
        if camp.id == AGRO
        else "agent-yugagro-anna"
        if camp.id == AGRO_ANNA
        else c.get("agent") or f"agent-{camp.id}"
    )
    current_agent = agent_rows.get(agent_id, {})
    base_agent = old_version.get("agent") or current_agent
    resolved_voice = (
        dkb.voice_id
        or (current_agent.get("voice") if camp.id != AGRO else "")
        or default_voice_id
        or "Александр (Kryukov)"
    )
    default_portrait = "2" if camp.id == AGRO_ANNA else "1"
    agent = {
        **base_agent,
        "id": agent_id, "name": dkb.agent_name or "Александр", "role": dkb.role, "company": dkb.company_name,
        "voice": resolved_voice,
        "voiceId": dkb.voice_id or base_agent.get("voiceId") or "",
        "gender": dkb.agent_gender or base_agent.get("gender") or "",
        "lang": "ru-RU", "speed": str(dkb.tts_speed if dkb.tts_speed is not None else default_tts_speed),
        "stability": str(dkb.tts_stability) if dkb.tts_stability is not None else base_agent.get("stability", ""),
        "similarityBoost": (
            str(dkb.tts_similarity_boost)
            if dkb.tts_similarity_boost is not None
            else base_agent.get("similarityBoost", "")
        ),
        "filterPreset": dkb.filter_preset or base_agent.get("filterPreset", ""),
        "roomReverb": dkb.room_reverb or base_agent.get("roomReverb", ""),
        "distance": str(dkb.audio_distance) if dkb.audio_distance is not None else base_agent.get("distance", ""),
        "bgSound": dkb.bg_sound or base_agent.get("bgSound", ""),
        "bgVolume": str(dkb.bg_volume) if dkb.bg_volume is not None else base_agent.get("bgVolume", ""),
        "gainDb": str(dkb.gain_db) if dkb.gain_db is not None else base_agent.get("gainDb", ""),
        "status": "Готов", "intro": dkb.first_message, "portrait": current_agent.get("portrait") or default_portrait,
        "created": current_agent.get("created") or now, "updated": current_agent.get("updated") or now,
    }
    if not current_agent or camp.id in AGRO_CAMPAIGN_IDS or current_agent == old_version.get("agent"):
        agent_rows[agent_id] = agent
    return agent_id, agent


def _project_knowledge(
    camp: CampaignConfig, c: Row, old_version: Row, knowledge_rows: dict[str, Row], camp_updated: str,
) -> list[Row]:
    old_docs = {
        k.get("backendId", k["id"]): k
        for k in select_resources(c.get("knowledge", []), list(knowledge_rows.values()), old_version.get("knowledge", []))
    }
    docs: list[Row] = []
    for doc in camp.dialog_kb.kb_documents:
        old_doc = old_docs.get(doc.id, {})
        doc_id = old_doc.get("id") or resource_id(knowledge_rows, camp.id, doc.id, "backendId")
        resource = {
            **old_doc, "id": doc_id, "backendId": doc.id, "campaign": camp.id, "name": doc.title,
            "type": KB_FORMAT_TO_UI[doc.format], "content": doc.content,
            "updated": old_doc.get("updated") or camp_updated,
        }
        if doc_id not in knowledge_rows or knowledge_rows[doc_id] == old_doc:
            knowledge_rows[doc_id] = resource
        docs.append(resource)
    return docs


def _project_tools(
    camp: CampaignConfig, c: Row, old_version: Row, tool_rows: dict[str, Row], camp_updated: str,
) -> list[Row]:
    old_tools = {
        tool_backend_name(t): t
        for t in select_resources(c.get("tools", []), list(tool_rows.values()), old_version.get("tools", []))
    }
    tools: list[Row] = []
    for action in camp.actions:
        old_tool = old_tools.get(action.name, {})
        tool_id = old_tool.get("id") or resource_id(tool_rows, camp.id, action.name, "backendName")
        default_query = "crop=Пшеница 3 класс" if action.name == "check_market_quotations" else ""
        default_body = (
            to_json({"supplier_name": "КФХ Колос", "crop": "Пшеница 3 класс", "volume_tons": 300, "slot_time": "10:00"})
            if action.name == "reserve_elevator_slot"
            else ""
        )
        resource = {
            **old_tool, "id": tool_id, "backendName": action.name, "campaign": camp.id,
            "name": old_tool.get("name") or action.name, "description": action.description,
            "mode": "Запись" if action.kind == "write" else "Чтение", "method": action.method,
            "url": action.url, "timeout": str(action.timeout_ms), "parameters": to_json(action.parameters_schema),
            "query": old_tool.get("query") or default_query, "body": old_tool.get("body") or default_body,
            "headers": ", ".join(action.headers), "idempotency": "1" if action.use_idempotency_key else "",
            "updated": old_tool.get("updated") or camp_updated,
        }
        if tool_id not in tool_rows or tool_rows[tool_id] == old_tool:
            tool_rows[tool_id] = resource
        tools.append(resource)
    return tools


def _project_schema_and_funnel(camp: CampaignConfig, c: Row) -> tuple[Row, list[Row]]:
    old_schema = c.get("schema", {})
    table = camp.schema_config.items_table
    groups: list[Row] = []
    if table:
        previous_groups = index_rows(old_schema.get("groups", []))
        existing = previous_groups.get(table.name, {})
        groups = [
            {"id": table.name, "name": table.label, "fields": project_fields(table.columns, existing.get("fields", []))}
        ]
        groups.extend(group for key, group in previous_groups.items() if key != table.name)
    prior_stages = {stage["name"]: stage for stage in c.get("funnel", [])}
    funnel = [
        {
            "id": f"agro{i}" if camp.id == AGRO else (f"anna{i}" if camp.id == AGRO_ANNA else f"stage-{i}"),
            "color": COLORS[i % len(COLORS)],
            "final": i in (0, 4) and camp.id in AGRO_CAMPAIGN_IDS,
            **prior_stages.get(name, {}),
            "name": name,
        }
        for i, name in enumerate(camp.funnel_rules.stages)
    ]
    schema = {"fields": project_fields(camp.schema_config.fields, old_schema.get("fields", [])), "groups": groups}
    return schema, funnel


def _build_campaign_config(
    camp: CampaignConfig, c: Row, agent_id: str, docs: list[Row], tools: list[Row], dialer_state: Row,
) -> Row:
    schema, funnel = _project_schema_and_funnel(camp, c)
    knowledge = [doc["id"] for doc in docs]
    tool_ids = [tool["id"] for tool in tools]
    delivery = camp.delivery
    provider = delivery.provider
    mobile = provider == ASTERISK_MOBILE_PROFILE
    return {
        **c, "id": camp.id, "name": camp.name, "goal": camp.dialog_kb.goal, "agent": agent_id,
        "description": c.get("description", ""),
        "expected": c.get("expected", "Предложения поставщиков" if camp.id in AGRO_CAMPAIGN_IDS else ""),
        "instructions": c.get("instructions", ""), "contacts": list(c.get("contacts", [])),
        "scenario": c.get("scenario") or build_default_scenario(camp, knowledge, tool_ids),
        "schema": schema, "funnel": funnel, "rules": c.get("rules", []),
        "knowledge": knowledge, "tools": tool_ids,
        "profile": PROFILE if provider == PROFILE else provider,
        "telephonyProvider": provider,
        "number": "" if mobile else delivery.caller_id, "zone": delivery.timezone,
        "start": delivery.work_window_start, "end": delivery.work_window_end,
        "parallel": 1 if mobile else dialer_state["concurrency"], "attempts": delivery.max_retries + 1,
        "interval": delivery.retry_interval_minutes, "silenceSeconds": delivery.silence_hangup_seconds,
        "postCallWebhook": delivery.post_call_webhook_url or "", "serverId": c.get("serverId") or camp.id,
        "schedule": c.get("schedule", ""), "stop": c.get("stop", ""),
    }


def project_campaign(
    camp: CampaignConfig, db: Row, rows: dict[str, dict[str, Row]], versions: dict[str, Row],
    phone: Row, now: str, *, dialer_state: Row, default_voice_id: str, default_tts_speed: float,
) -> Row:
    voice = db["voice"]
    row = rows["campaigns"].get(camp.id, {})
    old_version = versions.get(row.get("activeVersion"), {})
    c = old_version.get("config") or voice["drafts"].get(camp.id) or {}
    agent_id, agent = _project_agent(
        camp, c, old_version, rows["agents"],
        default_voice_id=default_voice_id, default_tts_speed=default_tts_speed, now=now,
    )
    camp_updated = local_time(camp.updated_at, camp.delivery.timezone) if getattr(camp, "updated_at", None) else now
    docs = _project_knowledge(camp, c, old_version, rows["knowledge"], camp_updated)
    tools = _project_tools(camp, c, old_version, rows["tools"], camp_updated)
    config = _build_campaign_config(camp, c, agent_id, docs, tools, dialer_state)
    version_id = old_version.get("id") or f"backend-{camp.id}-v1"
    version = {
        "id": version_id, "config": config, "agent": agent, "phone": dict(phone),
        "created": old_version.get("created") or now, "knowledge": docs, "tools": tools,
    }
    versions[version_id] = version
    status = row.get("status", "На паузе")
    if dialer_state["enabled"] and status not in ACTIVE_STATUSES:
        status = "Активна"
    elif not dialer_state["enabled"] and status in ACTIVE_STATUSES:
        status = "На паузе"
    rows["campaigns"][camp.id] = {
        **row, "id": camp.id, "name": camp.name, "goal": camp.dialog_kb.goal, "agent": agent_id,
        "status": status, "activeVersion": version_id, "created": row.get("created") or now,
        "updated": row.get("updated") or now, "parallel": str(config["parallel"]),
    }
    if config["scenario"]["id"] not in index_rows(voice["scenarios"]):
        voice["scenarios"].append({**config["scenario"], "version": 1})
    if config["scenario"]["id"] not in index_rows(voice["published"]):
        voice["published"].append({**config["scenario"], "version": 1})
    return version
