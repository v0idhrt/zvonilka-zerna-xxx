from __future__ import annotations

from typing import Any

import httpx
from urllib.parse import urlparse


def is_local_mock_url(url: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    port = parsed.port
    if host in {"127.0.0.1", "localhost", "0.0.0.0", "testserver"}:
        if port in {None, 8000} and parsed.path.startswith("/mock-external/"):
            return True
    return False


class HttpClientFactory:
    """Container-scoped HTTP client factory replacing global _ASGI_APP state."""

    def __init__(self, asgi_app: Any | None = None) -> None:
        self._asgi_app = asgi_app

    def bind_asgi_app(self, asgi_app: Any) -> None:
        self._asgi_app = asgi_app

    def transport_for(self, url: str) -> httpx.ASGITransport | None:
        if self._asgi_app is not None and is_local_mock_url(url):
            return httpx.ASGITransport(app=self._asgi_app)
        return None

    def create_client(self, url: str, *, timeout: float = 10.0, **kwargs: Any) -> httpx.AsyncClient:
        transport = self.transport_for(url)
        if transport is not None:
            return httpx.AsyncClient(transport=transport, timeout=timeout, **kwargs)
        return httpx.AsyncClient(timeout=timeout, **kwargs)
