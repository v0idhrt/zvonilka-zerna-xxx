from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx
from app.main import app

BASELINE_PATH = Path(__file__).resolve().parent / "openapi.baseline.json"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}


def _collect_operations(schema: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    ops: dict[tuple[str, str], dict[str, Any]] = {}
    for path, item in schema.get("paths", {}).items():
        for method, spec in item.items():
            if method.lower() in HTTP_METHODS:
                ops[(method.upper(), path)] = spec
    return ops


def _resolve_ref(schema: dict[str, Any], node: Any) -> Any:
    if isinstance(node, dict) and "$ref" in node:
        ref = str(node["$ref"])
        if ref.startswith("#/components/schemas/"):
            name = ref.split("/")[-1]
            return schema.get("components", {}).get("schemas", {}).get(name, {})
    return node


def _extract_props(schema: dict[str, Any], media_content: dict[str, Any]) -> set[str]:
    json_media = media_content.get("application/json", {})
    s = _resolve_ref(schema, json_media.get("schema", {}))
    if isinstance(s, dict):
        if "items" in s:
            inner = _resolve_ref(schema, s["items"])
            if isinstance(inner, dict):
                return set(inner.get("properties", {}).keys())
        return set(s.get("properties", {}).keys())
    return set()


def test_openapi_55_paths_and_63_operations_frozen() -> None:
    actual = app.openapi()
    if os.environ.get("UPDATE_OPENAPI_BASELINE") == "1":
        BASELINE_PATH.write_text(
            json.dumps(actual, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    baseline = json.loads(BASELINE_PATH.read_text(encoding="utf-8"))

    actual_paths = set(actual.get("paths", {}).keys())
    baseline_paths = set(baseline.get("paths", {}).keys())
    assert len(baseline_paths) == 55
    assert actual_paths == baseline_paths, (
        f"OpenAPI paths drifted! Missing={sorted(baseline_paths - actual_paths)}, "
        f"Extra={sorted(actual_paths - baseline_paths)}"
    )

    actual_ops = _collect_operations(actual)
    baseline_ops = _collect_operations(baseline)
    assert len(baseline_ops) == 63
    assert set(actual_ops.keys()) == set(baseline_ops.keys()), (
        f"HTTP method+path operations drifted! "
        f"Missing={sorted(set(baseline_ops) - set(actual_ops))}, "
        f"Extra={sorted(set(actual_ops) - set(baseline_ops))}"
    )

    for op_key, base_spec in sorted(baseline_ops.items()):
        act_spec = actual_ops[op_key]
        base_params = {(p["name"], p["in"], bool(p.get("required", False))) for p in base_spec.get("parameters", [])}
        act_params = {(p["name"], p["in"], bool(p.get("required", False))) for p in act_spec.get("parameters", [])}
        assert act_params == base_params, f"Parameter drift on {op_key}: {act_params} != {base_params}"

        base_req = _extract_props(baseline, base_spec.get("requestBody", {}).get("content", {}))
        act_req = _extract_props(actual, act_spec.get("requestBody", {}).get("content", {}))
        assert act_req == base_req, f"Request body schema drift on {op_key}: {act_req} != {base_req}"

        base_res = _extract_props(baseline, base_spec.get("responses", {}).get("200", {}).get("content", {}))
        act_res = _extract_props(actual, act_spec.get("responses", {}).get("200", {}).get("content", {}))
        assert act_res == base_res, f"200 response schema drift on {op_key}: {act_res} != {base_res}"


async def test_hidden_openai_models_probe_and_root_health() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        probe = await client.get("/v1/models")
        assert probe.status_code == 200
        assert probe.json() == {"object": "list", "data": []}

        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
