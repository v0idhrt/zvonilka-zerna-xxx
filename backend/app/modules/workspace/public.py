from __future__ import annotations

from app.modules.workspace.contracts import (
    WorkspaceDialerPort,
    WorkspaceSnapshot,
    WorkspaceTelephonyPort,
    WorkspaceUpdate,
)
from app.modules.workspace.domain.constants import (
    AGRO,
    ASTERISK_MOBILE_PROFILE,
    ASTERISK_PROFILE,
    MOBILE_PROFILE,
    PROFILE,
)
from app.modules.workspace.repo import WorkspaceRepository
from app.modules.workspace.router import router
from app.modules.workspace.service import WorkspaceService

__all__ = [
    "AGRO",
    "ASTERISK_MOBILE_PROFILE",
    "ASTERISK_PROFILE",
    "MOBILE_PROFILE",
    "PROFILE",
    "WorkspaceDialerPort",
    "WorkspaceRepository",
    "WorkspaceService",
    "WorkspaceSnapshot",
    "WorkspaceTelephonyPort",
    "WorkspaceUpdate",
    "router",
]
