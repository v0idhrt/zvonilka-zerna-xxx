from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

E = TypeVar("E")


@dataclass(frozen=True)
class CampaignDeleted:
    campaign_id: str


@dataclass(frozen=True)
class CredentialsRotated:
    elevenlabs_key_changed: bool = False


class EventChannel(Generic[E]):
    def __init__(self) -> None:
        self._subscribers: list[Callable[[E], None]] = []

    def subscribe(self, handler: Callable[[E], None]) -> None:
        self._subscribers.append(handler)

    def emit(self, event: E) -> None:
        for handler in list(self._subscribers):
            handler(event)


class EventBus:
    """Synchronous in-process domain events eliminating upward/circular slice dependencies."""

    def __init__(self) -> None:
        self.campaign_deleted: EventChannel[CampaignDeleted] = EventChannel()
        self.credentials_rotated: EventChannel[CredentialsRotated] = EventChannel()
