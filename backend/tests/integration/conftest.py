from __future__ import annotations

from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
import httpx
import pytest

from app.bootstrap.container import RuntimeContainer
from app.bootstrap.factory import create_app


@pytest.fixture
def container(tmp_path: Path) -> RuntimeContainer:
    return RuntimeContainer(
        runtime_dir=tmp_path / "runtime",
        env_path=tmp_path / ".env",
        load_process_env=False,
    )


@pytest.fixture
def test_app(container: RuntimeContainer) -> FastAPI:
    return create_app(container=container, start_dialer=False)


@pytest.fixture
async def client(test_app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
        yield ac
