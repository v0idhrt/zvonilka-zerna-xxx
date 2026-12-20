from __future__ import annotations

import json
import os
from pathlib import Path
import threading
import time
from typing import Any, Generic, TypeVar
from uuid import uuid4

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_RUNTIME_DIR = BACKEND_DIR / "data" / "runtime"


class JsonStore:
    """Coordinated thread-safe atomic JSON file store with corrupt-file quarantine."""

    def __init__(self, runtime_dir: Path | None = None) -> None:
        self.runtime_dir = runtime_dir or DEFAULT_RUNTIME_DIR
        self.lock = threading.RLock()
        self.runtime_dir.mkdir(parents=True, exist_ok=True)

    def read_raw(self, filename: str, default: Any) -> Any:
        with self.lock:
            path = self.runtime_dir / filename
            if not path.exists():
                return default
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                ts = int(time.time() * 1000)
                quarantine = self.runtime_dir / f"{filename}.corrupt-{ts}"
                try:
                    os.replace(path, quarantine)
                except OSError:
                    pass
                return default

    def write_raw(self, filename: str, payload: Any) -> None:
        with self.lock:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            path = self.runtime_dir / filename
            tmp_path = self.runtime_dir / f".{filename}.{uuid4().hex[:8]}.tmp"
            tmp_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp_path, path)


class JsonCollection(Generic[T]):
    """Typed single-file Pydantic collection preserving live object identity in memory."""

    def __init__(
        self,
        store: JsonStore,
        filename: str,
        model: type[T],
        key_field: str = "id",
    ) -> None:
        self._store = store
        self._filename = filename
        self._model = model
        self._key_field = key_field
        self._items: dict[str, T] = {}
        self.reload()

    @property
    def lock(self) -> threading.RLock:
        return self._store.lock

    def reload(self) -> None:
        with self._store.lock:
            raw_list = self._store.read_raw(self._filename, [])
            loaded: dict[str, T] = {}
            if isinstance(raw_list, list):
                for entry in raw_list:
                    if isinstance(entry, dict) and self._key_field in entry:
                        obj = self._model.model_validate(entry)
                        loaded[str(getattr(obj, self._key_field))] = obj
            self._items = loaded

    def persist(self) -> None:
        with self._store.lock:
            self._store.write_raw(
                self._filename,
                [item.model_dump() for item in self._items.values()],
            )

    def get(self, key: str) -> T | None:
        with self._store.lock:
            return self._items.get(key)

    def values(self) -> list[T]:
        with self._store.lock:
            return list(self._items.values())

    def save(self, item: T) -> T:
        with self._store.lock:
            key = str(getattr(item, self._key_field))
            self._items[key] = item
            self.persist()
            return item

    def delete(self, key: str) -> bool:
        with self._store.lock:
            if key not in self._items:
                return False
            del self._items[key]
            self.persist()
            return True

    def contains(self, key: str) -> bool:
        with self._store.lock:
            return key in self._items
