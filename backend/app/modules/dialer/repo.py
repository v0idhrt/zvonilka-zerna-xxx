from __future__ import annotations

from typing import Any

from app.kernel.json_store import JsonStore
from app.modules.dialer.contracts import DEFAULT_CAMPAIGN_DIALER_STATE

_DIALER_STATE_FILE = "dialer_state.json"


class DialerRepository:
    """Typed repository exclusively owning dialer_state.json via JsonStore."""

    def __init__(self, store: JsonStore) -> None:
        self._store = store

    def _read_all(self) -> dict[str, dict[str, Any]]:
        raw = self._store.read_raw(_DIALER_STATE_FILE, {})
        if not isinstance(raw, dict):
            return {}
        return {str(key): dict(value) for key, value in raw.items() if isinstance(value, dict)}

    def get_state(self, campaign_id: str) -> dict[str, Any]:
        states = self._read_all()
        return dict(states.get(campaign_id, DEFAULT_CAMPAIGN_DIALER_STATE))

    def save_state(self, campaign_id: str, state: dict[str, Any]) -> dict[str, Any]:
        with self._store.lock:
            states = self._read_all()
            states[campaign_id] = dict(state)
            self._store.write_raw(_DIALER_STATE_FILE, states)
            return dict(state)

    def update_state(
        self,
        campaign_id: str,
        updates: dict[str, Any] | None = None,
        *,
        increments: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        with self._store.lock:
            states = self._read_all()
            current = dict(states.get(campaign_id, DEFAULT_CAMPAIGN_DIALER_STATE))
            if updates:
                current.update(updates)
            for key, delta in (increments or {}).items():
                current[key] = int(current.get(key, 0)) + int(delta)
            states[campaign_id] = current
            self._store.write_raw(_DIALER_STATE_FILE, states)
            return dict(current)

    def delete_state(self, campaign_id: str) -> bool:
        with self._store.lock:
            states = self._read_all()
            removed = states.pop(campaign_id, None) is not None
            if removed:
                self._store.write_raw(_DIALER_STATE_FILE, states)
            return removed

    def delete_campaign_state(self, campaign_id: str) -> bool:
        return self.delete_state(campaign_id)
