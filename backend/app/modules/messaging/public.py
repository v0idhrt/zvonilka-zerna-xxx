from __future__ import annotations

from app.modules.messaging.contracts import (
    CHANNEL_LABELS_RU,
    FollowupChannelType,
    FollowupMessageRecord,
    FollowupMessageStatusType,
    MessengerAccountProfile,
    MessengerAccountProfilePublic,
    MessengerAccountProfileUpsert,
    SendFollowupRequest,
)
from app.modules.messaging.repo import MessagingRepository
from app.modules.messaging.router import router
from app.modules.messaging.service import MessagingService

__all__ = [
    "CHANNEL_LABELS_RU",
    "FollowupChannelType",
    "FollowupMessageStatusType",
    "FollowupMessageRecord",
    "SendFollowupRequest",
    "MessengerAccountProfile",
    "MessengerAccountProfileUpsert",
    "MessengerAccountProfilePublic",
    "MessagingRepository",
    "MessagingService",
    "router",
]
