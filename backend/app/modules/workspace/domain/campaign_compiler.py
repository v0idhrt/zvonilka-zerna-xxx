from __future__ import annotations

from zoneinfo import ZoneInfo

from app.modules.campaigns.public import CampaignConfig, SchemaField
from app.modules.workspace.domain.constants import (
    AGRO,
    AGRO_CAMPAIGN_IDS,
    ASTERISK_MOBILE_PROFILE,
    ASTERISK_PROFILE,
    NEXT_ACTIONS,
    PROFILE,
    UI_TYPE_TO_KB_FORMAT,
    Row,
)
from app.modules.workspace.domain.primitives import (
    active_config,
    compile_agent_audio_fields,
    index_rows,
    select_resources,
    valid_voice_id,
)
from app.modules.workspace.domain.scenario_compiler import (
    build_default_scenario,
    compile_script,
    compile_tool,
    format_spoken,
    resolve_intro,
    scenario_content,
)


def resolve_delivery_provider(c: Row, previous: CampaignConfig | None) -> str:
    c_deliv = c.get("delivery") if isinstance(c.get("delivery"), dict) else {}
    top_level = (c.get("telephonyProvider"), c.get("profile"))
    nested = (c_deliv.get("provider"),)
    for candidates in (top_level, nested):
        if any(value == ASTERISK_MOBILE_PROFILE for value in candidates):
            return ASTERISK_MOBILE_PROFILE
        if any(value == ASTERISK_PROFILE for value in candidates):
            return ASTERISK_PROFILE
        if any(value == PROFILE for value in candidates):
            return PROFILE
    if previous is not None and previous.delivery.provider in {ASTERISK_MOBILE_PROFILE, ASTERISK_PROFILE}:
        return previous.delivery.provider
    return PROFILE


def compile_schema_field(field: Row) -> SchemaField:
    options = field.get("options") or []
    if isinstance(options, str):
        options = [opt.strip() for opt in options.split(",") if opt.strip()]
    return SchemaField(
        name=field["id"],
        label=field["name"],
        type=field.get("type", "string"),
        required=bool(field.get("required")),
        enum_values=options or None,
        description=field.get("description") or None,
    )


def compile_rules(c: Row) -> list[Row]:
    stages = index_rows(c.get("funnel", []))
    rules: list[Row] = []
    ordered = sorted(c.get("rules", []), key=lambda rule: (not rule.get("conditions"), -int(rule.get("priority", 0))))
    for rule in ordered:
        actions = {a["kind"]: a.get("value", "") for a in rule.get("actions", [])}
        stage = stages.get(actions.get("Этап"), {})
        next_action = next((v for k, v in NEXT_ACTIONS.items() if k in actions), stage.get("action") or "complete")
        decision = (
            "refused_do_not_call"
            if "Запретить звонки" in actions
            else "refused_non_target"
            if "Нецелевой" in actions
            else None
        )
        rules.append({
            "id": rule["id"],
            "description": rule.get("name", ""),
            "condition": "",
            "conditions": rule.get("conditions", []),
            "join": rule.get("join", "AND"),
            "target_stage": stage.get("name", ""),
            "next_action": next_action,
            "decision": decision,
        })
    for stage in stages.values():
        if stage.get("condition"):
            rules.append({
                "id": f"stage-{stage['id']}",
                "description": stage.get("description", ""),
                "condition": "",
                "conditions": [{"field": "intent", "op": "содержит", "value": stage["condition"]}],
                "target_stage": stage["name"],
                "next_action": stage.get("action") or "complete",
            })
    return rules


def _is_dialog_untouched(
    c: Row,
    script: list[str],
    intro: str,
    goal: str,
    previous: CampaignConfig | None,
    baseline_db: Row | None,
) -> bool:
    if previous is None:
        return False
    previous_kb = previous.dialog_kb
    baseline = baseline_db or {}
    old_row = index_rows(baseline.get("campaigns", [])).get(c["id"])
    if old_row:
        old_voice = baseline["voice"]
        old_c, old_v = active_config(baseline, old_row, index_rows(old_voice["versions"]))
        old_agent = old_v.get("agent") or index_rows(baseline["agents"]).get(old_c.get("agent"), {})
        old_docs = select_resources(old_c.get("knowledge", []), old_voice["knowledge"], old_v.get("knowledge", []))
        old_tools = select_resources(old_c.get("tools", []), old_voice["tools"], old_v.get("tools", []))
        same_scenario = (
            scenario_content(c) == scenario_content(old_c)
            if c["id"] in AGRO_CAMPAIGN_IDS
            else script == compile_script(old_c, old_agent, old_docs, old_tools)
        )
        return (
            same_scenario
            and goal in (old_c.get("goal"), previous_kb.goal)
            and intro in (resolve_intro(old_c, old_agent), previous_kb.first_message)
        )
    if c["id"] in AGRO_CAMPAIGN_IDS:
        seed = build_default_scenario(previous, c.get("knowledge", []), c.get("tools", []))
        return goal == previous_kb.goal and intro == previous_kb.first_message and c.get("scenario") == seed
    return False


