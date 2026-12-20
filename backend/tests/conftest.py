from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterator

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROD_RUNTIME_DIR = BACKEND_DIR / "data" / "runtime"


def _snapshot_runtime_hashes() -> dict[str, str]:
    if not PROD_RUNTIME_DIR.exists():
        return {}
    snap: dict[str, str] = {}
    for p in sorted(PROD_RUNTIME_DIR.glob("*")):
        if p.is_file():
            snap[p.name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


@pytest.fixture(scope="session", autouse=True)
def guard_production_runtime_data() -> Iterator[None]:
    """Fails the test session immediately if any test leaks writes into backend/data/runtime/."""
    before = _snapshot_runtime_hashes()
    yield
    after = _snapshot_runtime_hashes()
    assert after == before, (
        "Tests leaked disk writes into production backend/data/runtime/! "
        f"Before={sorted(before.keys())}, After={sorted(after.keys())}"
    )
