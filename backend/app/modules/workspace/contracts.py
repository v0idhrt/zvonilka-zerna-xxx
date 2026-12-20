from __future__ import annotations

from typing import Any, Protocol

from pydantic import BaseModel


class WorkspaceSnapshot(BaseModel):
    db: dict[str, Any]


class WorkspaceUpdate(WorkspaceSnapshot):
    sync_elevenlabs: bool = False


class WorkspaceTelephonyPort(Protocol):
    async def list_caller_ids(self) -> dict[str, Any]: ...


class WorkspaceDialerPort(Protocol):
    def get_campaign_state(self, campaign_id: str) -> dict[str, Any]: ...

    def set_campaign_enabled(
        self,
        campaign_id: str,
        enabled: bool | None = None,
        concurrency: int | None = None,
    ) -> dict[str, Any]: ...