def _compile_delivery(
    c: Row,
    version: Row,
    db: Row,
    previous: CampaignConfig | None,
    default_caller_id: str,
) -> Row:
    delivery = previous.delivery.model_dump() if previous else {}
    provider = resolve_delivery_provider(c, previous)
    profile = index_rows(db["telephony"]).get(provider) or version.get("phone") or {}
    caller_id = (
        ""
        if provider == ASTERISK_MOBILE_PROFILE
        else c.get("number") or profile.get("name") or default_caller_id
    )
    zone = c.get("zone") or "Europe/Moscow"
    ZoneInfo(zone)
    c_deliv = c.get("delivery") if isinstance(c.get("delivery"), dict) else {}
    raw_attempts = c.get("attempts")
    resolved_max_retries = (
        int(c_deliv["max_retries"])
        if "max_retries" in c_deliv and c_deliv["max_retries"] is not None
        else max(0, int(raw_attempts) - 1)
        if raw_attempts is not None
        else 3
    )
    resolved_silence = int(
        c.get("silenceSeconds")
        or c_deliv.get("silence_hangup_seconds")
        or delivery.get("silence_hangup_seconds")
        or 8
    )
    resolved_webhook = (
        c.get("postCallWebhook")
        if c.get("postCallWebhook") is not None
        else c_deliv.get("post_call_webhook_url", delivery.get("post_call_webhook_url"))
    )
    delivery.update(
        provider=provider,
        caller_id=caller_id,
        timezone=zone,
        work_window_start=c.get("start") or "09:00",
        work_window_end=c.get("end") or "20:00",
        max_retries=resolved_max_retries,
        retry_interval_minutes=int(c.get("interval") if c.get("interval") is not None else 30),
        silence_hangup_seconds=resolved_silence,
        post_call_webhook_url=(str(resolved_webhook).strip() or None) if resolved_webhook else None,
    )
    return delivery


def _compile_dialog_kb(
    c: Row,
    agent: Row,
    docs: list[Row],
    goal: str,
    intro: str,
    script: list[str],
    untouched: bool,
    previous: CampaignConfig | None,
    *,
    default_voice_id: str,
    default_tts_speed: float,
) -> Row:
    previous_kb = previous.dialog_kb if previous else None
    raw_voice = agent.get("voiceId") or agent.get("voice")
    voice_id = (
        valid_voice_id(raw_voice) or (previous_kb.voice_id if previous_kb else None)
        if c["id"] != AGRO or raw_voice != default_voice_id
        else None
    )
    tts_speed = (
        float(agent["speed"])
        if agent.get("speed") and (c["id"] != AGRO or float(agent["speed"]) != default_tts_speed)
        else (previous_kb.tts_speed if previous_kb and c["id"] != AGRO else None)
    )
    return {
        "agent_name": agent.get("name") or (previous_kb.agent_name if previous_kb else "Александр"),
        "role": agent.get("role") or (previous_kb.role if previous_kb else "Менеджер"),
        "company_name": agent.get("company") or (previous_kb.company_name if previous_kb else c["name"]),
        "goal": goal,
        "first_message": previous_kb.first_message if untouched and previous_kb else format_spoken(intro),
        "script_guidelines": previous_kb.script_guidelines if untouched and previous_kb else script,
        "objection_handlers": previous_kb.objection_handlers if untouched and previous_kb else {},
        "voice_id": voice_id,
        "tts_speed": tts_speed,
        **compile_agent_audio_fields(agent, previous_kb),
        "kb_documents": [
            {
                "id": doc.get("backendId") or doc["id"],
                "title": doc.get("name") or doc["id"],
                "format": UI_TYPE_TO_KB_FORMAT.get(doc.get("type", "").lower(), "text"),
                "content": doc.get("content", ""),
            }
            for doc in docs
        ],
    }


def compile_campaign(
    c: Row,
    version: Row,
    db: Row,
    previous: CampaignConfig | None,
    baseline_db: Row | None,
    *,
    default_caller_id: str,
    default_voice_id: str,
    default_tts_speed: float,
) -> CampaignConfig:
    voice = db["voice"]
    agent = version.get("agent") or index_rows(db["agents"]).get(c.get("agent"), {})
    docs = select_resources(c.get("knowledge", []), voice["knowledge"], version.get("knowledge", []))
    tools = select_resources(c.get("tools", []), voice["tools"], version.get("tools", []))
    script = compile_script(c, agent, docs, tools)
    intro = resolve_intro(c, agent)
    goal = c.get("goal") or agent.get("goal") or c["name"]
    untouched = _is_dialog_untouched(c, script, intro, goal, previous, baseline_db)
    schema = c.get("schema", {})
    group = next(iter(schema.get("groups", [])), None)
    delivery = _compile_delivery(c, version, db, previous, default_caller_id)
    native_rules = [rule for rule in previous.funnel_rules.rules if rule.conditions is None] if previous else []
    stages = [f["name"] for f in c.get("funnel", [])]
    previous_actions = {action.name: action for action in previous.actions} if previous else {}
    return CampaignConfig(
        id=c["id"],
        name=c["name"],
        elevenlabs_agent_id=previous.elevenlabs_agent_id if previous else None,
        last_synced_at=previous.last_synced_at if previous else None,
        dialog_kb=_compile_dialog_kb(
            c,
            agent,
            docs,
            goal,
            intro,
            script,
            untouched,
            previous,
            default_voice_id=default_voice_id,
            default_tts_speed=default_tts_speed,
        ),
        schema_config={
            "fields": [compile_schema_field(f) for f in schema.get("fields", [])],
            "items_table": (
                {"name": group["id"], "label": group["name"], "columns": [compile_schema_field(f) for f in group["fields"]]}
                if group
                else None
            ),
        },
        funnel_rules={
            "stages": stages,
            "rules": [*(r for r in native_rules if r.target_stage in stages), *compile_rules(c)],
        },
        actions=[compile_tool(tool, previous_actions) for tool in tools if tool.get("url")],
        delivery=delivery,
    )
