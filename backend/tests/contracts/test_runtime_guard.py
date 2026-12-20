from __future__ import annotations

from pathlib import Path
import shutil

from pydantic import BaseModel

from app.bootstrap.container import RuntimeContainer
from app.kernel.idempotency import IdempotencyStore
from app.kernel.json_store import DEFAULT_RUNTIME_DIR, JsonCollection, JsonStore


class _SampleItem(BaseModel):
    id: str
    title: str


def test_json_store_atomic_persistence_aliasing_and_corrupt_quarantine(tmp_path: Path) -> None:
    store = JsonStore(runtime_dir=tmp_path / "rt")
    coll = JsonCollection(store=store, filename="sample.json", model=_SampleItem, key_field="id")

    item = _SampleItem(id="a1", title="Пшеница")
    coll.save(item)
    # Must preserve live instance identity (F3 aliasing contract)
    fetched = coll.get("a1")
    assert fetched is item

    # Reload from disk into a new JsonStore
    store2 = JsonStore(runtime_dir=tmp_path / "rt")
    coll2 = JsonCollection(store=store2, filename="sample.json", model=_SampleItem, key_field="id")
    assert coll2.get("a1") == _SampleItem(id="a1", title="Пшеница")

    # Corrupt file must be quarantined instead of silently overwritten without trace (F2 protection)
    bad_file = tmp_path / "rt" / "corrupt.json"
    bad_file.write_text("{broken json", encoding="utf-8")
    recovered = store2.read_raw("corrupt.json", default=[])
    assert recovered == []
    quarantined = list((tmp_path / "rt").glob("corrupt.json.corrupt-*"))
    assert len(quarantined) == 1


def test_idempotency_store_preserves_dual_namespaces(tmp_path: Path) -> None:
    store = JsonStore(runtime_dir=tmp_path / "rt")
    idem = IdempotencyStore(store)
    idem.set_tool("k1", {"ok": True})
    idem.set_voximplant_event("ev1", {"received": True})

    idem_reloaded = IdempotencyStore(JsonStore(runtime_dir=tmp_path / "rt"))
    assert idem_reloaded.get_tool("k1") == {"ok": True}
    assert idem_reloaded.get_voximplant_event("ev1") == {"received": True}


def test_existing_runtime_json_files_load_cleanly_in_modular_container(tmp_path: Path) -> None:
    copied_rt = tmp_path / "runtime_copy"
    if DEFAULT_RUNTIME_DIR.exists():
        shutil.copytree(DEFAULT_RUNTIME_DIR, copied_rt)
    container = RuntimeContainer(
        runtime_dir=copied_rt,
        env_path=tmp_path / ".env",
        load_process_env=False,
    )
    assert container.campaigns.get_campaign("agro-procurement-default") is not None
