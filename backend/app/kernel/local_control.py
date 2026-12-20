from urllib.parse import urlsplit

from fastapi import HTTPException, Request


def require_local_control(request: Request) -> None:
    local = {"localhost", "127.0.0.1", "::1"}
    origin = request.headers.get("origin")
    if (not request.client or request.client.host not in local
            or request.url.hostname not in local
            or (origin and urlsplit(origin).hostname not in local)):
        raise HTTPException(403, "Управление телефоном доступно только с этого компьютера.")
    if request.method == "POST" and request.headers.get("x-mobile-control") != "1":
        raise HTTPException(403, "Требуется подтверждение управления телефоном.")
