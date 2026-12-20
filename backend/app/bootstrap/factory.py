from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware

from app.bootstrap.container import RuntimeContainer
from app.kernel.local_control import require_local_control
from app.kernel.settings_models import HealthResponse
from app.modules.calls.public import router as calls_refusals_router
from app.modules.campaigns.public import router as campaigns_router
from app.modules.contacts.public import router as contacts_router
from app.modules.dialer.public import router as dialer_router
from app.modules.export.public import router as export_router
from app.modules.messaging.public import router as messaging_router
from app.modules.mock_external.public import router as mock_external_router
from app.modules.postcall.public import router as postcall_router
from app.modules.system.public import router as system_router
from app.modules.telephony.public import router as telephony_router
from app.modules.tools.public import router as tools_router
from app.modules.voice.public import router as voice_router
from app.modules.workspace.public import router as workspace_router


def create_app(
    *,
    container: RuntimeContainer | None = None,
    runtime_dir: Path | None = None,
    env_path: Path | None = None,
    load_process_env: bool = True,
    start_dialer: bool = True,
) -> FastAPI:
    runtime = container or RuntimeContainer(
        runtime_dir=runtime_dir,
        env_path=env_path,
        load_process_env=load_process_env,
    )

    async def guard_phone(request: Request) -> None:
        cid = request.path_params.get("campaign_id")
        if not cid or not request.url.path.endswith(("/start", "/tick")):
            return
        campaign = runtime.dialer.get_campaign(cid)
        mobile = campaign.delivery.provider == "asterisk_mobile"
        if not mobile:
            if request.headers.get("x-mobile-control") == "1":
                raise HTTPException(409, "Изменился профиль кампании. Проверьте выбранную линию.")
            return
        require_local_control(request)
        line = runtime.telephony.mobile.status()
        if not line["ready"]:
            raise HTTPException(409, line["message"])
        if not campaign.elevenlabs_agent_id:
            raise HTTPException(409, "Сначала синхронизируйте голосового агента.")

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if start_dialer:
            runtime.dialer.pause_mobile_campaigns()
            runtime.dialer.start_background_loop(interval_seconds=15.0)
        try:
            yield
        finally:
            if start_dialer:
                await runtime.dialer.stop_background_loop()
            await runtime.telephony.mobile.disconnect(shutdown=True)

    app = FastAPI(
        title="Zero-Code Autonomous Voice AI Platform Core",
        version="0.2.0",
        lifespan=lifespan,
        description=(
            "Ультра-универсальное ядро автономных голосовых ИИ-менеджеров "
            "(5 Zero-Code блоков, Autonomous Dialer, ElevenLabs ConvAI RU, Контур 2 1:N + Provenance, Voximplant RU SIP)."
        ),
    )
    app.state.container = runtime
    runtime.http_factory.bind_asgi_app(app)

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"https?://.*",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health", response_model=HealthResponse, tags=["system"])
    async def root_health_alias(request: Request) -> HealthResponse:
        return request.app.state.container.system.get_health()

    @app.get("/v1/models", include_in_schema=False)
    async def noop_openai_models_probe() -> dict[str, object]:
        """Silences background 404 log noise from local IDE/LLM tools probing port 8000 for OpenAI-compatible servers."""
        return {"object": "list", "data": []}

    # Explicit deterministic router registration order
    app.include_router(system_router)
    app.include_router(voice_router)
    app.include_router(campaigns_router)
    app.include_router(postcall_router)
    app.include_router(tools_router)
    app.include_router(calls_refusals_router)
    app.include_router(contacts_router)
    app.include_router(telephony_router)
    app.include_router(dialer_router, dependencies=[Depends(guard_phone)])
    app.include_router(export_router)
    app.include_router(messaging_router)
    app.include_router(mock_external_router)
    app.include_router(workspace_router)

    return app
