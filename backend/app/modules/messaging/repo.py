from __future__ import annotations

from app.kernel.json_store import JsonCollection, JsonStore
from app.modules.messaging.contracts import (
    FollowupMessageRecord,
    MessengerAccountProfile,
)


class MessagingRepository:
    """Typed repository owning messages.json and messaging_profiles.json."""

    def __init__(self, store: JsonStore) -> None:
        self._store = store
        self._messages: JsonCollection[FollowupMessageRecord] = JsonCollection(
            store,
            "messages.json",
            FollowupMessageRecord,
            key_field="id",
        )
        self._profiles: JsonCollection[MessengerAccountProfile] = JsonCollection(
            store,
            "messaging_profiles.json",
            MessengerAccountProfile,
            key_field="id",
        )

    def save_message(self, msg: FollowupMessageRecord) -> FollowupMessageRecord:
        return self._messages.save(msg)

    def get_message(self, message_id: str) -> FollowupMessageRecord | None:
        return self._messages.get(message_id)

    def delete_message(self, message_id: str) -> bool:
        return self._messages.delete(message_id)

    def list_messages(
        self,
        campaign_id: str | None = None,
        attempt_id: str | None = None,
    ) -> list[FollowupMessageRecord]:
        items = self._messages.values()
        if campaign_id:
            items = [m for m in items if m.campaign_id == campaign_id]
        if attempt_id:
            items = [m for m in items if m.attempt_id == attempt_id]
        return sorted(items, key=lambda m: m.created_at, reverse=True)

    def list_messaging_profiles(self) -> list[MessengerAccountProfile]:
        return sorted(
            self._profiles.values(),
            key=lambda p: p.created_at or p.id,
        )

    def get_messaging_profile(self, profile_id: str) -> MessengerAccountProfile | None:
        return self._profiles.get(profile_id)

    def get_messaging_profile_for_agent(self, agent_id: str) -> MessengerAccountProfile | None:
        for p in self._profiles.values():
            if p.agent_id and p.agent_id == agent_id:
                return p
        return None

    def save_messaging_profile(self, profile: MessengerAccountProfile) -> MessengerAccountProfile:
        return self._profiles.save(profile)

    def delete_messaging_profile(self, profile_id: str) -> bool:
        return self._profiles.delete(profile_id)
