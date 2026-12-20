from __future__ import annotations

from typing import Any

from app.kernel.json_store import JsonStore

WORKSPACE_FILENAME = "ui_workspace.json"


class WorkspaceRepository:
    """Repository owning ui_workspace.json snapshot persistence."""

    def __init__(self, store: JsonStore) -> None:
        self._store = store

    def load(self) -> dict[str, Any] | None:
        raw = self._store.read_raw(WORKSPACE_FILENAME, None)
        return raw if isinstance(raw, dict) else None

    def save(self, db: dict[str, Any]) -> None:
        self._store.write_raw(WORKSPACE_FILENAME, db)
