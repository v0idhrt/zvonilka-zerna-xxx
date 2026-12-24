from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.modules.campaigns.public import CampaignConfig, ExternalActionConfig
from app.modules.workspace.domain.constants import AGRO, AGRO_CAMPAIGN_IDS, SCENARIO_NODE_FIELDS, Row
from app.modules.workspace.domain.primitives import (
    index_rows,
    mock_absolute,
    parse_json,
    tool_backend_name,
)


def build_default_scenario(
    campaign: CampaignConfig,
    knowledge: list[str],
    tools: list[str],
) -> Row:
    agro = campaign.id in AGRO_CAMPAIGN_IDS
    nodes: list[Row] = []

    def add_node(node_id: str, kind: str, name: str, x: int, y: int, text: str = "", **extra: Any) -> None:
        nodes.append({"id": node_id, "type": kind, "name": name, "x": x, "y": y, "text": text, **extra})

    add_node("start", "Начало", "Начало", 80, 40)
    add_node("hello", "Диалог", "Приветствие", 80, 165, campaign.dialog_kb.first_message)
    links = [("start", "hello", "")]
    if agro:
        add_node("qualify", "Условие", "Квалификация", 80, 290, "У вас есть зерновые или масличные на продажу?")
        add_node("callback", "Перезвон", "Уточнить дату", -170, 480, "Когда вам перезвонить?")
        add_node("refusal", "Отказ", "Запрет звонков", -420, 480)
        if knowledge:
            add_node("kb", "Знания", "Справочник", 330, 480, resource=knowledge[0])
        add_node("collect", "Сбор данных", "Предложения поставщика", 330, 620, "Уточните культуры, объёмы и цены.")
        links.extend([
            ("hello", "qualify", ""),
            ("qualify", "refusal", "не звоните"),
            ("qualify", "callback", "перезвон"),
            ("qualify", "end", "нет товара"),
            ("qualify", "kb" if knowledge else "collect", "иначе"),
            ("refusal", "end", ""),
            ("callback", "end", ""),
        ])
        if knowledge:
            links.append(("kb", "collect", ""))
        if tools:
            add_node("quotes", "API", "Сверка цен", 330, 760, resource=tools[0])
            links.extend([("collect", "quotes", ""), ("quotes", "end", "успех"), ("quotes", "end", "ошибка")])
        else:
            links.append(("collect", "end", ""))
    else:
        links.append(("hello", "end", ""))
    add_node("end", "Завершение", "Завершение", 80, 900 if agro else 290, "Спасибо за разговор.")
    edges = [
        {"id": f"edge-{i}", "source": source, "target": target, "label": label}
        for i, (source, target, label) in enumerate(links)
    ]
    scenario_id = "agro" if campaign.id == AGRO else ("agro-anna" if agro else f"scenario-{campaign.id}")
    return {"id": scenario_id, "name": campaign.name, "nodes": nodes, "edges": edges}


def parse_headers(value: Any) -> dict[str, str]:
    if isinstance(value, str):
        decoded = parse_json(value)
        if isinstance(decoded, dict):
            value = decoded
        else:
            value = dict(
                (name.strip(), entry.strip())
                for line in value.splitlines()
                if ":" in line
                for name, entry in [line.split(":", 1)]
            )
    return {str(k): str(v) for k, v in (value or {}).items()}


def parse_query(value: str) -> dict[str, Any]:
    decoded = parse_json(value)
    return decoded if isinstance(decoded, dict) else dict(parse_qsl(value.lstrip("?"), keep_blank_values=True))


def merge_url_query(url: str, query: dict[str, Any]) -> str:
    if not query:
        return url
    parts = urlsplit(url)
    merged: dict[str, Any] = dict(parse_qsl(parts.query, keep_blank_values=True))
    merged.update(query)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(merged, doseq=True), parts.fragment))


def build_parameter_schema(tool: Row) -> Row:
    raw = parse_json(tool.get("parameters"))
    if isinstance(raw, dict) and isinstance(raw.get("properties"), dict):
        return raw
    bindings = parse_json(tool.get("bindings"))
    if not isinstance(bindings, dict):
        bindings = {}
    example = parse_json(tool.get("body"))
    if not isinstance(example, dict):
        example = {}
    query = parse_query(tool.get("query", ""))
    properties: Row = {}
    for key, value in {**query, **example, **(raw if isinstance(raw, dict) else {}), **bindings}.items():
        if isinstance(value, dict):
            properties[key] = value
        elif isinstance(value, str) and value in {"string", "number", "integer", "boolean", "object", "array"}:
            properties[key] = {"type": value}
        else:
            kind = {bool: "boolean", int: "integer", float: "number", list: "array"}.get(type(value), "string")
            properties[key] = {"type": kind}
    for line in str(tool.get("parameters") or "").splitlines():
        key, sep, kind = line.partition(":")
        if sep and kind.strip() in {"string", "number", "integer", "boolean", "object", "array"}:
            properties[key.strip()] = {"type": kind.strip()}
    return {"type": "object", "properties": properties}


