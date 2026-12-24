from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.modules.speech.public import normalize_phone_e164
from app.modules.workspace.domain.constants import (
    BUILTIN_TOOL_NAMES,
    DB_ROWS,
    VOICE_ROWS,
    Row,
)


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def parse_json(text: Any) -> Any:
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except ValueError:
        return None


def index_rows(rows: list[Row]) -> dict[str, Row]:
    return {row["id"]: row for row in rows}


def upsert_row(rows: dict[str, Row], row_id: str, **values: Any) -> Row:
    row = rows.setdefault(row_id, {"id": row_id})
    row.update(values)
    return row


def stable_id(prefix: str, value: str) -> str:
    return f"{prefix}-{hashlib.sha256(value.encode()).hexdigest()[:20]}"


def parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def local_time(value: str, zone: str = "Europe/Moscow") -> str:
    try:
        tz = ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        tz = ZoneInfo("Europe/Moscow")
    return parse_datetime(value).astimezone(tz).isoformat(timespec="seconds")[:19]


def validate_rows(rows: Any) -> None:
    if not isinstance(rows, list) or any(
        not isinstance(row, dict) or not isinstance(row.get("id"), str) for row in rows
    ):
        raise ValueError("Expected rows with string ids")


def ensure_workspace_shape(db: Row) -> Row:
    if not isinstance(db, dict):
        raise ValueError("Expected workspace object")
    for key in DB_ROWS:
        validate_rows(db.setdefault(key, []))
    voice = db.setdefault("voice", {})
    if not isinstance(voice, dict):
        raise ValueError("Expected voice object")
    voice["format"] = 2
    for key in VOICE_ROWS:
        validate_rows(voice.setdefault(key, []))
    for key in ("drafts", "attempts"):
        if not isinstance(voice.setdefault(key, {}), dict):
            raise ValueError(f"{key} must be an object")
    return db


def mock_absolute(url: str) -> str:
    if url.startswith("/mock-external/"):
        return "http://127.0.0.1:8000" + url
    return url


def resource_id(rows: dict[str, Row], campaign_id: str, name: str, key: str) -> str:
    row = rows.get(name)
    if row and row.get("campaign") not in (None, campaign_id):
        return f"{campaign_id}:{name}"
    if row and row.get(key) not in (None, name):
        return f"{campaign_id}:{name}"
    return name


def phone_key(phone: str) -> str:
    return normalize_phone_e164(phone) or phone.strip()


def select_resources(ids: list[str], catalog: list[Row], snapshot: list[Row]) -> list[Row]:
    resources = index_rows(catalog)
    resources.update(index_rows(snapshot))
    return [resources[key] for key in ids if key in resources]


def tool_backend_name(tool: Row) -> str:
    name = tool.get("backendName") or re.sub(r"[^a-zA-Z0-9_]", "_", tool["id"])
    if name in BUILTIN_TOOL_NAMES:
        name = f"custom_{name}"
    return name


def valid_voice_id(value: str | None) -> str | None:
    candidate = (value or "").strip()
    return candidate if re.fullmatch(r"[a-zA-Z0-9]{20}", candidate) else None


def active_config(db: Row, row: Row, versions: dict[str, Row]) -> tuple[Row, Row]:
    version = versions.get(row.get("activeVersion"), {})
    c = version.get("config") or db["voice"]["drafts"].get(row["id"]) or {}
    return c, version


def _pick_float(agent: Row, key: str, previous_kb: Any, attr: str) -> float | None:
    if key not in agent:
        return getattr(previous_kb, attr, None)
    raw = agent.get(key)
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return float(str(raw).replace(",", "."))
    except (TypeError, ValueError):
        return getattr(previous_kb, attr, None)


def _pick_str(agent: Row, key: str, previous_kb: Any, attr: str) -> str | None:
    if key not in agent:
        return getattr(previous_kb, attr, None)
    clean = str(agent.get(key) or "").strip()
    return clean or None


def compile_agent_audio_fields(agent: Row, previous_kb: Any) -> Row:
    gender = _pick_str(agent, "gender", previous_kb, "agent_gender")
    return {
        "agent_gender": gender if gender in {"male", "female"} else None,
        "tts_stability": _pick_float(agent, "stability", previous_kb, "tts_stability"),
        "tts_similarity_boost": _pick_float(agent, "similarityBoost", previous_kb, "tts_similarity_boost"),
        "filter_preset": _pick_str(agent, "filterPreset", previous_kb, "filter_preset"),
        "audio_distance": _pick_float(agent, "distance", previous_kb, "audio_distance"),
        "room_reverb": _pick_str(agent, "roomReverb", previous_kb, "room_reverb"),
        "bg_sound": _pick_str(agent, "bgSound", previous_kb, "bg_sound"),
        "bg_volume": _pick_float(agent, "bgVolume", previous_kb, "bg_volume"),
        "bg_noise_id": _pick_str(agent, "bgNoiseId", previous_kb, "bg_noise_id"),
        "gain_db": _pick_float(agent, "gainDb", previous_kb, "gain_db"),
    }
