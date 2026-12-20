"""Local-only supervisor for the paired phone. No user-supplied commands or ARI hosts."""
from __future__ import annotations

import asyncio
import os
from functools import partial
from pathlib import Path

import httpx

from app.kernel.settings import SettingsManager
from app.modules.telephony.asterisk_adapter import AsteriskClient

KIT = Path(__file__).resolve().parents[4] / "asterisk"
CONTAINER = "zvonilka-mobile"
ARI = "http://127.0.0.1:8088/ari"


class MobileUnavailable(RuntimeError):
    pass


async def docker(*args: str, timeout: int = 6) -> str:
    proc = await asyncio.create_subprocess_exec(
        "docker", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except (TimeoutError, asyncio.CancelledError):
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    if proc.returncode:
        raise MobileUnavailable("Проверьте Docker и локальный контейнер zvonilka-mobile.")
    return out.decode(errors="replace").strip()


def phone_state(table: str) -> str:
    for row in table.splitlines():
        fields = row.split()
        if len(fields) >= 6 and fields[0] == "galaxy" and fields[4] == "Yes":
            return {"Free": "ready", "Busy": "busy", "SMS": "busy"}.get(fields[5], "connecting")
    return "connecting"


class MobileHost:
    def __init__(self, settings: SettingsManager, kit: Path = KIT) -> None:
        self.settings = settings
        self.kit = kit
        self.profile = SettingsManager(kit / ".mobile" / ".env", load_process_env=False)
        self.client = AsteriskClient(self.profile, partial(httpx.AsyncClient, trust_env=False))
        self.bridge: asyncio.subprocess.Process | None = None
        self.owns_container = False

    def problem(self) -> str | None:
        if not self.client.is_configured() or self.profile.settings.asterisk_ari_url != ARI:
            return "Настройте локальный профиль Asterisk в asterisk/.mobile/.env."
        if not self.settings.settings.elevenlabs_api_key:
            return "Добавьте ключ ElevenLabs в настройках сервера."
        if not (self.kit / "ari_elevenlabs_bridge.js").is_file():
            return "Не найден голосовой мост Asterisk."
        return None

    @property
    def backend(self) -> str:
        return f"http://127.0.0.1:{self.settings.settings.backend_port}"

    async def ensure(self) -> None:
        running = await docker("inspect", "--format", "{{.State.Running}}", CONTAINER)
        if running != "true":
            await docker("start", CONTAINER, timeout=15)
            self.owns_container = True
        if self.bridge is not None and self.bridge.returncode is None:
            return
        cfg = self.profile.settings
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "ASTERISK_ARI_URL": ARI,
            "ASTERISK_ARI_USERNAME": cfg.asterisk_ari_username,
            "ASTERISK_ARI_PASSWORD": cfg.asterisk_ari_password,
            "ASTERISK_STASIS_APP": cfg.asterisk_stasis_app,
            "ELEVENLABS_API_KEY": self.settings.settings.elevenlabs_api_key,
            "BACKEND_BASE_URL": self.backend,
            "EXTERNAL_MEDIA_BIND_HOST": "127.0.0.1",
            "ZVONILKA_MOBILE": "1",
        }
        self.bridge = await asyncio.create_subprocess_exec(
            "node", str(self.kit / "ari_elevenlabs_bridge.js"), env=env,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )

    async def probe(self) -> tuple[str, set[str]]:
        if not self.bridge or self.bridge.returncode is not None:
            raise MobileUnavailable("Голосовой мост остановлен. Восстанавливаем соединение.")
        cfg = self.profile.settings
        async with httpx.AsyncClient(
            auth=(cfg.asterisk_ari_username, cfg.asterisk_ari_password), timeout=2, trust_env=False,
        ) as api:
            channels = (await api.get(f"{ARI}/channels")).raise_for_status().json()
            app = await api.get(f"{ARI}/applications/{cfg.asterisk_stasis_app}")
        ids = {c["id"] for c in channels if c.get("name", "").startswith("Mobile/")}
        if ids:
            return "busy", ids
        if app.status_code == 404:
            return "connecting", ids
        app.raise_for_status()
        table = await docker("exec", CONTAINER, "asterisk", "-rx", "mobile show devices")
        return phone_state(table), ids

    async def stop(self) -> None:
        if self.bridge is not None and self.bridge.returncode is None:
            self.bridge.terminate()
            try:
                await asyncio.wait_for(self.bridge.wait(), 5)
            except TimeoutError:
                self.bridge.kill()
                await self.bridge.wait()
        self.bridge = None
        if self.owns_container:
            await docker("stop", "-t", "5", CONTAINER, timeout=12)
            self.owns_container = False