def compile_tool(tool: Row, previous: dict[str, ExternalActionConfig]) -> ExternalActionConfig:
    name = tool_backend_name(tool)
    existing = previous.get(name)
    write = tool.get("mode") == "Запись"
    url = mock_absolute(tool["url"])
    query = parse_query(tool.get("query", ""))
    if query:
        url = merge_url_query(url, query)
    return ExternalActionConfig(
        name=name,
        description=tool.get("description") or tool.get("name") or name,
        kind="write" if write else "read",
        method=(tool.get("method") or "GET").upper(),
        url=url,
        timeout_ms=int(tool.get("timeout") or tool.get("timeout_ms") or 3000),
        use_idempotency_key=write or bool(tool.get("idempotency")),
        headers=parse_headers(tool.get("headers")) or (existing.headers if existing else {}),
        parameters_schema=build_parameter_schema(tool),
    )


def format_spoken(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(":", " — ").replace("!", ".").replace("...", ".")).strip()


def compile_script(c: Row, agent: Row, docs: list[Row], tools: list[Row]) -> list[str]:
    graph = c.get("scenario", {})
    nodes = index_rows(graph.get("nodes", []))
    edges: dict[str, list[Row]] = defaultdict(list)
    indegree = dict.fromkeys(nodes, 0)
    for edge in graph.get("edges", []):
        if edge["source"] in nodes and edge["target"] in nodes:
            edges[edge["source"]].append(edge)
            indegree[edge["target"]] += 1
    ready = deque(key for key in nodes if indegree[key] == 0)
    order: list[str] = []
    while ready:
        key = ready.popleft()
        order.append(key)
        for edge in edges[key]:
            target = edge["target"]
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)

    tool_names = {tool["id"]: tool_backend_name(tool) for tool in tools}
    doc_names = {doc["id"]: doc.get("name") or doc["id"] for doc in docs}
    steps = [c.get("instructions", ""), agent.get("prompt", "")]
    for key in [*order, *(key for key in nodes if indegree[key])]:
        node = nodes[key]
        kind = node.get("type") or "Диалог"
        props = {**node.get("data", {}), **node}
        name = props.get("name") or props.get("label") or kind
        details = [props.get(field) for field in ("goal", "text", "questions", "answers", "example", "ending")]
        resource = props.get("resource", "")
        if resource in tool_names:
            details.append(f"Вызови инструмент {tool_names[resource]}.")
        if resource in doc_names:
            details.append(f"Сверь ответ со справочником «{doc_names[resource]}».")
        if kind == "Перезвон":
            details.append("Согласуй удобную дату и время перезвона.")
        elif kind == "Отказ":
            details.append("Прими отказ, не настаивай и спокойно заверши разговор.")
        elif kind == "Завершение":
            details.append("Попрощайся и заверши звонок.")
        for edge in edges[key]:
            target = nodes[edge["target"]]
            label = edge.get("label") or ""
            target_name = target.get("name") or target.get("data", {}).get("label") or target["id"]
            if label:
                details.append(f"Если «{label}», перейди к шагу «{target_name}».")
            else:
                details.append(f"Затем перейди к шагу «{target_name}».")
        steps.append(" — ".join([name, *[str(v) for v in details if v]]))
    return [format_spoken(step) for step in steps if step.strip()]


def resolve_intro(c: Row, agent: Row) -> str:
    for node in c.get("scenario", {}).get("nodes", []):
        text = node.get("text") or node.get("data", {}).get("text")
        if text:
            return agent.get("intro") or text
    return agent.get("intro") or "Здравствуйте. Удобно сейчас говорить?"


def scenario_content(c: Row) -> tuple[dict[str, Row], list[tuple[str, str, str]]]:
    scenario = c.get("scenario", {})
    nodes: dict[str, Row] = {}
    for node in scenario.get("nodes", []):
        data = {**node.get("data", {}), **node}
        nodes[node["id"]] = {key: data.get(key) for key in SCENARIO_NODE_FIELDS}
    edges = sorted((edge["source"], edge["target"], edge.get("label") or "") for edge in scenario.get("edges", []))
    return nodes, edges
