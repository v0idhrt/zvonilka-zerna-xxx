from __future__ import annotations

from typing import Any

from app.kernel.json_store import JsonStore

IDEMPOTENCY_FILE = "idempotency.json"


class IdempotencyStore:
    """Exclusively owns idempotency.json across tool_idempotency, voximplant_events, and asterisk_events."""

    def __init__(self, store: JsonStore) -> None:
        self._store = store
        self.tool_idempotency: dict[str, dict[str, Any]] = {}
        self.voximplant_events: dict[str, dict[str, Any]] = {}
        self.asterisk_events: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        with self._store.lock:
            raw = self._store.read_raw(IDEMPOTENCY_FILE, {})
            if isinstance(raw, dict):
                self.tool_idempotency = dict(raw.get("tool_idempotency", {}))
                self.voximplant_events = dict(raw.get("voximplant_events", {}))
                self.asterisk_events = dict(raw.get("asterisk_events", {}))

    def _persist(self) -> None:
        with self._store.lock:
            self._store.write_raw(
                IDEMPOTENCY_FILE,
                {
                    "tool_idempotency": self.tool_idempotency,
                    "voximplant_events": self.voximplant_events,
                    "asterisk_events": self.asterisk_events,
                },
            )

    def get_tool(self, idem_key: str) -> dict[str, Any] | None:
        with self._store.lock:
            return self.tool_idempotency.get(idem_key)

    def set_tool(self, idem_key: str, payload: dict[str, Any]) -> None:
        with self._store.lock:
            self.tool_idempotency[idem_key] = payload
            self._persist()

    def get_voximplant_event(self, dedup_key: str) -> dict[str, Any] | None:
        with self._store.lock:
            return self.voximplant_events.get(dedup_key)

    def set_voximplant_event(self, dedup_key: str, payload: dict[str, Any]) -> None:
        with self._store.lock:
            self.voximplant_events[dedup_key] = payload
            self._persist()

    def get_asterisk_event(self, dedup_key: str) -> dict[str, Any] | None:
        with self._store.lock:
            return self.asterisk_events.get(dedup_key)

    def set_asterisk_event(self, dedup_key: str, payload: dict[str, Any]) -> None:
        with self._store.lock:
            self.asterisk_events[dedup_key] = payload
            self._persist()
